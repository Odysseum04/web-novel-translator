"""Translatable documents: XHTML chapters, NCX table of contents, OPF metadata.

Every document exposes the same tiny interface to the pipeline::

    doc.units      -> list[TextUnit]   (what must be translated)
    unit.apply(s)  -> writes a translation back into the document tree
    doc.to_bytes() -> serialised document

so the pipeline never needs to know about HTML, XML or namespaces.

A *unit* is one **whole paragraph** (a "run" of text and inline elements
between two block elements).  It is the atomic piece of the whole project:
it is never split, in any request, under any circumstance.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from html.entities import name2codepoint
from typing import Optional

from lxml import etree

from .. import markup
from ..errors import EpubError, MarkupError
from ..tokens import estimate_tokens

_HEADING = re.compile(r"^h[1-6]$")
_NAMED_ENTITY = re.compile(rb"&([A-Za-z][A-Za-z0-9]*);")
_XML_ENTITIES = {b"lt", b"gt", b"amp", b"quot", b"apos"}

#: Block elements whose content is never translated nor visited.
SKIP_TAGS = frozenset({"script", "style", "pre", "svg", "math"})

# Boundary quality used by the chunker when it has to cut a long chapter.
BREAK_NONE, BREAK_HEADING, BREAK_SCENE = 0, 1, 2


# -- XML helpers -------------------------------------------------------------


def _replace_named_entities(data: bytes) -> bytes:
    """``&nbsp;`` & co. are not XML: turn them into numeric references."""
    def repl(m: re.Match) -> bytes:
        name = m.group(1)
        if name in _XML_ENTITIES:
            return m.group(0)
        code = name2codepoint.get(name.decode("ascii"))
        return m.group(0) if code is None else b"&#%d;" % code

    return _NAMED_ENTITY.sub(repl, data) if b"&" in data else data


def parse_xml(data: bytes, name: str) -> tuple[etree._ElementTree, bool]:
    """Parse *data*; returns ``(tree, recovered)``.  Never resolves external entities."""
    data = _replace_named_entities(data)
    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
        return etree.parse(io.BytesIO(data), parser), False
    except etree.XMLSyntaxError:
        pass
    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, recover=True)
        tree = etree.parse(io.BytesIO(data), parser)
    except etree.XMLSyntaxError as exc:
        raise EpubError(f"{name}: not parseable as XML ({exc})") from exc
    if tree.getroot() is None:
        raise EpubError(f"{name}: empty or unparseable document")
    return tree, True


def serialize_xml(tree: etree._ElementTree, original: bytes) -> bytes:
    body = etree.tostring(tree, encoding="utf-8", xml_declaration=False)
    if original.lstrip().startswith(b"<?xml"):
        return b'<?xml version="1.0" encoding="utf-8"?>\n' + body
    return body


# -- runs and units ----------------------------------------------------------


class Run:
    """A paragraph: optional lead text + consecutive inline siblings (with tails).

    ``anchor`` is the sibling just before the run (a block element, whose
    *tail* is then the lead text) or ``None`` when the run starts the parent
    (lead text = ``parent.text``).  Elements are referenced, not indexed, so
    several runs of one parent can be rewritten in any order.
    """

    def __init__(self, parent: etree._Element, anchor: Optional[etree._Element],
                 children: list[etree._Element]) -> None:
        self.parent, self.anchor, self.children = parent, anchor, children
        self._unwrap()

    @classmethod
    def whole_element(cls, el: etree._Element) -> "Run":
        return cls(el, None, list(el))

    @property
    def lead(self) -> str | None:
        return self.anchor.tail if self.anchor is not None else self.parent.text

    def _unwrap(self) -> None:
        """``<p><em>text</em></p>`` -> work inside <em>: no useless placeholder."""
        while (
            len(self.children) == 1
            and not (self.lead or "").strip()
            and not (self.children[0].tail or "").strip()
        ):
            child = self.children[0]
            if markup.is_opaque(child):
                break
            self.parent, self.anchor, self.children = child, None, list(child)

    def encode(self) -> markup.Encoded:
        return markup.encode_run(self.lead, self.children)

    def apply(self, translated: str, enc: markup.Encoded) -> None:
        lead, elements = markup.decode(translated, enc)  # build first: nothing mutated on error
        parent = self.parent
        for child in self.children:
            parent.remove(child)           # lxml drops the tail together with the element
        if self.anchor is not None:
            self.anchor.tail = lead or None
            position = parent.index(self.anchor) + 1
        else:
            parent.text = lead or None
            position = 0
        for offset, element in enumerate(elements):
            parent.insert(position + offset, element)
        self.children = elements


@dataclass(eq=False)
class TextUnit:
    """One paragraph to translate."""

    index: int                    # position among the document's units
    source: str                   # marked-up text sent to the model
    plain: str                    # placeholder-free text (glossary matching, context)
    kind: str                     # "text" | "heading" | "meta"
    break_before: int             # BREAK_* quality of the boundary preceding this unit
    _run: Run = field(repr=False, default=None)
    _enc: markup.Encoded = field(repr=False, default=None)
    tokens: int = 0
    applied: bool = False

    def __post_init__(self) -> None:
        self.tokens = estimate_tokens(self.source)

    def check(self, translated: str) -> str:
        """Validate a translation; returns the (possibly softly repaired) text.

        Raises :class:`MarkupError` if the placeholders cannot be honoured.
        """
        try:
            markup.validate(translated, self._enc)
            return translated
        except MarkupError as first:
            repaired = markup.repair(translated, self._enc)
            if repaired is None:
                raise first
            return repaired

    def apply(self, translated: str) -> None:
        self._run.apply(translated, self._enc)
        self.applied = True


def _make_unit(index: int, run: Run, kind: str, break_before: int) -> TextUnit | None:
    enc = run.encode()
    plain = markup.flatten(enc.text)
    if not markup.has_letters(plain):
        return None
    return TextUnit(index=index, source=enc.text, plain=plain, kind=kind,
                    break_before=break_before, _run=run, _enc=enc)


# -- documents ---------------------------------------------------------------


class XmlDocument:
    """Base class: parse once, collect units, serialise on demand."""

    def __init__(self, path: str, data: bytes) -> None:
        self.path = path
        self._original = data
        self.tree, self.recovered = parse_xml(data, path)
        self.units: list[TextUnit] = []
        self._extra_change = False
        self._collect()

    @property
    def changed(self) -> bool:
        """True once at least one translation was written into the tree."""
        return self._extra_change or any(u.applied for u in self.units)

    def _collect(self) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def to_bytes(self) -> bytes:
        return serialize_xml(self.tree, self._original)


class XhtmlDocument(XmlDocument):
    """A chapter (or the EPUB3 navigation document)."""

    def _collect(self) -> None:
        self._pending_break = BREAK_NONE
        self._walk(self.tree.getroot())

    def _walk(self, parent: etree._Element) -> None:
        anchor: Optional[etree._Element] = None
        run_children: list[etree._Element] = []
        for child in parent:
            if markup.is_inline(child):
                run_children.append(child)
                continue
            self._flush(parent, anchor, run_children)
            run_children = []
            name = markup.local_name(child)
            if name == "hr":
                self._pending_break = BREAK_SCENE
            elif name not in SKIP_TAGS:
                self._walk(child)
            anchor = child
        self._flush(parent, anchor, run_children)

    def _flush(self, parent: etree._Element, anchor: Optional[etree._Element],
               children: list[etree._Element]) -> None:
        lead = anchor.tail if anchor is not None else parent.text
        probe = Run(parent, anchor, children)
        has_content = bool((lead or "").strip()) or any(
            (isinstance(c.tag, str) and markup.has_text(c)) or (c.tail or "").strip() for c in children
        )
        if not has_content:
            return
        name = markup.local_name(parent) or ""
        heading = bool(_HEADING.match(name)) or name == "title"
        unit = _make_unit(
            len(self.units), probe,
            "heading" if heading else "text",
            self._pending_break or (BREAK_HEADING if heading else BREAK_NONE),
        )
        if unit is None:
            # "* * *", "---", "..." : a scene separator, nothing to translate.
            self._pending_break = BREAK_SCENE
            return
        self._pending_break = BREAK_NONE
        self.units.append(unit)


class NcxDocument(XmlDocument):
    """EPUB2 table of contents: every ``<text>`` element is one unit."""

    def _collect(self) -> None:
        for el in self.tree.getroot().iter():
            if markup.local_name(el) == "text" and markup.has_text(el):
                unit = _make_unit(len(self.units), Run.whole_element(el), "meta", BREAK_NONE)
                if unit:
                    self.units.append(unit)


class OpfDocument(XmlDocument):
    """Package metadata: title and description are translated; language is updated."""

    TRANSLATED = ("title", "description")

    def _collect(self) -> None:
        for el in self.tree.getroot().iter():
            name = markup.local_name(el)
            if name in self.TRANSLATED and "purl.org/dc" in (etree.QName(el.tag).namespace or ""):
                if markup.has_text(el):
                    unit = _make_unit(len(self.units), Run.whole_element(el), "meta", BREAK_NONE)
                    if unit:
                        self.units.append(unit)

    def set_language(self, code: str) -> bool:
        changed = False
        for el in self.tree.getroot().iter():
            if markup.local_name(el) == "language" and "purl.org/dc" in (etree.QName(el.tag).namespace or ""):
                if (el.text or "").strip() != code:
                    el.text = code
                    changed = True
        self._extra_change = self._extra_change or changed
        return changed


def load_document(kind: str, path: str, data: bytes) -> XmlDocument:
    """Factory: ``kind`` is ``xhtml`` | ``ncx`` | ``opf``."""
    classes = {"xhtml": XhtmlDocument, "ncx": NcxDocument, "opf": OpfDocument}
    try:
        return classes[kind](path, data)
    except KeyError as exc:
        raise ValueError(f"Unknown document kind: {kind}") from exc
