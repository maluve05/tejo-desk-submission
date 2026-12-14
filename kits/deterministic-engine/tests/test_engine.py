"""Standalone verification suite for Kit 1 (Deterministic Engine & Seed Store)."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mcp.server import MCPServer
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.testclient import TestClient

KIT_ROOT = Path(__file__).resolve().parents[1]
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from deterministic_engine import (  # noqa: E402
    MetricEnvelope,
    MetricRegistry,
    SeedStore,
    build_starlette_routes,
    default_registry,
    register_mcp_tools,
)


def test_seed_store_substream_determinism_without_global_mutation() -> None:
    store = SeedStore(default_seed=99, offline=True)
    draws_a = [store.rng("sim").random() for _ in range(3)]
    draws_b = [store.rng("sim").random() for _ in range(3)]
    draws_other = [store.rng("other").random() for _ in range(3)]
    assert draws_a == draws_b
    assert draws_a != draws_other


def _make_sample_registry() -> tuple[MetricRegistry, SeedStore]:
    """Build a self-contained registry so tests survive custom `domain_metrics.py` edits."""
    store = SeedStore(default_seed=2026)
    store.register_generator(
        "sample_rows",
        lambda rng, _seed: [
            {"id": f"item-{i}", "score": round(rng.uniform(0.1, 0.99), 4)}
            for i in range(1, 11)
        ],
    )
    reg = MetricRegistry()

    @reg.metric("ratio_delta", unit="ratio", formula="(observed - baseline) / baseline")
    def ratio_delta(observed: float, baseline: float, source_id: str = "sample:pair") -> dict:
        return {"value": round((observed - baseline) / baseline, 6), "source_ids": [source_id]}

    @reg.metric("threshold_breach_rate", unit="fraction", formula="count(x >= threshold) / count(x)")
    def threshold_breach_rate(threshold: float = 0.5, seed: int = 2026) -> dict:
        rows, used_seed = store.load_fixture("sample_rows", seed=seed)
        rate = round(sum(1 for r in rows if r["score"] >= threshold) / len(rows), 6)
        return {
            "value": rate,
            "source_ids": [r["id"] for r in rows],
            "seed_used": used_seed,
            "demo_mode": "offline" if store.is_offline_demo() else "live",
        }

    return reg, store


def test_registry_envelope_and_inputs_hash_stability() -> None:
    reg, _ = _make_sample_registry()
    assert len(default_registry.list_metrics()) >= 1
    env1 = reg.compute("ratio_delta", {"observed": 12.0, "baseline": 10.0})
    env2 = reg.compute("ratio_delta", {"baseline": 10.0, "observed": 12.0})
    env_with_default = reg.compute("ratio_delta", {"observed": 12.0, "baseline": 10.0, "source_id": "sample:pair"})
    assert isinstance(env1, MetricEnvelope)
    assert env1.value == 0.2
    assert env1.inputs_hash == env2.inputs_hash == env_with_default.inputs_hash
    assert "threshold_breach_rate" in reg.json_schemas()


def test_offline_demo_mode_uses_seeded_fixture(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "offline")
    reg, _ = _make_sample_registry()
    env1 = reg.compute("threshold_breach_rate", {"threshold": 0.5, "seed": 2026})
    env2 = reg.compute("threshold_breach_rate", {"threshold": 0.5, "seed": 2026})
    assert env1.demo_mode == "offline"
    assert env1.seed_used == 2026
    assert len(env1.source_ids) == 10
    assert env1.value == env2.value


def test_starlette_routes_list_schemas_and_compute() -> None:
    reg, _ = _make_sample_registry()
    app = Starlette(routes=[Mount("/api/metrics", routes=build_starlette_routes(reg))])
    client = TestClient(app)

    r_list = client.get("/api/metrics/")
    assert r_list.status_code == 200
    assert "ratio_delta" in r_list.json()["metrics"]

    r_eval = client.post("/api/metrics/ratio_delta", json={"observed": 15, "baseline": 10})
    assert r_eval.status_code == 200
    assert r_eval.json()["value"] == 0.5

    r_missing = client.post("/api/metrics/unknown_metric", json={})
    assert r_missing.status_code == 404


def test_mcp_server_registers_read_only_tools_and_invokes() -> None:
    reg = MetricRegistry()

    @reg.metric("double_val", unit="count", formula="x * 2")
    def double_val(x: float) -> float:
        return x * 2

    server = MCPServer(name="kit1-test")
    names = register_mcp_tools(server, reg)
    assert names == ["double_val"]

    res = asyncio.run(server.call_tool("double_val", {"x": 3.5}))
    assert "7.0" in str(res)
