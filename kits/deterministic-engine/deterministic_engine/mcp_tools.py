"""Auto-export registered deterministic metrics as read-only FastMCP / MCP tools."""
from __future__ import annotations

import functools
import inspect
from typing import Any

from mcp.types import ToolAnnotations

from .registry import MetricRegistry

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)


def register_mcp_tools(server: Any, registry: MetricRegistry) -> list[str]:
    """Register every metric in `registry` as a read-only tool on `server`."""
    registered: list[str] = []
    for metric_name in registry.list_metrics():
        spec = registry.get_spec(metric_name)

        def _make_wrapper(name: str, spec_fn: Any) -> Any:
            sig = inspect.signature(spec_fn)
            wrapper_sig = sig.replace(return_annotation=dict[str, Any])

            @functools.wraps(spec_fn)
            def _tool_fn(*args: Any, **kwargs: Any) -> dict[str, Any]:
                bound = sig.bind(*args, **kwargs)
                bound.apply_defaults()
                return registry.compute(name, dict(bound.arguments)).model_dump()

            # Remove __wrapped__ so signature/return inspection sees the MetricEnvelope dict return type.
            if hasattr(_tool_fn, "__wrapped__"):
                delattr(_tool_fn, "__wrapped__")
            _tool_fn.__signature__ = wrapper_sig
            anns = dict(getattr(spec_fn, "__annotations__", {}))
            anns["return"] = dict[str, Any]
            _tool_fn.__annotations__ = anns
            return _tool_fn

        wrapper = _make_wrapper(metric_name, spec.fn)
        desc = f"{spec.description} [unit={spec.unit}; formula={spec.formula}]"
        if hasattr(server, "add_tool"):
            server.add_tool(
                wrapper,
                name=metric_name,
                description=desc,
                annotations=READ_ONLY_ANNOTATIONS,
            )
        else:
            server.tool(name=metric_name, description=desc, annotations=READ_ONLY_ANNOTATIONS)(wrapper)
        registered.append(metric_name)
    return registered
