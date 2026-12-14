"""Typed deterministic metric registry satisfying Kit 2's `MetricLookup` protocol."""
from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import TypeAdapter

from .contracts import MetricEnvelope, canonical_inputs_hash


class MetricNotFoundError(KeyError):
    """Raised when looking up or computing an unregistered metric name."""


@dataclass(frozen=True)
class MetricSpec:
    """Metadata and callable backing a single deterministic metric."""

    name: str
    unit: str
    formula: str
    description: str
    fn: Callable[..., dict[str, Any] | tuple[float | int, list[str], int | None, Literal["live", "offline"]] | float | int]
    input_schema: dict[str, Any]


def _build_input_schema(fn: Callable[..., Any]) -> dict[str, Any]:
    sig = inspect.signature(fn)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for param_name, param in sig.parameters.items():
        ann = param.annotation if param.annotation is not inspect.Parameter.empty else Any
        try:
            prop_schema = TypeAdapter(ann).json_schema()
        except Exception:
            prop_schema = {}
        if param.default is inspect.Parameter.empty:
            required.append(param_name)
        else:
            prop_schema["default"] = param.default
        properties[param_name] = prop_schema
    return {"type": "object", "properties": properties, "required": required}


class MetricRegistry:
    """Registry of deterministic, schema-exported calculations."""

    def __init__(self) -> None:
        self._metrics: dict[str, MetricSpec] = {}

    def metric(
        self,
        name: str,
        *,
        unit: str,
        formula: str,
        description: str = "",
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator registering `fn` under `name`."""

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            spec = MetricSpec(
                name=name,
                unit=unit,
                formula=formula,
                description=description or (inspect.getdoc(fn) or name),
                fn=fn,
                input_schema=_build_input_schema(fn),
            )
            self._metrics[name] = spec
            return fn

        return decorator

    def list_metrics(self) -> list[str]:
        return sorted(self._metrics)

    def get_spec(self, name: str) -> MetricSpec:
        try:
            return self._metrics[name]
        except KeyError as exc:
            raise MetricNotFoundError(f"Unknown metric: {name}") from exc

    def json_schemas(self) -> dict[str, dict[str, Any]]:
        """Export metadata and parameter JSON schemas for every registered metric."""
        return {
            name: {
                "name": spec.name,
                "unit": spec.unit,
                "formula": spec.formula,
                "description": spec.description,
                "parameters": spec.input_schema,
            }
            for name, spec in sorted(self._metrics.items())
        }

    def compute(self, metric_name: str, params: dict[str, Any] | None = None) -> MetricEnvelope:
        """Execute `metric_name` deterministically and wrap the output in `MetricEnvelope`."""
        spec = self.get_spec(metric_name)
        clean_params = dict(params or {})
        sig = inspect.signature(spec.fn)
        has_varkw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if has_varkw:
            resolved_params = clean_params
        else:
            bound = sig.bind(**clean_params)
            bound.apply_defaults()
            resolved_params = dict(bound.arguments)
        raw = spec.fn(**resolved_params)
        if isinstance(raw, MetricEnvelope):
            return raw
        if isinstance(raw, dict):
            value = raw["value"]
            source_ids = [str(x) for x in raw.get("source_ids", ())]
            seed_used = raw.get("seed_used")
            demo_mode = raw.get("demo_mode", "live")
            formula = str(raw.get("formula", spec.formula))
            unit = str(raw.get("unit", spec.unit))
        elif isinstance(raw, tuple):
            value, source_ids, seed_used, demo_mode = raw
            formula = spec.formula
            unit = spec.unit
        else:
            value = raw
            source_ids = []
            seed_used = None
            demo_mode = "live"
            formula = spec.formula
            unit = spec.unit

        return MetricEnvelope(
            metric_name=spec.name,
            value=value,
            unit=unit,
            formula=formula,
            source_ids=source_ids,
            seed_used=seed_used,
            demo_mode=demo_mode,
            inputs_hash=canonical_inputs_hash(resolved_params),
        )

    def lookup(self, metric_name: str, params: dict[str, Any] | None = None) -> MetricEnvelope:
        """Structural `MetricLookup` protocol entrypoint for verifiers."""
        return self.compute(metric_name, params)
