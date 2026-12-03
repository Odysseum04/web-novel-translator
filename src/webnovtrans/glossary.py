"""Glossary of names and recurring terms, shared by every chapter of a project.

Consistency is the hardest part of translating a long web novel: the same
character must keep the same name over 1,000 chapters.  The glossary

* is injected into each request (only the entries that appear in the text),
* is enriched automatically when the model proposes new names,
* is a plain YAML file the user can edit by hand (and reuse across volumes).

Entries written by hand are never overwritten by automatic ones.  To make that
guarantee absolute (and to keep the user's comments intact) the tool *never
writes* the hand-made file: automatic discoveries go to a separate
``glossary.auto.yaml``.  To adopt an automatic entry, copy it into the manual
file; on conflict the manual one wins.

Manual file format (both forms are accepted)::

    terms:
      - source: 林风
        target: Lin Feng
        kind: character          # optional: character | place | skill | item | ...
        aliases: [风哥]          # optional: other spellings found in the source
        note: "male lead"        # optional: hint for the translator

    # or the compact form:
    terms:
      林风: Lin Feng
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import yaml

from .errors import GlossaryError

logger = logging.getLogger(__name__)

_CJK = re.compile("[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]")
MAX_TERM_LENGTH = 80


@dataclass
class Term:
    source: str
    target: str
    kind: str = ""
    note: str = ""
    aliases: list[str] = field(default_factory=list)
    origin: str = "manual"   # "manual" | "auto"

    def to_yaml(self) -> dict:
        data: dict = {"source": self.source, "target": self.target}
        if self.kind:
            data["kind"] = self.kind
        if self.aliases:
            data["aliases"] = list(self.aliases)
        if self.note:
            data["note"] = self.note
        return data


def _matcher(words: Iterable[str]) -> re.Pattern:
    """Regex matching any of *words*: substring for CJK, whole word otherwise."""
    parts = []
    for w in sorted({w for w in words if w}, key=len, reverse=True):
        esc = re.escape(w)
        parts.append(esc if _CJK.search(w) else rf"(?<!\w){esc}(?!\w)")
    return re.compile("|".join(parts), re.IGNORECASE)


def _parse_terms(raw: object, origin: str, where: str) -> list[Term]:
    if raw is None:
        return []
    if not isinstance(raw, dict) or "terms" not in raw:
        raise GlossaryError(f"{where}: expected a top-level 'terms' key.")
    body = raw["terms"]
    terms: list[Term] = []
    if body is None:
        return terms
    if isinstance(body, dict):
        for src, tgt in body.items():
            if isinstance(tgt, dict):
                tgt = {**tgt, "source": str(src)}
                body_item = tgt
            else:
                body_item = {"source": str(src), "target": str(tgt)}
            terms.append(_term_from(body_item, origin, where))
    elif isinstance(body, list):
        for item in body:
            if not isinstance(item, dict):
                raise GlossaryError(f"{where}: each term must be a mapping, got {item!r}.")
            terms.append(_term_from(item, origin, where))
    else:
        raise GlossaryError(f"{where}: 'terms' must be a list or a mapping.")
    return terms


def _term_from(item: dict, origin: str, where: str) -> Term:
    source = str(item.get("source", "")).strip()
    target = str(item.get("target", "")).strip()
    if not source or not target:
        raise GlossaryError(f"{where}: every term needs a 'source' and a 'target' ({item!r}).")
    aliases = item.get("aliases") or []
    if isinstance(aliases, str):
        aliases = [aliases]
    return Term(source=source, target=target, kind=str(item.get("kind") or ""),
                note=str(item.get("note") or ""), aliases=[str(a) for a in aliases], origin=origin)


def _read_yaml(path: Path) -> object:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise GlossaryError(f"Cannot read glossary {path}: {exc}") from exc


class Glossary:
    """Manual + automatic glossary with relevance filtering."""

    def __init__(self, manual_path: Optional[Path] = None, auto_path: Optional[Path] = None) -> None:
        self.manual_path = Path(manual_path) if manual_path else None
        self.auto_path = Path(auto_path) if auto_path else None
        self._terms: dict[str, Term] = {}     # key: casefolded source
        self._matcher: Optional[re.Pattern] = None
        self._lookup: dict[str, Term] = {}    # casefolded surface form -> term
        self._lock = threading.Lock()
        self.load()

    # -- persistence ----------------------------------------------------------

    def load(self) -> None:
        self._terms.clear()
        if self.manual_path and self.manual_path.exists():
            for t in _parse_terms(_read_yaml(self.manual_path), "manual", str(self.manual_path)):
                self._terms[t.source.casefold()] = t
        if self.auto_path and self.auto_path.exists():
            for t in _parse_terms(_read_yaml(self.auto_path), "auto", str(self.auto_path)):
                self._terms.setdefault(t.source.casefold(), t)   # manual wins
        self._rebuild()

    def _rebuild(self) -> None:
        self._lookup = {}
        for term in self._terms.values():
            for form in [term.source, *term.aliases]:
                self._lookup.setdefault(form.casefold(), term)
        self._matcher = _matcher(self._lookup.keys()) if self._lookup else None

    def _save_auto(self) -> None:
        if not self.auto_path:
            return
        autos = [t.to_yaml() for t in self._terms.values() if t.origin == "auto"]
        header = ("# Automatically discovered terms (never read as 'manual').\n"
                  "# Copy an entry to glossary.yaml to make it permanent and authoritative.\n")
        text = header + yaml.safe_dump({"terms": autos}, allow_unicode=True, sort_keys=False)
        self.auto_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.auto_path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(tmp, self.auto_path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def save_manual(self, terms: Iterable[Term]) -> None:
        """Replace the hand-written glossary (used by the app's editor, never by the pipeline).

        The previous file is kept as ``<name>.bak``: comments written by hand are not preserved.
        """
        if not self.manual_path:
            raise GlossaryError("No manual glossary path configured.")
        cleaned = []
        seen = set()
        for t in terms:
            source, target = t.source.strip(), t.target.strip()
            if not source or not target or source.casefold() in seen:
                continue
            seen.add(source.casefold())
            cleaned.append(Term(source, target, t.kind.strip(), t.note.strip(),
                                [a.strip() for a in t.aliases if a.strip()], "manual"))
        text = ("# Glossary edited with web-novel-translator. Entries here always win over glossary.auto.yaml.\n"
                + yaml.safe_dump({"terms": [t.to_yaml() for t in cleaned]}, allow_unicode=True, sort_keys=False))
        self.manual_path.parent.mkdir(parents=True, exist_ok=True)
        if self.manual_path.exists():
            self.manual_path.with_suffix(".yaml.bak").write_text(
                self.manual_path.read_text(encoding="utf-8"), encoding="utf-8")
        tmp = self.manual_path.with_suffix(".yaml.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.manual_path)
        self.load()

    def remove_auto(self, source: str) -> bool:
        """Forget an automatically discovered term (no effect on manual entries)."""
        with self._lock:
            term = self._terms.get(source.strip().casefold())
            if term is None or term.origin != "auto":
                return False
            del self._terms[source.strip().casefold()]
            self._rebuild()
            self._save_auto()
        return True

    # -- queries --------------------------------------------------------------

    def __len__(self) -> int:
        return len(self._terms)

    def terms(self) -> list[Term]:
        return list(self._terms.values())

    def relevant(self, text: str, limit: int = 150) -> list[Term]:
        """Entries whose source form (or alias) occurs in *text*, in order of appearance."""
        if not self._matcher or not text:
            return []
        found: dict[int, Term] = {}
        for m in self._matcher.finditer(text):
            term = self._lookup.get(m.group(0).casefold())
            if term is not None and id(term) not in found:
                found[id(term)] = term
                if len(found) >= limit:
                    break
        return list(found.values())

    # -- automatic enrichment ---------------------------------------------------

    def add_auto(self, proposals: Iterable[dict]) -> list[Term]:
        """Register terms proposed by the model.  Existing entries are never changed."""
        added: list[Term] = []
        with self._lock:
            for p in proposals:
                source = str(p.get("source", "")).strip()
                target = str(p.get("target", "")).strip()
                if not source or not target or len(source) > MAX_TERM_LENGTH or len(target) > MAX_TERM_LENGTH:
                    continue
                if source.casefold() in self._terms or source.casefold() in self._lookup:
                    continue
                term = Term(source=source, target=target, kind=str(p.get("kind", "")).strip(), origin="auto")
                self._terms[source.casefold()] = term
                added.append(term)
            if added:
                self._rebuild()
                self._save_auto()
        if added:
            logger.info("Glossary: %d new term(s): %s", len(added),
                        ", ".join(f"{t.source}->{t.target}" for t in added[:5]) + (" ..." if len(added) > 5 else ""))
        return added
