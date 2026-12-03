"""EPUB container access at the ZIP level.

The previous version round-tripped the book through ``ebooklib``, which
rewrites the whole package.  Here every file is copied byte-for-byte and only
the documents we translated are replaced, so covers, fonts, CSS, metadata and
reading order are guaranteed untouched.
"""

from __future__ import annotations

import os
import posixpath
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from urllib.parse import unquote, urldefrag

from lxml import etree

from ..errors import EpubError

_CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"
_OPF_NS = "http://www.idpf.org/2007/opf"
_DC_NS = "http://purl.org/dc/elements/1.1/"
XHTML_TYPES = ("application/xhtml+xml", "text/html")
NCX_TYPE = "application/x-dtbncx+xml"


@dataclass(frozen=True)
class ManifestItem:
    id: str
    path: str                 # path inside the ZIP (POSIX, resolved)
    media_type: str
    properties: frozenset[str]


@dataclass(frozen=True)
class Chapter:
    number: int               # 1-based position in reading order
    id: str
    path: str
    size: int


def _safe_parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)


class EpubPackage:
    """Read access to an EPUB plus a byte-preserving writer."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise EpubError(f"EPUB not found: {self.path}")
        try:
            self._zip = zipfile.ZipFile(self.path)
        except zipfile.BadZipFile as exc:
            raise EpubError(f"Not a valid EPUB/ZIP file: {self.path}") from exc
        self._names = set(self._zip.namelist())
        self.opf_path = self._find_opf()
        self.manifest: dict[str, ManifestItem] = {}
        self.spine: list[str] = []
        self.toc_id: str | None = None
        self.title = self.creator = self.language = ""
        self._parse_opf()

    # -- lifecycle ----------------------------------------------------------

    def close(self) -> None:
        self._zip.close()

    def __enter__(self) -> "EpubPackage":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- parsing ------------------------------------------------------------

    def read(self, name: str) -> bytes:
        try:
            return self._zip.read(name)
        except KeyError as exc:
            raise EpubError(f"Missing file in EPUB: {name}") from exc

    def _find_opf(self) -> str:
        try:
            root = etree.fromstring(self.read("META-INF/container.xml"), _safe_parser())
        except etree.XMLSyntaxError as exc:
            raise EpubError("META-INF/container.xml is not valid XML.") from exc
        rootfile = root.find(f".//{{{_CONTAINER_NS}}}rootfile")
        if rootfile is None or not rootfile.get("full-path"):
            raise EpubError("No rootfile declared in META-INF/container.xml.")
        return rootfile.get("full-path")

    def _resolve(self, href: str) -> str:
        href = unquote(urldefrag(href)[0])
        base = posixpath.dirname(self.opf_path)
        return posixpath.normpath(posixpath.join(base, href)) if base else posixpath.normpath(href)

    def _parse_opf(self) -> None:
        try:
            root = etree.fromstring(self.read(self.opf_path), _safe_parser())
        except etree.XMLSyntaxError as exc:
            raise EpubError(f"{self.opf_path} is not valid XML.") from exc
        ns = {"o": _OPF_NS}
        for el in root.iterfind(".//o:manifest/o:item", ns):
            item_id, href = el.get("id"), el.get("href")
            if not item_id or not href:
                continue
            self.manifest[item_id] = ManifestItem(
                id=item_id,
                path=self._resolve(href),
                media_type=(el.get("media-type") or "").strip(),
                properties=frozenset((el.get("properties") or "").split()),
            )
        spine = root.find(".//o:spine", ns)
        if spine is None:
            raise EpubError("The OPF file has no <spine>.")
        for field_name in ("title", "creator", "language"):
            el = root.find(f".//{{{_DC_NS}}}{field_name}")
            if el is not None and (el.text or "").strip():
                setattr(self, field_name, " ".join(el.text.split()))
        self.toc_id = spine.get("toc")
        self.spine = [ref.get("idref") for ref in spine.iterfind("o:itemref", ns) if ref.get("idref")]

    # -- logical views ------------------------------------------------------

    @property
    def nav_item(self) -> ManifestItem | None:
        for item in self.manifest.values():
            if "nav" in item.properties and item.path in self._names:
                return item
        return None

    @property
    def ncx_item(self) -> ManifestItem | None:
        item = self.manifest.get(self.toc_id or "")
        if item is None:
            item = next((i for i in self.manifest.values() if i.media_type == NCX_TYPE), None)
        return item if item and item.path in self._names else None

    def chapters(self) -> list[Chapter]:
        """Content documents in reading order (the navigation document excluded).

        The 1-based ``number`` is the one used by ``--from-chapter`` / ``--to-chapter``.
        """
        result: list[Chapter] = []
        for item_id in self.spine:
            item = self.manifest.get(item_id)
            if item is None or item.media_type not in XHTML_TYPES or "nav" in item.properties:
                continue
            if item.path not in self._names:
                continue
            result.append(Chapter(len(result) + 1, item.id, item.path, self._zip.getinfo(item.path).file_size))
        return result

    # -- writing ------------------------------------------------------------

    def write_copy(self, output: str | Path, replacements: Mapping[str, bytes]) -> None:
        """Write a new EPUB identical to this one except for *replacements*.

        ``mimetype`` stays first and uncompressed (EPUB requirement); entry
        order, timestamps and compression of all other files are preserved.
        The file is written atomically (temp file + rename).
        """
        output = Path(output)
        if output.resolve() == self.path.resolve():
            raise EpubError("The output file must differ from the input file.")
        output.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(suffix=".epub.tmp", dir=output.parent)
        os.close(fd)
        try:
            with zipfile.ZipFile(tmp_name, "w") as zout:
                for info in self._zip.infolist():
                    data = replacements.get(info.filename)
                    if data is None:
                        data = b"" if info.is_dir() else self._zip.read(info.filename)
                    new = zipfile.ZipInfo(info.filename, info.date_time)
                    new.compress_type = (
                        zipfile.ZIP_STORED if info.filename == "mimetype" else info.compress_type
                    )
                    new.external_attr = info.external_attr
                    new.create_system = info.create_system
                    zout.writestr(new, data)
            os.replace(tmp_name, output)
        except BaseException:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
