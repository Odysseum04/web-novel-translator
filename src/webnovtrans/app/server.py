"""Local HTTP server (standard library only).

Security model -- the server only listens on 127.0.0.1, and since any web page
open in the user's browser can try to talk to localhost, every API call must:

* carry the random per-launch token (``X-WNT-Token``, delivered to the page
  through the URL *fragment*, which browsers never send to servers),
* come with a ``Host`` header naming this server (defeats DNS rebinding),
* and, if it has an ``Origin`` header, come from this server's own origin.

The API key is never returned by any endpoint.
"""

from __future__ import annotations

import hmac
import json
import logging
import mimetypes
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from .. import __version__
from ..errors import WebNovTransError
from .context import ApiError, AppContext

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 1024 * 1024 * 1024   # 1 GB

Route = tuple[str, "re.Pattern[str]", str]   # (method, path regex, handler name)


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, ctx: AppContext, host: str = "127.0.0.1", port: int = 0) -> None:
        self.ctx = ctx
        super().__init__((host, port), Handler)
        self.port = self.server_address[1]
        #: set when the app must quit (Quit button, idle timeout); the launcher waits on it
        self.stop_event = threading.Event()
        ctx.shutdown = self.stop_event.set

    @property
    def allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}


def _routes() -> list[Route]:
    book = r"/api/books/([a-z0-9-]+)"
    table = [
        ("GET", r"/api/ping", "ping"),
        ("GET", r"/api/state", "state"),
        ("POST", r"/api/settings", "save_settings"),
        ("POST", r"/api/settings/test-key", "test_key"),
        ("GET", r"/api/books", "list_books"),
        ("POST", r"/api/books", "upload_book"),
        ("GET", book, "book_detail"),
        ("DELETE", book, "delete_book"),
        ("POST", book + r"/languages", "book_languages"),
        ("GET", book + r"/glossary", "get_glossary"),
        ("PUT", book + r"/glossary", "put_glossary"),
        ("POST", book + r"/glossary/remove-auto", "remove_auto"),
        ("POST", book + r"/translate", "translate"),
        ("GET", book + r"/download", "download"),
        ("POST", book + r"/open-folder", "open_folder"),
        ("GET", r"/api/job", "job"),
        ("POST", r"/api/job/cancel", "job_cancel"),
        ("POST", r"/api/quit", "quit"),
    ]
    return [(m, re.compile(f"^{p}$"), h) for m, p, h in table]


ROUTES = _routes()


class Handler(BaseHTTPRequestHandler):
    server: AppServer
    protocol_version = "HTTP/1.1"
    server_version = "WebNovelTranslator"

    # -- plumbing -----------------------------------------------------------------

    def log_message(self, fmt: str, *args) -> None:   # keep the console/log quiet
        logger.debug("%s - %s", self.address_string(), fmt % args)

    @property
    def ctx(self) -> AppContext:
        return self.server.ctx

    def _send(self, status: int, body: bytes, content_type: str, headers: Optional[dict] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload, status: int = 200) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status: int, code: str, message: str) -> None:
        self._json({"error": {"code": code, "message": message}}, status)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_JSON_BYTES:
            raise ApiError(413, "too_large", "Request too large.")
        if length == 0:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ApiError(400, "bad_json", "Invalid JSON body.") from exc
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "JSON object expected.")
        return data

    # -- security -----------------------------------------------------------------------

    def _check_host_and_origin(self) -> None:
        if (self.headers.get("Host") or "") not in self.server.allowed_hosts:
            raise ApiError(403, "bad_host", "Forbidden host.")
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlparse(origin).netloc not in self.server.allowed_hosts:
            raise ApiError(403, "bad_origin", "Forbidden origin.")

    def _check_token(self) -> None:
        supplied = self.headers.get("X-WNT-Token") or ""
        if not hmac.compare_digest(supplied, self.ctx.token):
            raise ApiError(401, "bad_token", "Missing or invalid token. Reopen the application.")

    # -- dispatch ---------------------------------------------------------------------------

    def _dispatch(self, method: str) -> None:
        try:
            self._check_host_and_origin()
            path = urllib.parse.urlparse(self.path).path
            if not path.startswith("/api/"):
                if method != "GET":
                    raise ApiError(405, "method_not_allowed", "Method not allowed.")
                return self._static(path)
            for route_method, pattern, handler_name in ROUTES:
                match = pattern.match(path)
                if match and route_method == method:
                    if handler_name != "ping":
                        self._check_token()
                    return getattr(self, "h_" + handler_name)(*match.groups())
            raise ApiError(404, "not_found", "Unknown endpoint.")
        except ApiError as exc:
            self._error(exc.status, exc.code, exc.message)
        except WebNovTransError as exc:
            self._error(400, "error", str(exc))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:  # noqa: BLE001
            logger.exception("Unhandled error on %s %s", method, self.path)
            self._error(500, "internal", "Unexpected error. See the log file for details.")

    do_GET = lambda self: self._dispatch("GET")        # noqa: E731
    do_POST = lambda self: self._dispatch("POST")      # noqa: E731
    do_PUT = lambda self: self._dispatch("PUT")        # noqa: E731
    do_DELETE = lambda self: self._dispatch("DELETE")  # noqa: E731

    # -- static files ----------------------------------------------------------------------------

    def _static(self, path: str) -> None:
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (STATIC_DIR / name).resolve()
        if STATIC_DIR.resolve() not in target.parents or not target.is_file():
            raise ApiError(404, "not_found", "Not found.")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype, {
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                       "img-src 'self' data:; frame-ancestors 'none'"})

    # -- API handlers -------------------------------------------------------------------------------

    def h_ping(self) -> None:
        self.ctx.last_seen = time.time()
        self._json({"ok": True, "version": __version__})

    def h_state(self) -> None:
        self.ctx.last_seen = time.time()
        self._json(self.ctx.state())

    def h_save_settings(self) -> None:
        self._json(self.ctx.save_settings(self._read_json()))

    def h_test_key(self) -> None:
        self._json(self.ctx.test_key(self._read_json()))

    def h_list_books(self) -> None:
        self._json({"books": self.ctx.list_books()})

    def h_upload_book(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            raise ApiError(400, "empty", "Empty upload.")
        if length > MAX_UPLOAD_BYTES:
            raise ApiError(413, "too_large", "File too large (limit 1 GB).")
        name = urllib.parse.unquote(self.headers.get("X-Filename") or "book.epub")
        if not name.lower().endswith(".epub"):
            raise ApiError(400, "bad_epub", "Only .epub files are supported.")
        tmp = self.ctx.library.incoming_path()
        remaining = length
        with tmp.open("wb") as fh:
            while remaining > 0:
                chunk = self.rfile.read(min(1 << 20, remaining))
                if not chunk:
                    break
                fh.write(chunk)
                remaining -= len(chunk)
        if remaining:
            tmp.unlink(missing_ok=True)
            raise ApiError(400, "incomplete", "Upload interrupted.")
        self._json(self.ctx.add_book(tmp, name), 201)

    def h_book_detail(self, book_id: str) -> None:
        self._json(self.ctx.book_detail(book_id))

    def h_delete_book(self, book_id: str) -> None:
        self.ctx.delete_book(book_id)
        self._json({"ok": True})

    def h_book_languages(self, book_id: str) -> None:
        self._json(self.ctx.set_book_languages(book_id, self._read_json()))

    def h_get_glossary(self, book_id: str) -> None:
        self._json(self.ctx.get_glossary(book_id))

    def h_put_glossary(self, book_id: str) -> None:
        self._json(self.ctx.put_glossary(book_id, self._read_json()))

    def h_remove_auto(self, book_id: str) -> None:
        self._json(self.ctx.remove_auto_term(book_id, self._read_json()))

    def h_translate(self, book_id: str) -> None:
        self._json(self.ctx.start_translation(book_id, self._read_json()), 202)

    def h_download(self, book_id: str) -> None:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        path = self.ctx.output_file(book_id, (query.get("name") or [None])[0])
        data = path.read_bytes()
        quoted = urllib.parse.quote(path.name)
        self._send(200, data, "application/epub+zip",
                   {"Content-Disposition": f"attachment; filename*=UTF-8''{quoted}"})

    def h_open_folder(self, book_id: str) -> None:
        self._json(self.ctx.open_folder(book_id))

    def h_job(self) -> None:
        self._json(self.ctx.jobs.status())

    def h_job_cancel(self) -> None:
        self.ctx.jobs.cancel()
        self._json(self.ctx.jobs.status())

    def h_quit(self) -> None:
        if self.ctx.jobs.is_running():
            raise ApiError(409, "job_running", "A translation is running. Stop it first.")
        self._json({"ok": True})
        self.ctx.shutdown()


def serve_in_thread(server: AppServer) -> threading.Thread:
    thread = threading.Thread(target=server.serve_forever, name="http", daemon=True)
    thread.start()
    return thread
