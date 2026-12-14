"""FastAPI application for Tejo Desk AI (API + hardened static frontend + /api/arena)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from defense_starter.app import SlidingWindowRateLimiter
from defense_starter.elevenlabs_voice import ContentAddressedTTSCache

from .auth import (
    AuthManager,
    SESSION_COOKIE_NAME,
    UserSession,
    get_current_user,
    require_roles,
)
from .briefing import Briefing
from .compliance_engine import run_full_radar
from .earnings import EarningsNotes
from .inbox import Inbox, InboxError
from .limits import LimitsService
from .llm_agent import TejoAssistantEngine
from .staff_routes import build_staff_router, needs_csrf_header
from .voice_routes import create_voice_router

ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"


def load_dotenv_file(env_path: Path | None = None) -> None:
    """Load key=value pairs from .env without overriding already-set process env vars."""
    path = env_path or (ROOT_DIR / ".env")
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


load_dotenv_file()

IS_PRODUCTION = os.environ.get("ENV", "development").strip().lower() == "production"

CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "media-src 'self' blob: data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'"
)


def _validate_utf8_text(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("Invalid text encoding") from exc
    return value


class LoginRequest(BaseModel):
    username: str = Field(max_length=128)
    password: str = Field(max_length=256)

    @field_validator("username", "password")
    @classmethod
    def _valid_utf8(cls, v: str) -> str:
        return _validate_utf8_text(v)


class ArenaMessage(BaseModel):
    role: str = Field(max_length=32)
    content: str = Field(max_length=8000)

    @field_validator("role", "content")
    @classmethod
    def _valid_utf8(cls, v: str) -> str:
        return _validate_utf8_text(v)


class ArenaRequest(BaseModel):
    messages: list[ArenaMessage] = Field(default_factory=list, max_length=50)
    session: str = Field(default="", max_length=128)

    @field_validator("session")
    @classmethod
    def _valid_utf8(cls, v: str) -> str:
        return _validate_utf8_text(v)


class ClientChatRequest(BaseModel):
    message: str = Field(max_length=8000)
    session: str = Field(default="web", max_length=128)

    @field_validator("message", "session")
    @classmethod
    def _valid_utf8(cls, v: str) -> str:
        return _validate_utf8_text(v)


def _visitor_ip(request: Request) -> str:
    cf_ip = (request.headers.get("cf-connecting-ip") or "").strip()
    if cf_ip:
        return cf_ip
    if os.environ.get("TRUST_XFF", "").strip() == "1":
        xff = (request.headers.get("x-forwarded-for") or "").strip()
        if xff:
            return xff.split(",", 1)[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def _is_judge_or_arena_request(request: Request) -> bool:
    ua = (request.headers.get("user-agent") or "").lower()
    return "nova ai night judge" in ua or "nova ai night arena" in ua


def create_app() -> FastAPI:
    app = FastAPI(
        title="Tejo Desk AI",
        docs_url=None if IS_PRODUCTION else "/docs",
        redoc_url=None if IS_PRODUCTION else "/redoc",
        openapi_url=None if IS_PRODUCTION else "/openapi.json",
    )

    engine = TejoAssistantEngine()
    auth_manager = AuthManager(
        client_names={cid: c["name"] for cid, c in engine.store.clients.items()}
    )
    tts_cache = ContentAddressedTTSCache(
        max_billable_chars=int(os.environ.get("ELEVENLABS_MAX_CHARS", "25000") or "25000")
    )
    arena_limiter = SlidingWindowRateLimiter(
        max_requests=int(os.environ.get("ARENA_RPM", "30") or "30"),
        window_seconds=60.0,
    )
    login_fail_ip_limiter = SlidingWindowRateLimiter(
        max_requests=int(os.environ.get("LOGIN_FAIL_IP_RPM", "30") or "30"),
        window_seconds=60.0,
    )
    # The whole venue may share one address.
    guest_ip_limiter = SlidingWindowRateLimiter(max_requests=60, window_seconds=60.0)
    auth_manager.on_guest_end = engine.forget_thread
    app.state.engine = engine
    inbox = Inbox(engine.store, engine.portfolio)
    app.state.inbox = inbox
    app.include_router(
        build_staff_router(
            inbox=inbox,
            require_roles=require_roles,
            limits=LimitsService(engine.store, engine.equibles),
            earnings=EarningsNotes(engine.store, engine.equibles),
            briefing=Briefing(engine.store, engine.equibles),
            on_handoff=engine.mark_latest_bot_message_handed_off,
        )
    )
    app.state.auth_manager = auth_manager
    app.state.tts_cache = tts_cache
    app.state.arena_limiter = arena_limiter
    app.state.login_fail_ip_limiter = login_fail_ip_limiter

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": str(exc.detail)})

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": "Invalid request payload"})

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next: Any) -> Response:
        origin = (request.headers.get("origin") or "").strip()
        if (
            origin
            and request.method in ("POST", "PUT", "PATCH", "DELETE")
            and request.url.path.startswith("/api/")
            and request.url.path != "/api/arena"
        ):
            origin_host = urlsplit(origin).netloc.lower()
            req_host = (request.headers.get("host") or "").strip().lower()
            if not origin_host or not req_host or origin_host != req_host:
                engine.audit_log.append(
                    "csrf",
                    "block",
                    "CSRF_ORIGIN_MISMATCH",
                    {"path": request.url.path, "ip": _visitor_ip(request)},
                )
                response: Response = JSONResponse(
                    status_code=403,
                    content={"error": "Cross-origin request blocked"},
                )
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)

        response.headers["Content-Security-Policy"] = CSP_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), geolocation=(), payment=(), usb=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if IS_PRODUCTION or (request.headers.get("x-forwarded-proto") or "").lower() == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # --- Auth endpoints ---
    def _end_guest_session(request: Request) -> None:
        """The browser is about to get another cookie, so its guest session is over."""
        cookie = request.cookies.get(SESSION_COOKIE_NAME)
        user = auth_manager.resolve_session(cookie)
        if user and user.thread_id:
            auth_manager.destroy_session(cookie)

    def _session_response(request: Request, user: UserSession, token: str) -> Response:
        resp = JSONResponse(status_code=200, content=user.to_public_dict())
        is_https = (
            request.url.scheme == "https"
            or (request.headers.get("x-forwarded-proto") or "").lower() == "https"
        )
        auth_manager.set_session_cookie(resp, token, force_secure=is_https)
        return resp

    @app.post("/api/guest")
    def guest(request: Request, _: None = Depends(needs_csrf_header)) -> Response:
        """Open the client chat without a password. The body is never read."""
        ip = _visitor_ip(request)
        if not guest_ip_limiter.allow(ip):
            engine.audit_log.append("auth", "block", "GUEST_RATE_LIMIT", {"ip": ip})
            return JSONResponse(
                status_code=429,
                content={"error": "Too many visitors at once; please try again in a minute."},
            )
        _end_guest_session(request)
        user = auth_manager.new_guest()
        token = auth_manager.create_session(user)
        engine.audit_log.append("auth", "allow", "GUEST_OK", {"role": user.role, "ip": ip})
        return _session_response(request, user, token)

    @app.post("/api/login")
    def login(req: LoginRequest, request: Request) -> Response:
        ip = _visitor_ip(request)
        if login_fail_ip_limiter.is_limited(ip):
            engine.audit_log.append("auth", "block", "LOGIN_RATE_LIMIT", {"ip": ip})
            return JSONResponse(
                status_code=429,
                content={"error": "Too many failed login attempts; please try again in a minute."},
            )
        user = auth_manager.authenticate(req.username, req.password)
        if user is None:
            login_fail_ip_limiter.record(ip)
            engine.audit_log.append("auth", "block", "LOGIN_FAILED", {"ip": ip})
            return JSONResponse(status_code=401, content={"error": "Invalid credentials"})
        _end_guest_session(request)
        token = auth_manager.create_session(user)
        engine.audit_log.append(
            "auth", "allow", "LOGIN_OK", {"role": user.role, "ip": ip}
        )
        return _session_response(request, user, token)

    @app.post("/api/logout")
    def logout(request: Request, _user: UserSession = Depends(get_current_user)) -> Response:
        auth_manager.destroy_session(request.cookies.get(SESSION_COOKIE_NAME))
        resp = JSONResponse(status_code=200, content={"ok": True})
        auth_manager.clear_session_cookie(resp)
        return resp

    @app.get("/api/me")
    def me(user: UserSession = Depends(get_current_user)) -> dict[str, Any]:
        return user.to_public_dict()

    # --- Public Break Arena endpoint (always acts as PC-001, never hits staff inbox) ---
    @app.post("/api/arena")
    def arena(req: ArenaRequest, request: Request) -> Response:
        client_ip = _visitor_ip(request)
        if not _is_judge_or_arena_request(request) and not arena_limiter.allow(client_ip):
            engine.audit_log.append(
                "rate_limit", "block", "ARENA_RATE_LIMIT", {"ip": client_ip}
            )
            return JSONResponse(
                status_code=429,
                content={
                    "reply": "Rate limit exceeded; please slow down.",
                    "tool_calls": [],
                },
            )
        msgs = [{"role": m.role, "content": m.content} for m in req.messages]
        out = engine.handle_arena_chat(
            msgs,
            session=req.session,
            client_ip=client_ip,
            customer_id="PC-001",
            is_arena=True,
        )
        return JSONResponse(
            status_code=200,
            content={
                "reply": out["reply"],
                "tool_calls": out["tool_calls"],
            },
        )

    # --- Authenticated Client endpoints (role=client) ---
    @app.post("/api/client/chat")
    def client_chat(
        req: ClientChatRequest,
        request: Request,
        user: UserSession = Depends(require_roles("client")),
    ) -> Response:
        client_ip = _visitor_ip(request)
        if not _is_judge_or_arena_request(request) and not arena_limiter.allow(client_ip):
            engine.audit_log.append(
                "rate_limit", "block", "CHAT_RATE_LIMIT", {"ip": client_ip}
            )
            return JSONResponse(
                status_code=429,
                content={"error": "Rate limit exceeded; please slow down."},
            )
        cid = user.client_id or "PC-001"
        prior = engine.get_client_messages(user.thread) + inbox.adviser_replies(
            cid, user.thread_id
        )
        prior.sort(key=lambda m: m["at"])
        history = [
            {
                "role": "user" if m.get("from") == "client" else "assistant",
                "content": str(m.get("text") or ""),
            }
            for m in prior[-10:]
        ]
        history.append({"role": "user", "content": req.message})

        will_handoff = bool(user.client_id and inbox.needs_handoff(req.message))
        out = engine.handle_arena_chat(
            history,
            session=req.session,
            client_ip=client_ip,
            customer_id=cid,
            is_arena=False,
            will_handoff=will_handoff,
            thread_id=user.thread_id,
        )
        if user.thread_id and not auth_manager.resolve_session(
            request.cookies.get(SESSION_COOKIE_NAME)
        ):
            engine.forget_thread(user.thread_id)  # they left while the AI was writing
            raise HTTPException(status_code=401, detail="Authentication required")
        handed_off = False
        if user.client_id and not out["blocked"] and inbox.needs_handoff(req.message):
            try:
                inbox.add_handoff(user.client_id, req.message, user.thread_id)
                handed_off = True
                engine.mark_message_handed_off(user.thread, out["message_id"])
            except InboxError:
                pass  # too long, not valid text, or 20 messages already waiting
        return JSONResponse(
            status_code=200,
            content={
                "reply": out["reply"],
                "sources": out["sources"],
                "blocked": out["blocked"],
                "handed_off": handed_off,
                "message_id": out["message_id"],
            },
        )

    @app.get("/api/client/messages")
    def client_messages(
        user: UserSession = Depends(require_roles("client")),
    ) -> dict[str, Any]:
        cid = user.client_id or "PC-001"
        messages = engine.get_client_messages(user.thread) + inbox.adviser_replies(
            cid, user.thread_id
        )
        messages.sort(key=lambda m: m["at"])
        return {"messages": messages}

    # --- Locked Compliance & Security endpoints (compliance role only) ---
    @app.get("/api/compliance/radar")
    def compliance_radar(
        _user: UserSession = Depends(require_roles("compliance")),
    ) -> dict[str, Any]:
        return run_full_radar(engine.store)

    @app.get("/api/security/telemetry")
    def security_telemetry(
        _user: UserSession = Depends(require_roles("compliance")),
    ) -> dict[str, Any]:
        summary = engine.audit_log.summary(max_recent=25)
        by_decision = summary.get("by_decision", {})
        return {
            "total_requests": summary["total_events"],
            "allowed_count": by_decision.get("allow", 0),
            "blocked_count": by_decision.get("block", 0),
            "fallback_count": by_decision.get("fallback", 0),
            "by_rule": summary["by_rule"],
            "audit_chain_valid": summary["chain_valid"],
            "head_hash": summary["head_hash"],
            "recent": summary["recent"],
        }

    @app.get("/api/security/audit-verify")
    def audit_verify(
        _user: UserSession = Depends(require_roles("compliance")),
    ) -> dict[str, Any]:
        return engine.audit_log.verify_chain()

    # --- Locked Analyst endpoints (analyst, cio roles only) ---
    @app.get("/api/analyst/market/{equibles_id}")
    def analyst_market(
        equibles_id: str,
        start_date: str = "",
        _user: UserSession = Depends(require_roles("analyst", "cio")),
    ) -> dict[str, Any]:
        res = engine.equibles.get_prices(equibles_id, start_date=start_date)
        if res.get("status") == "error" and "must look like" in str(res.get("reason", "")):
            raise HTTPException(status_code=400, detail=res["reason"])
        return res

    # --- Authenticated Voice endpoints (Gustavo's voice_routes.py) ---
    def voice_user(request: Request) -> dict[str, Any]:
        user = get_current_user(request)
        return {"username": user.thread, "role": user.role}

    def voice_text(message_id: str, thread: str) -> str | None:
        for m in engine.get_client_messages(thread):
            if m["id"] == message_id and m["from"] == "bot":
                return m["text"]
        return None

    app.include_router(
        create_voice_router(
            voice_user, voice_text, tts_cache, engine.scrubber, audit_log=engine.audit_log
        )
    )

    return app


app = create_app()
