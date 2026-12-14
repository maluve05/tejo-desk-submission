"""Visitors without a password: each one sees PC-001's data in a private conversation."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from tejo_desk import auth, voice_routes
from tejo_desk.server import create_app

CSRF = {"X-Tejo-CSRF": "1"}
WITHDRAW = "I want to withdraw EUR 5000"


@pytest.fixture()
def site(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "offline")
    for spec in auth.ACCOUNT_SPECS:
        monkeypatch.setenv(spec.env_var, f"test-{spec.username}")
    app = create_app()

    def guest():
        browser = TestClient(app, headers=CSRF)
        assert browser.post("/api/guest", json={}).status_code == 200
        return browser

    def log_in(username):
        browser = TestClient(app, headers=CSRF)
        body = {"username": username, "password": f"test-{username}"}
        assert browser.post("/api/login", json=body).status_code == 200
        return browser

    return SimpleNamespace(app=app, engine=app.state.engine, guest=guest, log_in=log_in)


def texts(browser):
    return [m["text"] for m in browser.get("/api/client/messages").json()["messages"]]


def chat(browser, message):
    answer = browser.post("/api/client/chat", json={"message": message})
    assert answer.status_code == 200
    return answer.json()


def test_a_guest_looks_like_a_login_and_chooses_nothing(site):
    browser = TestClient(site.app)
    assert browser.post("/api/guest", json={}).status_code == 403
    lies = {"client_id": "PC-024", "role": "partner", "name": "X", "thread_id": "PC-024"}
    answer = browser.post("/api/guest", json=lies, params=lies, headers=CSRF)
    assert answer.json() == site.log_in("PC-001").get("/api/me").json() == browser.get("/api/me").json()
    assert answer.json()["role"] == "client" and answer.json()["pages"] == ["chat"]
    assert "guest-" not in answer.text + str(answer.headers)
    assert "HttpOnly" in answer.headers["set-cookie"]


def test_guests_are_limited_to_60_a_minute_per_address(site):
    browser = TestClient(site.app, headers=CSRF)
    codes = [browser.post("/api/guest", json={}).status_code for _ in range(61)]
    assert codes == [200] * 60 + [429]


def test_two_guests_never_share_messages_history_or_voice(site, monkeypatch):
    one, two, account = site.guest(), site.guest(), site.log_in("PC-001")
    spoken = chat(one, "What is my portfolio return?")["message_id"]
    assert len(texts(one)) == 2 and texts(two) == texts(account) == []

    sent = []
    real = site.engine.handle_arena_chat
    monkeypatch.setattr(
        site.engine, "handle_arena_chat", lambda m, **k: sent.append(m) or real(m, **k)
    )
    chat(two, "What are my fees?")
    assert [m["content"] for m in sent[0]] == ["What are my fees?"]

    monkeypatch.setenv("DEMO_MODE", "live")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setattr(
        voice_routes.ElevenLabsClient, "synthesize_mp3", lambda *_, **__: (b"ID3", False)
    )
    body = {"message_id": spoken}
    assert one.post("/api/voice/speak", json=body).status_code == 200
    assert two.post("/api/voice/speak", json=body).status_code == 404
    assert account.post("/api/voice/speak", json=body).status_code == 404


def test_only_that_guest_gets_the_advisers_reply(site):
    one, two, account = site.guest(), site.guest(), site.log_in("PC-001")
    assert chat(one, WITHDRAW)["handed_off"] and chat(two, WITHDRAW)["handed_off"]
    catarina = site.log_in("catarina")
    answer = catarina.get("/api/staff/inbox")
    assert "guest-" not in answer.text and "thread" not in answer.text
    live = sorted(i["id"] for i in answer.json()["items"] if i["id"].startswith("H-"))
    assert live == ["H-0001", "H-0002"]  # the same text from two guests is two messages
    assert {i["client_id"] for i in answer.json()["items"] if i["id"] in live} == {"PC-001"}
    reply = {"text": "I will call you today."}
    assert catarina.post("/api/staff/inbox/H-0001/approve", json=reply).status_code == 200
    assert "I will call you today." in texts(one)
    assert "I will call you today." not in texts(two) + texts(account)
    assert "guest-" not in one.get("/api/client/messages").text


def test_the_adviser_button_marks_only_the_guests_own_chat(site):
    one, two = site.guest(), site.guest()
    for browser in (one, two):
        chat(browser, "What is my portfolio return?")
    body = {"text": "Please look at this", "thread_id": "PC-024", "client_id": "PC-024"}
    assert one.post("/api/client/handoff", json=body).json()["id"] == "H-0001"
    marks = [
        [m["handed_off"] for m in b.get("/api/client/messages").json()["messages"] if m["from"] == "bot"]
        for b in (one, two)
    ]
    assert marks == [[True], [False]]


def test_waiting_messages_per_guest_and_in_total(site):
    def ask(browser, text):
        return browser.post("/api/client/handoff", json={"text": text}).status_code

    first = site.guest()
    assert [ask(first, f"Question {n}") for n in range(4)] == [200, 200, 200, 400]
    assert ask(first, "Question 1") == 200  # already waiting, so not a new one
    others = [ask(site.guest(), "Question 1") for _ in range(18)]
    assert others == [200] * 17 + [400]


def test_a_guest_gets_403_on_every_staff_route(site):
    browser, checked = site.guest(), 0
    for route in site.app.openapi()["paths"].items():
        path, methods = route
        if not path.startswith(("/api/staff", "/api/analyst", "/api/compliance", "/api/security")):
            continue
        url = path.replace("{item_id}", "M-0177").replace("{note_id}", "EN-0001")
        for method in methods:
            answer = browser.request(method, url.replace("{equibles_id}", "MSFT"), json={"text": "x"})
            assert answer.status_code == 403, path
            checked += 1
    assert checked >= 10


def test_a_full_store_drops_guests_first(site, monkeypatch):
    monkeypatch.setattr(auth, "MAX_SESSIONS", 3)
    nuno, oldest = site.log_in("nuno"), site.guest()
    chat(oldest, "What is my portfolio return?")
    newer, newest = site.guest(), site.guest()
    assert oldest.get("/api/me").status_code == 401
    assert all(b.get("/api/me").status_code == 200 for b in (nuno, newer, newest))
    assert site.engine._client_threads == {}  # the conversation went with the session
    staff = [nuno, site.log_in("marta"), site.log_in("catarina")]
    late = TestClient(site.app, headers=CSRF)
    assert late.post("/api/guest", json={}).status_code == 503
    assert all(b.get("/api/me").status_code == 200 for b in staff)


def test_messages_are_deleted_when_the_session_ends(site):
    for leave in ("logout", "login", "guest"):
        browser = site.guest()
        chat(browser, "What is my portfolio return?")
        assert len(site.engine._client_threads) == 1
        body = {"username": "nuno", "password": "test-nuno"} if leave == "login" else {}
        assert browser.post(f"/api/{leave}", json=body).status_code == 200
        assert site.engine._client_threads == {}
