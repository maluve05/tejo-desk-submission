"""Web routes for staff: the inbox, fund limits, earnings notes and the briefing.

Also the client's "Ask my adviser" button.

Who the user is always comes from the login session. Nothing in a web address or a
request body can change that: the body is only ever read for one named text.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from .auth import UserSession
from .briefing import Briefing
from .earnings import EarningsNotes
from .inbox import Inbox, InboxError
from .limits import LimitsService

# 4,000 characters fit easily, even if every one is written as a JSON escape.
MAX_BODY_BYTES = 64 * 1024


def build_staff_router(
    *,
    inbox: Inbox,
    require_roles: Callable[..., Callable[..., UserSession]],
    limits: LimitsService | None = None,
    earnings: EarningsNotes | None = None,
    briefing: Briefing | None = None,
    on_handoff: Callable[[str], None] | None = None,
) -> APIRouter:
    """Make the router. Fails straight away if there is no working login check.

    Without `limits`, `earnings` or `briefing`, those routes do not exist.
    """
    staff = _login_check(require_roles, "adviser", "partner")
    client = _login_check(require_roles, "client")
    limits_staff = _login_check(require_roles, "cio", "compliance")
    analysts = _login_check(require_roles, "analyst", "cio")
    router = APIRouter()

    @router.get("/api/staff/inbox")
    def list_inbox(status: str = "open", user: UserSession = Depends(staff)) -> JSONResponse:
        """All messages this person may see. Never waits for the AI."""
        return _answer(
            lambda: {"items": inbox.list_items(user, status), "stats": inbox.stats(user)}
        )

    @router.get("/api/staff/inbox/{item_id}")
    def open_message(item_id: str, user: UserSession = Depends(staff)) -> JSONResponse:
        """One message. The first time, this writes its AI draft, so it can take seconds."""
        return _answer(lambda: inbox.get_item(user, item_id))

    @router.post("/api/staff/inbox/{item_id}/approve")
    async def approve(
        item_id: str, request: Request, user: UserSession = Depends(staff),
        _: None = Depends(needs_csrf_header)
    ) -> JSONResponse:
        """Show the reply in the client's chat. Nothing reaches a client without this."""
        text = await _text_from(request)
        return _answer(lambda: inbox.approve(user, item_id, text))

    @router.post("/api/client/handoff")
    async def ask_my_adviser(
        request: Request, user: UserSession = Depends(client),
        _: None = Depends(needs_csrf_header)
    ) -> JSONResponse:
        """The "Ask my adviser" button, for messages the keyword rules do not catch."""
        text = await _text_from(request)

        def _handoff() -> dict[str, Any]:
            result = inbox.add_handoff(user.client_id, text, user.thread_id)
            if on_handoff is not None and user.client_id:
                on_handoff(user.thread)
            return result

        return _answer(_handoff)

    if limits is not None:

        @router.get("/api/staff/limits")
        def fund_limits(_user: UserSession = Depends(limits_staff)) -> JSONResponse:
            """Both funds against their limits, on 30 November and at the latest prices."""
            return _answer(limits.limits)

    if earnings is not None:

        @router.post("/api/analyst/earnings-note")
        async def earnings_note(
            request: Request, user: UserSession = Depends(analysts),
            _: None = Depends(needs_csrf_header)
        ) -> JSONResponse:
            """Draft a note on a company's latest call. This can take up to a minute."""
            company = await _text_from(request, "equibles_id")
            # In a worker thread, so that nobody else has to wait for the AI.
            return await run_in_threadpool(_answer, lambda: earnings.create(user, company))

        @router.post("/api/analyst/earnings-note/{note_id}/approve")
        async def approve_note(
            note_id: str, request: Request, user: UserSession = Depends(analysts),
            _: None = Depends(needs_csrf_header)
        ) -> JSONResponse:
            """Approve the final text. Records who did it and when."""
            text = await _text_from(request)
            return _answer(lambda: earnings.approve(user, note_id, text))

    if briefing is not None:

        @router.get("/api/analyst/briefing")
        def morning_briefing(
            refresh: str = "0", user: UserSession = Depends(analysts)
        ) -> JSONResponse:
            """Markets, our movers, currencies and coming results. No client or trade data."""
            return _answer(lambda: briefing.get(user, refresh == "1"))

    return router


def _login_check(require_roles: Any, *roles: str) -> Callable[..., UserSession]:
    # Depends(None) would silently skip the login check, so check before using it.
    check = require_roles(*roles) if callable(require_roles) else None
    if not callable(check):
        raise ValueError("build_staff_router needs a working require_roles login check")
    return check


def needs_csrf_header(request: Request) -> None:
    """Another website cannot send this header, so it cannot act for a logged-in person."""
    if request.headers.get("x-tejo-csrf") != "1":
        raise HTTPException(403, "The X-Tejo-CSRF header is missing")


def _answer(action: Callable[[], dict[str, Any]]) -> JSONResponse:
    try:
        status, content = 200, action()
    except InboxError as exc:
        status, content = exc.status_code, {"error": exc.message}
    # Client data must not stay in a browser or proxy cache.
    return JSONResponse(content, status_code=status, headers={"Cache-Control": "no-store"})


async def _text_from(request: Request, name: str = "text") -> Any:
    """One field of a JSON body, or None. Whoever uses it refuses anything but text."""
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            return None
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return None
    return data.get(name) if isinstance(data, dict) else None
