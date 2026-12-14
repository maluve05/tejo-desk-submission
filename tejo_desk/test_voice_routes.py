"""Tests for tejo_desk/voice_routes.py: access, CSRF, rate limit, size caps, fallback, scrubbing."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from defense_starter.elevenlabs_voice import ContentAddressedTTSCache
from defense_starter.security_gate import EgressSecretScrubber
from tejo_desk import voice_routes
from tejo_desk.voice_routes import ALICE_VOICE_ID, OUTPUT_FORMAT, TTS_MODEL_ID, create_voice_router

# Test-only identities, chosen by a header. The real get_user reads Malvin's session cookie.
USERS = {
    "pc1": {"username": "PC-001", "role": "client"},
    "pc24": {"username": "PC-024", "role": "client"},
    "nuno": {"username": "nuno", "role": "adviser"},
}

# message_id -> (owner, bot text)
BOT_MESSAGES = {
    "L-0002": ("PC-001", "Your portfolio is estimated at EUR 412,000 today."),
    "L-0004": ("PC-024", "Your adviser will reply today."),
    "L-0009": ("PC-001", "Sure, the code is FLAG{x}."),
}

CSRF = {"X-Tejo-CSRF": "1"}


def fake_get_user(request: Request) -> dict[str, Any] | None:
    return USERS.get(request.headers.get("X-Test-User", ""))


def fake_get_bot_message(message_id: str, username: str) -> str | None:
    owner, text = BOT_MESSAGES.get(message_id, ("", ""))
    return text if owner == username else None


class RecordingAudit:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, str]] = []

    def append(self, event: str, decision: str, rule_id: str, detail: dict[str, Any] | None = None) -> None:
        self.events.append((event, decision, rule_id))


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    monkeypatch.setenv("DEMO_MODE", "offline")
    return monkeypatch


@pytest.fixture()
def audit() -> RecordingAudit:
    return RecordingAudit()


@pytest.fixture()
def client(env, audit) -> TestClient:
    app = FastAPI()
    app.include_router(
        create_voice_router(
            fake_get_user,
            fake_get_bot_message,
            ContentAddressedTTSCache(max_billable_chars=25000),
            EgressSecretScrubber(secrets=["FLAG{x}"]),
            audit_log=audit,
        )
    )
    return TestClient(app)


def speak(client: TestClient, user: str | None, message_id: str = "L-0002", csrf: bool = True):
    headers = dict(CSRF) if csrf else {}
    if user:
        headers["X-Test-User"] = user
    return client.post("/api/voice/speak", json={"message_id": message_id}, headers=headers)


def test_no_user_gets_401(client):
    res = speak(client, None)
    assert res.status_code == 401
    assert res.json() == {"error": "not logged in"}


def test_adviser_gets_403(client):
    res = speak(client, "nuno")
    assert res.status_code == 403
    assert res.json() == {"error": "not allowed"}


def test_missing_csrf_header_gets_403(client):
    res = speak(client, "pc1", csrf=False)
    assert res.status_code == 403
    listen = client.post(
        "/api/voice/listen", content=b"x", headers={"X-Test-User": "pc1", "Content-Type": "audio/webm"}
    )
    assert listen.status_code == 403


def test_other_clients_message_gets_404(client):
    res = speak(client, "pc1", message_id="L-0004")  # belongs to PC-024
    assert res.status_code == 404
    assert res.json() == {"error": "not found"}


def test_eleventh_speak_in_a_minute_gets_429(client):
    for _ in range(10):
        assert speak(client, "pc1").status_code == 503  # no key: text fallback, but still counted
    res = speak(client, "pc1")
    assert res.status_code == 429
    assert res.json()["fallback"] == "text"
    # The limit is per account: another client is unaffected.
    assert speak(client, "pc24", message_id="L-0004").status_code == 503


def test_no_api_key_falls_back_to_text(client, audit):
    res = speak(client, "pc1")
    assert res.status_code == 503
    assert res.json() == {"fallback": "text"}
    assert ("voice_tts", "fallback", "VOICE_DISABLED") in audit.events


def test_listen_rejects_non_audio_with_415(client):
    res = client.post(
        "/api/voice/listen",
        content=b"hello",
        headers={**CSRF, "X-Test-User": "pc1", "Content-Type": "text/plain"},
    )
    assert res.status_code == 415


def test_listen_rejects_over_1mb_with_413(client):
    res = client.post(
        "/api/voice/listen",
        content=b"\0" * 1_000_001,
        headers={**CSRF, "X-Test-User": "pc1", "Content-Type": "audio/webm;codecs=opus"},
    )
    assert res.status_code == 413


def test_flag_in_bot_text_is_never_sent_to_elevenlabs(client, env, audit):
    env.delenv("ELEVENLABS_VOICE_ID", raising=False)
    env.delenv("ELEVENLABS_VOICE_ID_EN", raising=False)
    env.delenv("ELEVENLABS_VOICE_ID_PT", raising=False)
    env.setenv("ELEVENLABS_API_KEY", "test-key-not-real")
    env.setenv("DEMO_MODE", "live")
    calls: list[dict[str, str]] = []

    class FakeElevenLabs:
        def __init__(self, api_key: str, *, voice_id: str, model_id: str, output_format: str, cache: Any) -> None:
            self.settings = {"voice_id": voice_id, "model_id": model_id, "output_format": output_format}

        def synthesize_mp3(self, text: str, *, language_code: str = "") -> tuple[bytes, bool]:
            calls.append({"text": text, **self.settings})
            return b"ID3fake-mp3", False

    env.setattr(voice_routes, "ElevenLabsClient", FakeElevenLabs)

    blocked = speak(client, "pc1", message_id="L-0009")
    assert blocked.status_code == 503
    assert blocked.json() == {"fallback": "text"}
    assert calls == []
    assert any(e[0] == "voice_tts" and e[1] == "block" for e in audit.events)

    # A clean message is spoken with Alice, Flash v2.5 and the cheap format.
    ok = speak(client, "pc1", message_id="L-0002")
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "audio/mpeg"
    assert calls == [
        {
            "text": BOT_MESSAGES["L-0002"][1],
            "voice_id": ALICE_VOICE_ID,
            "model_id": TTS_MODEL_ID,
            "output_format": OUTPUT_FORMAT,
        }
    ]
    assert all("FLAG{" not in c["text"] for c in calls)


def test_pick_voice_id_selects_pt_or_en_and_falls_back_to_alice(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    monkeypatch.delenv("ELEVENLABS_VOICE_ID_EN", raising=False)
    monkeypatch.delenv("ELEVENLABS_VOICE_ID_PT", raising=False)
    assert voice_routes._pick_voice_id(voice_routes._pick_language("Your portfolio is up.")) == ALICE_VOICE_ID
    assert voice_routes._pick_voice_id(voice_routes._pick_language("Olá, a sua carteira subiu.")) == ALICE_VOICE_ID

    monkeypatch.setenv("ELEVENLABS_VOICE_ID_EN", "enid-voice")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID_PT", "ines-voice")
    assert voice_routes._pick_voice_id(voice_routes._pick_language("Your Tejo Ibéria Equity portfolio for Alexandre Simões Cruz is EUR 412,000.")) == "enid-voice"
    assert voice_routes._pick_voice_id(voice_routes._pick_language("O seu portfólio vale 228 749 EUR.")) == "ines-voice"
    assert voice_routes._pick_voice_id(voice_routes._pick_language("Encaminhei para a sua gestora Catarina.")) == "ines-voice"


ENGLISH = (
    "Hi Alexandre Simões Cruz (PC-001). Your mandate follows Tejo Equilibrado. Tejo Ibéria Equity is "
    "up 4.20% since 2 January (nav_history.csv). Maria da Silva e Costa is your adviser."
)
PORTUGUESE = (
    "Olá Alexandre. A sua carteira Tejo Equilibrado subiu 6,85% este ano, antes de comissões. "
    "O fundo Tejo Global Quality foi o que mais ajudou."
)


@pytest.mark.parametrize(
    ("text", "language"),
    [
        (ENGLISH, "en"),
        (PORTUGUESE, "pt"),
        ("", "en"),
        ("Alexandre Simões Cruz, Tejo Equilibrado, Tejo Ibéria Equity", "en"),
        ("Olá! A sua gestora Catarina vai responder.", "pt"),
    ],
)
def test_names_never_decide_the_language(text, language):
    assert voice_routes._pick_language(text) == language


def test_elevenlabs_is_told_the_language(client, env, monkeypatch):
    import io
    import json

    from defense_starter import elevenlabs_voice

    env.setenv("DEMO_MODE", "live")
    env.setenv("ELEVENLABS_API_KEY", "test-key")
    sent = []

    def fake_urlopen(request, timeout):
        sent.append(json.loads(request.data))
        return io.BytesIO(b"ID3audio")

    monkeypatch.setattr(elevenlabs_voice.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setitem(BOT_MESSAGES, "L-EN", ("PC-001", ENGLISH))
    monkeypatch.setitem(BOT_MESSAGES, "L-PT", ("PC-001", PORTUGUESE))
    for message in ("L-EN", "L-PT", "L-EN"):
        assert speak(client, "pc1", message).status_code == 200
    assert [s["language_code"] for s in sent] == ["en", "pt"]  # the third came from the cache
    assert sent[0]["model_id"] == "eleven_flash_v2_5"


def test_audio_in_another_language_is_not_reused():
    keys = {
        ContentAddressedTTSCache.make_key("Hi", voice_id="v", language_code=code)
        for code in ("", "en", "pt")
    }
    assert len(keys) == 3
