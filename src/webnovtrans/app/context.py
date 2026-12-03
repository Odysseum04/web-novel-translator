"""Application logic behind the HTTP API (no HTTP code in here: easy to test)."""

from __future__ import annotations

import logging
import os
import secrets
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable, Optional

from .. import __version__
from ..config import AppConfig
from ..errors import (
    EpubError, FatalProviderError, GlossaryError, ProviderError, WebNovTransError,
)
from ..glossary import Glossary, Term
from ..job import JobSpec, TranslationJob
from ..providers import create_provider
from ..providers.base import Provider
from .jobs import JobManager
from .library import Book, BookNotFound, Library
from .settings import SecretStore, Settings, SettingsStore

logger = logging.getLogger(__name__)

#: ``(cfg, api_key) -> Provider``; replaced in tests by an offline provider.
ProviderMaker = Callable[[AppConfig, Optional[str]], Provider]


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _default_provider_maker(cfg: AppConfig, api_key: Optional[str]) -> Provider:
    return create_provider(cfg.provider, api_key)


def _open_in_file_manager(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class AppContext:
    def __init__(
        self,
        data_dir: Optional[Path] = None,
        *,
        settings_store: Optional[SettingsStore] = None,
        secret_store: Optional[SecretStore] = None,
        provider_maker: ProviderMaker = _default_provider_maker,
        opener: Callable[[Path], None] = _open_in_file_manager,
        use_keyring: Optional[bool] = None,
    ) -> None:
        self.settings_store = settings_store or SettingsStore(data_dir)
        self.secrets = secret_store or SecretStore(data_dir, use_keyring=use_keyring)
        self.provider_maker = provider_maker
        self.opener = opener
        self.jobs = JobManager()
        self.token = secrets.token_urlsafe(24)
        self.last_seen = time.time()
        self.shutdown: Callable[[], None] = lambda: None

    # -- helpers ---------------------------------------------------------------

    @property
    def settings(self) -> Settings:
        return self.settings_store.load()

    @property
    def library(self) -> Library:
        return Library(self.settings.library_path())

    def _book(self, book_id: str) -> Book:
        try:
            return self.library.get(book_id)
        except BookNotFound as exc:
            raise ApiError(404, "book_not_found", str(exc)) from exc

    def _require_key(self) -> Optional[str]:
        key = self.secrets.get()
        if not key and self.provider_maker is _default_provider_maker:
            raise ApiError(400, "no_key", "No API key configured. Open Settings and paste your Anthropic key.")
        return key

    # -- state & settings --------------------------------------------------------

    def state(self) -> dict:
        key = self.secrets.get()
        return {
            "version": __version__,
            "settings": asdict(self.settings),
            "library_dir": str(self.settings.library_path()),
            "has_key": bool(key),
            "key_hint": SecretStore.hint(key),
            "job": self.jobs.status(),
            "platform": sys.platform,
        }

    def save_settings(self, body: dict) -> dict:
        new_key = body.get("api_key")
        try:
            if isinstance(new_key, str) and new_key.strip():
                self.secrets.set(new_key)
            elif body.get("clear_key"):
                self.secrets.delete()
            self.settings_store.update({k: v for k, v in body.items() if k not in ("api_key", "clear_key")})
        except ValueError as exc:
            raise ApiError(400, "invalid_setting", str(exc)) from exc
        return self.state()

    def test_key(self, body: dict) -> dict:
        key = (body.get("api_key") or "").strip() or self.secrets.get()
        if not key and self.provider_maker is _default_provider_maker:
            raise ApiError(400, "no_key", "Paste your API key first.")
        cfg = self.settings.to_app_config()
        try:
            models = self.provider_maker(cfg, key).list_models()
        except (ProviderError, FatalProviderError, NotImplementedError) as exc:
            raise ApiError(400, "key_rejected", str(exc)) from exc
        usable = sorted(m for m in models if m.startswith("claude")) or sorted(models)
        return {"ok": True, "models": usable, "model_available": self.settings.model in models}

    # -- books ---------------------------------------------------------------------

    def list_books(self) -> list[dict]:
        return self.library.list()

    def add_book(self, tmp_file: Path, original_name: str) -> dict:
        s = self.settings
        try:
            book = self.library.add(tmp_file, original_name, target_lang=s.target_lang, source_lang=s.source_lang)
        except EpubError as exc:
            tmp_file.unlink(missing_ok=True)
            raise ApiError(400, "bad_epub", str(exc)) from exc
        return book.summary()

    def delete_book(self, book_id: str) -> None:
        if self.jobs.is_running() and self.jobs.status().get("book_id") == book_id:
            raise ApiError(409, "job_running", "Stop the running translation first.")
        try:
            self.library.delete(book_id)
        except BookNotFound as exc:
            raise ApiError(404, "book_not_found", str(exc)) from exc

    def _languages(self, book: Book) -> tuple[str, str]:
        meta, s = book.meta(), self.settings
        return meta.get("target_lang") or s.target_lang, meta.get("source_lang") or s.source_lang

    def book_detail(self, book_id: str) -> dict:
        book = self._book(book_id)
        cfg = self.settings.to_app_config()
        target, source = self._languages(book)
        spec = JobSpec(input=book.source_path, output=book.output_path(target), target_lang=target,
                       source_lang=source, project_dir=book.project.directory)
        try:
            rows = TranslationJob(cfg, spec).estimate()
        except WebNovTransError as exc:
            raise ApiError(400, "bad_epub", str(exc)) from exc
        glossary = Glossary(book.project.glossary_path, book.project.auto_glossary_path)
        return {
            **book.summary(),
            "target_lang": target,
            "source_lang": source,
            "budget_tokens": cfg.chunk_budget(),
            "chapters_detail": [asdict(r) for r in rows],
            "glossary_terms": len(glossary),
            "outputs": [p.name for p in book.outputs()],
        }

    def set_book_languages(self, book_id: str, body: dict) -> dict:
        book = self._book(book_id)
        changes = {k: str(body[k]).strip() for k in ("target_lang", "source_lang") if body.get(k)}
        if "target_lang" in changes and len(changes["target_lang"]) > 40:
            raise ApiError(400, "invalid_setting", "Language name too long.")
        book.update_meta(**changes)
        # remember as the default for the next books
        self.settings_store.update(changes)
        return book.summary()

    # -- glossary ----------------------------------------------------------------------

    def _glossary(self, book: Book) -> Glossary:
        try:
            return Glossary(book.project.glossary_path, book.project.auto_glossary_path)
        except GlossaryError as exc:
            raise ApiError(400, "glossary_invalid", str(exc)) from exc

    @staticmethod
    def _term_dict(t: Term) -> dict:
        return {"source": t.source, "target": t.target, "kind": t.kind, "note": t.note,
                "aliases": list(t.aliases), "origin": t.origin}

    def get_glossary(self, book_id: str) -> dict:
        terms = self._glossary(self._book(book_id)).terms()
        return {"manual": [self._term_dict(t) for t in terms if t.origin == "manual"],
                "auto": [self._term_dict(t) for t in terms if t.origin == "auto"]}

    def put_glossary(self, book_id: str, body: dict) -> dict:
        book = self._book(book_id)
        items = body.get("terms")
        if not isinstance(items, list):
            raise ApiError(400, "invalid_glossary", "'terms' must be a list.")
        terms = []
        for item in items:
            if not isinstance(item, dict):
                raise ApiError(400, "invalid_glossary", "Each term must be an object.")
            aliases = item.get("aliases") or []
            if isinstance(aliases, str):
                aliases = [a for a in (x.strip() for x in aliases.split(",")) if a]
            terms.append(Term(str(item.get("source", "")), str(item.get("target", "")),
                              str(item.get("kind", "")), str(item.get("note", "")), list(map(str, aliases))))
        try:
            glossary = Glossary(book.project.glossary_path, book.project.auto_glossary_path)
        except GlossaryError:
            glossary = Glossary(None, book.project.auto_glossary_path)
            glossary.manual_path = book.project.glossary_path
        glossary.save_manual(terms)
        return self.get_glossary(book_id)

    def remove_auto_term(self, book_id: str, body: dict) -> dict:
        glossary = self._glossary(self._book(book_id))
        glossary.remove_auto(str(body.get("source", "")))
        return self.get_glossary(book_id)

    # -- translation -----------------------------------------------------------------------

    def start_translation(self, book_id: str, body: dict) -> dict:
        book = self._book(book_id)
        key = self._require_key()
        meta = book.meta()
        total = int(meta.get("chapters", 0))
        try:
            first = int(body.get("from_chapter") or 1)
            last = int(body["to_chapter"]) if body.get("to_chapter") else None
        except (TypeError, ValueError) as exc:
            raise ApiError(400, "invalid_range", "Chapter numbers must be integers.") from exc
        if first < 1 or (last is not None and last < first) or first > total:
            raise ApiError(400, "invalid_range", f"Choose chapters between 1 and {total}.")
        target, source = self._languages(book)
        if not target:
            raise ApiError(400, "no_target", "Choose a target language.")
        try:
            self.jobs.start(
                book, self.settings.to_app_config(), target_lang=target, source_lang=source,
                from_chapter=first, to_chapter=last, force=bool(body.get("force")), api_key=key,
                provider_factory=(None if self.provider_maker is _default_provider_maker
                                  else (lambda: self.provider_maker(self.settings.to_app_config(), key))))
        except FatalProviderError as exc:
            raise ApiError(400, "provider_error", str(exc)) from exc
        except WebNovTransError as exc:
            raise ApiError(409, "job_running", str(exc)) from exc
        return self.jobs.status()

    def output_file(self, book_id: str, name: Optional[str] = None) -> Path:
        book = self._book(book_id)
        outputs = book.outputs()
        if name:
            outputs = [p for p in outputs if p.name == name]   # whitelist: no path from the client
        if not outputs:
            raise ApiError(404, "no_output", "No translated file yet.")
        return outputs[0]

    def open_folder(self, book_id: str) -> dict:
        book = self._book(book_id)
        folder = book.output_dir if book.output_dir.exists() else book.root
        try:
            self.opener(folder)
        except OSError as exc:
            raise ApiError(500, "open_failed", f"Could not open the folder: {exc}") from exc
        return {"path": str(folder)}
