"""Language names <-> BCP-47 codes (only used to update ``dc:language``)."""

from __future__ import annotations

import re

_NAME_TO_CODE = {
    "english": "en", "french": "fr", "français": "fr", "francais": "fr",
    "german": "de", "deutsch": "de", "spanish": "es", "español": "es",
    "italian": "it", "portuguese": "pt", "dutch": "nl", "russian": "ru",
    "polish": "pl", "turkish": "tr", "arabic": "ar", "hindi": "hi",
    "indonesian": "id", "vietnamese": "vi", "thai": "th",
    "chinese": "zh", "mandarin": "zh", "japanese": "ja", "korean": "ko",
}

_CODE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")


def language_code(name: str) -> str | None:
    """Best-effort BCP-47 code for a language name; ``None`` if unknown."""
    cleaned = (name or "").strip()
    if not cleaned:
        return None
    mapped = _NAME_TO_CODE.get(cleaned.lower())
    if mapped:
        return mapped
    if _CODE.match(cleaned) and len(cleaned) <= 12:
        return cleaned
    return None
