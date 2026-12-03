"""Settings and secret storage."""

from __future__ import annotations

import json

import pytest

from webnovtrans.app.library import safe_filename, slugify
from webnovtrans.app.settings import SecretStore, Settings, SettingsStore


def test_secret_file_fallback_roundtrip(tmp_path):
    store = SecretStore(tmp_path, use_keyring=False)
    assert store.get() is None
    assert store.set("  sk-ant-abc1234567890  ") == "file"
    assert store.get() == "sk-ant-abc1234567890"
    store.delete()
    assert store.get() is None


def test_hint_never_reveals_the_key():
    assert SecretStore.hint(None) == ""
    hint = SecretStore.hint("sk-ant-usr-SECRETSECRETSECRET-wxyz")
    assert hint == "sk-ant-…wxyz" and "SECRET" not in hint


def test_settings_roundtrip_validation_and_corruption(tmp_path):
    store = SettingsStore(tmp_path)
    assert store.load() == Settings()
    s = store.update({"target_lang": " Spanish ", "max_input_tokens": "30000", "unknown": 1})
    assert s.target_lang == "Spanish" and s.max_input_tokens == 30000
    assert "unknown" not in json.loads(store.path.read_text(encoding="utf-8"))
    with pytest.raises(ValueError):
        store.update({"max_input_tokens": 10})
    with pytest.raises(ValueError):
        store.update({"model": 123})
    store.path.write_text("{ not json", encoding="utf-8")        # corrupted file -> defaults, no crash
    assert store.load() == Settings()


def test_effort_and_budget_reach_the_config(tmp_path):
    cfg = Settings(model="claude-haiku-5-5", effort="low", max_input_tokens=30000, style_notes="tu").to_app_config()
    assert cfg.provider.effort == "low" and cfg.translation.max_input_tokens == 30000
    assert cfg.translation.style_notes == "tu"


def test_slug_and_filename_helpers():
    assert slugify("Les Misérables – Tome 1") == "les-miserables-tome-1"
    assert slugify("!!!") == "book"
    assert safe_filename(r'a/b\c:d*e?"f<g>h|i') == "a_b_c_d_e_f_g_h_i"
    assert "/" not in safe_filename("../../etc/passwd")
