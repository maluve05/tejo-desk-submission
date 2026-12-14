"""Session authentication and role-based access control for Tejo Desk AI."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from fastapi import HTTPException, Request, Response

SESSION_COOKIE_NAME = "tejo_session"
SESSION_TTL_SECONDS = 12 * 3600
MAX_SESSIONS = 2000
GUEST_ACCOUNT = "pc-001"


@dataclass(frozen=True)
class AccountSpec:
    username: str
    name: str
    role: str
    language: str
    pages: tuple[str, ...]
    env_var: str
    client_id: str | None = None
    adviser_name: str | None = None


ACCOUNT_SPECS: tuple[AccountSpec, ...] = (
    AccountSpec(
        username="PC-001",
        name="Alexandre Simões Cruz",
        role="client",
        language="PT",
        pages=("chat",),
        env_var="AUTH_PASS_PC001",
        client_id="PC-001",
    ),
    AccountSpec(
        username="PC-024",
        name="Client PC-024",
        role="client",
        language="EN",
        pages=("chat",),
        env_var="AUTH_PASS_PC024",
        client_id="PC-024",
    ),
    AccountSpec(
        username="nuno",
        name="Nuno Fragoso",
        role="adviser",
        language="PT",
        pages=("inbox",),
        env_var="AUTH_PASS_NUNO",
        adviser_name="Nuno Fragoso",
    ),
    AccountSpec(
        username="catarina",
        name="Catarina Moura",
        role="adviser",
        language="PT",
        pages=("inbox",),
        env_var="AUTH_PASS_CATARINA",
        adviser_name="Catarina Moura",
    ),
    AccountSpec(
        username="luisa",
        name="Luísa Cardoso Reis",
        role="partner",
        language="PT",
        pages=("inbox",),
        env_var="AUTH_PASS_LUISA",
    ),
    AccountSpec(
        username="marta",
        name="Marta Sequeira",
        role="analyst",
        language="EN",
        pages=("earnings", "briefing"),
        env_var="AUTH_PASS_MARTA",
    ),
    AccountSpec(
        username="henrique",
        name="Henrique Vasconcelos",
        role="cio",
        language="EN",
        pages=("earnings", "briefing", "limits"),
        env_var="AUTH_PASS_HENRIQUE",
    ),
    AccountSpec(
        username="anarita",
        name="Ana Rita Gaspar",
        role="compliance",
        language="EN",
        pages=("limits", "compliance", "security"),
        env_var="AUTH_PASS_ANARITA",
    ),
)


@dataclass(frozen=True)
class UserSession:
    username: str
    name: str
    role: str
    language: str
    pages: list[str]
    client_id: str | None = None
    adviser_name: str | None = None
    # Only guests have one. It keeps their conversation private and never leaves the server.
    thread_id: str | None = field(default=None, repr=False)

    @property
    def thread(self) -> str:
        """The key of this person's own conversation."""
        return self.thread_id or self.client_id or self.username

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "username": self.username,
            "name": self.name,
            "role": self.role,
            "language": self.language,
            "pages": list(self.pages),
        }


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)


class AuthManager:
    """In-memory PBKDF2-hashed account directory and signed HttpOnly session store."""

    def __init__(self, client_names: dict[str, str] | None = None) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, tuple[float, UserSession]] = {}
        # Called with the thread_id of a guest whose session has ended.
        self.on_guest_end: Callable[[str], None] | None = None
        self._secret = (
            os.environ.get("SESSION_SECRET", "").strip()
            or secrets.token_hex(32)
        ).encode("utf-8")
        self._accounts: dict[str, tuple[AccountSpec, bytes, bytes]] = {}
        self._aliases: dict[str, str] = {}

        names_map = client_names or {}
        for spec in ACCOUNT_SPECS:
            raw_pw = os.environ.get(spec.env_var, "").strip()
            if not raw_pw:
                raw_pw = secrets.token_urlsafe(18)
            salt = secrets.token_bytes(16)
            digest = _hash_password(raw_pw, salt)
            resolved_name = (
                names_map.get(spec.client_id, spec.name)
                if spec.client_id
                else spec.name
            )
            resolved = AccountSpec(
                username=spec.username,
                name=resolved_name,
                role=spec.role,
                language=spec.language,
                pages=spec.pages,
                env_var=spec.env_var,
                client_id=spec.client_id,
                adviser_name=spec.adviser_name,
            )
            key = spec.username.lower()
            self._accounts[key] = (resolved, salt, digest)
            self._aliases[key] = key
            self._aliases[resolved_name.lower()] = key

    def authenticate(self, username: str, password: str) -> UserSession | None:
        lookup = self._aliases.get((username or "").strip().lower())
        if not lookup or not password:
            # Constant-time dummy work so invalid usernames don't leak timing
            _hash_password(password or "dummy", b"\x00" * 16)
            return None
        spec, salt, expected_digest = self._accounts[lookup]
        candidate = _hash_password(password, salt)
        if not hmac.compare_digest(candidate, expected_digest):
            return None
        return UserSession(
            username=spec.username,
            name=spec.name,
            role=spec.role,
            language=spec.language,
            pages=list(spec.pages),
            client_id=spec.client_id,
            adviser_name=spec.adviser_name,
        )

    def new_guest(self) -> UserSession:
        """A visitor without a password: sees the demo client, in a conversation of their own."""
        spec = self._accounts[GUEST_ACCOUNT][0]
        return UserSession(
            username=spec.username,
            name=spec.name,
            role="client",
            language=spec.language,
            pages=["chat"],
            client_id=spec.client_id,
            thread_id=f"guest-{secrets.token_urlsafe(18)}",
        )

    def _ended(self, users: list[UserSession]) -> None:
        for user in users:
            if user.thread_id and self.on_guest_end is not None:
                self.on_guest_end(user.thread_id)

    def _sign_token(self, token_id: str) -> str:
        sig = hmac.new(self._secret, token_id.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{token_id}.{sig}"

    def _verify_cookie(self, cookie_val: str) -> str | None:
        if not cookie_val or "." not in cookie_val:
            return None
        token_id, sig = cookie_val.rsplit(".", 1)
        if not token_id or not token_id.isascii() or not sig.isascii():
            return None
        expected = hmac.new(self._secret, token_id.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        return token_id

    def create_session(self, user: UserSession) -> str:
        """Start a session. A full store drops the oldest guest first.

        A guest never pushes out anyone else: without a guest to drop, this raises a 503.
        """
        token_id = secrets.token_urlsafe(24)
        now = time.time()
        exp = now + SESSION_TTL_SECONDS
        ended: list[UserSession] = []
        full = False
        with self._lock:
            expired = [tid for tid, (t_exp, _) in self._sessions.items() if t_exp < now]
            for tid in expired:
                ended.append(self._sessions.pop(tid)[1])
            while len(self._sessions) >= MAX_SESSIONS:
                oldest_tid = next((t for t, (_, u) in self._sessions.items() if u.thread_id), None)
                if oldest_tid is None and user.thread_id:
                    full = True
                    break
                ended.append(self._sessions.pop(oldest_tid or next(iter(self._sessions)))[1])
            if not full:
                self._sessions[token_id] = (exp, user)
        self._ended(ended)
        if full:
            raise HTTPException(status_code=503, detail="Too many visitors; please try again later.")
        return self._sign_token(token_id)

    def resolve_session(self, cookie_val: str | None) -> UserSession | None:
        if not cookie_val:
            return None
        token_id = self._verify_cookie(cookie_val)
        if not token_id:
            return None
        now = time.time()
        with self._lock:
            item = self._sessions.get(token_id)
            if not item:
                return None
            exp, user = item
            if exp >= now:
                return user
            self._sessions.pop(token_id, None)
        self._ended([user])
        return None

    def destroy_session(self, cookie_val: str | None) -> None:
        if not cookie_val:
            return
        token_id = self._verify_cookie(cookie_val)
        if token_id:
            with self._lock:
                item = self._sessions.pop(token_id, None)
            if item:
                self._ended([item[1]])

    @staticmethod
    def set_session_cookie(
        response: Response, signed_token: str, *, force_secure: bool = False
    ) -> None:
        is_prod = os.environ.get("ENV", "development").strip().lower() == "production"
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=signed_token,
            httponly=True,
            samesite="lax",
            secure=is_prod or force_secure,
            max_age=SESSION_TTL_SECONDS,
            path="/",
        )

    @staticmethod
    def clear_session_cookie(response: Response) -> None:
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def get_current_user(request: Request) -> UserSession:
    auth_mgr: AuthManager = request.app.state.auth_manager
    cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
    user = auth_mgr.resolve_session(cookie_val)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


def require_roles(*allowed_roles: str) -> Callable[[Request], UserSession]:
    allowed = set(allowed_roles)

    def _dep(request: Request) -> UserSession:
        user = get_current_user(request)
        if user.role not in allowed:
            raise HTTPException(status_code=403, detail="Forbidden for your role")
        return user

    return _dep
