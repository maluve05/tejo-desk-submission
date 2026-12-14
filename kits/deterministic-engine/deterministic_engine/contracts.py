"""Immutable calculation receipt contracts for deterministic metrics."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


def canonical_inputs_hash(params: dict[str, Any]) -> str:
    """Return a deterministic SHA-256 hex digest for canonical sorted JSON parameters."""
    payload = json.dumps(params, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class MetricEnvelope(BaseModel):
    """Auditable receipt returned by every deterministic metric invocation."""

    model_config = ConfigDict(frozen=True)

    metric_name: str
    value: float | int
    unit: str
    formula: str
    source_ids: list[str] = Field(default_factory=list)
    seed_used: int | None = None
    demo_mode: Literal["live", "offline"] = "live"
    inputs_hash: str
