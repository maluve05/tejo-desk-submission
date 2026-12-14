"""Deterministic claim audit, bounded rewrite loop, and planted-error evaluator."""
from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .ports import LLMPort, MetricLookup
from .schemas import (
    AuditResult,
    Claim,
    ClaimCheck,
    EvalScorecard,
    LLMMessage,
    LLMResponse,
    PlantedErrorCase,
    PlantedErrorResult,
)


def _extract_envelope_fields(raw: Any) -> tuple[float, str, list[str]]:
    if isinstance(raw, dict):
        return float(raw["value"]), str(raw.get("unit", "")), [str(x) for x in raw.get("source_ids", ())]
    return float(raw.value), str(getattr(raw, "unit", "")), [str(x) for x in getattr(raw, "source_ids", ())]


class ClaimVerifier:
    """Recomputes every claimed value against `MetricLookup` within explicit tolerances."""

    def __init__(self, lookup: MetricLookup, *, abs_tol: float = 1e-6, rel_tol: float = 1e-3) -> None:
        self.lookup = lookup
        self.abs_tol = abs_tol
        self.rel_tol = rel_tol

    def check_claim(self, claim: Claim) -> ClaimCheck:
        try:
            envelope = self.lookup.lookup(claim.metric_name, claim.params)
        except Exception as exc:
            return ClaimCheck(
                claim_id=claim.claim_id,
                metric_name=claim.metric_name,
                passed=False,
                claimed_value=claim.claimed_value,
                unit=claim.unit,
                reason=f"lookup failed for {claim.metric_name}: {exc}",
            )

        expected_val, unit, source_ids = _extract_envelope_fields(envelope)
        if claim.unit and unit and claim.unit != unit:
            return ClaimCheck(
                claim_id=claim.claim_id,
                metric_name=claim.metric_name,
                passed=False,
                claimed_value=claim.claimed_value,
                expected_value=expected_val,
                unit=unit,
                source_ids=source_ids,
                reason=f"unit mismatch for {claim.metric_name}: claimed {claim.unit!r}, expected {unit!r}",
            )

        matches = math.isclose(claim.claimed_value, expected_val, rel_tol=self.rel_tol, abs_tol=self.abs_tol)
        reason = (
            ""
            if matches
            else (
                f"value mismatch for {claim.metric_name}: claimed {claim.claimed_value}, "
                f"expected {expected_val} (rel_tol={self.rel_tol}, abs_tol={self.abs_tol})"
            )
        )
        return ClaimCheck(
            claim_id=claim.claim_id,
            metric_name=claim.metric_name,
            passed=matches,
            claimed_value=claim.claimed_value,
            expected_value=expected_val,
            unit=unit or claim.unit,
            source_ids=source_ids,
            reason=reason,
        )

    def audit_claims(self, claims: list[Claim]) -> AuditResult:
        checks = [self.check_claim(c) for c in claims]
        if not checks:
            return AuditResult(passed=True, checks=[], pass_rate=1.0)
        passed_count = sum(1 for ch in checks if ch.passed)
        return AuditResult(
            passed=(passed_count == len(checks)),
            checks=checks,
            pass_rate=round(passed_count / len(checks), 4),
        )


def verify_with_rewrite(
    llm: LLMPort,
    initial_messages: list[LLMMessage],
    parse_fn: Callable[[str], tuple[Any, list[Claim]]],
    verifier: ClaimVerifier,
    fallback_fn: Callable[[list[ClaimCheck]], Any],
    *,
    max_rewrites: int = 2,
    model: str | None = None,
) -> tuple[Any, AuditResult, list[LLMResponse]]:
    """Run LLM generation + claim audit, retrying up to `max_rewrites`, else falling back cleanly."""
    messages = list(initial_messages)
    responses: list[LLMResponse] = []
    last_audit = AuditResult(passed=False, checks=[], pass_rate=0.0)

    for attempt in range(max_rewrites + 1):
        resp = llm.generate(messages, model=model)
        responses.append(resp)
        try:
            payload, claims = parse_fn(resp.text)
            audit = verifier.audit_claims(claims)
        except Exception as exc:
            audit = AuditResult(
                passed=False,
                checks=[
                    ClaimCheck(
                        claim_id="parse",
                        metric_name="parser",
                        passed=False,
                        claimed_value=0.0,
                        reason=f"output parse error: {exc}",
                    )
                ],
                pass_rate=0.0,
            )
            payload = None

        audit.rewrites_used = attempt
        last_audit = audit
        if audit.passed:
            return payload, audit, responses

        if attempt < max_rewrites:
            failure_lines = "\n".join(f"- [{c.claim_id}] {c.reason}" for c in audit.checks if not c.passed)
            messages.append(LLMMessage(role="assistant", content=resp.text))
            messages.append(
                LLMMessage(
                    role="user",
                    content=(
                        "Your previous output failed deterministic verification for these exact reasons:\n"
                        f"{failure_lines}\n"
                        "Rewrite using ONLY the expected verified values above."
                    ),
                )
            )

    fallback_payload = fallback_fn(last_audit.checks)
    last_audit.fell_back_to_deterministic = True
    return fallback_payload, last_audit, responses


def run_planted_error_eval(verifier: ClaimVerifier, cases: list[PlantedErrorCase]) -> EvalScorecard:
    """Measure verifier catch rate and false-alarm rate across planted-error and clean cases."""
    results: list[PlantedErrorResult] = []
    planted = 0
    controls = 0
    caught_errors = 0
    caught_right_reason = 0
    false_alarms = 0

    for case in cases:
        audit = verifier.audit_claims(case.claims)
        caught = not audit.passed
        reasons = [c.reason for c in audit.checks if not c.passed and c.reason]
        needle = case.expected_reason_substring.strip().lower()
        right_reason = caught and (not needle or any(needle in r.lower() for r in reasons))

        if case.expected_catch:
            planted += 1
            if caught:
                caught_errors += 1
            if right_reason:
                caught_right_reason += 1
        else:
            controls += 1
            if caught:
                false_alarms += 1

        results.append(
            PlantedErrorResult(
                case_id=case.case_id,
                expected_catch=case.expected_catch,
                caught=caught,
                right_reason=right_reason,
                reasons=reasons,
            )
        )

    return EvalScorecard(
        total_cases=len(cases),
        planted_error_cases=planted,
        clean_control_cases=controls,
        caught_errors=caught_errors,
        caught_for_right_reason=caught_right_reason,
        false_alarms=false_alarms,
        catch_rate=round(caught_errors / planted, 4) if planted else 1.0,
        false_alarm_rate=round(false_alarms / controls, 4) if controls else 0.0,
        results=results,
    )
