"""ASGI routes for Starlette and lazy 1-line FastAPI mounting."""
from __future__ import annotations

import json
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .registry import MetricNotFoundError, MetricRegistry


def build_starlette_routes(registry: MetricRegistry) -> list[Route]:
    """Return Starlette `Route` objects exposing metric list, schemas, and evaluation."""

    async def list_metrics(_request: Request) -> JSONResponse:
        return JSONResponse({"metrics": registry.list_metrics()})

    async def list_schemas(_request: Request) -> JSONResponse:
        return JSONResponse({"schemas": registry.json_schemas()})

    async def evaluate_metric(request: Request) -> JSONResponse:
        metric_name = request.path_params["metric_name"]
        try:
            raw_body = await request.body()
            params: dict[str, Any] = json.loads(raw_body) if raw_body else {}
        except json.JSONDecodeError as exc:
            return JSONResponse({"error": f"Invalid JSON payload: {exc}"}, status_code=400)
        try:
            envelope = registry.compute(metric_name, params)
        except MetricNotFoundError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except (TypeError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse(envelope.model_dump())

    return [
        Route("/", list_metrics, methods=["GET"]),
        Route("/schemas", list_schemas, methods=["GET"]),
        Route("/{metric_name}", evaluate_metric, methods=["POST"]),
    ]


def build_fastapi_router(registry: MetricRegistry) -> Any:
    """Build a FastAPI `APIRouter` lazily so core modules need no hard `fastapi` install."""
    from fastapi import APIRouter, HTTPException

    router = APIRouter()

    @router.get("/")
    def list_metrics() -> dict[str, list[str]]:
        return {"metrics": registry.list_metrics()}

    @router.get("/schemas")
    def list_schemas() -> dict[str, Any]:
        return {"schemas": registry.json_schemas()}

    @router.post("/{metric_name}")
    def evaluate_metric(metric_name: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            return registry.compute(metric_name, params).model_dump()
        except MetricNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router
