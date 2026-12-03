"""The app's HTTP API, against a real local server and the offline provider."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from webnovtrans.app.context import AppContext
from webnovtrans.app.server import AppServer, serve_in_thread
from webnovtrans.app.settings import SecretStore, SettingsStore
from webnovtrans.providers.fake import FakeProvider

from conftest import build_epub


class Client:
    def __init__(self, server: AppServer, token: str) -> None:
        self.base = f"http://127.0.0.1:{server.port}"
        self.token = token

    def call(self, method, path, body=None, *, headers=None, raw=None, token=True):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        hdrs = {"Host": self.base.split("//")[1]}
        if token:
            hdrs["X-WNT-Token"] = self.token
        if body is not None:
            hdrs["Content-Type"] = "application/json"
        hdrs.update(headers or {})
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                payload = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                return resp.status, (json.loads(payload) if "json" in ctype else payload)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            try:
                return exc.code, json.loads(payload)
            except ValueError:
                return exc.code, payload


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("WNT_NO_KEYRING", "1")
    data = tmp_path / "appdata"
    ctx = AppContext(
        data, settings_store=SettingsStore(data), secret_store=SecretStore(data, use_keyring=False),
        provider_maker=lambda cfg, key: FakeProvider(), opener=lambda p: opened.append(p))
    opened: list[Path] = []
    ctx.settings_store.update({"library_dir": str(tmp_path / "library")})
    server = AppServer(ctx)
    serve_in_thread(server)
    client = Client(server, ctx.token)
    client.ctx, client.opened = ctx, opened
    yield client
    server.shutdown()
    server.server_close()


def upload(client, epub: Path, name="My Book.epub"):
    return client.call("POST", "/api/books", raw=epub.read_bytes(),
                       headers={"X-Filename": urllib.parse.quote(name), "Content-Type": "application/epub+zip"})


def wait_job(client, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, job = client.call("GET", "/api/job")
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


# -- security --------------------------------------------------------------------


def test_api_requires_token_but_ping_does_not(app):
    assert app.call("GET", "/api/ping", token=False)[0] == 200
    assert app.call("GET", "/api/state", token=False)[0] == 401
    assert app.call("GET", "/api/state", headers={"X-WNT-Token": "wrong"})[0] == 401


def test_dns_rebinding_and_foreign_origin_are_rejected(app):
    assert app.call("GET", "/api/ping", headers={"Host": "evil.example.com"})[0] == 403
    status, body = app.call("POST", "/api/settings", {"model": "x"}, headers={"Origin": "https://evil.example.com"})
    assert status == 403 and body["error"]["code"] == "bad_origin"


def test_static_page_served_and_no_path_traversal(app):
    status, html = app.call("GET", "/", token=False)
    assert status == 200 and b"Web Novel Translator" in html
    assert app.call("GET", "/app.js", token=False)[0] == 200
    assert app.call("GET", "/..%2f..%2fsettings.py", token=False)[0] == 404
    assert app.call("GET", "/%2e%2e/context.py", token=False)[0] == 404


def test_api_key_is_never_returned(app):
    secret = "sk-ant-SUPERSECRET-1234567890"
    status, state = app.call("POST", "/api/settings", {"api_key": secret})
    assert status == 200 and state["has_key"] is True
    assert secret not in json.dumps(state) and state["key_hint"].endswith("7890")
    assert secret not in json.dumps(app.call("GET", "/api/state")[1])
    assert secret not in (app.ctx.settings_store.path.read_text(encoding="utf-8"))      # not in settings.json
    status, state = app.call("POST", "/api/settings", {"clear_key": True})
    assert state["has_key"] is False


# -- settings --------------------------------------------------------------------------


def test_settings_validation_and_test_key(app):
    assert app.call("POST", "/api/settings", {"max_input_tokens": 5})[0] == 400
    assert app.call("POST", "/api/settings", {"ui_language": "xx"})[0] == 400
    status, state = app.call("POST", "/api/settings", {"model": "claude-haiku-5-5", "ui_language": "en"})
    assert status == 200 and state["settings"]["ui_language"] == "en"
    status, res = app.call("POST", "/api/settings/test-key", {"api_key": "whatever"})
    assert status == 200 and res["ok"] is True


# -- library & translation -----------------------------------------------------------------


def test_full_user_journey(app, tmp_path):
    epub = build_epub(tmp_path / "src.epub")
    status, book = upload(app, epub)
    assert status == 201 and book["title"] == "The Frost Sword" and book["chapters"] == 2
    bid = book["id"]
    assert [b["id"] for b in app.call("GET", "/api/books")[1]["books"]] == [bid]

    status, detail = app.call("GET", f"/api/books/{bid}")
    assert status == 200 and [c["number"] for c in detail["chapters_detail"]] == [1, 2]
    assert detail["chapters_detail"][0]["title"] == "Chapter 1: The Awakening"
    assert app.call("POST", f"/api/books/{bid}/languages", {"target_lang": "French", "source_lang": "English"})[0] == 200

    assert app.call("POST", f"/api/books/{bid}/translate", {"from_chapter": 5})[0] == 400      # out of range
    status, _ = app.call("POST", f"/api/books/{bid}/translate", {"from_chapter": 1, "to_chapter": 2})
    assert status == 202
    job = wait_job(app)
    assert job["state"] == "done" and job["report"]["units_failed"] == 0 and job["docs_done"] == job["docs_total"]

    status, data = app.call("GET", f"/api/books/{bid}/download")
    assert status == 200 and data[:2] == b"PK"                                                 # a real EPUB (ZIP)
    detail = app.call("GET", f"/api/books/{bid}")[1]
    assert all(c["cached_units"] == c["units"] for c in detail["chapters_detail"])             # progress reflected
    assert detail["outputs"] and app.call("POST", f"/api/books/{bid}/open-folder")[0] == 200
    assert app.opened and app.opened[0].name == "output"
    assert app.call("GET", f"/api/books/{bid}/download?name=../../etc/passwd")[0] == 404         # name is whitelisted

    assert app.call("DELETE", f"/api/books/{bid}")[0] == 200
    assert app.call("GET", f"/api/books/{bid}")[0] == 404


def test_bad_uploads(app, tmp_path):
    txt = tmp_path / "notes.txt"
    txt.write_text("hello")
    assert upload(app, txt, "notes.txt")[0] == 400                                               # only .epub accepted
    fake = tmp_path / "fake.epub"
    fake.write_bytes(b"this is not a zip file")
    status, body = upload(app, fake)
    assert status == 400 and body["error"]["code"] == "bad_epub"
    assert app.call("GET", "/api/books")[1]["books"] == []
    assert not list((app.ctx.settings.library_path()).glob(".incoming-*"))                       # temp file cleaned
    assert app.call("GET", "/api/books/not..valid")[0] == 404
    assert app.call("GET", "/api/books/unknown-book")[0] == 404


def test_glossary_editing_roundtrip_and_adoption(app, tmp_path):
    bid = upload(app, build_epub(tmp_path / "s.epub"))[1]["id"]
    status, g = app.call("PUT", f"/api/books/{bid}/glossary", {"terms": [
        {"source": "Lin Feng", "target": "Lin Feng", "kind": "character", "aliases": "Feng, 风"},
        {"source": "", "target": "ignored"}, {"source": "Lin Feng", "target": "duplicate"}]})
    assert status == 200 and [t["source"] for t in g["manual"]] == ["Lin Feng"] and g["manual"][0]["aliases"] == ["Feng", "风"]
    assert app.call("PUT", f"/api/books/{bid}/glossary", {"terms": "nope"})[0] == 400
    # automatic terms appear in 'auto' and can be forgotten
    book = app.ctx.library.get(bid)
    from webnovtrans.glossary import Glossary
    Glossary(book.project.glossary_path, book.project.auto_glossary_path).add_auto([{"source": "Mei", "target": "Mei"}])
    assert [t["source"] for t in app.call("GET", f"/api/books/{bid}/glossary")[1]["auto"]] == ["Mei"]
    g = app.call("POST", f"/api/books/{bid}/glossary/remove-auto", {"source": "Mei"})[1]
    assert g["auto"] == []


def test_cancel_and_single_job(app, tmp_path):
    bid = upload(app, build_epub(tmp_path / "s.epub"))[1]["id"]

    class Slow(FakeProvider):
        def complete(self, request):
            time.sleep(0.4)
            return super().complete(request)

    app.ctx.provider_maker = lambda cfg, key: Slow()
    assert app.call("POST", f"/api/books/{bid}/translate", {"from_chapter": 1})[0] == 202
    assert app.call("POST", f"/api/books/{bid}/translate", {"from_chapter": 1})[0] == 409         # one job at a time
    assert app.call("DELETE", f"/api/books/{bid}")[0] == 409                                      # not while running
    assert app.call("POST", "/api/quit")[0] == 409
    app.call("POST", "/api/job/cancel")
    job = wait_job(app)
    assert job["state"] == "cancelled" and "Progress is saved" in job["error"]


def test_missing_key_is_reported_clearly(app, tmp_path):
    bid = upload(app, build_epub(tmp_path / "s.epub"))[1]["id"]
    from webnovtrans.app import context
    app.ctx.provider_maker = context._default_provider_maker                                     # real maker, no key stored
    status, body = app.call("POST", f"/api/books/{bid}/translate", {"from_chapter": 1})
    assert status == 400 and body["error"]["code"] == "no_key"
