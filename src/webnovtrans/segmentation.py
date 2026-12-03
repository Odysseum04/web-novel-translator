"""Request planning: group whole paragraphs into requests.

Design rule (the most important one of the project):

    A paragraph is NEVER cut.  Sending one big request is always preferred to
    cutting a sentence in the middle, because a cut destroys the context the
    translator needs (pronouns, tense, tone, who is speaking...).

Consequences:

* the unit of planning is the paragraph (:class:`~webnovtrans.epub.documents.TextUnit`);
* a chapter that fits in the budget is sent as a **single** request;
* a longer chapter is split in the *fewest, most balanced* parts, cutting only
  between paragraphs, preferably at scene breaks (``* * *``, ``<hr/>``) or
  headings, never in the middle of a scene when a better place exists;
* a single paragraph larger than the budget is sent alone (the budget is a soft
  limit; the model's real limits are far larger).
"""

from __future__ import annotations

import math
from typing import Sequence, TypeVar

from .epub.documents import BREAK_NONE, TextUnit

T = TypeVar("T")

#: A chunk may not be smaller than this fraction of the ideal balanced size,
#: unless nothing else is possible.
MIN_FILL = 0.55
#: How much a "good" break is worth, in fractions of the ideal chunk size.
BREAK_BONUS = {0: 0.0, 1: 0.12, 2: 0.30}


def plan_chunks(units: Sequence[TextUnit], budget: int) -> list[list[TextUnit]]:
    """Split *units* into consecutive groups of at most *budget* tokens.

    Cuts only occur between units.  The result is deterministic, covers every
    unit exactly once and preserves order.
    """
    if budget < 1:
        raise ValueError("budget must be positive")
    n = len(units)
    if n == 0:
        return []

    prefix = [0]
    for unit in units:
        prefix.append(prefix[-1] + max(1, unit.tokens))

    chunks: list[list[TextUnit]] = []
    start = 0
    while start < n:
        remaining = prefix[n] - prefix[start]
        if remaining <= budget:
            chunks.append(list(units[start:n]))
            break

        parts = math.ceil(remaining / budget)
        ideal = remaining / parts

        # every end e (exclusive) that keeps the chunk within budget
        ends: list[int] = []
        e = start + 1
        while e <= n and (e == start + 1 or prefix[e] - prefix[start] <= budget):
            ends.append(e)
            e += 1

        floor = ideal * MIN_FILL
        candidates = [e for e in ends if prefix[e] - prefix[start] >= floor] or [ends[-1]]

        def score(end: int) -> float:
            size = prefix[end] - prefix[start]
            quality = units[end].break_before if end < n else BREAK_NONE
            return BREAK_BONUS.get(quality, 0.0) - abs(size - ideal) / ideal

        best = max(candidates, key=lambda end: (score(end), end))
        chunks.append(list(units[start:best]))
        start = best
    return chunks


def split_in_two(units: Sequence[T]) -> tuple[list[T], list[T]]:
    """Halve a group (used after a truncated answer); still paragraph-aligned."""
    mid = max(1, len(units) // 2)
    return list(units[:mid]), list(units[mid:])
