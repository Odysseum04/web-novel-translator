"""Progress events emitted by the pipeline.

The core never prints or draws anything: it emits these plain data objects to
an *event sink* (any callable).  The CLI turns them into a progress bar; a
future desktop or web UI can subscribe to the very same stream.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional


@dataclass(frozen=True)
class Event:
    """Base class of every event."""


@dataclass(frozen=True)
class JobStarted(Event):
    total_documents: int
    total_units: int


@dataclass(frozen=True)
class DocumentStarted(Event):
    index: int           # 1-based position among the documents of this job
    total: int
    label: str
    units: int           # translatable paragraphs in the document
    cached: int          # of which already available in the cache


@dataclass(frozen=True)
class ChunkTranslated(Event):
    label: str
    units: int
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class DocumentFinished(Event):
    index: int
    total: int
    label: str
    failed_units: int


@dataclass(frozen=True)
class Notice(Event):
    """A warning worth showing to the user (never fatal)."""
    message: str
    level: str = "warning"


@dataclass(frozen=True)
class JobFinished(Event):
    output_path: Optional[str] = None
    summary: dict = field(default_factory=dict)


EventSink = Callable[[Event], None]


def null_sink(_event: Event) -> None:
    """Sink that ignores every event."""
