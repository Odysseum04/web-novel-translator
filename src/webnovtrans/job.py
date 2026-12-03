"""High-level entry point shared by every front-end.

A front-end (CLI, desktop app, web UI...) only has to:

1. build a :class:`JobSpec` from the user's choices,
2. subscribe a callable to the event stream,
3. call :meth:`TranslationJob.run` (in a worker thread for a GUI) and, if the
   user presses *Stop*, :meth:`TranslationJob.cancel`.

Component wiring (provider, cache, glossary, pipeline) stays in one place.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .cache import TranslationCache
from .config import AppConfig
from .epub.container import EpubPackage
from .events import EventSink, null_sink
from .glossary import Glossary
from .pipeline import ChapterEstimate, Pipeline, Report, estimate
from .project import Project
from .providers import create_provider
from .providers.base import Provider


@dataclass
class JobSpec:
    input: Path
    output: Path
    target_lang: str
    source_lang: str = "auto"
    project_dir: Optional[Path] = None
    glossary: Optional[Path] = None
    from_chapter: int = 1
    to_chapter: Optional[int] = None
    metadata: Optional[bool] = None      # None = only for a full-book run
    force: bool = False


class TranslationJob:
    def __init__(self, cfg: AppConfig, spec: JobSpec, sink: EventSink = null_sink,
                 provider: Optional[Provider] = None, api_key: Optional[str] = None) -> None:
        self.cfg, self.spec, self.sink = cfg, spec, sink
        self._api_key = api_key
        self.project = Project.for_book(spec.input, spec.project_dir, spec.glossary)
        self._provider = provider
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> Report:
        spec = self.spec
        self.project.ensure()
        provider = self._provider or create_provider(self.cfg.provider, self._api_key)
        cache = TranslationCache(self.project.cache_path)
        glossary = Glossary(self.project.glossary_path, self.project.auto_glossary_path)
        pipeline = Pipeline(
            self.cfg, provider, cache, glossary, source_lang=spec.source_lang,
            target_lang=spec.target_lang, sink=self.sink, force=spec.force, cancel_event=self._cancel)
        try:
            with EpubPackage(spec.input) as package:
                report = pipeline.translate_epub(
                    package, spec.output, from_chapter=spec.from_chapter,
                    to_chapter=spec.to_chapter, metadata=spec.metadata)
        finally:
            cache.close()
        report.save(self.project.report_path)
        return report

    def estimate(self) -> list[ChapterEstimate]:
        spec = self.spec
        cache = TranslationCache(self.project.cache_path if self.project.cache_path.exists() else None)
        try:
            with EpubPackage(spec.input) as package:
                return estimate(package, self.cfg, from_chapter=spec.from_chapter, to_chapter=spec.to_chapter,
                                cache=cache, source_lang=spec.source_lang, target_lang=spec.target_lang)
        finally:
            cache.close()
