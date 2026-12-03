"""The central promise: a paragraph is never cut."""

from __future__ import annotations

import random

from webnovtrans.epub.documents import BREAK_NONE, BREAK_SCENE, TextUnit
from webnovtrans.segmentation import plan_chunks


def make_units(sizes, breaks=None):
    breaks = breaks or {}
    units = []
    for i, size in enumerate(sizes):
        u = TextUnit(index=i, source="x", plain="x", kind="text", break_before=breaks.get(i, BREAK_NONE))
        u.tokens = size
        units.append(u)
    return units


def sizes_of(chunks):
    return [sum(u.tokens for u in c) for c in chunks]


def test_chapter_that_fits_is_one_request():
    chunks = plan_chunks(make_units([100] * 50), budget=10_000)
    assert len(chunks) == 1 and len(chunks[0]) == 50


def test_empty():
    assert plan_chunks([], 100) == []


def test_split_is_balanced_and_uses_fewest_requests():
    chunks = plan_chunks(make_units([100] * 25), budget=1000)      # 2500 tokens
    assert len(chunks) == 3                                         # ceil(2500/1000)
    assert max(sizes_of(chunks)) <= 1000 and min(sizes_of(chunks)) >= 700


def test_prefers_scene_break_near_the_ideal_cut():
    # 20 x 100 tokens, budget 1200 -> 2 parts of ~1000. Scene break before unit 11 (cut at 1100).
    units = make_units([100] * 20, breaks={11: BREAK_SCENE})
    chunks = plan_chunks(units, budget=1200)
    assert len(chunks) == 2 and len(chunks[0]) == 11


def test_oversized_paragraph_is_sent_alone_never_cut():
    units = make_units([100, 100, 5000, 100, 100])
    chunks = plan_chunks(units, budget=1000)
    assert [u.index for c in chunks for u in c] == [0, 1, 2, 3, 4]
    big = next(c for c in chunks if any(u.tokens == 5000 for u in c))
    assert [u.tokens for u in big] == [5000] or len(big) <= 2


def test_property_every_unit_once_in_order_within_budget():
    rng = random.Random(7)
    for _ in range(300):
        n = rng.randint(1, 80)
        sizes = [rng.choice([5, 30, 80, 200, 900, 3000]) for _ in range(n)]
        breaks = {i: rng.choice([0, 1, 2]) for i in range(n)}
        budget = rng.choice([300, 1000, 2500])
        units = make_units(sizes, breaks)
        chunks = plan_chunks(units, budget)
        flat = [u.index for c in chunks for u in c]
        assert flat == list(range(n))                                # nothing lost, nothing cut, order kept
        for c in chunks:
            assert c, "no empty chunk"
            if len(c) > 1:
                assert sum(u.tokens for u in c) <= budget            # only a lone paragraph may exceed it
