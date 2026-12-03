"""The user's library: one folder per book.

::

    <library>/<book-id>/
        source.epub          the uploaded book (never modified)
        book.json            title, author, languages chosen for this book
        project/             cache, glossary.yaml, glossary.auto.yaml, report.json
        output/              translated EPUB files (<name>.<lang>.epub)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import unicodedata
import uuid
from pathlib import Path

from ..epub.container import EpubPackage
from ..errors import EpubError, WebNovTransError
from ..project import Project

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")


class BookNotFound(WebNovTransError):
    pass


def slugify(text: str, fallback: str = "book") -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:40]
    return slug or fallback


def safe_filename(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", text).strip(" .")
    return cleaned[:100] or "book"


class Book:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.id = root.name

    @property
    def source_path(self) -> Path:
        return self.root / "source.epub"

    @property
    def output_dir(self) -> Path:
        return self.root / "output"

    @property
    def project(self) -> Project:
        return Project(self.root / "project")

    @property
    def meta_path(self) -> Path:
        return self.root / "book.json"

    def meta(self) -> dict:
        try:
            return json.loads(self.meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def update_meta(self, **changes) -> dict:
        meta = {**self.meta(), **changes}
        tmp = self.meta_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.meta_path)
        return meta

    def output_path(self, target_lang: str) -> Path:
        stem = safe_filename(self.meta().get("title") or self.id)
        return self.output_dir / f"{stem}.{safe_filename(target_lang).lower()}.epub"

    def outputs(self) -> list[Path]:
        return sorted(self.output_dir.glob("*.epub"), key=lambda p: p.stat().st_mtime, reverse=True) \
            if self.output_dir.exists() else []

    def summary(self) -> dict:
        meta = self.meta()
        outputs = self.outputs()
        return {
            "id": self.id,
            "title": meta.get("title") or self.id,
            "author": meta.get("author", ""),
            "chapters": meta.get("chapters", 0),
            "target_lang": meta.get("target_lang", ""),
            "source_lang": meta.get("source_lang", ""),
            "created_at": meta.get("created_at", 0),
            "has_output": bool(outputs),
            "output_name": outputs[0].name if outputs else "",
        }


class Library:
    def __init__(self, root: Path) -> None:
        self.root = root

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def list(self) -> list[dict]:
        if not self.root.exists():
            return []
        books = [Book(p).summary() for p in self.root.iterdir()
                 if p.is_dir() and _ID.match(p.name) and (p / "source.epub").exists()]
        return sorted(books, key=lambda b: b["created_at"], reverse=True)

    def get(self, book_id: str) -> Book:
        if not _ID.match(book_id or ""):
            raise BookNotFound("Unknown book.")
        folder = self.root / book_id
        if not (folder / "source.epub").is_file():
            raise BookNotFound("Unknown book.")
        return Book(folder)

    def add(self, tmp_file: Path, original_name: str, *, target_lang: str, source_lang: str) -> Book:
        """Validate *tmp_file* as an EPUB and move it into a new book folder."""
        try:
            with EpubPackage(tmp_file) as package:
                title, author = package.title, package.creator
                chapters = len(package.chapters())
        except EpubError as exc:
            raise EpubError(f"This file is not a readable EPUB ({exc}).") from exc
        if chapters == 0:
            raise EpubError("This EPUB contains no readable chapter.")
        self.ensure()
        stem = Path(original_name).stem
        book_id = f"{slugify(title or stem)}-{uuid.uuid4().hex[:6]}"
        folder = self.root / book_id
        folder.mkdir(parents=True)
        shutil.move(str(tmp_file), folder / "source.epub")
        book = Book(folder)
        book.update_meta(title=title or stem, author=author, original_name=original_name,
                         chapters=chapters, created_at=time.time(),
                         target_lang=target_lang, source_lang=source_lang)
        return book

    def delete(self, book_id: str) -> None:
        book = self.get(book_id)
        shutil.rmtree(book.root)

    def incoming_path(self) -> Path:
        self.ensure()
        return self.root / f".incoming-{uuid.uuid4().hex}.tmp"
