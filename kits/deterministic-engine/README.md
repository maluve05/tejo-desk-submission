# Kit 1: Deterministic Engine & Seed Store

Clean-room, copy-and-own deterministic computation engine with a SHA-256 seeded fixture store (`DEMO_MODE=offline` fallback), JSON-schema registry, ASGI/FastAPI routes, and read-only FastMCP tool export.

## Dependencies

- Runtime: `pydantic>=2`, `starlette` (or `fastapi`), `mcp>=2.3` (optional unless using `mcp_tools.py`)
- Tests: `pytest>=8`

## Design Provenance & Licence

- **Code licence:** Original clean-room implementation written for `hackathon-kb` (safe for MIT hackathon templates; zero code copied from extracted submissions).
- **Inspired by vault concepts & MIT winners:**
  - [`deterministic-tools-over-mcp`](../../../vault/techniques/deterministic-tools-over-mcp.md) — single-source metrics callable in-process, over HTTP, and as read-only MCP tools.
  - [`seeded-deterministic-simulation`](../../../vault/techniques/seeded-deterministic-simulation.md) & [`deterministic-demo-seed`](../../../vault/winning-moves/deterministic-demo-seed.md) — SHA-256 sub-stream RNGs and fixed fixture replay (`pitch-ledger`, MIT; `absolute-scenes`, MIT; `footballytics`, MIT).

## 60-Second Drop-In Checklist

1. Copy `deterministic_engine/` directly into your repo root (or `backend/deterministic_engine/` alongside `verifier_telemetry/` with **no package name collision**).
2. Edit **only** [`deterministic_engine/domain_metrics.py`](deterministic_engine/domain_metrics.py) to register your domain calculations with `@registry.metric(...)` and optional `SeedStore` offline fixtures.
3. Mount the router in your backend:
   - FastAPI: `app.include_router(build_fastapi_router(default_registry), prefix="/api/metrics")`
   - Starlette / bare ASGI: `Mount("/api/metrics", routes=build_starlette_routes(default_registry))`
4. Optionally expose read-only MCP tools with `register_mcp_tools(mcp_server, default_registry)` and snap into Kit 2 (`verifier_telemetry`) via `default_registry` (`MetricLookup` protocol).
5. Run `pytest tests/test_engine.py` to verify determinism, schema export, HTTP routes, and `DEMO_MODE=offline`.
