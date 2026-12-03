"""Prompt construction and response parsing.

Wire format (XML-like, easy for any LLM and easy to parse leniently)::

    request                                response
    ------------------------------------   ------------------------------------
    <previous>  read-only context          <s id="1">translation</s>
    <glossary>  names to use               <s id="2">translation</s>
    <translate>                            <new_terms>
      <s id="1">He drew <g1>Frost</g1></s>   <term source=".." target=".." kind=".."/>
      <s id="2">...</s>                    </new_terms>
    </translate>

Segment ids are local to a request (1..n): short and impossible to confuse
with chapter numbers.  Bump ``PROMPT_VERSION`` whenever the prompt changes in a
way that should invalidate cached translations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

from .glossary import Term
from .markup import escape, unescape

PROMPT_VERSION = "1"

_SEGMENT = re.compile(r'<s\s+id\s*=\s*"(\d+)"\s*>(.*?)</s>', re.DOTALL)
_NEW_TERMS = re.compile(r"<new_terms>(.*?)</new_terms>", re.DOTALL)
_TERM = re.compile(r"<term\s+([^>]*?)/?>", re.DOTALL)
_ATTR = re.compile(r'(\w+)\s*=\s*"([^"]*)"')


def build_system_prompt(source_lang: str, target_lang: str, style_notes: str = "") -> str:
    src = "its original language" if source_lang.lower() in ("", "auto") else source_lang
    lines = [
        "You are an expert literary translator specialised in web novels and light novels.",
        f"You translate from {src} into {target_lang}. Your readers are fans of the genre: "
        "the translation must read like a book originally written in "
        f"{target_lang}, while staying faithful to the author's meaning, tone and voice.",
        "",
        "INPUT",
        "The user message contains a <translate> block of numbered segments, "
        '<s id="N">...</s>. Each segment is one complete paragraph, heading or line, and '
        "segments follow each other in the story. Two optional blocks may precede it:",
        "- <previous>: the end of the text that comes just before, with its existing "
        "translation. It is READ-ONLY context for continuity (who speaks, tense, tone, "
        "terminology). Never translate or repeat it.",
        "- <glossary>: mandatory translations of names and terms. Always use them exactly, "
        "adapting only grammar (case, number, elision).",
        "",
        "OUTPUT FORMAT (strict)",
        '1. Answer with the translated segments only: <s id="N">translation</s>, same ids, '
        "same order, one output segment per input segment. No other text, no markdown, "
        "no code fences.",
        "2. Never merge, split, drop, reorder or add segments. Translate every segment "
        "completely, even very short ones. Never summarise or censor.",
        "3. Inline markers <g1>...</g1> (a formatted span) and <x1/> (an image, line break "
        "or other non-text element) must be kept: each marker exactly once, correctly "
        "nested, with the same numbers. Move them to follow the new word order; "
        "translate the text inside <gN> tags. Never invent markers, never output HTML tags.",
        "4. Text is XML-escaped: keep &amp; &lt; &gt; as they are.",
        "",
        "TRANSLATION GUIDELINES",
        "- Keep one consistent rendering for each name, title, skill, place and recurring "
        "term, across segments and with the <previous> context.",
        f"- Follow the typographic conventions of {target_lang} (quotation marks, "
        "punctuation spacing, number and date formats).",
        "- Preserve line-level style: dialogue stays dialogue, inner thoughts stay thoughts, "
        "sound effects and system messages (game-like windows, [brackets]) keep their form.",
        "- Do not explain, annotate or add translator's notes inside the text.",
        "",
        "NEW TERMS",
        "After the last segment, ALWAYS finish with a <new_terms> block. List in it the proper "
        "names and recurring specialised terms (characters, places, organisations, skills, items) "
        "that appear in this passage and are NOT already in the glossary, with the rendering you "
        'chose: <term source="..." target="..." kind="character|place|organization|skill|item|other"/>. '
        "Use the dictionary form as written in the source text, real proper nouns or fixed terms "
        "only, at most 30. Include names you left unchanged (e.g. a person's name kept as is): "
        "they matter for consistency. If there is truly nothing, write an empty block: "
        "<new_terms></new_terms>.",
    ]
    if style_notes.strip():
        lines += ["", "PROJECT-SPECIFIC INSTRUCTIONS (from the user)", style_notes.strip()]
    return "\n".join(lines)


def _format_term(term: Term) -> str:
    extra = f" [{term.kind}]" if term.kind else ""
    note = f" -- {term.note}" if term.note else ""
    return f"{escape(term.source)} => {escape(term.target)}{extra}{note}"


def build_user_prompt(
    segments: Sequence[str],
    glossary: Sequence[Term] = (),
    context: Sequence[tuple[str, str]] = (),
) -> str:
    """Build the user message.  *segments* are marked-up texts; *context* pairs are plain."""
    parts: list[str] = []
    if context:
        parts.append("<previous>")
        for src, tgt in context:
            parts.append(f"<pair><source>{escape(src)}</source><translation>{escape(tgt)}</translation></pair>")
        parts.append("</previous>")
    if glossary:
        parts.append("<glossary>")
        parts.extend(_format_term(t) for t in glossary)
        parts.append("</glossary>")
    parts.append("<translate>")
    parts.extend(f'<s id="{i}">{text}</s>' for i, text in enumerate(segments, start=1))
    parts.append("</translate>")
    return "\n".join(parts)


@dataclass
class ParsedResponse:
    segments: dict[int, str] = field(default_factory=dict)   # id -> marked-up translation
    new_terms: list[dict] = field(default_factory=list)


def parse_response(text: str) -> ParsedResponse:
    """Extract complete segments (and proposed terms) from a model answer.

    A segment whose closing tag is missing -- typically the last one of a
    truncated answer -- is ignored: only whole paragraphs are ever accepted.
    """
    result = ParsedResponse()
    terms_match = _NEW_TERMS.search(text)
    body = text[:terms_match.start()] if terms_match else text
    for m in _SEGMENT.finditer(body):
        result.segments.setdefault(int(m.group(1)), m.group(2).strip())
    if terms_match:
        for tm in _TERM.finditer(terms_match.group(1)):
            attrs = {k: unescape(v) for k, v in _ATTR.findall(tm.group(1))}
            if attrs.get("source") and attrs.get("target"):
                result.new_terms.append(attrs)
    return result


def parse_user_segments(user_prompt: str) -> dict[int, str]:
    """Inverse of :func:`build_user_prompt` for the ``<translate>`` block (tests, fake provider)."""
    start = user_prompt.rfind("<translate>")
    block = user_prompt[start:] if start >= 0 else user_prompt
    return {int(m.group(1)): m.group(2) for m in _SEGMENT.finditer(block)}
