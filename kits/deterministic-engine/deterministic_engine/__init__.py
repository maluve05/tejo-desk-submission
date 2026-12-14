"""Deterministic Engine & Seed Store copy-and-own starter kit."""
from .contracts import MetricEnvelope, canonical_inputs_hash
from .domain_metrics import default_registry, default_seed_store
from .mcp_tools import register_mcp_tools
from .registry import MetricNotFoundError, MetricRegistry, MetricSpec
from .router import build_fastapi_router, build_starlette_routes
from .seed_store import FixtureNotFoundError, SeedStore

__all__ = [
    "FixtureNotFoundError",
    "MetricEnvelope",
    "MetricNotFoundError",
    "MetricRegistry",
    "MetricSpec",
    "SeedStore",
    "build_fastapi_router",
    "build_starlette_routes",
    "canonical_inputs_hash",
    "default_registry",
    "default_seed_store",
    "register_mcp_tools",
]
