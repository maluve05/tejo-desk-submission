"""Minimal Protocol-decoupled tool-calling agent loop paired with deterministic claim verification."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from .ports import LLMPort, MetricLookup
from .schemas import Claim, ClaimCheck, LLMMessage, TelemetrySnapshot, VerifiedOutput
from .verifier import ClaimVerifier, verify_with_rewrite


def _try_parse_tool_call(raw_text: str) -> tuple[str, dict[str, Any]] | None:
    """Parse `{"tool_call": {"metric_name": ..., "params": {...}}}` when present."""
    stripped = raw_text.strip()
    if not stripped.startswith("{"):
        return None
    try:
        doc = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    if not isinstance(doc, dict) or "tool_call" not in doc:
        return None
    call = doc["tool_call"]
    if not isinstance(call, dict) or not call.get("metric_name"):
        return None
    params = call.get("params") or {}
    return str(call["metric_name"]), dict(params) if isinstance(params, dict) else {}


def _receipt_payload(envelope: Any) -> dict[str, Any]:
    if hasattr(envelope, "model_dump"):
        return dict(envelope.model_dump())
    if isinstance(envelope, dict):
        return dict(envelope)
    return {
        "value": getattr(envelope, "value", None),
        "unit": getattr(envelope, "unit", ""),
        "formula": getattr(envelope, "formula", ""),
        "source_ids": list(getattr(envelope, "source_ids", ())),
    }


def run_tool_agent(
    llm: LLMPort,
    initial_messages: list[LLMMessage],
    lookup: MetricLookup,
    parse_final_fn: Callable[[str], tuple[Any, list[Claim]]],
    verifier: ClaimVerifier,
    fallback_fn: Callable[[list[ClaimCheck]], Any],
    *,
    max_tool_steps: int = 4,
    max_rewrites: int = 2,
    model: str | None = None,
) -> tuple[VerifiedOutput, list[dict[str, Any]]]:
    """Run an agent loop that calls `MetricLookup` tools before auditing the final output."""
    t0 = time.perf_counter()
    messages = list(initial_messages)
    tool_trace: list[dict[str, Any]] = []
    tool_in_tokens = 0
    tool_out_tokens = 0
    prefetched_final_text: str | None = None

    for step in range(1, max_tool_steps + 1):
        resp = llm.generate(messages, model=model)
        tool_in_tokens += resp.input_tokens
        tool_out_tokens += resp.output_tokens

        parsed_call = _try_parse_tool_call(resp.text)
        if parsed_call is None:
            prefetched_final_text = resp.text
            messages.append(LLMMessage(role="assistant", content=resp.text))
            break

        metric_name, params = parsed_call
        try:
            receipt = _receipt_payload(lookup.lookup(metric_name, params))
            tool_error: str | None = None
        except Exception as exc:
            receipt = {"error": str(exc)}
            tool_error = str(exc)

        tool_trace.append({
            "step": step,
            "metric_name": metric_name,
            "params": params,
            "result": receipt,
            "error": tool_error,
        })
        messages.append(LLMMessage(role="assistant", content=resp.text))
        messages.append(
            LLMMessage(
                role="user",
                content=(
                    f"Tool result for {metric_name}: {json.dumps(receipt, sort_keys=True)}\n"
                    "Use ONLY the verified tool values above when writing your final answer."
                ),
            )
        )

    if prefetched_final_text is not None:
        # Evaluate the already-fetched final answer via a single-turn shim before rewrite retries.
        class _PrefetchedLLM:
            def __init__(self, inner: LLMPort, first_text: str, first_model: str) -> None:
                self._inner = inner
                self._first_text = first_text
                self._first_model = first_model
                self._used_first = False

            def generate(self, msgs: list[LLMMessage], *, model: str | None = None, temperature: float = 0.0) -> Any:
                if not self._used_first:
                    self._used_first = True
                    from .schemas import LLMResponse

                    return LLMResponse(text=self._first_text, model=self._first_model, input_tokens=0, output_tokens=0)
                return self._inner.generate(msgs, model=model, temperature=temperature)

        eval_llm: LLMPort = _PrefetchedLLM(llm, prefetched_final_text, model or "agent")
        eval_messages = messages[:-1]
    else:
        eval_llm = llm
        eval_messages = messages

    payload, audit, final_responses = verify_with_rewrite(
        eval_llm,
        eval_messages,
        parse_final_fn,
        verifier,
        fallback_fn,
        max_rewrites=max_rewrites,
        model=model,
    )
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    in_tokens = tool_in_tokens + sum(r.input_tokens for r in final_responses)
    out_tokens = tool_out_tokens + sum(r.output_tokens for r in final_responses)
    used_model = (final_responses[-1].model if final_responses else None) or model or "agent"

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
    return VerifiedOutput(payload=payload, telemetry=telemetry, audit=audit), tool_trace
