"""Offline provider for tests and demos (``provider.name: fake``).

It "translates" by wrapping each segment in ``[TR: ...]`` (placeholders are
preserved), so the whole pipeline -- parsing, cache, EPUB rewriting -- can be
exercised without network or API key.  Behaviour can be sabotaged on purpose
to test the recovery paths.
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from ..prompts import parse_user_segments
from .base import LLMRequest, LLMResponse, Provider


class FakeProvider(Provider):
    name = "fake"

    def __init__(
        self,
        *,
        max_segments_per_answer: Optional[int] = None,
        drop_placeholders_for: Callable[[str], bool] = lambda text: False,
        new_terms: Optional[list[dict]] = None,
        fail_with: Optional[Exception] = None,
    ) -> None:
        #: Pretend the output limit is reached after this many segments (truncation).
        self.max_segments_per_answer = max_segments_per_answer
        #: Predicate: corrupt the answer (drop all markers) for matching segments.
        self.drop_placeholders_for = drop_placeholders_for
        self.new_terms = new_terms or []
        self.fail_with = fail_with
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if self.fail_with is not None:
            raise self.fail_with
        segments = parse_user_segments(request.user)
        items = list(segments.items())
        truncated = False
        if self.max_segments_per_answer is not None and len(items) > self.max_segments_per_answer:
            items, truncated = items[: self.max_segments_per_answer], True
        out = []
        for seg_id, text in items:
            body = f"[TR: {text}]"
            if self.drop_placeholders_for(text):
                body = re.sub(r"</?[gx]\d+/?>", "", body)
            out.append(f'<s id="{seg_id}">{body}</s>')
        if not truncated and self.new_terms:
            terms = "".join(
                f'<term source="{t["source"]}" target="{t["target"]}" kind="{t.get("kind", "")}"/>'
                for t in self.new_terms)
            out.append(f"<new_terms>{terms}</new_terms>")
        text_out = "\n".join(out)
        return LLMResponse(text=text_out, input_tokens=len(request.user) // 4,
                           output_tokens=len(text_out) // 4, truncated=truncated)

    def list_models(self) -> list[str]:
        return ["fake-model"]
