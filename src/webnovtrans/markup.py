"""Inline-markup codec.

Instead of sending raw HTML to the model, each paragraph is converted to plain
text where inline elements become numbered placeholders::

    <p>He drew <em>Frostbite</em>.<br/>Silence.</p>
        ->  "He drew <g1>Frostbite</g1>.<x2/>Silence."

* ``<gN>...</gN>`` : an element with text content (em, strong, a, span...)
* ``<xN/>``        : an opaque element (br, img, empty anchors, comments...)

The attributes live on our side, never in the prompt, so the model cannot
corrupt them and we spend far fewer tokens.  After translation the output is
*validated* (every placeholder present exactly once, properly nested) and
re-injected by cloning the original elements.

Text is XML-escaped (``& < >``) in the prompt so that a literal ``<`` in the
book can never be mistaken for a placeholder.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Union

from lxml import etree

from .errors import MarkupError

# -- element classification --------------------------------------------------

#: Inline elements whose *text* may be translated (wrapped as <gN>).
INLINE_TAGS = frozenset(
    "a abbr b bdi bdo big cite data del dfn em font i ins mark nobr q rp rt "
    "ruby s small span strike strong sub sup time tt u label".split()
)

#: Inline elements kept verbatim, never translated (wrapped as <xN/>).
OPAQUE_TAGS = frozenset(
    "img br wbr svg math script style code kbd samp var audio video object "
    "iframe canvas image input button".split()
)

_WS = re.compile(r"[ \t\r\n\f]+")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_TOKEN = re.compile(r"<g(\d+)>|</g(\d+)>|<x(\d+)\s*/>")
_G_TOKEN = re.compile(r"</?g\d+>")
_STRAY_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_ENTITY = re.compile(r"&(lt|gt|amp|quot|apos);")
_ENTITY_MAP = {"lt": "<", "gt": ">", "amp": "&", "quot": '"', "apos": "'"}


def local_name(el: etree._Element) -> str | None:
    """Lower-case local tag name, or ``None`` for comments / PIs / entities."""
    tag = el.tag
    if not isinstance(tag, str):
        return None
    return etree.QName(tag).localname.lower()


def is_inline(el: etree._Element) -> bool:
    """True if *el* can live inside a run of text (recursively pure inline)."""
    name = local_name(el)
    if name is None or name in OPAQUE_TAGS:
        return True
    if name not in INLINE_TAGS:
        return False
    return all(is_inline(child) for child in el)


def has_text(el: etree._Element) -> bool:
    """True if *el* contains any non-whitespace text (own text or descendants')."""
    if (el.text or "").strip() and isinstance(el.tag, str):
        return True
    for child in el:
        if isinstance(child.tag, str) and has_text(child):
            return True
        if (child.tail or "").strip():
            return True
    return False


def is_opaque(el: etree._Element) -> bool:
    name = local_name(el)
    return name is None or name in OPAQUE_TAGS or not has_text(el)


def has_letters(text: str) -> bool:
    """True if *text* holds something worth translating (any letter, any script)."""
    return any(ch.isalpha() for ch in text)


# -- escaping ----------------------------------------------------------------


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def unescape(text: str) -> str:
    return _ENTITY.sub(lambda m: _ENTITY_MAP[m.group(1)], text)


def _clean(text: str) -> str:
    return _CTRL.sub("", unescape(text))


# -- encoding ----------------------------------------------------------------


@dataclass
class Encoded:
    """A paragraph converted to marked-up text, plus what is needed to rebuild it."""

    text: str
    #: placeholder number -> template element (live reference to the source)
    registry: dict[int, etree._Element] = field(default_factory=dict)
    #: placeholder number -> "g" (wrapping) or "x" (opaque)
    kinds: dict[int, str] = field(default_factory=dict)


class _Encoder:
    def __init__(self) -> None:
        self.n = 0
        self.parts: list[str] = []
        self.enc = Encoded("")

    def text(self, s: str | None) -> None:
        if s:
            self.parts.append(escape(_WS.sub(" ", s)))

    def nodes(self, children: list[etree._Element]) -> None:
        for child in children:
            self.n += 1
            n = self.n
            self.enc.registry[n] = child
            if is_opaque(child):
                self.enc.kinds[n] = "x"
                self.parts.append(f"<x{n}/>")
            else:
                self.enc.kinds[n] = "g"
                self.parts.append(f"<g{n}>")
                self.text(child.text)
                self.nodes(list(child))
                self.parts.append(f"</g{n}>")
            self.text(child.tail)


def encode_run(lead: str | None, children: list[etree._Element]) -> Encoded:
    """Encode ``lead`` text followed by sibling *children* (with their tails)."""
    enc = _Encoder()
    enc.text(lead)
    enc.nodes(children)
    enc.enc.text = "".join(enc.parts).strip()
    return enc.enc


# -- parsing / validation ----------------------------------------------------


@dataclass
class _Node:
    kind: str  # "g" | "x"
    n: int
    children: list[Union[str, "_Node"]] = field(default_factory=list)


def _parse(translated: str) -> list[Union[str, _Node]]:
    root = _Node("root", 0)
    stack = [root]
    pos = 0
    for m in _TOKEN.finditer(translated):
        if m.start() > pos:
            stack[-1].children.append(translated[pos:m.start()])
        pos = m.end()
        if m.group(1):  # <gN>
            node = _Node("g", int(m.group(1)))
            stack[-1].children.append(node)
            stack.append(node)
        elif m.group(2):  # </gN>
            n = int(m.group(2))
            if len(stack) < 2 or stack[-1].n != n:
                raise MarkupError(f"unbalanced closing tag </g{n}>")
            stack.pop()
        else:  # <xN/>
            stack[-1].children.append(_Node("x", int(m.group(3))))
    if pos < len(translated):
        stack[-1].children.append(translated[pos:])
    if len(stack) != 1:
        raise MarkupError(f"unclosed tag <g{stack[-1].n}>")
    return root.children


def _walk(items: list[Union[str, _Node]]):
    for it in items:
        if isinstance(it, str):
            yield it
        else:
            yield it
            yield from _walk(it.children)


def validate(translated: str, enc: Encoded, *, allow_missing_g: bool = False) -> None:
    """Raise :class:`MarkupError` unless *translated* honours the contract."""
    if not translated.strip():
        raise MarkupError("empty translation")
    items = _parse(translated)
    seen: dict[int, int] = {}
    for it in _walk(items):
        if isinstance(it, str):
            if _STRAY_TAG.search(it):
                raise MarkupError(f"unexpected tag in text: {_STRAY_TAG.search(it).group(0)}")
            continue
        if it.n not in enc.registry or enc.kinds[it.n] != it.kind:
            raise MarkupError(f"unknown placeholder <{it.kind}{it.n}>")
        seen[it.n] = seen.get(it.n, 0) + 1
    for n, count in seen.items():
        if count > 1:
            raise MarkupError(f"placeholder {n} used {count} times")
    for n, kind in enc.kinds.items():
        if n not in seen and not (kind == "g" and allow_missing_g):
            raise MarkupError(f"placeholder <{kind}{n}> is missing")


def repair(translated: str, enc: Encoded) -> str | None:
    """Soft repair: drop every ``<gN>`` wrapper (formatting lost, text kept).

    Returns the repaired string if it then validates, else ``None``.  Opaque
    ``<xN/>`` placeholders (images, line breaks) are never fabricated.
    """
    candidate = _G_TOKEN.sub("", translated)
    try:
        validate(candidate, enc, allow_missing_g=True)
    except MarkupError:
        return None
    return candidate


# -- decoding ----------------------------------------------------------------


def _clone_shallow(tpl: etree._Element) -> etree._Element:
    return tpl.makeelement(tpl.tag, dict(tpl.attrib))


def _build(items: list[Union[str, _Node]], enc: Encoded) -> tuple[str, list[etree._Element]]:
    lead = ""
    elems: list[etree._Element] = []
    for it in items:
        if isinstance(it, str):
            text = _clean(it)
            if elems:
                elems[-1].tail = (elems[-1].tail or "") + text
            else:
                lead += text
            continue
        tpl = enc.registry[it.n]
        if it.kind == "g":
            el = _clone_shallow(tpl)
            inner_lead, inner = _build(it.children, enc)
            el.text = inner_lead or None
            for child in inner:
                el.append(child)
        else:
            el = copy.deepcopy(tpl)
            el.tail = None
        elems.append(el)
    return lead, elems


def decode(translated: str, enc: Encoded) -> tuple[str, list[etree._Element]]:
    """Rebuild ``(lead_text, elements)`` from validated *translated* text.

    The elements carry their tail text; the caller inserts them where the
    original run was.
    """
    return _build(_parse(translated), enc)


def flatten(marked: str) -> str:
    """Plain text of a marked-up string (placeholders removed, entities decoded)."""
    text = _TOKEN.sub(lambda m: " " if m.group(3) else "", marked)
    return _WS.sub(" ", unescape(text)).strip()
