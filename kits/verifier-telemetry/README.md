# Kit 2: Verifier & Live Telemetry Pill

Clean-room, copy-and-own deterministic verification gate, bounded rewrite loop (`<= 2` retries + deterministic fallback), `MetricLookup` tool-calling agent loop (`run_tool_agent`), planted-error evaluation harness, provider-agnostic `LLMPort` adapters (`openai_compat`, `anthropic`, AWS `bedrock` Converse), and a zero-dependency `'use client'` Next.js `TelemetryPill.tsx` header component.

## Dependencies

- Runtime: `pydantic>=2`, `httpx`, plus `boto3` when using `LLM_PROVIDER=bedrock`
- Tests: `pytest>=8`, `botocore` (ships with `boto3`, used for `Stubber` offline tests)

## Design Provenance & Licence

- **Code licence:** Original clean-room implementation written for `hackathon-kb` (safe for MIT hackathon templates; zero code copied from extracted submissions).
- **Inspired by vault concepts & MIT winners:**
  - [`deterministic-verifier`](../../../vault/techniques/deterministic-verifier.md) & [`verifier-rewrite-loop`](../../../vault/techniques/verifier-rewrite-loop.md) (`matchcast`, MIT; `talkback`, MIT; `footballytics`, MIT; `pitch-ledger`, MIT).
  - [`planted-error-evaluation`](../../../vault/techniques/planted-error-evaluation.md) & [`planted-error-eval`](../../../vault/winning-moves/planted-error-eval.md) — measure catch rate and clean-control false alarms.
  - [`attributed-number-generation`](../../../vault/techniques/attributed-number-generation.md) & [`live-latency-pill`](../../../vault/winning-moves/live-latency-pill.md).

## 60-Second Drop-In Checklist

1. Copy `verifier_telemetry/` alongside `deterministic_engine/` in your repo root (no package name collision) and `frontend/TelemetryPill.tsx` to `frontend/components/`.
2. Configure `LLM_PROVIDER` (`openai_compat`, `anthropic`, or `bedrock`) and create an adapter with `create_llm_adapter()`.
3. Pass any `MetricLookup` implementation (e.g. `deterministic_engine.default_registry` — zero cross-imports required) into `ClaimVerifier(lookup)`.
4. Wrap generation endpoints with `verified_generate(...)` or multi-step tool calls with `run_tool_agent(...)`, and render `<TelemetryPill telemetry={res.telemetry} audit={res.audit} />` in your header.
5. Run `pytest tests/test_verifier.py` to verify rewrite recovery, deterministic fallback, Bedrock Converse (`Stubber`), tool calling, and planted-error catch rates.
