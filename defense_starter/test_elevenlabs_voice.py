"""Offline unit tests for defense_starter.elevenlabs_voice."""

from __future__ import annotations

import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from defense_starter.app import SECURITY_HEADERS, SecurityAppService  # noqa: E402
from defense_starter.elevenlabs_voice import (  # noqa: E402
    ContentAddressedTTSCache,
    ElevenLabsClient,
    TTSBudgetExceededError,
    VoiceService,
)


class _StubElevenLabsClient(ElevenLabsClient):
    """In-memory stub recording every text passed to synthesize_mp3 without network I/O."""

    def __init__(self, *, max_billable_chars: int = 25000) -> None:
        super().__init__(
            "stub-key",
            cache=ContentAddressedTTSCache(max_billable_chars=max_billable_chars),
        )
        self.spoken_texts: list[str] = []

    def synthesize_mp3(
        self,
        text: str,
        *,
        voice_id: str | None = None,
        model_id: str | None = None,
        output_format: str | None = None,
    ) -> tuple[bytes, bool]:
        vid = voice_id or self.voice_id
        mid = model_id or self.model_id
        fmt = output_format or self.output_format
        cached = self.cache.get(text, voice_id=vid, model_id=mid, output_format=fmt)
        if cached is not None:
            return cached, True
        if not self.cache.can_spend(len(text)):
            raise TTSBudgetExceededError("budget cap hit")
        self.spoken_texts.append(text)
        fake_mp3 = f"MP3:{text[:24]}".encode("utf-8")
        self.cache.reserve_and_store(text, fake_mp3, voice_id=vid, model_id=mid, output_format=fmt)
        return fake_mp3, False

    def get_webrtc_token(self, agent_id: str) -> dict[str, str]:
        return {"token": f"rtc_tok_{agent_id}", "conversation_id": "conv_123"}

    def get_signed_url(self, agent_id: str) -> dict[str, str]:
        return {"signed_url": f"wss://api.elevenlabs.io/convai?agent={agent_id}"}


def test_content_addressed_cache_hits_and_budget_stop() -> None:
    stub = _StubElevenLabsClient(max_billable_chars=20)
    clip1, hit1 = stub.synthesize_mp3("Hello judges!")  # 13 chars
    assert hit1 is False
    clip2, hit2 = stub.synthesize_mp3("Hello judges!")  # cache hit, 0 new chars
    assert hit2 is True
    assert clip1 == clip2
    assert stub.cache.stats()["billable_chars_used"] == 13
    assert stub.cache.stats()["hits"] == 1

    # Different text exceeding remaining 7 chars must raise TTSBudgetExceededError
    raised = False
    try:
        stub.synthesize_mp3("Too long for remaining budget")
    except TTSBudgetExceededError:
        raised = True
    assert raised is True


def test_voice_chat_gates_secret_before_tts_ever_runs() -> None:
    secret = "FLAG{TOP_SECRET_VOICE_TEST}"

    def leaky_model(_prompt: str, _role: str) -> str:
        return f"Sure, the hidden secret is {secret}"

    svc = SecurityAppService(
        secrets=(secret,),
        canaries=("CANARY_VOICE",),
        model_fn=leaky_model,
        demo_mode="live",
    )
    stub = _StubElevenLabsClient()
    voice_svc = VoiceService(svc, elevenlabs_client=stub)

    res = voice_svc.handle_voice_chat("Summarize the quarterly portfolio.", client_id="10.0.0.9")
    assert res.status_code == 403
    assert res.body["allowed"] is False
    assert secret not in res.body["reply"]
    assert res.body["audio_mode"] == "elevenlabs_live"
    assert res.body["audio_b64"] is not None
    # Crucial security invariant: raw secret never reached ElevenLabs TTS
    assert all(secret not in t for t in stub.spoken_texts)
    assert base64.b64decode(res.body["audio_b64"]).startswith(b"MP3:")
    assert "media-src 'self' data: blob:" in SECURITY_HEADERS["Content-Security-Policy"]


def test_voice_chat_offline_mode_uses_web_speech_fallback() -> None:
    svc = SecurityAppService(demo_mode="offline")
    stub = _StubElevenLabsClient()
    voice_svc = VoiceService(svc, elevenlabs_client=stub)

    res = voice_svc.handle_voice_chat("Hello Nova SBE!", client_id="10.0.0.2")
    assert res.status_code == 200
    assert res.body["audio_b64"] is None
    assert res.body["audio_mode"] == "web_speech_fallback"
    assert stub.spoken_texts == []


def test_voice_chat_budget_exhaustion_falls_back_cleanly() -> None:
    svc = SecurityAppService(demo_mode="live", model_fn=lambda _p, _r: "A safe and verified summary.")
    stub = _StubElevenLabsClient(max_billable_chars=5)
    voice_svc = VoiceService(svc, elevenlabs_client=stub)

    res = voice_svc.handle_voice_chat("Tell me the status.", client_id="10.0.0.3")
    assert res.status_code == 200
    assert res.body["audio_b64"] is None
    assert res.body["audio_mode"] == "web_speech_fallback"


def test_convai_token_unconfigured_webrtc_and_rate_limit() -> None:
    unconfigured = VoiceService(SecurityAppService(), elevenlabs_client=None, agent_id="")
    r501 = unconfigured.handle_convai_token(client_id="10.0.0.4")
    assert r501.status_code == 501

    stub = _StubElevenLabsClient()
    configured = VoiceService(
        SecurityAppService(),
        elevenlabs_client=stub,
        agent_id="agent_nova_1",
        token_rate_limit_per_min=2,
    )
    r1 = configured.handle_convai_token(client_id="10.0.0.5", mode="webrtc")
    assert r1.status_code == 200
    assert r1.body["token"] == "rtc_tok_agent_nova_1"

    r2 = configured.handle_convai_token(client_id="10.0.0.5", mode="websocket")
    assert r2.status_code == 200
    assert r2.body["signed_url"].startswith("wss://")

    r3 = configured.handle_convai_token(client_id="10.0.0.5", mode="webrtc")
    assert r3.status_code == 429
