"""Shared fixtures: a small but nasty EPUB built on the fly."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from webnovtrans.cache import TranslationCache
from webnovtrans.config import AppConfig, config_from_dict
from webnovtrans.glossary import Glossary

XHTML_NS = 'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"'

CH1 = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html {XHTML_NS}>
<head><title>Chapter 1: The Awakening</title><link rel="stylesheet" href="style.css"/></head>
<body>
  <h1 epub:type="title">Chapter 1: The Awakening</h1>
  <p class="first">Lin Feng opened his eyes.&nbsp;Everything was <em>dark</em>.</p>
  <p>He drew <em class="sword">Frostbite</em>.<br/>Silence.</p>
  <p>* * *</p>
  <p>"Who are you?" asked <span class="n">Mei</span>.</p>
  <div class="note">Loose text before<p>Inner paragraph.</p>loose text after</div>
  <hr/>
  <p><img src="img/map.png" alt="map"/></p>
  <p>Last line of the chapter.</p>
</body>
</html>
"""

CH2 = f"""<?xml version="1.0" encoding="utf-8"?>
<html {XHTML_NS}>
<head><title>Chapter 2</title></head>
<body>
  <h1>Chapter 2: The Sect</h1>
  <p>Mei bowed to <strong>Lin Feng</strong>, <em>deeply</em>.</p>
  <p>It was a <a href="ch1.xhtml#a">link</a> to the past.</p>
</body>
</html>
"""

NAV = f"""<?xml version="1.0" encoding="utf-8"?>
<html {XHTML_NS}><head><title>Contents</title></head>
<body><nav epub:type="toc"><ol>
<li><a href="ch1.xhtml">Chapter 1: The Awakening</a></li>
<li><a href="ch2.xhtml">Chapter 2: The Sect</a></li>
</ol></nav></body></html>
"""

NCX = """<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
<head/><docTitle><text>The Frost Sword</text></docTitle>
<navMap>
<navPoint id="n1" playOrder="1"><navLabel><text>Chapter 1: The Awakening</text></navLabel><content src="ch1.xhtml"/></navPoint>
<navPoint id="n2" playOrder="2"><navLabel><text>Chapter 2: The Sect</text></navLabel><content src="ch2.xhtml"/></navPoint>
</navMap></ncx>
"""

OPF = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="uid">urn:uuid:1234</dc:identifier>
<dc:title>The Frost Sword</dc:title>
<dc:creator>Some Author</dc:creator>
<dc:language>en</dc:language>
<dc:description>A boy finds a sword.</dc:description>
</metadata>
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
<item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
<item id="ch2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
<item id="css" href="style.css" media-type="text/css"/>
<item id="map" href="img/map.png" media-type="image/png"/>
</manifest>
<spine toc="ncx"><itemref idref="ch1"/><itemref idref="ch2"/></spine>
</package>
"""

CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4   # arbitrary binary payload


def build_epub(path: Path, *, chapters: dict[str, str] | None = None) -> Path:
    files = {
        "OEBPS/content.opf": OPF, "OEBPS/nav.xhtml": NAV, "OEBPS/toc.ncx": NCX,
        "OEBPS/ch1.xhtml": CH1, "OEBPS/ch2.xhtml": CH2, "OEBPS/style.css": "p{margin:0}",
    }
    if chapters:
        files.update(chapters)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")   # stored, first
        z.writestr("META-INF/container.xml", CONTAINER, zipfile.ZIP_DEFLATED)
        for name, content in files.items():
            z.writestr(name, content, zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/img/map.png", PNG, zipfile.ZIP_STORED)
    return path


@pytest.fixture
def epub_path(tmp_path: Path) -> Path:
    return build_epub(tmp_path / "book.epub")


@pytest.fixture
def cfg() -> AppConfig:
    return config_from_dict({"provider": {"name": "fake", "model": "fake-model"},
                             "translation": {"retry_base_delay": 0}})


@pytest.fixture
def cache() -> TranslationCache:
    return TranslationCache(None)


@pytest.fixture
def glossary(tmp_path: Path) -> Glossary:
    return Glossary(tmp_path / "glossary.yaml", tmp_path / "glossary.auto.yaml")
