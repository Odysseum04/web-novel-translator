"""Persistent translation cache (SQLite).

Every translated passage is stored as soon as it is received.  Re-running a
job after a crash, a quota error or Ctrl-C therefore costs nothing for the
part already done -- this *is* the resume mechanism.

Granularity is the paragraph (not the request), so the cache stays valid even
if the request plan changes between runs (different budget, truncated answer
re-split, ...).

Key = hash(scope, source text, languages, model, prompt version).  ``scope``
pins a paragraph to its position in the book, so two identical lines ("Yes.")
in different scenes are never forced to share a translation.
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from pathlib import Path
from typing import Iterable, Mapping, Optional

_SCHEMA = """
CREATE TABLE IF NOT EXISTS translations (
    key         TEXT PRIMARY KEY,
    source_hash TEXT NOT NULL,
    scope       TEXT NOT NULL,
    source      TEXT NOT NULL,
    target      TEXT NOT NULL,
    model       TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_translations_source_hash ON translations(source_hash);
"""


def _sha(*parts: str) -> str:
    h = hashlib.sha256()
    for part in parts:
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def source_hash(source: str) -> str:
    return _sha(source)


class TranslationCache:
    def __init__(self, path: Optional[str | Path]) -> None:
        """``path=None`` gives an in-memory cache (tests, dry runs)."""
        self._lock = threading.Lock()
        if path is None:
            self._db = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(str(path), check_same_thread=False)
            self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- keys -----------------------------------------------------------------

    @staticmethod
    def make_key(scope: str, source: str, src_lang: str, tgt_lang: str,
                 model: str, prompt_version: str) -> str:
        return _sha(scope, source, src_lang, tgt_lang, model, prompt_version)

    # -- access ---------------------------------------------------------------

    def get_many(self, keys: Iterable[str]) -> dict[str, str]:
        keys = list(keys)
        found: dict[str, str] = {}
        with self._lock:
            for i in range(0, len(keys), 500):
                batch = keys[i:i + 500]
                marks = ",".join("?" * len(batch))
                rows = self._db.execute(
                    f"SELECT key, target FROM translations WHERE key IN ({marks})", batch)
                found.update(rows.fetchall())
        return found

    def find_by_source(self, src_hash: str) -> Optional[str]:
        """Any stored translation of exactly this source text (used for the table
        of contents, so chapter titles match the titles inside the chapters)."""
        with self._lock:
            row = self._db.execute(
                "SELECT target FROM translations WHERE source_hash=? ORDER BY created_at LIMIT 1",
                (src_hash,)).fetchone()
        return row[0] if row else None

    def put_many(self, rows: Mapping[str, tuple[str, str, str, str]], model: str) -> None:
        """Store ``{key: (scope, source, target, ...)}`` atomically (one transaction)."""
        now = time.time()
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO translations(key, source_hash, scope, source, target, model, created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                [(k, source_hash(v[1]), v[0], v[1], v[2], model, now) for k, v in rows.items()])

    # -- maintenance ----------------------------------------------------------

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM translations").fetchone()[0]

    def clear(self) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM translations")
