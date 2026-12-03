"""Provider interface: the only thing the pipeline knows about an LLM.

To add a provider, implement :class:`Provider` and register it in
``providers/__init__.py``.  Providers translate errors into the three
exception types of :mod:`webnovtrans.errors` so the pipeline can decide what
to do (retry later / split the request / abort) without knowing any SDK.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class LLMRequest:
    system: str
    user: str
    max_output_tokens: int


@dataclass
class LLMResponse:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    #: True when the answer was cut because the output limit was reached.
    truncated: bool = False


class Provider(ABC):
    name: str = "base"

    @abstractmethod
    def complete(self, request: LLMRequest) -> LLMResponse:
        """Run one request.  Raises ``TransientProviderError``, ``RequestTooLargeError``
        or ``FatalProviderError``."""

    def list_models(self) -> list[str]:
        """IDs of the models the account can use (optional capability)."""
        raise NotImplementedError(f"Provider '{self.name}' cannot list models.")
