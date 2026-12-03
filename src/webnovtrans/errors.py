"""Exception hierarchy shared by every module.

Front-ends (CLI today, GUI tomorrow) only need to catch ``WebNovTransError``
to present a clean message to the user.
"""

from __future__ import annotations


class WebNovTransError(Exception):
    """Base class of all expected, user-presentable errors."""


class ConfigError(WebNovTransError):
    """Invalid or inconsistent configuration."""


class EpubError(WebNovTransError):
    """The EPUB file is missing, corrupted or has an unexpected structure."""


class MarkupError(WebNovTransError):
    """A translated segment does not respect the inline-markup contract."""


class GlossaryError(WebNovTransError):
    """The glossary file cannot be read."""


class ProviderError(WebNovTransError):
    """Error raised by a translation provider (LLM API)."""


class FatalProviderError(ProviderError):
    """Not worth retrying: bad key, unknown model, invalid request..."""


class TransientProviderError(ProviderError):
    """Worth retrying later: rate limit, network, overloaded server..."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class RequestTooLargeError(ProviderError):
    """The request exceeds the model's input limits; split it and retry."""


class TranslationAborted(WebNovTransError):
    """The job stopped early; everything translated so far is in the cache."""
