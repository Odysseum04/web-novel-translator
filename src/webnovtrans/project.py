"""A *project* = the working folder of one book.

Everything the tool persists for a book lives in one directory, which makes a
project easy to back up, move, delete, and -- later -- to list in a UI::

    <book>.wnt/
        cache.sqlite         translated paragraphs (resume)
        glossary.yaml        hand-written glossary (never modified by the tool)
        glossary.auto.yaml   terms discovered by the model
        report.json          result of the last run
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class Project:
    directory: Path
    glossary_override: Optional[Path] = None

    @classmethod
    def for_book(cls, epub_path: str | Path, directory: str | Path | None = None,
                 glossary: str | Path | None = None) -> "Project":
        epub_path = Path(epub_path)
        folder = Path(directory) if directory else epub_path.with_suffix(".wnt")
        return cls(folder, Path(glossary) if glossary else None)

    @property
    def cache_path(self) -> Path:
        return self.directory / "cache.sqlite"

    @property
    def glossary_path(self) -> Path:
        return self.glossary_override or self.directory / "glossary.yaml"

    @property
    def auto_glossary_path(self) -> Path:
        return self.directory / "glossary.auto.yaml"

    @property
    def report_path(self) -> Path:
        return self.directory / "report.json"

    def ensure(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
