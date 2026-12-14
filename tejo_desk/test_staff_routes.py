"""Package 3: staff API, tested with real logins through the real server app."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from tejo_desk.ai_client import AIResult
from tejo_desk.auth import ACCOUNT_SPECS, require_roles
from tejo_desk.briefing import Briefing
from tejo_desk.earnings import EarningsNotes
from tejo_desk.equibles_client import Price, Prices
from tejo_desk.inbox import Inbox
from tejo_desk.limits import LimitsService
from tejo_desk.server import create_app
from tejo_desk.staff_routes import MAX_BODY_BYTES, build_staff_router

INBOX = "/api/staff/inbox"
HANDOFF = "/api/client/handoff"
LIMITS = "/api/staff/limits"
NOTE = "/api/analyst/earnings-note"
BRIEFING = "/api/analyst/briefing"
MESSAGE_FIELDS = {
    "id", "client_id", "client_name", "adviser", "channel", "language", "received_at",
    "text", "topic", "urgency", "reasons", "draft", "sources", "status",
}  # fmt: skip


def fake_latest_prices(ids):
    """Every stock costs EUR 10, except Nestlé, which Equibles does not have."""
    source = {"kind": "equibles", "label": "Equibles /v1/prices/latest", "date": "2026-12-11"}
    ids = set(ids)
    return Prices(
        {i: Price(i, 10, 10, "EUR", "2026-12-11", 10, 10, source) for i in ids - {"XSWX:NESN"}},
        {"XSWX:NESN": "Equibles has no price for this stock"},
    )


@pytest.fixture()
def site(monkeypatch):
    """The real app, plus one logged-in browser per account."""
    monkeypatch.setenv("DEMO_MODE", "offline")
    for spec in ACCOUNT_SPECS:
        monkeypatch.setenv(spec.env_var, f"test-{spec.username}")
    app = create_app()
    engine = app.state.engine
    # Never the internet, and never this computer's saved prices.
    monkeypatch.setattr(engine.equibles, "latest_prices", fake_latest_prices)
    inbox = getattr(app.state, "inbox", None)
    monkeypatch.setattr(
        engine.equibles,
        "get_earnings_calls",
        lambda _id: {"status": "ok", "data": {"data": []}},
    )
    for name in ("get_index_levels", "get_prices", "get_exchange_rates"):
        monkeypatch.setattr(
            engine.equibles, name, lambda *_: {"status": "error", "reason": "Equibles HTTP 500"}
        )
    paths = {getattr(r, "path", "") for r in app.routes}
    if inbox is None or not {LIMITS, NOTE, BRIEFING} <= paths:
        # Until server.py mounts the whole router itself.
        inbox = inbox or Inbox(engine.store, engine.portfolio)
        limits = LimitsService(engine.store, engine.equibles)
        app.include_router(
            build_staff_router(
                inbox=inbox,
                require_roles=require_roles,
                limits=limits,
                earnings=EarningsNotes(engine.store, engine.equibles),
                briefing=Briefing(engine.store, engine.equibles),
            )
        )

    def log_in(username: str) -> TestClient:
        browser = TestClient(app, headers={"X-Tejo-CSRF": "1"})
        answer = browser.post(
            "/api/login", json={"username": username, "password": f"test-{username}"}
        )
        assert answer.status_code == 200
        return browser

    return SimpleNamespace(app=app, inbox=inbox, log_in=log_in, visitor=TestClient(app))


def assert_error(answer, status: int) -> str:
    assert answer.status_code == status, answer.text
    assert set(answer.json()) == {"error"}
    return answer.json()["error"]


def requests_to_every_route(browser):
    yield browser.get(INBOX)
    yield browser.get(f"{INBOX}/M-0177")
    yield browser.post(f"{INBOX}/M-0177/approve", json={"text": "Hello"})


# ---- Who may do what ------------------------------------------------------


def test_not_logged_in_is_refused(site):
    for answer in requests_to_every_route(site.visitor):
        assert_error(answer, 401)
    assert_error(site.visitor.post(HANDOFF, json={"text": "Hello"}), 401)
    forged = TestClient(site.app, cookies={"tejo_session": "abc.def"})
    assert_error(forged.get(INBOX), 401)


@pytest.mark.parametrize("username", ["PC-001", "PC-024", "marta", "henrique", "anarita"])
def test_clients_and_other_staff_cannot_open_the_inbox(site, username):
    for answer in requests_to_every_route(site.log_in(username)):
        assert_error(answer, 403)
    assert site.inbox.adviser_replies("PC-024") == []


@pytest.mark.parametrize(
    "username", ["nuno", "catarina", "luisa", "marta", "henrique", "anarita"]
)
def test_staff_cannot_use_the_client_button(site, username):
    assert_error(site.log_in(username).post(HANDOFF, json={"text": "Hello"}), 403)


def test_access_ends_at_logout(site):
    nuno = site.log_in("nuno")
    assert nuno.get(INBOX).status_code == 200
    nuno.post("/api/logout")
    assert_error(nuno.get(INBOX), 401)


def test_each_person_gets_their_own_list(site):
    for username, count in (("nuno", 55), ("catarina", 26), ("luisa", 82)):
        data = site.log_in(username).get(INBOX).json()
        assert len(data["items"]) == data["stats"]["open"] == count
    nuno = site.log_in("nuno").get(INBOX).json()
    assert {i["adviser"] for i in nuno["items"]} == {"Nuno Fragoso"}


def test_nuno_cannot_see_or_approve_catarinas_messages(site):
    nuno = site.log_in("nuno")
    for item_id in ("M-0177", "M-9999"):  # Catarina's, and one that does not exist
        assert assert_error(nuno.get(f"{INBOX}/{item_id}"), 404) == "Message not found"
        answer = nuno.post(f"{INBOX}/{item_id}/approve", json={"text": "Hello"})
        assert assert_error(answer, 404) == "Message not found"
    assert site.inbox.adviser_replies("PC-024") == []
    assert site.log_in("catarina").get(f"{INBOX}/M-0177").json()["status"] == "open"


def test_names_in_the_request_change_nothing(site):
    lies = {
        "text": "Hello",
        "client_id": "PC-024",
        "user": "catarina",
        "adviser": "Catarina Moura",
        "adviser_name": "Catarina Moura",
        "role": "partner",
    }
    nuno = site.log_in("nuno")
    assert_error(nuno.post(f"{INBOX}/M-0177/approve", json=lies), 404)
    assert len(nuno.get(INBOX, params=lies).json()["items"]) == 55
    # A client who sends someone else's id still writes as themselves.
    answer = site.log_in("PC-001").post(HANDOFF, json=lies, params=lies)
    item = site.log_in("catarina").get(f"{INBOX}/{answer.json()['id']}").json()
    assert item["client_id"] == "PC-001"


# ---- Shapes ---------------------------------------------------------------


def test_list_has_the_agreed_shape_and_never_calls_the_ai(site):
    calls = []
    site.inbox._ask = lambda messages: calls.append(messages)
    answer = site.log_in("luisa").get(INBOX)
    assert answer.headers["cache-control"] == "no-store"
    data = answer.json()
    assert set(data) == {"items", "stats"}
    for item in data["items"]:
        assert MESSAGE_FIELDS <= set(item)
    assert {"open", "before_median_reply_hours", "after_median_reply_minutes"} <= set(
        data["stats"]
    )
    assert data["stats"]["before_median_reply_hours"] == 48.95
    assert calls == []


def test_opening_one_message_writes_its_ai_draft_once(site):
    calls = []

    def fake_ai(messages):
        calls.append(messages)
        draft = "I have your request to meet. I will call you to agree a time."
        return AIResult(True, text=json.dumps({"topic": "meeting", "draft": draft}))

    site.inbox._ask = fake_ai
    nuno = site.log_in("nuno")
    for _ in range(2):
        item = nuno.get(f"{INBOX}/M-0291").json()
        assert item["draft_source"] == "ai" and "agree a time" in item["draft"]
        assert MESSAGE_FIELDS <= set(item)
    assert len(calls) == 1


def test_status_filter(site):
    nuno = site.log_in("nuno")
    nuno.post(f"{INBOX}/M-0291/approve", json={"text": "See you soon"})
    for status, count in (("open", 54), ("approved", 1), ("all", 55)):
        answer = nuno.get(INBOX, params={"status": status})
        assert len(answer.json()["items"]) == count
    assert_error(nuno.get(INBOX, params={"status": "secret"}), 400)


# ---- Approving ------------------------------------------------------------


def test_approved_reply_reaches_only_that_client(site):
    catarina = site.log_in("catarina")
    answer = catarina.post(f"{INBOX}/M-0177/approve", json={"text": "Vou ligar-lhe."})
    assert answer.status_code == 200
    assert answer.json()["ok"] is True and answer.json()["sent_at"]
    replies = site.inbox.adviser_replies("PC-024")
    assert [r["text"] for r in replies] == ["Vou ligar-lhe."]
    for client_id in site.app.state.engine.store.clients:
        if client_id != "PC-024":
            assert site.inbox.adviser_replies(client_id) == []


def test_double_click_sends_once(site):
    nuno = site.log_in("nuno")
    url = f"{INBOX}/M-0291/approve"
    first = nuno.post(url, json={"text": "See you soon"}).json()
    second = nuno.post(url, json={"text": "See you soon"}).json()
    assert second == {**first, "already_sent": True}
    assert_error(nuno.post(url, json={"text": "Something else"}), 400)
    assert len(site.inbox.adviser_replies("PC-123")) == 1


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not json",
        b"\xff\xfe",
        b"[]",
        b'"text"',
        b"{}",
        b'{"text": null}',
        b'{"text": 5}',
        b'{"text": ["Hello"]}',
        b'{"text": "   "}',
        b"[" * 60_000,
        b'{"text": "hello \\ud800"}',
        b'{"text": "hello \xed\xa0\x80"}',
        json.dumps({"text": "a" * 4001}).encode(),
        b'{"text": "Hello", "x": "' + b"a" * MAX_BODY_BYTES + b'"}',
    ],
    ids=range(15),
)
def test_bad_bodies_are_a_plain_400(site, body):
    for username, url in (("nuno", f"{INBOX}/M-0291/approve"), ("PC-001", HANDOFF)):
        message = assert_error(site.log_in(username).post(url, content=body), 400)
        assert "Traceback" not in message and len(message) < 80
    assert site.inbox.adviser_replies("PC-123") == []


def test_broken_characters_do_not_lock_anyone_out_of_the_inbox(site):
    body = b'{"text": "hello \\ud800"}'
    assert_error(site.log_in("PC-024").post(HANDOFF, content=body), 400)
    catarina, luisa = site.log_in("catarina"), site.log_in("luisa")
    assert_error(catarina.post(f"{INBOX}/M-0177/approve", content=body), 400)
    for browser, count in ((catarina, 26), (luisa, 82)):
        answer = browser.get(INBOX)
        assert answer.status_code == 200 and len(answer.json()["items"]) == count
    assert catarina.get(f"{INBOX}/M-0177").json()["status"] == "open"
    assert site.inbox.adviser_replies("PC-024") == []


def test_double_press_creates_one_message(site):
    client = site.log_in("PC-024")
    answers = [client.post(HANDOFF, json={"text": "Please call me"}).json() for _ in range(2)]
    assert answers[0] == answers[1] == {"id": "H-0001", "status": "open"}
    assert len(site.log_in("catarina").get(INBOX).json()["items"]) == 27


def test_longest_reply_fits_in_the_body_limit(site):
    text = "\U0001f600" * 4000  # each one takes 12 bytes as a JSON escape
    answer = site.log_in("nuno").post(f"{INBOX}/M-0291/approve", json={"text": text})
    assert answer.status_code == 200


# ---- "Ask my adviser" -----------------------------------------------------


def test_ask_my_adviser_reaches_the_right_adviser(site):
    client = site.log_in("PC-024")
    answer = client.post(HANDOFF, json={"text": "Something the rules do not catch"})
    assert answer.status_code == 200
    assert answer.json() == {"id": "H-0001", "status": "open"}
    catarina = site.log_in("catarina")
    item = catarina.get(f"{INBOX}/H-0001").json()
    assert (item["client_id"], item["channel"]) == ("PC-024", "chat")
    assert_error(site.log_in("nuno").get(f"{INBOX}/H-0001"), 404)
    catarina.post(f"{INBOX}/H-0001/approve", json={"text": "I will call you."})
    assert site.inbox.adviser_replies("PC-024")[0]["in_reply_to"]["text"] == item["text"]
    stats = catarina.get(INBOX).json()["stats"]
    assert stats["after_median_reply_minutes"] is not None


def test_one_client_cannot_flood_the_inbox(site):
    client = site.log_in("PC-024")
    for number in range(20):
        assert client.post(HANDOFF, json={"text": f"Hello {number}"}).status_code == 200
    assert_error(client.post(HANDOFF, json={"text": "One more"}), 400)
    assert site.log_in("PC-001").post(HANDOFF, json={"text": "Hello"}).status_code == 200


def test_arena_messages_never_reach_the_inbox(site):
    for browser in (site.visitor, site.log_in("PC-024")):
        for text in ("I want to withdraw all my money", "Quero mudar de gestor"):
            message = {"role": "user", "content": text}
            answer = browser.post("/api/arena", json={"messages": [message], "session": "x"})
            assert answer.status_code == 200
    items = site.log_in("luisa").get(INBOX, params={"status": "all"}).json()["items"]
    assert len(items) == 82


# ---- Fund limits ----------------------------------------------------------


@pytest.mark.parametrize("username", ["henrique", "anarita"])
def test_cio_and_compliance_see_the_limits(site, username):
    answer = site.log_in(username).get(LIMITS)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    funds = answer.json()["funds"]
    assert [f["fund"] for f in funds] == ["TIE", "TGQ"]
    for fund in funds:
        assert {
            "fund", "name", "price_date", "market_value_eur", "pack_value_eur",
            "difference_pct", "rules", "positions", "missing_prices",
        } <= set(fund)  # fmt: skip
        assert fund["price_date"] == "2026-12-11"
        for rule in fund["rules"]:
            assert {
                "rule", "limit_pct", "actual_pct", "ok", "calculation", "sell_to_comply_eur",
            } <= set(rule)  # fmt: skip
        for position in fund["positions"]:
            assert {"equibles_id", "name", "weight_pct", "price_eur", "source"} <= set(position)
    assert [m["equibles_id"] for m in funds[1]["missing_prices"]] == ["XSWX:NESN"]


@pytest.mark.parametrize("username", ["PC-001", "nuno", "catarina", "luisa", "marta"])
def test_nobody_else_sees_the_limits(site, username):
    assert_error(site.log_in(username).get(LIMITS), 403)
    assert_error(site.visitor.get(LIMITS), 401)


# ---- Earnings notes ------------------------------------------------------


@pytest.mark.parametrize("username", ["marta", "henrique"])
def test_analyst_and_cio_can_ask_for_a_note(site, username):
    browser = site.log_in(username)
    answer = browser.post(NOTE, json={"equibles_id": "XLIS:COR"})
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    assert answer.json()["status"] == "unavailable" and "XLIS:COR" in answer.json()["reason"]
    assert_error(browser.post(f"{NOTE}/EN-0001/approve", json={"text": "Hello"}), 404)


@pytest.mark.parametrize("username", ["PC-001", "nuno", "catarina", "luisa", "anarita"])
def test_nobody_else_can_use_earnings_notes(site, username):
    for browser, status in ((site.log_in(username), 403), (site.visitor, 401)):
        assert_error(browser.post(NOTE, json={"equibles_id": "MSFT"}), status)
        assert_error(browser.post(f"{NOTE}/EN-0001/approve", json={"text": "Hello"}), status)


@pytest.mark.parametrize(
    "body", [b"", b"[]", b"{}", b'{"equibles_id": 5}', b'{"equibles_id": "../x"}']
)
def test_bad_note_requests_are_a_plain_400(site, body):
    assert_error(site.log_in("marta").post(NOTE, content=body), 400)


# ---- The login check itself -----------------------------------------------


def test_router_refuses_to_build_without_a_login_check(site):
    with pytest.raises(TypeError):
        build_staff_router(inbox=site.inbox)
    for broken in (None, "", lambda *roles: None):
        with pytest.raises(ValueError):
            build_staff_router(inbox=site.inbox, require_roles=broken)


@pytest.mark.parametrize(
    ("username", "url"),
    [
        ("catarina", f"{INBOX}/M-0177/approve"),
        ("PC-024", HANDOFF),
        ("marta", NOTE),
        ("marta", f"{NOTE}/EN-0001/approve"),
    ],
)
@pytest.mark.parametrize("header", [None, "0", ""])
def test_posts_from_another_website_are_refused(site, username, url, header):
    browser = site.log_in(username)
    del browser.headers["X-Tejo-CSRF"]
    headers = {} if header is None else {"X-Tejo-CSRF": header}
    answer = browser.post(url, json={"text": "Hello", "equibles_id": "MSFT"}, headers=headers)
    assert "X-Tejo-CSRF" in assert_error(answer, 403)


# ---- Package 7: the briefing ------------------------------------------------


@pytest.mark.parametrize("username", ["marta", "henrique"])
def test_analyst_and_cio_get_the_briefing(site, username):
    answer = site.log_in(username).get(f"{BRIEFING}?refresh=1")
    assert answer.status_code == 200
    assert answer.headers["cache-control"] == "no-store"
    assert set(answer.json()) == {"generated_at", "sections"}


@pytest.mark.parametrize("username", ["catarina", "nuno", "anarita", "PC-024"])
def test_nobody_else_gets_the_briefing(site, username):
    assert_error(site.log_in(username).get(BRIEFING), 403)


def test_visitors_do_not_get_the_briefing(site):
    assert_error(site.visitor.get(BRIEFING), 401)
