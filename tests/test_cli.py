"""CLI smoke tests (fake provider, real files)."""

from __future__ import annotations

import zipfile

import pytest

from webnovtrans.cli import EXIT_ERROR, EXIT_OK, main


@pytest.fixture
def conf(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("provider:\n  name: fake\n  model: fake-model\ntranslation:\n  retry_base_delay: 0\n", encoding="utf-8")
    return str(path)


def test_translate_then_resume_and_helpers(epub_path, tmp_path, conf, capsys):
    out = tmp_path / "out.fr.epub"
    code = main(["translate", str(epub_path), "--to-lang", "French", "-o", str(out), "--config", conf])
    assert code == EXIT_OK and out.exists()
    printed = capsys.readouterr().out
    assert "0 failed" in printed and "Output:" in printed
    assert (tmp_path / "book.wnt" / "cache.sqlite").exists() and (tmp_path / "book.wnt" / "report.json").exists()
    with zipfile.ZipFile(out) as z:
        assert "[TR:" in z.read("OEBPS/ch1.xhtml").decode()

    # second run: everything comes from the cache
    assert main(["translate", "--input", str(epub_path), "--to-lang", "French", "-o", str(out), "--config", conf]) == EXIT_OK
    assert "0 translated" in capsys.readouterr().out

    assert main(["estimate", str(epub_path), "--to-lang", "French", "--config", conf]) == EXIT_OK
    assert "request(s)" in capsys.readouterr().out
    assert main(["inspect", str(epub_path), "--config", conf]) == EXIT_OK
    assert "OEBPS/ch1.xhtml" in capsys.readouterr().out
    assert main(["cache", "stats", str(epub_path), "--config", conf]) == EXIT_OK
    assert "translated paragraph(s)" in capsys.readouterr().out
    assert main(["cache", "clear", str(epub_path), "--config", conf]) == EXIT_OK
    assert main(["glossary", str(epub_path), "--config", conf]) == EXIT_OK


def test_errors_are_clean(tmp_path, conf, capsys):
    assert main(["inspect", str(tmp_path / "nope.epub"), "--config", conf]) == EXIT_ERROR
    assert "Error:" in capsys.readouterr().err
    assert main(["inspect", "--config", str(tmp_path / "missing.yaml")]) == EXIT_ERROR


def test_config_unknown_keys_collected():
    from webnovtrans.config import config_from_dict
    cfg = config_from_dict({"provider": {"modle": "x"}, "bogus": 1})
    assert any("provider.modle" in w for w in cfg.warnings) and any("bogus" in w for w in cfg.warnings)


def test_shipped_config_is_valid_and_matches_code_defaults():
    from pathlib import Path
    from webnovtrans.config import AppConfig, load_config
    shipped = load_config(Path(__file__).parent.parent / "config.yaml")
    assert shipped.warnings == []
    assert shipped.to_dict() == AppConfig().to_dict()          # file documents the defaults, never drifts
    assert shipped.provider.model == "claude-haiku-5-5"
    assert shipped.chunk_budget() == 24_000


def test_shipped_glossary_example_is_loadable():
    from pathlib import Path
    from webnovtrans.glossary import Glossary
    g = Glossary(Path(__file__).parent.parent / "glossary.example.yaml")
    assert [t.target for t in g.relevant("林风拔出了霜之哀伤")] == ["Lin Feng", "Frostmourne"]
