"""Anthropic provider against a stubbed SDK client (no network, no key needed)."""

from __future__ import annotations

from types import SimpleNamespace

import anthropic
import pytest

try:                      # anthropic 2.x ships httpx2, older versions use httpx
    import httpx2 as httpx
except ImportError:       # pragma: no cover
    import httpx

from webnovtrans.config import ProviderConfig
from webnovtrans.errors import FatalProviderError, RequestTooLargeError, TransientProviderError
from webnovtrans.providers.anthropic_provider import AnthropicProvider
from webnovtrans.providers.base import LLMRequest

REQ = LLMRequest(system="sys", user="usr", max_output_tokens=5000)


def status_error(cls, status, message, headers=None):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx.Response(status, request=request, headers=headers or {}, json={"error": {"message": message}})
    return cls(message, response=response, body={"error": {"message": message}})


class FakeStream:
    def __init__(self, outcome):
        self.outcome = outcome

    def __enter__(self):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.outcome


def message(text="<s id=\"1\">ok</s>", stop="end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", text="hidden"), SimpleNamespace(type="text", text=text)],
        stop_reason=stop, usage=SimpleNamespace(input_tokens=11, output_tokens=7))


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    def _make(outcomes, **cfg):
        provider = AnthropicProvider(ProviderConfig(**cfg))
        calls, queue = [], list(outcomes)

        def stream(**kwargs):
            calls.append(kwargs)
            return FakeStream(queue.pop(0))

        provider._client = SimpleNamespace(messages=SimpleNamespace(stream=stream))
        return provider, calls
    return _make


def test_defaults_target_haiku_5_5_with_low_effort_and_no_temperature(make):
    provider, calls = make([message()])
    resp = provider.complete(REQ)
    kw = calls[0]
    assert kw["model"] == "claude-haiku-5-5"
    assert kw["output_config"] == {"effort": "low"}
    assert "temperature" not in kw
    assert kw["max_tokens"] == 5000 and kw["system"] == "sys"
    assert resp.text == '<s id="1">ok</s>'                     # thinking blocks ignored
    assert (resp.input_tokens, resp.output_tokens, resp.truncated) == (11, 7, False)


def test_truncation_flag(make):
    provider, _ = make([message(stop="max_tokens")])
    assert provider.complete(REQ).truncated is True


def test_missing_key_is_explicit(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(FatalProviderError, match="ANTHROPIC_API_KEY"):
        AnthropicProvider(ProviderConfig())


def test_temperature_is_dropped_when_the_model_rejects_it(make):
    err = status_error(anthropic.BadRequestError, 400, "`temperature` is not supported for this model")
    provider, calls = make([err, message()], temperature=0.3)
    assert provider.complete(REQ).text
    assert calls[0]["temperature"] == 0.3 and "temperature" not in calls[1]


@pytest.mark.parametrize("status,cls,expected", [
    (429, anthropic.RateLimitError, TransientProviderError),
    (529, anthropic.APIStatusError, TransientProviderError),
    (500, anthropic.InternalServerError, TransientProviderError),
    (401, anthropic.AuthenticationError, FatalProviderError),
    (404, anthropic.NotFoundError, FatalProviderError),
])
def test_error_mapping(make, status, cls, expected):
    provider, _ = make([status_error(cls, status, "boom")])
    with pytest.raises(expected):
        provider.complete(REQ)


def test_retry_after_header_is_honoured(make):
    provider, _ = make([status_error(anthropic.RateLimitError, 429, "slow down", {"retry-after": "17"})])
    with pytest.raises(TransientProviderError) as info:
        provider.complete(REQ)
    assert info.value.retry_after == 17.0


def test_prompt_too_long_maps_to_request_too_large(make):
    provider, _ = make([status_error(anthropic.BadRequestError, 400, "prompt is too long: 1200000 tokens")])
    with pytest.raises(RequestTooLargeError):
        provider.complete(REQ)


def test_unknown_model_message_points_to_models_command(make):
    provider, _ = make([status_error(anthropic.NotFoundError, 404, "model: nope")])
    with pytest.raises(FatalProviderError, match="wnt models"):
        provider.complete(REQ)
