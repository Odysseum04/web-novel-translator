"""OpenAI-compatible provider (optional: ``pip install web-novel-translator[openai]``).

Kept from the first version of the tool so the model can be swapped from the
configuration alone.  Works with any OpenAI-compatible endpoint via ``base_url``.
NOTE: not exercised against the live API in this repository's test-suite.
"""

from __future__ import annotations

import os

from ..config import ProviderConfig
from ..errors import FatalProviderError, RequestTooLargeError, TransientProviderError
from .base import LLMRequest, LLMResponse, Provider


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(self, cfg: ProviderConfig, api_key: str | None = None) -> None:
        try:
            import openai
        except ImportError as exc:  # pragma: no cover
            raise FatalProviderError("Install the OpenAI extra: pip install 'web-novel-translator[openai]'") from exc
        self._openai = openai
        key = api_key or os.environ.get(cfg.api_key_env)
        if not key:
            raise FatalProviderError(f"API key not found: set the {cfg.api_key_env} environment variable.")
        self._cfg = cfg
        self._client = openai.OpenAI(api_key=key, base_url=cfg.base_url,
                                     timeout=cfg.request_timeout, max_retries=0)

    def complete(self, request: LLMRequest) -> LLMResponse:
        o = self._openai
        kwargs: dict = dict(
            model=self._cfg.model,
            max_completion_tokens=request.max_output_tokens,
            messages=[{"role": "system", "content": request.system},
                      {"role": "user", "content": request.user}],
        )
        if self._cfg.temperature is not None:
            kwargs["temperature"] = self._cfg.temperature
        try:
            resp = self._client.chat.completions.create(**kwargs)
        except (o.RateLimitError, o.APIConnectionError, o.InternalServerError) as exc:
            raise TransientProviderError(str(exc)) from exc
        except o.BadRequestError as exc:
            if "context_length" in str(exc) or "maximum context" in str(exc):
                raise RequestTooLargeError(str(exc)) from exc
            raise FatalProviderError(str(exc)) from exc
        except o.APIError as exc:
            raise FatalProviderError(str(exc)) from exc
        choice = resp.choices[0]
        usage = resp.usage
        return LLMResponse(
            text=choice.message.content or "",
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
            truncated=choice.finish_reason == "length",
        )

    def list_models(self) -> list[str]:
        return [m.id for m in self._client.models.list()]
