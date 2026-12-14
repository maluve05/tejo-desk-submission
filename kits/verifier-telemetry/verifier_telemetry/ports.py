"""Structural Python typing Protocols decoupling adapters, engines, and verifier."""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .schemas import LLMMessage, LLMResponse


@runtime_checkable
class LLMPort(Protocol):
    """Provider-neutral synchronous text generation port."""

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse: ...


@runtime_checkable
class MetricLookup(Protocol):
    """Structural lookup contract satisfied by Kit 1's `MetricRegistry` or any fixture double."""

    def lookup(self, metric_name: str, params: dict[str, Any] | None = None) -> Any: ...
