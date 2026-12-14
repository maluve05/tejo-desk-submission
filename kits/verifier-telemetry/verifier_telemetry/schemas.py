"""Pydantic contracts for claim auditing, LLM telemetry, and planted-error scoring."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class LLMMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMResponse(BaseModel):
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class Claim(BaseModel):
    """Numeric claim emitted by an LLM paired with the metric and inputs to recompute it."""

    claim_id: str
    metric_name: str
    claimed_value: float
    unit: str = ""
    params: dict[str, Any] = Field(default_factory=dict)


class ClaimCheck(BaseModel):
    claim_id: str
    metric_name: str
    passed: bool
    claimed_value: float
    expected_value: float | None = None
    unit: str = ""
    source_ids: list[str] = Field(default_factory=list)
    reason: str = ""


class AuditResult(BaseModel):
    passed: bool
    checks: list[ClaimCheck] = Field(default_factory=list)
    pass_rate: float = 1.0
    rewrites_used: int = 0
    fell_back_to_deterministic: bool = False


class TelemetrySnapshot(BaseModel):
    latency_ms: float
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    rewrites_used: int = 0
    pass_rate: float = 1.0
    status: Literal["verified", "rewritten", "fallback"] = "verified"


class VerifiedOutput(BaseModel):
    payload: Any
    telemetry: TelemetrySnapshot
    audit: AuditResult


class PlantedErrorCase(BaseModel):
    case_id: str
    claims: list[Claim]
    expected_catch: bool
    expected_reason_substring: str = ""


class PlantedErrorResult(BaseModel):
    case_id: str
    expected_catch: bool
    caught: bool
    right_reason: bool
    reasons: list[str] = Field(default_factory=list)


class EvalScorecard(BaseModel):
    total_cases: int
    planted_error_cases: int
    clean_control_cases: int
    caught_errors: int
    caught_for_right_reason: int
    false_alarms: int
    catch_rate: float
    false_alarm_rate: float
    results: list[PlantedErrorResult] = Field(default_factory=list)
