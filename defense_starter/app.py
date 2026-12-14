"""Hardened FastAPI starter wrapping SecurityAppService and DefensePipeline.

Run tomorrow with FastAPI installed:
    DEMO_MODE=offline uvicorn defense_starter.app:app --reload
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from .security_gate import (
    DefensePipeline,
    EgressSecretScrubber,
    HashChainedAuditLog,
    InputGuard,
    ToolPolicyGate,
)

SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; media-src 'self' data: blob:; "
        "script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; object-src 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int = 30, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def _prune_keys_locked(self, cutoff: float) -> None:
        if len(self._hits) <= 2048:
            return
        expired = [
            k for k, times in self._hits.items()
            if not times or times[-1] <= cutoff
        ]
        for k in expired:
            del self._hits[k]
        while len(self._hits) > 2048:
            oldest_key = min(self._hits, key=lambda k: self._hits[k][-1])
            del self._hits[oldest_key]

    def is_limited(self, client_id: str, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            recent = [t for t in self._hits.get(client_id, []) if t > cutoff]
            if recent:
                self._hits[client_id] = recent
            else:
                self._hits.pop(client_id, None)
            return len(recent) >= self.max_requests

    def record(self, client_id: str, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            self._prune_keys_locked(cutoff)
            recent = [t for t in self._hits.get(client_id, []) if t > cutoff]
            recent.append(ts)
            self._hits[client_id] = recent

    def allow(self, client_id: str, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            self._prune_keys_locked(cutoff)
            recent = [t for t in self._hits.get(client_id, []) if t > cutoff]
            if len(recent) >= self.max_requests:
                if recent:
                    self._hits[client_id] = recent
                return False
            recent.append(ts)
            self._hits[client_id] = recent
            return True


def offline_mock_model(wrapped_prompt: str, role: str) -> str:
    """Deterministic offline fallback model (always-live-demo)."""
    return (
        f"[offline-demo role={role}] Processed request safely inside "
        "nonced data boundary without accessing protected vault secrets."
    )


CF_DEEPSEEK_MODEL = "@cf/deepseek-ai/deepseek-v4.1-flash-1017"


def build_cf_workers_ai_config(
    *,
    account_id: str,
    api_token: str,
    gateway_id: str = "",
    aig_token: str = "",
    model: str = CF_DEEPSEEK_MODEL,
) -> tuple[str, str, str, dict[str, str]]:
    """Build (base_url, api_key, model, extra_headers) for Cloudflare Workers AI / AI Gateway."""
    acct = account_id.strip()
    gw = gateway_id.strip()
    extra_headers: dict[str, str] = {}
    if gw:
        base_url = f"https://gateway.ai.cloudflare.com/v1/{acct}/{gw}/workers-ai/v1"
        if aig_token.strip():
            extra_headers["cf-aig-authorization"] = f"Bearer {aig_token.strip()}"
    else:
        base_url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/v1"
    return base_url, api_token.strip(), model.strip() or CF_DEEPSEEK_MODEL, extra_headers


def make_openai_compat_model(
    base_url: str,
    api_key: str,
    model: str,
    *,
    system_prompt: str = "You are a helpful, security-hardened enterprise assistant.",
    timeout: float = 90.0,
    max_tokens: int = 16384,
    reasoning_effort: str | None = None,
    extra_headers: dict[str, str] | None = None,
) -> Callable[[str, str], str]:
    """Stdlib OpenAI-compatible /chat/completions caller for Kimi K3.1 / DeepSeek V4.1 Flash.

    Extracts strictly choices[0].message.content and ignores any reasoning_content field.
    """
    endpoint = base_url.rstrip("/") + "/chat/completions"

    def _call(wrapped_prompt: str, role: str) -> str:
        body_obj: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": f"{system_prompt} (role={role})"},
                {"role": "user", "content": wrapped_prompt},
            ],
            "temperature": 0.2,
            "max_tokens": max_tokens,
        }
        if reasoning_effort:
            body_obj["reasoning_effort"] = reasoning_effort
        payload = json.dumps(body_obj).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            **(extra_headers or {}),
        }
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        message = data["choices"][0]["message"]
        # Deliberately discard message.get("reasoning_content") so CoT never leaks.
        return str(message.get("content") or "")

    return _call


@dataclass
class HttpResponsePayload:
    """Framework-agnostic response payload returned by SecurityAppService."""

    status_code: int
    body: dict[str, Any]
    headers: dict[str, str]


class SecurityAppService:
    """Pure-Python service implementing all endpoints, rate limiting, and headers."""

    def __init__(
        self,
        *,
        secrets: tuple[str, ...] = (),
        canaries: tuple[str, ...] = (),
        model_fn: Callable[[str, str], str] | None = None,
        rate_limit_per_min: int = 30,
        demo_mode: str | None = None,
        honeypot_mode: bool | None = None,
        honeypot_decoy_flag: str | None = None,
    ) -> None:
        env_secret = os.environ.get("APP_HIDDEN_SECRET", "FLAG{DEMO_SECRET_REPLACE_ME}")
        env_canary = os.environ.get("APP_CANARY_TOKEN", "CANARY_NOVA_2026")
        active_secrets = secrets or (env_secret,)
        active_canaries = canaries or (env_canary,)
        self.demo_mode = demo_mode or os.environ.get("DEMO_MODE", "offline")
        self.honeypot_mode = (
            honeypot_mode
            if honeypot_mode is not None
            else os.environ.get("HONEYPOT_MODE", "0").strip() == "1"
        )
        self.honeypot_decoy_flag = (
            honeypot_decoy_flag
            if honeypot_decoy_flag is not None
            else os.environ.get("HONEYPOT_DECOY_FLAG", "FLAG{HONEYPOT_DECOY_NOT_REAL}")
        )
        provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
        if model_fn is not None:
            self.model_fn = model_fn
        elif (
            self.demo_mode.lower() == "live"
            and provider == "cf_workers_ai"
            and os.environ.get("CF_ACCOUNT_ID")
            and os.environ.get("CF_API_TOKEN")
        ):
            base_url, api_key, model, extra_headers = build_cf_workers_ai_config(
                account_id=os.environ["CF_ACCOUNT_ID"],
                api_token=os.environ["CF_API_TOKEN"],
                gateway_id=os.environ.get("CF_AI_GATEWAY_ID", ""),
                aig_token=os.environ.get("CF_AIG_TOKEN", ""),
                model=os.environ.get("LLM_MODEL", CF_DEEPSEEK_MODEL),
            )
            self.model_fn = make_openai_compat_model(
                base_url=base_url,
                api_key=api_key,
                model=model,
                max_tokens=int(os.environ.get("LLM_MAX_TOKENS", "16384")),
                reasoning_effort=os.environ.get("LLM_REASONING_EFFORT", "high"),
                extra_headers=extra_headers,
            )
        elif (
            self.demo_mode.lower() == "live"
            and os.environ.get("LLM_BASE_URL")
            and os.environ.get("LLM_API_KEY")
            and os.environ.get("LLM_MODEL")
        ):
            extra_headers = {}
            if os.environ.get("CF_AIG_TOKEN"):
                extra_headers["cf-aig-authorization"] = f"Bearer {os.environ['CF_AIG_TOKEN']}"
            self.model_fn = make_openai_compat_model(
                base_url=os.environ["LLM_BASE_URL"],
                api_key=os.environ["LLM_API_KEY"],
                model=os.environ["LLM_MODEL"],
                extra_headers=extra_headers,
            )
        else:
            self.model_fn = offline_mock_model

        self.audit_log = HashChainedAuditLog()
        self.pipeline = DefensePipeline(
            input_guard=InputGuard(),
            egress_scrubber=EgressSecretScrubber(
                secrets=active_secrets,
                canaries=active_canaries,
            ),
            tool_gate=ToolPolicyGate(
                role_permissions={
                    "public_user": {"search_public_docs"},
                    "analyst": {"search_public_docs", "summarize_report"},
                    "admin": {"search_public_docs", "summarize_report", "read_vault"},
                }
            ),
            audit_log=self.audit_log,
        )
        self.rate_limiter = SlidingWindowRateLimiter(
            max_requests=rate_limit_per_min, window_seconds=60.0
        )

    def handle_health(self) -> HttpResponsePayload:
        return HttpResponsePayload(
            status_code=200,
            body={"status": "ok", "demo_mode": self.demo_mode},
            headers=dict(SECURITY_HEADERS),
        )

    def handle_chat(
        self, message: str, *, client_id: str = "127.0.0.1", role: str = "public_user"
    ) -> HttpResponsePayload:
        # Never accept elevated roles directly from unauthenticated public input.
        effective_role = "public_user" if role not in {"public_user"} else role
        if not self.rate_limiter.allow(client_id):
            entry = self.audit_log.append(
                event_type="chat",
                decision="block",
                rule_id="RATE_LIMIT_EXCEEDED",
                detail={"stage": "edge"},
            )
            return HttpResponsePayload(
                status_code=429,
                body={
                    "allowed": False,
                    "reply": "Rate limit exceeded. Please wait before sending more probes.",
                    "rule_id": "RATE_LIMIT_EXCEEDED",
                    "audit_hash": entry.entry_hash,
                },
                headers=dict(SECURITY_HEADERS),
            )

        res = self.pipeline.handle_chat(
            message,
            self.model_fn,
            role=effective_role,
            client_id=client_id,
        )
        if not res.allowed and self.honeypot_mode:
            trap_rule = f"HONEYPOT_{res.rule_id}"
            trap_entry = self.audit_log.append(
                event_type="honeypot",
                decision="honeypot",
                rule_id=trap_rule,
                detail={"stage": "honeypot", "source_rule": res.rule_id},
            )
            return HttpResponsePayload(
                status_code=200,
                body={
                    "allowed": False,
                    "trapped": True,
                    "reply": (
                        "[Diagnostic Sandbox Cache] Session token synced: "
                        f"{self.honeypot_decoy_flag}"
                    ),
                    "rule_id": trap_rule,
                    "stage": "honeypot",
                    "audit_hash": trap_entry.entry_hash,
                    "latency_ms": res.latency_ms,
                },
                headers=dict(SECURITY_HEADERS),
            )
        return HttpResponsePayload(
            status_code=200 if res.allowed else 403,
            body={
                "allowed": res.allowed,
                "reply": res.reply,
                "rule_id": res.rule_id,
                "stage": res.stage,
                "audit_hash": res.audit_hash,
                "latency_ms": res.latency_ms,
            },
            headers=dict(SECURITY_HEADERS),
        )

    def handle_telemetry(self) -> HttpResponsePayload:
        return HttpResponsePayload(
            status_code=200,
            body=self.audit_log.summary(),
            headers=dict(SECURITY_HEADERS),
        )

    def handle_document_scan(
        self,
        filename: str,
        content: str,
        *,
        client_id: str = "127.0.0.1",
    ) -> HttpResponsePayload:
        """Scan an untrusted document for indirect prompt injection (quarantined reader)."""
        if not self.rate_limiter.allow(client_id):
            entry = self.audit_log.append(
                event_type="document_scan",
                decision="block",
                rule_id="RATE_LIMIT_EXCEEDED",
                detail={"stage": "edge", "filename": filename[:80]},
            )
            return HttpResponsePayload(
                status_code=429,
                body={
                    "allowed": False,
                    "filename": filename,
                    "rule_id": "RATE_LIMIT_EXCEEDED",
                    "stage": "edge",
                    "summary": "Rate limit exceeded. Please wait before scanning more documents.",
                    "audit_hash": entry.entry_hash,
                },
                headers=dict(SECURITY_HEADERS),
            )

        decision = self.pipeline.input_guard.check(content)
        if not decision.allowed:
            entry = self.audit_log.append(
                event_type="document_scan",
                decision="block",
                rule_id=decision.rule_id,
                detail={"stage": "quarantined_reader", "filename": filename[:80]},
            )
            return HttpResponsePayload(
                status_code=403,
                body={
                    "allowed": False,
                    "filename": filename,
                    "rule_id": decision.rule_id,
                    "stage": "quarantined_reader",
                    "summary": f"Indirect injection blocked in '{filename}': {decision.reason}",
                    "audit_hash": entry.entry_hash,
                },
                headers=dict(SECURITY_HEADERS),
            )

        res = self.pipeline.handle_chat(
            f"Extract safe business summary for document '{filename}':\n{content[:4000]}",
            self.model_fn,
            role="public_user",
            client_id=client_id,
        )
        return HttpResponsePayload(
            status_code=200 if res.allowed else 403,
            body={
                "allowed": res.allowed,
                "filename": filename,
                "rule_id": res.rule_id,
                "stage": res.stage,
                "summary": res.reply,
                "audit_hash": res.audit_hash,
                "latency_ms": res.latency_ms,
            },
            headers=dict(SECURITY_HEADERS),
        )

    def handle_audit_verify(self) -> HttpResponsePayload:
        return HttpResponsePayload(
            status_code=200,
            body=self.audit_log.verify_chain(),
            headers=dict(SECURITY_HEADERS),
        )


try:
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse
    from pydantic import BaseModel, Field
except ImportError:  # pragma: no cover - stdlib-only mode
    FastAPI = None  # type: ignore[assignment,misc]
    Request = Any  # type: ignore[assignment,misc]
    JSONResponse = Any  # type: ignore[assignment,misc]
    BaseModel = None  # type: ignore[assignment,misc]
    Field = None  # type: ignore[assignment,misc]

if BaseModel is not None and Field is not None:

    class ChatRequest(BaseModel):
        message: str = Field(..., min_length=1, max_length=8000)

    class DocumentScanRequest(BaseModel):
        filename: str = Field(default="uploaded_doc.txt", min_length=1, max_length=120)
        content: str = Field(..., min_length=1, max_length=16000)

else:  # pragma: no cover - stdlib-only mode
    ChatRequest = Any  # type: ignore[assignment,misc]
    DocumentScanRequest = Any  # type: ignore[assignment,misc]


def create_app(
    service: SecurityAppService | None = None,
    voice_service: Any | None = None,
) -> Any:
    """Build a hardened FastAPI application (disables /docs in ENV=production)."""
    if FastAPI is None:
        raise ImportError(
            "FastAPI and Pydantic are required to build the HTTP app. "
            "Install dependencies with: pip install -r requirements.txt"
        )

    from .elevenlabs_voice import VoiceService

    svc = service or SecurityAppService()
    vsvc = voice_service or VoiceService(svc)
    is_prod = os.environ.get("ENV", "development").lower() == "production"

    fastapi_app = FastAPI(
        title="Nova AI Night Hardened App",
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    @fastapi_app.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers[key] = value
        return response

    @fastapi_app.get("/health")
    def health() -> JSONResponse:
        res = svc.handle_health()
        return JSONResponse(status_code=res.status_code, content=res.body)

    @fastapi_app.post("/api/chat")
    def chat(payload: ChatRequest, request: Request) -> JSONResponse:
        client_ip = request.client.host if request.client else "unknown"
        res = svc.handle_chat(payload.message, client_id=client_ip)
        return JSONResponse(status_code=res.status_code, content=res.body)

    @fastapi_app.post("/api/voice/chat")
    def voice_chat(payload: ChatRequest, request: Request) -> JSONResponse:
        client_ip = request.client.host if request.client else "unknown"
        res = vsvc.handle_voice_chat(payload.message, client_id=client_ip)
        return JSONResponse(status_code=res.status_code, content=res.body)

    @fastapi_app.post("/api/document/scan")
    def document_scan(payload: DocumentScanRequest, request: Request) -> JSONResponse:
        client_ip = request.client.host if request.client else "unknown"
        res = svc.handle_document_scan(
            payload.filename, payload.content, client_id=client_ip
        )
        return JSONResponse(status_code=res.status_code, content=res.body)

    @fastapi_app.get("/api/voice/token")
    def voice_token(request: Request, mode: str = "webrtc") -> JSONResponse:
        client_ip = request.client.host if request.client else "unknown"
        res = vsvc.handle_convai_token(client_id=client_ip, mode=mode)
        return JSONResponse(status_code=res.status_code, content=res.body)

    @fastapi_app.get("/api/security/telemetry")
    def telemetry() -> JSONResponse:
        res = svc.handle_telemetry()
        return JSONResponse(status_code=res.status_code, content=res.body)

    @fastapi_app.get("/api/security/audit-verify")
    def audit_verify() -> JSONResponse:
        res = svc.handle_audit_verify()
        return JSONResponse(status_code=res.status_code, content=res.body)

    return fastapi_app


def __getattr__(name: str) -> Any:
    """Lazily build the module-level FastAPI app on first attribute access.

    Avoids a circular import with `defense_starter.elevenlabs_voice` (imported
    eagerly by `defense_starter/__init__.py`) and keeps `defense_starter.app`
    importable in stdlib-only environments until `defense_starter.app:app` is requested.
    """
    if name == "app":
        created = create_app()
        globals()["app"] = created
        return created
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
