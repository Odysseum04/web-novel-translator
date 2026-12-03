"""Translation pipeline: orchestrates book -> units -> requests -> book.

The pipeline is UI-agnostic: it reports progress through an event sink and
raises :class:`~webnovtrans.errors.WebNovTransError` subclasses, nothing else.

Per document the algorithm is:

1. look every paragraph up in the cache (resume);
2. plan the remaining ones into requests -- whole paragraphs only, as few
   requests as possible (see :mod:`webnovtrans.segmentation`);
3. for each request: add the glossary entries that occur in it plus the end of
   the already translated text as read-only context, call the model, validate
   every paragraph, store the valid ones in the cache *immediately*;
4. paragraphs that are missing/invalid are re-requested (smaller groups); a
   truncated answer keeps its complete paragraphs and only the rest is asked
   again -- nothing is ever cut in the middle.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from . import markup, prompts
from .cache import TranslationCache, source_hash
from .config import AppConfig
from .epub.container import Chapter, EpubPackage
from .epub.documents import OpfDocument, TextUnit, XmlDocument, load_document
from .errors import (
    EpubError, FatalProviderError, MarkupError, ProviderError, RequestTooLargeError,
    TransientProviderError, TranslationAborted,
)
from .events import (
    ChunkTranslated, DocumentFinished, DocumentStarted, EventSink, JobFinished,
    JobStarted, Notice, null_sink,
)
from .glossary import Glossary
from .languages import language_code
from .providers.base import LLMRequest, Provider
from .segmentation import plan_chunks, split_in_two
from .tokens import estimate_tokens

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


@dataclass
class FailedUnit:
    document: str
    index: int
    reason: str
    preview: str


@dataclass
class Report:
    """Outcome of a run (also written to ``report.json``)."""

    documents: int = 0
    units_total: int = 0
    units_cached: int = 0
    units_translated: int = 0
    units_failed: int = 0
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    glossary_terms_added: int = 0
    elapsed_seconds: float = 0.0
    output_path: Optional[str] = None
    failures: list[FailedUnit] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)

    def cost_usd(self, cfg: AppConfig) -> Optional[float]:
        p = cfg.provider
        if p.price_input_per_mtok is None or p.price_output_per_mtok is None:
            return None
        return (self.input_tokens * p.price_input_per_mtok
                + self.output_tokens * p.price_output_per_mtok) / 1_000_000

    def to_dict(self) -> dict:
        return asdict(self)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")


@dataclass
class ChapterEstimate:
    number: int
    path: str
    units: int
    tokens: int
    requests: int
    cached_units: int
    title: str = ""


def unit_scope(scope: str, path: str, index: int) -> str:
    """Cache scope of a paragraph: pins it to its position in the book."""
    return f"{scope}:{path}#{index}"


# ---------------------------------------------------------------------------
# Selection helpers
# ---------------------------------------------------------------------------


def select_chapters(chapters: Sequence[Chapter], from_chapter: int = 1,
                    to_chapter: Optional[int] = None) -> list[Chapter]:
    upper = to_chapter if to_chapter is not None else math.inf
    return [c for c in chapters if from_chapter <= c.number <= upper]


def estimate(package: EpubPackage, cfg: AppConfig, *, from_chapter: int = 1,
             to_chapter: Optional[int] = None, cache: Optional[TranslationCache] = None,
             source_lang: str = "auto", target_lang: str = "") -> list[ChapterEstimate]:
    """Dry run: how many paragraphs / tokens / requests each chapter needs.  No API call."""
    from .prompts import PROMPT_VERSION
    budget = cfg.chunk_budget()
    rows: list[ChapterEstimate] = []
    for chapter in select_chapters(package.chapters(), from_chapter, to_chapter):
        doc = load_document("xhtml", chapter.path, package.read(chapter.path))
        units = doc.units
        pending = units
        cached = 0
        if cache is not None and units:
            keys = {u.index: TranslationCache.make_key(unit_scope("ch", chapter.path, u.index), u.source, source_lang,
                                                       target_lang, cfg.provider.model, PROMPT_VERSION)
                    for u in units}
            hits = cache.get_many(keys.values())
            pending = [u for u in units if keys[u.index] not in hits]
            cached = len(units) - len(pending)
        heading = next((u for u in units if u.kind == "heading"), units[0] if units else None)
        rows.append(ChapterEstimate(
            chapter.number, chapter.path, len(units), sum(u.tokens for u in units),
            len(plan_chunks(pending, budget)), cached, heading.plain[:80] if heading else ""))
    return rows


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


class _DocState:
    """Per-document bookkeeping: accepted translations, for context building."""

    def __init__(self, doc: XmlDocument, label: str, scope: str, fallback: bool) -> None:
        self.doc, self.label, self.scope, self.fallback = doc, label, scope, fallback
        self.resolved: dict[int, str] = {}    # unit index -> accepted marked-up translation

    def key_scope(self, unit: TextUnit) -> str:
        return unit_scope(self.scope, self.doc.path, unit.index)


class Pipeline:
    def __init__(
        self,
        cfg: AppConfig,
        provider: Provider,
        cache: TranslationCache,
        glossary: Glossary,
        *,
        source_lang: str = "auto",
        target_lang: str,
        sink: EventSink = null_sink,
        sleep: Callable[[float], None] = time.sleep,
        force: bool = False,
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        self._cancel = cancel_event or threading.Event()
        self.cfg, self.provider, self.cache, self.glossary = cfg, provider, cache, glossary
        self.source_lang, self.target_lang = source_lang, target_lang
        self.sink, self._sleep, self.force = sink, sleep, force
        self.report = Report()
        self._system = prompts.build_system_prompt(source_lang, target_lang, cfg.translation.style_notes)
        self._tail: deque[tuple[str, str]] = deque(maxlen=cfg.translation.context_units)

    # -- public API ---------------------------------------------------------

    def cancel(self) -> None:
        """Ask the running job to stop before its next request (thread-safe).

        Nothing is lost: finished paragraphs are already in the cache.
        """
        self._cancel.set()

    def _check_cancelled(self) -> None:
        if self._cancel.is_set():
            raise TranslationAborted("Cancelled. Progress is saved; run again to resume.")

    def translate_epub(
        self,
        package: EpubPackage,
        output: str | Path,
        *,
        from_chapter: int = 1,
        to_chapter: Optional[int] = None,
        metadata: Optional[bool] = None,
    ) -> Report:
        """Translate *package* into *output*.

        ``metadata=None`` translates the table of contents / title only when
        the whole book is processed (a partial run would mix two languages).
        """
        started = time.time()
        chapters = package.chapters()
        selected = select_chapters(chapters, from_chapter, to_chapter)
        full_book = len(selected) == len(chapters)
        do_meta = self.cfg.translation.translate_metadata if metadata is None else metadata
        if metadata is None and not full_book:
            do_meta = False

        states: list[_DocState] = []
        for chapter in selected:
            state = self._load(f"Ch {chapter.number}", "xhtml", chapter.path, package, "ch", False)
            if state:
                states.append(state)
        meta_states: list[_DocState] = []
        if do_meta:
            meta_states = self._load_metadata(package)

        all_states = states + meta_states
        self.sink(JobStarted(len(all_states), sum(len(s.doc.units) for s in all_states)))
        replacements: dict[str, bytes] = {}
        for position, state in enumerate(all_states, start=1):
            if state in meta_states:
                self._tail.clear()
            self._translate_document(state, position, len(all_states))
            if state.doc.changed:
                replacements[state.doc.path] = state.doc.to_bytes()
            self.report.documents += 1

        package.write_copy(output, replacements)
        self.report.output_path = str(output)
        self.report.elapsed_seconds = round(time.time() - started, 1)
        self.sink(JobFinished(str(output), self.report.to_dict()))
        return self.report

    # -- loading --------------------------------------------------------------

    def _notice(self, message: str, level: str = "warning") -> None:
        self.report.notices.append(message)
        self.sink(Notice(message, level))

    def _load(self, label: str, kind: str, path: str, package: EpubPackage,
              scope: str, fallback: bool) -> Optional[_DocState]:
        try:
            doc = load_document(kind, path, package.read(path))
        except EpubError as exc:
            self._notice(f"{label} ({path}) skipped, kept as is: {exc}")
            return None
        if getattr(doc, "recovered", False):
            self._notice(f"{label} ({path}) is not well-formed XML; parsed in recovery mode.")
        return _DocState(doc, f"{label} ({path})", scope, fallback)

    def _load_metadata(self, package: EpubPackage) -> list[_DocState]:
        states: list[_DocState] = []
        nav, ncx = package.nav_item, package.ncx_item
        if nav:
            s = self._load("Navigation", "xhtml", nav.path, package, "toc", True)
            s and states.append(s)
        if ncx:
            s = self._load("NCX", "ncx", ncx.path, package, "toc", True)
            s and states.append(s)
        s = self._load("Metadata", "opf", package.opf_path, package, "meta", True)
        if s:
            states.append(s)
        return states

    # -- one document -----------------------------------------------------------

    def _key(self, state: _DocState, unit: TextUnit) -> str:
        return TranslationCache.make_key(
            state.key_scope(unit), unit.source, self.source_lang, self.target_lang,
            self.cfg.provider.model, prompts.PROMPT_VERSION)

    def _translate_document(self, state: _DocState, position: int, total: int) -> None:
        units = state.doc.units
        keys = {u.index: self._key(state, u) for u in units}
        hits = {} if self.force else self.cache.get_many(keys.values())

        pending: list[TextUnit] = []
        for unit in units:
            text = hits.get(keys[unit.index])
            if text is None and state.fallback and not self.force:
                text = self.cache.find_by_source(source_hash(unit.source))
            if text is not None:
                try:
                    state.resolved[unit.index] = text = unit.check(text)
                    unit.apply(text)
                    self.report.units_cached += 1
                    continue
                except MarkupError:
                    pass  # stale cache entry: translate again
            pending.append(unit)

        self.report.units_total += len(units)
        self.sink(DocumentStarted(position, total, state.label, len(units), len(units) - len(pending)))
        failed_before = self.report.units_failed

        if isinstance(state.doc, OpfDocument):
            code = language_code(self.target_lang)
            if code:
                state.doc.set_language(code)

        for chunk in plan_chunks(pending, self.cfg.chunk_budget()):
            self._translate_chunk(state, chunk)

        # continuity: the next document starts with the end of this one as context
        if state.scope == "ch":
            for unit in units[-self.cfg.translation.context_units:]:
                if unit.index in state.resolved:
                    self._tail.append((unit.plain, markup.flatten(state.resolved[unit.index])))
        self.sink(DocumentFinished(position, total, state.label, self.report.units_failed - failed_before))

    # -- one request (with recovery) ---------------------------------------------

    def _context_before(self, state: _DocState, first_index: int) -> list[tuple[str, str]]:
        t = self.cfg.translation
        pairs: list[tuple[str, str]] = []
        used = 0
        units = state.doc.units
        i = first_index - 1
        while i >= 0 and len(pairs) < t.context_units:
            if i in state.resolved:
                src, tgt = units[i].plain, markup.flatten(state.resolved[i])
                cost = estimate_tokens(src) + estimate_tokens(tgt)
                if used + cost > t.context_max_tokens and pairs:
                    break
                pairs.append((src, tgt))
                used += cost
            i -= 1
        pairs.reverse()
        if len(pairs) < t.context_units and state.scope == "ch" and i < 0:
            # reached the start of the document: borrow the end of the previous one
            missing = t.context_units - len(pairs)
            extra = list(self._tail)[-missing:]
            while extra and used + sum(estimate_tokens(a) + estimate_tokens(b) for a, b in extra) > t.context_max_tokens:
                extra.pop(0)
            pairs = extra + pairs
        return pairs

    def _call(self, request: LLMRequest):
        t = self.cfg.translation
        delay = t.retry_base_delay
        for attempt in range(t.transient_retries + 1):
            try:
                return self.provider.complete(request)
            except TransientProviderError as exc:
                if attempt >= t.transient_retries:
                    raise TranslationAborted(
                        f"Giving up after {attempt + 1} attempts: {exc}. "
                        f"Progress is saved; run the same command again to resume.") from exc
                wait = min(exc.retry_after or delay, t.retry_max_delay)
                self._notice(f"Temporary API error ({exc}); retry {attempt + 1}/{t.transient_retries} in {wait:.0f}s.", "info")
                self._sleep(wait)
                delay = min(delay * 2, t.retry_max_delay)
            except FatalProviderError as exc:
                raise TranslationAborted(str(exc)) from exc
            except RequestTooLargeError:
                raise
            except ProviderError as exc:
                raise TranslationAborted(str(exc)) from exc
        raise AssertionError("unreachable")  # pragma: no cover

    def _fail(self, state: _DocState, unit: TextUnit, reason: str) -> None:
        self.report.units_failed += 1
        self.report.failures.append(FailedUnit(state.doc.path, unit.index, reason, unit.plain[:80]))
        self._notice(f"{state.label}: paragraph {unit.index + 1} left untranslated ({reason}).")

    def _accept(self, state: _DocState, accepted: list[tuple[TextUnit, str]]) -> None:
        rows = {}
        for unit, text in accepted:
            rows[self._key(state, unit)] = (state.key_scope(unit), unit.source, text)
            state.resolved[unit.index] = text
            unit.apply(text)
        self.cache.put_many(rows, self.cfg.provider.model)    # stored as soon as received
        self.report.units_translated += len(accepted)

    def _translate_chunk(self, state: _DocState, chunk: list[TextUnit]) -> None:
        t = self.cfg.translation
        queue: deque[tuple[list[TextUnit], int]] = deque([(chunk, 1)])
        while queue:
            self._check_cancelled()
            units, attempt = queue.popleft()
            terms = self.glossary.relevant("\n".join(u.plain for u in units), t.max_glossary_terms)
            user = prompts.build_user_prompt(
                [u.source for u in units], terms, self._context_before(state, units[0].index))
            request = LLMRequest(self._system, user, self.cfg.provider.max_output_tokens)
            try:
                response = self._call(request)
            except RequestTooLargeError as exc:
                if len(units) == 1:
                    self._fail(state, units[0], f"paragraph too large for the model: {exc}")
                else:
                    a, b = split_in_two(units)
                    queue.appendleft((b, attempt))
                    queue.appendleft((a, attempt))
                continue

            self.report.requests += 1
            self.report.input_tokens += response.input_tokens
            self.report.output_tokens += response.output_tokens
            self.sink(ChunkTranslated(state.label, len(units), response.input_tokens, response.output_tokens))

            parsed = prompts.parse_response(response.text)
            accepted: list[tuple[TextUnit, str]] = []
            bad: list[tuple[TextUnit, str]] = []
            for pos, unit in enumerate(units, start=1):
                segment = parsed.segments.get(pos)
                if segment is None:
                    bad.append((unit, "missing from the answer"))
                    continue
                try:
                    text = unit.check(segment)
                except MarkupError as exc:
                    bad.append((unit, f"invalid markup: {exc}"))
                    continue
                if text != segment:
                    self._notice(f"{state.label}: inline formatting simplified in paragraph {unit.index + 1}.", "info")
                accepted.append((unit, text))
            if accepted:
                self._accept(state, accepted)
            if t.auto_glossary and parsed.new_terms and not response.truncated:
                self.report.glossary_terms_added += len(self.glossary.add_auto(parsed.new_terms))
            if not bad:
                continue

            remaining = [u for u, _ in bad]
            if response.truncated:
                # Output limit reached.  Complete paragraphs are kept; the rest is asked again.
                if accepted:
                    queue.appendleft((remaining, attempt))
                elif len(units) == 1:
                    self._fail(state, units[0], "paragraph longer than the model's output limit")
                else:
                    a, b = split_in_two(units)
                    queue.appendleft((b, attempt))
                    queue.appendleft((a, attempt))
                continue

            if attempt >= t.validation_attempts:
                for unit, reason in bad:
                    self._fail(state, unit, reason)
                continue
            self._notice(f"{state.label}: {len(bad)} paragraph(s) rejected ({bad[0][1]}); asking again.", "info")
            if attempt >= 2 and len(remaining) > 1:
                for unit in reversed(remaining):
                    queue.appendleft(([unit], attempt + 1))   # isolate stubborn paragraphs
            else:
                queue.appendleft((remaining, attempt + 1))
