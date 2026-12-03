"""Start the app: free port, single instance, open the browser, idle shutdown."""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Optional

from .context import AppContext
from .server import AppServer, serve_in_thread
from .settings import app_data_dir

logger = logging.getLogger("webnovtrans.app")

#: Exit after this long without the page being open *and* no translation running.
IDLE_SHUTDOWN_SECONDS = 30 * 60


def _setup_logging(data_dir: Path, verbose: bool) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(data_dir / "app.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if sys.stderr is not None:          # windowed executables have no console
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=handlers, force=True,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    for noisy in ("httpx", "httpcore", "httpx2", "anthropic", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _url(port: int, token: str) -> str:
    # The token travels in the fragment: browsers never send it to the server or in Referer.
    return f"http://127.0.0.1:{port}/#t={token}"


def _running_instance(instance_file: Path) -> Optional[str]:
    """URL of an already running instance, or ``None``."""
    try:
        info = json.loads(instance_file.read_text(encoding="utf-8"))
        port, token = int(info["port"]), str(info["token"])
        request = urllib.request.Request(f"http://127.0.0.1:{port}/api/ping",
                                         headers={"Host": f"127.0.0.1:{port}"})
        with urllib.request.urlopen(request, timeout=2) as resp:
            if resp.status == 200:
                return _url(port, token)
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        pass
    return None


def run_app(*, open_browser: bool = True, port: int = 0, verbose: bool = False,
            data_dir: Optional[Path] = None) -> int:
    data_dir = data_dir or app_data_dir()
    _setup_logging(data_dir, verbose)
    instance_file = data_dir / "instance.json"

    existing = _running_instance(instance_file)
    if existing:
        logger.info("Application already running: reopening the page.")
        if open_browser:
            webbrowser.open(existing)
        return 0

    ctx = AppContext(data_dir)
    server = AppServer(ctx, port=port)
    url = _url(server.port, ctx.token)
    instance_file.write_text(json.dumps({"port": server.port, "token": ctx.token, "pid": os.getpid()}),
                             encoding="utf-8")
    try:
        os.chmod(instance_file, 0o600)
    except OSError:
        pass
    logger.info("Web Novel Translator listening on 127.0.0.1:%d", server.port)
    if sys.stdout is not None:
        print(f"\nWeb Novel Translator is running.\nIf the page does not open, go to:\n  {url}\n"
              f"Close this window or press Ctrl+C to quit.\n")
    serve_in_thread(server)
    if open_browser:
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()

    def watchdog() -> None:
        while True:
            time.sleep(30)
            if not ctx.jobs.is_running() and time.time() - ctx.last_seen > IDLE_SHUTDOWN_SECONDS:
                logger.info("Idle for %d minutes: shutting down.", IDLE_SHUTDOWN_SECONDS // 60)
                ctx.shutdown()
                return

    threading.Thread(target=watchdog, name="watchdog", daemon=True).start()
    try:
        while not server.stop_event.wait(0.5):
            pass
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    finally:
        server.shutdown()
        server.server_close()
        try:
            instance_file.unlink()
        except OSError:
            pass
    return 0


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="wnt-app", description="Web Novel Translator (local web app).")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser automatically.")
    parser.add_argument("--port", type=int, default=0, help="Fixed port (default: any free port).")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    return run_app(open_browser=not args.no_browser, port=args.port, verbose=args.verbose)


if __name__ == "__main__":
    raise SystemExit(main())
