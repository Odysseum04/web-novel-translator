"""Glossary, cache and ZIP-level EPUB handling."""

from __future__ import annotations

import zipfile

import pytest
import yaml

from webnovtrans.cache import TranslationCache, source_hash
from webnovtrans.epub.container import EpubPackage
from webnovtrans.errors import EpubError, GlossaryError
from webnovtrans.glossary import Glossary


# -- glossary ----------------------------------------------------------------


def test_relevant_filters_by_presence_cjk_and_latin(tmp_path):
    g_path = tmp_path / "g.yaml"
    g_path.write_text(
        "terms:\n"
        "  - {source: 林风, target: Lin Feng, kind: character, aliases: [风哥]}\n"
        "  - {source: Frostbite, target: Morsure-de-Givre}\n"
        "  - {source: Mei, target: Mei}\n", encoding="utf-8")
    g = Glossary(g_path)
    assert [t.target for t in g.relevant("林风拔出了剑")] == ["Lin Feng"]
    assert [t.target for t in g.relevant("风哥来了")] == ["Lin Feng"]            # alias
    assert [t.target for t in g.relevant("He drew frostbite.")] == ["Morsure-de-Givre"]
    assert g.relevant("Meiling arrived.") == []                                  # whole words only
    assert g.relevant("nothing here") == []


def test_compact_form_and_errors(tmp_path):
    p = tmp_path / "g.yaml"
    p.write_text("terms:\n  林风: Lin Feng\n", encoding="utf-8")
    assert Glossary(p).terms()[0].target == "Lin Feng"
    p.write_text("terms:\n  - {source: only}\n", encoding="utf-8")
    with pytest.raises(GlossaryError):
        Glossary(p)


def test_auto_terms_never_override_manual_and_manual_file_is_never_written(tmp_path):
    manual = tmp_path / "glossary.yaml"
    original = "# my precious comment\nterms:\n  - {source: Mei, target: Mei-Mei}\n"
    manual.write_text(original, encoding="utf-8")
    g = Glossary(manual, tmp_path / "glossary.auto.yaml")
    added = g.add_auto([{"source": "Mei", "target": "WRONG"}, {"source": "Lin", "target": "Lin", "kind": "character"}])
    assert [t.source for t in added] == ["Lin"]
    assert manual.read_text(encoding="utf-8") == original                       # byte-identical
    assert yaml.safe_load((tmp_path / "glossary.auto.yaml").read_text(encoding="utf-8"))["terms"][0]["source"] == "Lin"
    reloaded = Glossary(manual, tmp_path / "glossary.auto.yaml")
    assert {t.source: t.origin for t in reloaded.terms()} == {"Mei": "manual", "Lin": "auto"}


def test_manual_wins_over_auto_on_reload(tmp_path):
    (tmp_path / "glossary.auto.yaml").write_text("terms:\n  - {source: Mei, target: AUTO}\n", encoding="utf-8")
    (tmp_path / "glossary.yaml").write_text("terms:\n  - {source: Mei, target: MANUAL}\n", encoding="utf-8")
    g = Glossary(tmp_path / "glossary.yaml", tmp_path / "glossary.auto.yaml")
    assert g.terms()[0].target == "MANUAL"


# -- cache -------------------------------------------------------------------


def test_cache_persists_and_is_keyed_by_context(tmp_path):
    path = tmp_path / "c.sqlite"
    key = TranslationCache.make_key("ch1#0", "Hello", "en", "fr", "m", "1")
    c = TranslationCache(path)
    c.put_many({key: ("ch1#0", "Hello", "Bonjour")}, "m")
    c.close()
    c2 = TranslationCache(path)                                  # "after a crash"
    assert c2.get_many([key]) == {key: "Bonjour"}
    assert key != TranslationCache.make_key("ch1#1", "Hello", "en", "fr", "m", "1")   # same line elsewhere
    assert key != TranslationCache.make_key("ch1#0", "Hello", "en", "fr", "other-model", "1")
    assert c2.find_by_source(source_hash("Hello")) == "Bonjour"
    assert c2.count() == 1
    c2.clear()
    assert c2.count() == 0


# -- container -----------------------------------------------------------------


def test_chapters_follow_spine_and_exclude_nav(epub_path):
    with EpubPackage(epub_path) as pkg:
        assert [(c.number, c.path) for c in pkg.chapters()] == [(1, "OEBPS/ch1.xhtml"), (2, "OEBPS/ch2.xhtml")]
        assert pkg.nav_item.path == "OEBPS/nav.xhtml" and pkg.ncx_item.path == "OEBPS/toc.ncx"


def test_write_copy_is_byte_identical_except_replacements(epub_path, tmp_path):
    out = tmp_path / "out.epub"
    with EpubPackage(epub_path) as pkg:
        pkg.write_copy(out, {"OEBPS/ch2.xhtml": b"<replaced/>"})
    with zipfile.ZipFile(epub_path) as a, zipfile.ZipFile(out) as b:
        assert a.namelist() == b.namelist()                       # same order
        assert b.infolist()[0].filename == "mimetype" and b.infolist()[0].compress_type == zipfile.ZIP_STORED
        for name in a.namelist():
            if name == "OEBPS/ch2.xhtml":
                assert b.read(name) == b"<replaced/>"
            else:
                assert a.read(name) == b.read(name), name          # covers, css, images untouched
        assert b.testzip() is None


def test_errors(tmp_path, epub_path):
    with pytest.raises(EpubError):
        EpubPackage(tmp_path / "missing.epub")
    bad = tmp_path / "bad.epub"
    bad.write_bytes(b"not a zip")
    with pytest.raises(EpubError):
        EpubPackage(bad)
    with EpubPackage(epub_path) as pkg, pytest.raises(EpubError):
        pkg.write_copy(epub_path, {})                              # refuses to overwrite the source
