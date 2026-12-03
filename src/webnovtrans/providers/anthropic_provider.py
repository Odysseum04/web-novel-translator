"""Anthropic (Claude) provider -- default translation agent: Claude Haiku 5.5."""

from __future__ import annotations

import logging
import os

import anthropic

from ..config import ProviderConfig
from ..errors import FatalProviderError, RequestTooLargeError, TransientProviderError
from .base import LLMRequest, LLMResponse, Provider

logger = logging.getLogger(__name__)

_TRANSIENT_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}
_TOO_LARGE_HINTS = ("prompt is too long", "too many tokens", "context length", "too large", "exceed")


def _retry_after(exc: anthropic.APIStatusError) -> float | None:
    try:
        value = exc.response.headers.get("retry-after")
        return float(value) if value else None
    except (AttributeError, ValueError):
        return None


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, cfg: ProviderConfig, api_key: str | None = None) -> None:
        """*api_key* (e.g. from a desktop app's secret store) wins over the environment."""
        key = api_key or os.environ.get(cfg.api_key_env)
        if not key:
            raise FatalProviderError(
                f"API key not found: set the {cfg.api_key_env} environment variable "
                f"(the key is never read from the config file)."
            )
        self._cfg = cfg
        # Retries are handled by the pipeline (visible, configurable): disable the SDK's own.
        self._client = anthropic.Anthropic(
            api_key=key, base_url=cfg.base_url, timeout=cfg.request_timeout, max_retries=0)
        self._send_temperature = cfg.temperature is not None

    def complete(self, request: LLMRequest) -> LLMResponse:
        try:
            return self._complete_once(request)
        except anthropic.BadRequestError as exc:
            # Some models restrict sampling parameters: retry once without temperature.
            if self._send_temperature and "temperature" in str(exc).lower():
                logger.warning("The model rejected 'temperature'; continuing without it.")
                self._send_temperature = False
                try:
                    return self._complete_once(request)
                except anthropic.APIError as exc2:
                    raise self._map(exc2) from exc2
            raise self._map(exc) from exc
        except anthropic.APIError as exc:
            raise self._map(exc) from exc

    def _complete_once(self, request: LLMRequest) -> LLMResponse:
        cfg = self._cfg
        kwargs: dict = dict(
            model=cfg.model,
            max_tokens=request.max_output_tokens,
            system=request.system,
            messages=[{"role": "user", "content": request.user}],
        )
        if self._send_temperature:
            kwargs["temperature"] = cfg.temperature
        if cfg.effort:
            kwargs["output_config"] = {"effort": cfg.effort}
        # Streaming is required by the SDK for large max_tokens and avoids idle-connection timeouts.
        with self._client.messages.stream(**kwargs) as stream:
            message = stream.get_final_message()
        text = "".join(b.text for b in message.content if getattr(b, "type", "") == "text")
        return LLMResponse(
            text=text,
            input_tokens=getattr(message.usage, "input_tokens", 0) or 0,
            output_tokens=getattr(message.usage, "output_tokens", 0) or 0,
            truncated=message.stop_reason == "max_tokens",
        )

    @staticmethod
    def _map(exc: anthropic.APIError) -> Exception:
        if isinstance(exc, anthropic.APIConnectionError):   # includes timeouts
            return TransientProviderError(f"Network error: {exc}")
        if isinstance(exc, anthropic.APIStatusError):
            status, text = exc.status_code, str(exc)
            if status in _TRANSIENT_STATUS:
                return TransientProviderError(f"API error {status}: {text}", _retry_after(exc))
            if status == 413 or (status == 400 and any(h in text.lower() for h in _TOO_LARGE_HINTS)):
                return RequestTooLargeError(text)
            if status in (401, 403):
                return FatalProviderError(f"Authentication/permission error ({status}): {text}")
            if status == 404:
                return FatalProviderError(
                    f"Model not found or not accessible ({status}): {text}. "
                    f"Run `wnt models` to list the model IDs available to your key.")
            return FatalProviderError(f"API error {status}: {text}")
        return FatalProviderError(str(exc))

    def list_models(self) -> list[str]:
        try:
            return [m.id for m in self._client.models.list(limit=100)]
        except anthropic.APIError as exc:
            raise self._map(exc) from exc
