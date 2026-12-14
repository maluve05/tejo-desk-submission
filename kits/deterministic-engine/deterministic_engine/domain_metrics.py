"""Single domain-edit module: replace or extend these example metrics for your brief."""
from __future__ import annotations

from typing import Any

from .registry import MetricRegistry
from .seed_store import SeedStore

default_seed_store = SeedStore(default_seed=2026)
default_seed_store.register_generator(
    "sample_events",
    lambda rng, seed: [
        {"id": f"evt-{i}", "score": round(rng.uniform(0.1, 0.99), 4)}
        for i in range(1, 11)
    ],
)

default_registry = MetricRegistry()


@default_registry.metric(
    name="ratio_delta",
    unit="ratio",
    formula="(observed - baseline) / baseline",
    description="Relative change of observed value over positive baseline.",
)
def compute_ratio_delta(
    observed: float,
    baseline: float,
    source_id: str = "calc:direct",
) -> dict[str, Any]:
    if baseline <= 0:
        raise ValueError("baseline must be strictly positive")
    value = round((observed - baseline) / baseline, 6)
    return {
        "value": value,
        "source_ids": [source_id],
        "seed_used": None,
        "demo_mode": "offline" if default_seed_store.is_offline_demo() else "live",
    }


@default_registry.metric(
    name="threshold_breach_rate",
    unit="fraction",
    formula="count(score >= threshold) / count(records)",
    description="Fraction of records meeting or exceeding threshold; falls back to SeedStore in DEMO_MODE=offline.",
)
def compute_threshold_breach_rate(
    threshold: float = 0.75,
    scores: list[float] | None = None,
    seed: int = 2026,
) -> dict[str, Any]:
    if scores is not None and len(scores) > 0:
        values = scores
        source_ids = [f"input:{len(scores)}"]
        seed_used = None
        mode = "offline" if default_seed_store.is_offline_demo() else "live"
    elif default_seed_store.is_offline_demo():
        rows, used_seed = default_seed_store.load_fixture("sample_events", seed=seed)
        values = [float(row["score"]) for row in rows]
        source_ids = [str(row["id"]) for row in rows]
        seed_used = used_seed
        mode = "offline"
    else:
        raise ValueError("scores cannot be empty outside DEMO_MODE=offline")

    breaches = sum(1 for v in values if v >= threshold)
    rate = round(breaches / len(values), 6)
    return {
        "value": rate,
        "source_ids": source_ids,
        "seed_used": seed_used,
        "demo_mode": mode,
    }
