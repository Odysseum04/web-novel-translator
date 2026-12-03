"""Dependency-free token estimation.

Anthropic models have no local tokenizer, and an exact count is not needed:
the estimate only sizes requests.  It deliberately errs on the high side
(CJK text costs about one token per character, Latin text about 3.3
characters per token) so a request never exceeds its budget by surprise.
"""

from __future__ import annotations

import re

_CJK = re.compile(
    "[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef\U00020000-\U0002fa1f]"
)

CJK_TOKENS_PER_CHAR = 1.3
LATIN_CHARS_PER_TOKEN = 3.3


def estimate_tokens(text: str) -> int:
    """Return a conservative token estimate for *text* (0 for empty text)."""
    if not text:
        return 0
    cjk = len(_CJK.findall(text))
    other = len(text) - cjk
    return int(cjk * CJK_TOKENS_PER_CHAR + other / LATIN_CHARS_PER_TOKEN) + 1
