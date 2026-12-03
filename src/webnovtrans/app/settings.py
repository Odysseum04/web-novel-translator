"""Application settings and secret storage.

* Non-secret settings live in ``settings.json`` inside the per-user app-data folder.
* The API key never goes to ``settings.json`` and is never sent back to the
  browser.  It is stored in the operating system's secret vault (Windows
  Credential Manager, macOS Keychain, Linux Secret Service) through the optional
  ``keyring`` package; if no vault is available it falls back to a file that only
  the current user can read.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional

from ..config import AppConfig, config_from_dict

logger = logging.getLogger(__name__)

APP_NAME = "WebNovelTranslator"
KEYRING_SERVICE = "web-novel-translator"
KEYRING_USER = "anthropic-api-key"


def app_data_dir() -> Path:
    """Per-user folder for settings, secrets, logs (override with ``WNT_APP_DATA``)."""
    override = os.environ.get("WNT_APP_DATA")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_NAME


def default_library_dir() -> Path:
    """Where books and translations are stored (override with ``WNT_HOME``)."""
    override = os.environ.get("WNT_HOME")
    if override:
        return Path(override)
    documents = Path.home() / "Documents"
    return (documents if documents.exists() else Path.home()) / "Web Novel Translator"


@dataclass
class Settings:
    ui_language: str = "fr"                 # "fr" | "en"
    model: str = "claude-haiku-5-5"
    target_lang: str = "French"
    source_lang: str = "auto"
    style_notes: str = ""
    max_input_tokens: int = 24_000
    effort: str = "low"
    library_dir: str = ""                   # empty = default_library_dir()

    def library_path(self) -> Path:
        return Path(self.library_dir) if self.library_dir else default_library_dir()

    def to_app_config(self) -> AppConfig:
        return config_from_dict({
            "provider": {"model": self.model, "effort": self.effort},
            "translation": {"style_notes": self.style_notes, "max_input_tokens": self.max_input_tokens},
        })


_EDITABLE = {f.name for f in fields(Settings)}


class SettingsStore:
    def __init__(self, directory: Optional[Path] = None) -> None:
        self.directory = directory or app_data_dir()
        self.path = self.directory / "settings.json"

    def load(self) -> Settings:
        settings = Settings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return settings
        for key, value in raw.items():
            if key in _EDITABLE and isinstance(value, type(getattr(settings, key))):
                setattr(settings, key, value)
        return settings

    def update(self, changes: dict) -> Settings:
        settings = self.load()
        for key, value in changes.items():
            if key not in _EDITABLE:
                continue
            current = getattr(settings, key)
            if isinstance(current, int) and not isinstance(current, bool):
                value = int(value)
            if not isinstance(value, type(current)):
                raise ValueError(f"Invalid value for '{key}'.")
            if key == "max_input_tokens" and not 2_000 <= value <= 200_000:
                raise ValueError("max_input_tokens must be between 2000 and 200000.")
            if key == "ui_language" and value not in ("fr", "en"):
                raise ValueError("ui_language must be 'fr' or 'en'.")
            setattr(settings, key, value.strip() if isinstance(value, str) and key != "style_notes" else value)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(settings), indent=2, ensure_ascii=False), encoding="utf-8")
        return settings


class SecretStore:
    """API key storage: OS vault first, user-only file as fallback."""

    def __init__(self, directory: Optional[Path] = None, use_keyring: Optional[bool] = None) -> None:
        self.directory = directory or app_data_dir()
        self._file = self.directory / "api_key.secret"
        if use_keyring is None:
            use_keyring = os.environ.get("WNT_NO_KEYRING") != "1"
        self._keyring = None
        if use_keyring:
            try:
                import keyring
                self._keyring = keyring
            except Exception:  # noqa: BLE001 - keyring is optional
                self._keyring = None

    def get(self) -> Optional[str]:
        if self._keyring is not None:
            try:
                value = self._keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
                if value:
                    return value
            except Exception as exc:  # noqa: BLE001
                logger.warning("Secret vault unavailable (%s); using the local file.", exc)
        try:
            return self._file.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def set(self, key: str) -> str:
        """Store *key*; returns where it went (``vault`` | ``file``)."""
        key = key.strip()
        if self._keyring is not None:
            try:
                self._keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)
                self._remove_file()
                return "vault"
            except Exception as exc:  # noqa: BLE001
                logger.warning("Could not use the secret vault (%s); using a protected file.", exc)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._file.write_text(key, encoding="utf-8")
        try:
            os.chmod(self._file, 0o600)
        except OSError:
            pass
        return "file"

    def delete(self) -> None:
        if self._keyring is not None:
            try:
                self._keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
            except Exception:  # noqa: BLE001
                pass
        self._remove_file()

    def _remove_file(self) -> None:
        try:
            self._file.unlink()
        except OSError:
            pass

    @staticmethod
    def hint(key: Optional[str]) -> str:
        """Safe display form: ``sk-ant-…abcd``."""
        if not key:
            return ""
        return f"{key[:7]}…{key[-4:]}" if len(key) > 14 else "…"
