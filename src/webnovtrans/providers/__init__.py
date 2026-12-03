"""Provider registry.  Add new providers here."""

from __future__ import annotations

from ..config import ProviderConfig
from ..errors import ConfigError
from .base import LLMRequest, LLMResponse, Provider


def create_provider(cfg: ProviderConfig, api_key: str | None = None) -> Provider:
    """Instantiate the provider named in ``cfg.name`` (SDKs are imported lazily)."""
    name = cfg.name.lower()
    if name == "anthropic":
        from .anthropic_provider import AnthropicProvider
        return AnthropicProvider(cfg, api_key)
    if name == "openai":
        from .openai_provider import OpenAIProvider
        return OpenAIProvider(cfg, api_key)
    if name == "fake":
        from .fake import FakeProvider
        return FakeProvider()
    raise ConfigError(f"Unknown provider '{cfg.name}'. Available: anthropic, openai, fake.")


__all__ = ["LLMRequest", "LLMResponse", "Provider", "create_provider"]
