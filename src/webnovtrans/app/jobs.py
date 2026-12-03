"""Background translation job for the app.

One job at a time (API quotas, simplicity).  The pipeline's event stream is
folded into a small status dictionary the UI polls.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Callable, Optional

from ..config import AppConfig
from ..errors import TranslationAborted, WebNovTransError
from ..events import (
    ChunkTranslated, DocumentFinished, DocumentStarted, Event, JobFinished, JobStarted, Notice,
)
from ..job import JobSpec, TranslationJob
from ..providers.base import Provider
from .library import Book

logger = logging.getLogger(__name__)

ProviderFactory = Callable[[], Provider]


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._job: Optional[TranslationJob] = None
        self._status: dict = {"state": "idle"}
        self._notices: deque[dict] = deque(maxlen=40)

    # -- queries ----------------------------------------------------------------

    def status(self) -> dict:
        with self._lock:
            return {**self._status, "notices": list(self._notices)}

    def is_running(self) -> bool:
        with self._lock:
            return self._status.get("state") == "running"

    # -- control ----------------------------------------------------------------

    def start(self, book: Book, cfg: AppConfig, *, target_lang: str, source_lang: str,
              from_chapter: int, to_chapter: Optional[int], force: bool,
              api_key: Optional[str], provider_factory: Optional[ProviderFactory] = None) -> None:
        with self._lock:
            if self._status.get("state") == "running":
                raise WebNovTransError("A translation is already running.")
            self._notices.clear()
            self._status = {
                "state": "running", "book_id": book.id, "started_at": time.time(),
                "docs_total": 0, "docs_done": 0, "label": "", "requests": 0,
                "tokens_in": 0, "tokens_out": 0, "report": None, "error": None, "output_name": "",
            }
        output = book.output_path(target_lang)
        spec = JobSpec(input=book.source_path, output=output, target_lang=target_lang,
                       source_lang=source_lang, project_dir=book.project.directory,
                       from_chapter=from_chapter, to_chapter=to_chapter, force=force)
        provider = provider_factory() if provider_factory else None
        job = TranslationJob(cfg, spec, sink=self._on_event, provider=provider, api_key=api_key)
        self._job = job
        self._thread = threading.Thread(target=self._run, args=(job, output), name="translation", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        if self._job and self.is_running():
            self._job.cancel()
            self._set(label="Stopping…")

    def wait(self, timeout: float = 30.0) -> None:
        """Block until the current job thread ends (tests)."""
        if self._thread:
            self._thread.join(timeout)

    # -- internals ----------------------------------------------------------------

    def _set(self, **changes) -> None:
        with self._lock:
            self._status.update(changes)

    def _run(self, job: TranslationJob, output) -> None:
        try:
            report = job.run()
            self._set(state="done", report=report.to_dict(), output_name=output.name,
                      label="", finished_at=time.time())
        except TranslationAborted as exc:
            cancelled = str(exc).startswith("Cancelled")
            self._set(state="cancelled" if cancelled else "failed", error=str(exc),
                      label="", finished_at=time.time())
        except WebNovTransError as exc:
            self._set(state="failed", error=str(exc), label="", finished_at=time.time())
        except Exception:  # noqa: BLE001 - never let the thread die silently
            logger.exception("Unexpected error in translation job")
            self._set(state="failed", error="Unexpected error. See the log file for details.",
                      label="", finished_at=time.time())

    def _on_event(self, event: Event) -> None:
        with self._lock:
            s = self._status
            if isinstance(event, JobStarted):
                s["docs_total"] = event.total_documents
            elif isinstance(event, DocumentStarted):
                s["label"] = event.label
            elif isinstance(event, DocumentFinished):
                s["docs_done"] += 1
            elif isinstance(event, ChunkTranslated):
                s["requests"] += 1
                s["tokens_in"] += event.input_tokens
                s["tokens_out"] += event.output_tokens
            elif isinstance(event, Notice):
                self._notices.append({"level": event.level, "message": event.message})
            elif isinstance(event, JobFinished):
                pass
