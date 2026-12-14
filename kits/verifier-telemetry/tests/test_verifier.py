"""Standalone verification suite for Kit 2 (Verifier & Live Telemetry Pill)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import botocore.session
import httpx
from botocore.stub import Stubber

KIT_ROOT = Path(__file__).resolve().parents[1]
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from verifier_telemetry import (  # noqa: E402
    AnthropicAdapter,
    BedrockConverseAdapter,
    Claim,
    ClaimVerifier,
    LLMMessage,
    LLMResponse,
    OpenAICompatAdapter,
    PlantedErrorCase,
    run_planted_error_eval,
    run_tool_agent,
    verified_generate,
)


class _StubMetricLookup:
    def __init__(self, table: dict[str, dict[str, Any]]) -> None:
        self.table = table

    def lookup(self, metric_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if metric_name not in self.table:
            raise KeyError(f"missing metric {metric_name}")
        return self.table[metric_name]


class _ScriptedLLM:
    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.calls = 0

    def generate(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        idx = min(self.calls, len(self.texts) - 1)
        self.calls += 1
        return LLMResponse(text=self.texts[idx], model=model or "stub-model", input_tokens=10, output_tokens=8)


def _parse_json_claims(raw: str) -> tuple[dict[str, Any], list[Claim]]:
    doc = json.loads(raw)
    claims = [Claim(**c) for c in doc["claims"]]
    return doc, claims


def test_clean_pass_and_rewrite_repair_and_deterministic_fallback() -> None:
    lookup = _StubMetricLookup({"accuracy": {"value": 0.92, "unit": "fraction", "source_ids": ["eval-1"]}})
    verifier = ClaimVerifier(lookup)
    init = [LLMMessage(role="user", content="Report accuracy.")]

    res_ok = verified_generate(
        _ScriptedLLM([json.dumps({"summary": "92%", "claims": [{"claim_id": "c1", "metric_name": "accuracy", "claimed_value": 0.92, "unit": "fraction"}]})]),
        init,
        _parse_json_claims,
        verifier,
        lambda checks: {"fallback": checks[0].expected_value},
    )
    assert res_ok.telemetry.status == "verified"
    assert res_ok.audit.pass_rate == 1.0

    llm_retry = _ScriptedLLM([
        json.dumps({"claims": [{"claim_id": "c1", "metric_name": "accuracy", "claimed_value": 0.50}]}),
        json.dumps({"claims": [{"claim_id": "c1", "metric_name": "accuracy", "claimed_value": 0.92}]}),
    ])
    res_fixed = verified_generate(
        llm_retry,
        init,
        _parse_json_claims,
        verifier,
        lambda checks: {"fallback": checks[0].expected_value},
        max_rewrites=2,
    )
    assert res_fixed.telemetry.status == "rewritten"
    assert res_fixed.telemetry.rewrites_used == 1
    assert res_fixed.audit.passed is True

    llm_stubborn = _ScriptedLLM([json.dumps({"claims": [{"claim_id": "c1", "metric_name": "accuracy", "claimed_value": 0.11}]})])
    res_fb = verified_generate(
        llm_stubborn,
        init,
        _parse_json_claims,
        verifier,
        lambda checks: {"fallback_expected": checks[0].expected_value},
        max_rewrites=2,
    )
    assert res_fb.telemetry.status == "fallback"
    assert res_fb.audit.fell_back_to_deterministic is True
    assert res_fb.payload == {"fallback_expected": 0.92}


def test_planted_error_eval_catches_100pct_and_zero_false_alarms() -> None:
    lookup = _StubMetricLookup({"latency_p50": {"value": 42.0, "unit": "ms", "source_ids": ["bench-1"]}})
    verifier = ClaimVerifier(lookup)
    scorecard = run_planted_error_eval(
        verifier,
        [
            PlantedErrorCase(
                case_id="wrong-number",
                claims=[Claim(claim_id="c1", metric_name="latency_p50", claimed_value=99.0, unit="ms")],
                expected_catch=True,
                expected_reason_substring="value mismatch",
            ),
            PlantedErrorCase(
                case_id="wrong-unit",
                claims=[Claim(claim_id="c2", metric_name="latency_p50", claimed_value=42.0, unit="s")],
                expected_catch=True,
                expected_reason_substring="unit mismatch",
            ),
            PlantedErrorCase(
                case_id="clean-control",
                claims=[Claim(claim_id="c3", metric_name="latency_p50", claimed_value=42.0, unit="ms")],
                expected_catch=False,
            ),
        ],
    )
    assert scorecard.catch_rate == 1.0
    assert scorecard.caught_for_right_reason == 2
    assert scorecard.false_alarm_rate == 0.0


def test_http_adapters_with_mock_transport() -> None:
    def openai_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(
            200,
            json={
                "model": "mock-gpt",
                "choices": [{"message": {"content": "ok-openai"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3},
            },
        )

    def anthropic_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/v1/messages")
        return httpx.Response(
            200,
            json={
                "model": "mock-claude",
                "content": [{"type": "text", "text": "ok-anthropic"}],
                "usage": {"input_tokens": 7, "output_tokens": 4},
            },
        )

    oa = OpenAICompatAdapter(api_key="k", transport=httpx.MockTransport(openai_handler))
    r1 = oa.generate([LLMMessage(role="user", content="hi")])
    assert r1.text == "ok-openai" and r1.input_tokens == 5

    an = AnthropicAdapter(api_key="k", transport=httpx.MockTransport(anthropic_handler))
    r2 = an.generate([LLMMessage(role="system", content="sys"), LLMMessage(role="user", content="hi")])
    assert r2.text == "ok-anthropic" and r2.output_tokens == 4


def test_bedrock_converse_adapter_with_stubber() -> None:
    client = botocore.session.get_session().create_client(
        "bedrock-runtime",
        region_name="us-east-1",
        aws_access_key_id="test-ak",
        aws_secret_access_key="test-sk",
    )
    stub_resp = {
        "output": {"message": {"role": "assistant", "content": [{"text": "ok-bedrock"}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 11, "outputTokens": 6, "totalTokens": 17},
        "metrics": {"latencyMs": 42},
    }
    with Stubber(client) as stubber:
        stubber.add_response("converse", stub_resp)
        adapter = BedrockConverseAdapter(client=client, model="us.amazon.nova-lite-v1:0")
        resp = adapter.generate([LLMMessage(role="system", content="sys"), LLMMessage(role="user", content="hi")])
        assert resp.text == "ok-bedrock"
        assert resp.input_tokens == 11 and resp.output_tokens == 6


def test_run_tool_agent_executes_tools_and_verifies_claims() -> None:
    lookup = _StubMetricLookup({"accuracy": {"value": 0.92, "unit": "fraction", "source_ids": ["eval-1"]}})
    verifier = ClaimVerifier(lookup)
    llm = _ScriptedLLM([
        json.dumps({"tool_call": {"metric_name": "accuracy", "params": {}}}),
        json.dumps({"summary": "92%", "claims": [{"claim_id": "c1", "metric_name": "accuracy", "claimed_value": 0.92, "unit": "fraction"}]}),
    ])
    out, trace = run_tool_agent(
        llm,
        [LLMMessage(role="user", content="Check accuracy then answer.")],
        lookup,
        _parse_json_claims,
        verifier,
        lambda checks: {"fallback": checks[0].expected_value},
    )
    assert len(trace) == 1 and trace[0]["metric_name"] == "accuracy"
    assert out.audit.passed is True
    assert out.telemetry.status == "verified"
    assert out.telemetry.input_tokens == 20 and out.telemetry.output_tokens == 16
