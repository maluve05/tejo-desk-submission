"""Telemetry wrapper timing verification and producing `VerifiedOutput` receipts."""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from .ports import LLMPort
from .schemas import Claim, ClaimCheck, LLMMessage, TelemetrySnapshot, VerifiedOutput
from .verifier import ClaimVerifier, verify_with_rewrite


def verified_generate(
    llm: LLMPort,
    messages: list[LLMMessage],
    parse_fn: Callable[[str], tuple[Any, list[Claim]]],
    verifier: ClaimVerifier,
    fallback_fn: Callable[[list[ClaimCheck]], Any],
    *,
    max_rewrites: int = 2,
    model: str | None = None,
) -> VerifiedOutput:
    """Execute `verify_with_rewrite` and attach a judge-ready `TelemetrySnapshot`."""
    t0 = time.perf_counter()
    payload, audit, responses = verify_with_rewrite(
        llm,
        messages,
        parse_fn,
        verifier,
        fallback_fn,
        max_rewrites=max_rewrites,
        model=model,
    )
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    in_tokens = sum(r.input_tokens for r in responses)
    out_tokens = sum(r.output_tokens for r in responses)
    used_model = responses[-1].model if responses else (model or "deterministic-fallback")

    if audit.fell_back_to_deterministic:
        status = "fallback"
    elif audit.rewrites_used > 0:
        status = "rewritten"
    else:
        status = "verified"

    telemetry = TelemetrySnapshot(
        latency_ms=latency_ms,
        model=used_model,
        input_tokens=in_tokens,
        output_tokens=out_tokens,
        rewrites_used=audit.rewrites_used,
        pass_rate=audit.pass_rate,
        status=status,
    )
    return VerifiedOutput(payload=payload, telemetry=telemetry, audit=audit)
