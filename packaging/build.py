"""Build the stand-alone application with PyInstaller.

    pip install -e .[app] pyinstaller
    python packaging/build.py

Produces ``dist/WebNovelTranslator`` (``.exe`` on Windows, ``.app`` bundle on macOS).
Run it on each target OS: PyInstaller does not cross-compile (the GitHub Actions
workflow does exactly that).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent.parent
NAME = "WebNovelTranslator"


def main() -> int:
    static = ROOT / "src" / "webnovtrans" / "app" / "static"
    args = [
        str(ROOT / "packaging" / "app_entry.py"),
        "--name", NAME,
        "--noconfirm", "--clean",
        "--paths", str(ROOT / "src"),
        "--add-data", f"{static}{os.pathsep}webnovtrans/app/static",
        # SDKs and parsers that load modules dynamically
        "--collect-submodules", "anthropic",
        "--collect-submodules", "keyring.backends",
        "--hidden-import", "lxml._elementpath",
        "--exclude-module", "tkinter",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    if sys.platform == "darwin":
        args += ["--windowed"]          # .app bundle, no terminal
    elif sys.platform == "win32":
        args += ["--onefile", "--noconsole"]
    else:
        args += ["--onefile"]           # Linux: keep a terminal so users can see the URL
    PyInstaller.__main__.run(args)
    out = ROOT / "dist" / (NAME + (".exe" if sys.platform == "win32" else ""))
    print(f"\nBuilt: {out}")
    shutil.rmtree(ROOT / "build", ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
