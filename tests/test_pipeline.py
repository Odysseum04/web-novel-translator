"""End-to-end tests with the offline fake provider."""

from __future__ import annotations

import zipfile

import pytest

from webnovtrans.config import config_from_dict
from webnovtrans.epub.container import EpubPackage
from webnovtrans.errors import RequestTooLargeError, TransientProviderError, TranslationAborted
from webnovtrans.pipeline import Pipeline, estimate
from webnovtrans.prompts import parse_user_segments
from webnovtrans.providers.fake import FakeProvider

from conftest import build_epub


def run(epub_path, out, provider, cfg, cache, glossary, **kw):
    pipe_kw = dict(source_lang="en", target_lang="French", sleep=lambda s: None)
    pipe_kw.update({k: kw.pop(k) for k in ("force", "sink") if k in kw})
    pipeline = Pipeline(cfg, provider, cache, glossary, **pipe_kw)
    with EpubPackage(epub_path) as pkg:
        return pipeline.translate_epub(pkg, out, **kw)


def read(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read(name).decode("utf-8")


def test_full_translation_one_request_per_chapter(epub_path, tmp_path, cfg, cache, glossary):
    provider, out = FakeProvider(), tmp_path / "out.epub"
    report = run(epub_path, out, provider, cfg, cache, glossary)

    ch1 = read(out, "OEBPS/ch1.xhtml")
    assert "[TR: He drew <em class=\"sword\">Frostbite</em>.<br/>Silence.]" in ch1
    assert "[TR: Chapter 1: The Awakening]" in ch1
    assert 'epub:type="title"' in ch1
    # whole chapters in one request each: nothing was cut
    chapter_requests = [r for r in provider.requests if "Chapter 1" in r.user or "Mei bowed" in r.user]
    assert len(chapter_requests) >= 2
    first = parse_user_segments(provider.requests[0].user)
    assert "Last line of the chapter." in "".join(first.values())     # all of ch1 in request #1
    # TOC reuses chapter-title translations (cache fallback), identical text
    assert "[TR: Chapter 1: The Awakening]" in read(out, "OEBPS/nav.xhtml")
    assert "[TR: Chapter 2: The Sect]" in read(out, "OEBPS/toc.ncx")
    opf = read(out, "OEBPS/content.opf")
    assert "<dc:language>fr</dc:language>" in opf and "[TR: The Frost Sword]" in opf
    assert "Some Author" in opf                                          # creator untouched
    assert report.units_failed == 0 and report.requests == len(provider.requests)

    with zipfile.ZipFile(epub_path) as a, zipfile.ZipFile(out) as b:
        for untouched in ("OEBPS/style.css", "OEBPS/img/map.png", "mimetype", "META-INF/container.xml"):
            assert a.read(untouched) == b.read(untouched)


def test_resume_costs_nothing(epub_path, tmp_path, cfg, cache, glossary):
    run(epub_path, tmp_path / "a.epub", FakeProvider(), cfg, cache, glossary)
    second = FakeProvider()
    report = run(epub_path, tmp_path / "b.epub", second, cfg, cache, glossary)
    assert second.requests == [] and report.units_translated == 0 and report.units_cached == report.units_total
    assert read(tmp_path / "a.epub", "OEBPS/ch1.xhtml") == read(tmp_path / "b.epub", "OEBPS/ch1.xhtml")


def test_force_ignores_cache(epub_path, tmp_path, cfg, cache, glossary):
    run(epub_path, tmp_path / "a.epub", FakeProvider(), cfg, cache, glossary)
    provider = FakeProvider()
    run(epub_path, tmp_path / "b.epub", provider, cfg, cache, glossary, force=True)
    assert provider.requests


def test_truncated_answers_keep_whole_paragraphs_and_only_redo_the_rest(epub_path, tmp_path, cfg, cache, glossary):
    provider = FakeProvider(max_segments_per_answer=3)
    out = tmp_path / "out.epub"
    report = run(epub_path, out, provider, cfg, cache, glossary, from_chapter=1, to_chapter=1)
    assert report.units_failed == 0
    ch1 = read(out, "OEBPS/ch1.xhtml")
    for text in ("Last line of the chapter.", "Inner paragraph.", "Everything was <em>dark</em>."):
        assert "[TR: " in ch1 and text in ch1
    # every request after the first only contains paragraphs that had not been answered yet
    seen: list[str] = []
    for req in provider.requests:
        segs = list(parse_user_segments(req.user).values())
        assert not set(segs) & set(seen), "a completed paragraph was sent again"
        seen += segs[:3]


def test_lost_placeholders_are_retried_then_left_untranslated(epub_path, tmp_path, cfg, cache, glossary):
    provider = FakeProvider(drop_placeholders_for=lambda t: "<x" in t)      # the <br/> paragraph can't be repaired
    out = tmp_path / "out.epub"
    report = run(epub_path, out, provider, cfg, cache, glossary, from_chapter=1, to_chapter=1)
    assert report.units_failed == 1 and len(report.failures) == 1
    ch1 = read(out, "OEBPS/ch1.xhtml")
    assert "He drew <em class=\"sword\">Frostbite</em>.<br/>Silence." in ch1     # original kept, structure intact
    assert "[TR: Last line of the chapter.]" in ch1                            # the others were translated
    assert len(provider.requests) >= 1 + (cfg.translation.validation_attempts - 1)


def test_formatting_only_loss_is_softly_repaired(epub_path, tmp_path, cfg, cache, glossary):
    provider = FakeProvider(drop_placeholders_for=lambda t: "<g" in t and "<x" not in t)
    report = run(epub_path, tmp_path / "o.epub", provider, cfg, cache, glossary, from_chapter=2, to_chapter=2)
    assert report.units_failed == 0
    assert "[TR: Mei bowed to Lin Feng, deeply.]" in read(tmp_path / "o.epub", "OEBPS/ch2.xhtml")


class DiesAfter(FakeProvider):
    def __init__(self, n):
        super().__init__()
        self.n = n

    def complete(self, request):
        if len(self.requests) >= self.n:
            raise TransientProviderError("network down")
        return super().complete(request)


def test_outage_aborts_then_resume_finishes_the_job(epub_path, tmp_path, cfg, cache, glossary):
    cfg.translation.transient_retries = 2
    with pytest.raises(TranslationAborted, match="resume"):
        run(epub_path, tmp_path / "x.epub", DiesAfter(1), cfg, cache, glossary)
    assert not (tmp_path / "x.epub").exists()                    # no half-written output
    assert cache.count() > 0                                      # chapter 1 was saved
    healthy = FakeProvider()
    report = run(epub_path, tmp_path / "x.epub", healthy, cfg, cache, glossary)
    assert report.units_cached > 0 and report.units_failed == 0
    assert all("Last line of the chapter." not in parse_user_segments(r.user).values() for r in healthy.requests)   # ch1 not redone


def test_oversized_request_is_split_in_halves(epub_path, tmp_path, cfg, cache, glossary):
    class Picky(FakeProvider):
        def complete(self, request):
            if len(parse_user_segments(request.user)) > 3:
                self.requests.append(request)
                raise RequestTooLargeError("prompt is too long")
            return super().complete(request)

    report = run(epub_path, tmp_path / "o.epub", Picky(), cfg, cache, glossary, from_chapter=1, to_chapter=1)
    assert report.units_failed == 0 and report.units_translated == 9


def test_glossary_enrichment_and_injection(epub_path, tmp_path, cfg, cache, glossary):
    provider = FakeProvider(new_terms=[{"source": "Lin Feng", "target": "Lin Feng-FR", "kind": "character"}])
    report = run(epub_path, tmp_path / "o.epub", provider, cfg, cache, glossary, from_chapter=1, to_chapter=2)
    assert report.glossary_terms_added == 1
    ch2_request = next(r for r in provider.requests if "Mei bowed" in r.user)
    assert "Lin Feng => Lin Feng-FR [character]" in ch2_request.user         # injected only where it appears


def test_context_carries_over_between_chapters(epub_path, tmp_path, cfg, cache, glossary):
    provider = FakeProvider()
    run(epub_path, tmp_path / "o.epub", provider, cfg, cache, glossary, from_chapter=1, to_chapter=2)
    ch2_request = next(r for r in provider.requests if "Mei bowed" in r.user)
    assert "<previous>" in ch2_request.user and "Last line of the chapter." in ch2_request.user
    assert "<previous>" not in provider.requests[0].user                      # nothing before chapter 1


def test_partial_range_leaves_toc_and_metadata_alone(epub_path, tmp_path, cfg, cache, glossary):
    out = tmp_path / "o.epub"
    run(epub_path, out, FakeProvider(), cfg, cache, glossary, from_chapter=2, to_chapter=2)
    assert read(out, "OEBPS/content.opf") == read(epub_path, "OEBPS/content.opf")
    assert read(out, "OEBPS/ch1.xhtml") == read(epub_path, "OEBPS/ch1.xhtml")


def test_small_budget_splits_but_never_inside_a_paragraph(tmp_path, glossary):
    cfg = config_from_dict({"provider": {"name": "fake", "max_output_tokens": 1000},
                            "translation": {"max_input_tokens": 500, "output_expansion": 1.0}})
    paragraphs = [f"Paragraph number {i} " + "word " * 40 for i in range(30)]
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    ch = ('<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><head/><body>' + body + "</body></html>")
    epub = build_epub(tmp_path / "long.epub", chapters={"OEBPS/ch1.xhtml": ch})
    provider = FakeProvider()
    from webnovtrans.cache import TranslationCache
    run(epub, tmp_path / "o.epub", provider, cfg, TranslationCache(None), glossary, from_chapter=1, to_chapter=1)
    sent = [t for r in provider.requests for t in parse_user_segments(r.user).values()]
    assert len(provider.requests) > 1
    assert sorted(sent) == sorted(p.strip() for p in paragraphs)               # each paragraph sent whole, once
    with EpubPackage(epub) as pkg:
        rows = estimate(pkg, cfg, from_chapter=1, to_chapter=1)
    assert rows[0].requests == len(provider.requests)                          # estimate == reality


def test_estimate_makes_no_calls_and_counts_cache(epub_path, cfg, cache, glossary, tmp_path):
    with EpubPackage(epub_path) as pkg:
        before = estimate(pkg, cfg, cache=cache, source_lang="en", target_lang="French")
        assert [r.requests for r in before] == [1, 1] and sum(r.cached_units for r in before) == 0
    run(epub_path, tmp_path / "o.epub", FakeProvider(), cfg, cache, glossary)
    with EpubPackage(epub_path) as pkg:
        after = estimate(pkg, cfg, cache=cache, source_lang="en", target_lang="French")
    assert [r.requests for r in after] == [0, 0]


def test_cancel_stops_before_next_request_and_keeps_progress(epub_path, tmp_path, cfg, cache, glossary):
    import threading
    stop = threading.Event()

    class StopsAfterFirst(FakeProvider):
        def complete(self, request):
            result = super().complete(request)
            stop.set()                           # the user presses "Stop" during request #1
            return result

    pipeline = Pipeline(cfg, StopsAfterFirst(), cache, glossary, source_lang="en", target_lang="French",
                        sleep=lambda s: None, cancel_event=stop)
    with EpubPackage(epub_path) as pkg, pytest.raises(TranslationAborted, match="Cancelled"):
        pipeline.translate_epub(pkg, tmp_path / "o.epub")
    assert cache.count() > 0 and not (tmp_path / "o.epub").exists()


def test_job_facade_end_to_end(epub_path, tmp_path, cfg):
    from webnovtrans.job import JobSpec, TranslationJob
    events = []
    spec = JobSpec(input=epub_path, output=tmp_path / "o.epub", target_lang="French", source_lang="en")
    job = TranslationJob(cfg, spec, sink=events.append, provider=FakeProvider())
    report = job.run()
    assert report.units_failed == 0 and (tmp_path / "o.epub").exists()
    assert job.project.report_path.exists()
    assert type(events[0]).__name__ == "JobStarted" and type(events[-1]).__name__ == "JobFinished"
