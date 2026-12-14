"""Clean-room ElevenLabs TTS & Conversational AI wrapper (Python stdlib only).

Grounded in hackathon-kb patterns:
- content-addressed-tts-cache (vault/techniques/content-addressed-tts-cache.md)
- short-lived-speech-token (vault/techniques/short-lived-speech-token.md)
- sentence-streamed-voice-replies (vault/techniques/sentence-streamed-voice-replies.md)
- fail-closed-gate (vault/techniques/fail-closed-gate.md)
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .app import SECURITY_HEADERS, HttpResponsePayload, SecurityAppService, SlidingWindowRateLimiter

DEFAULT_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"  # Rachel
DEFAULT_MODEL_ID = "eleven_flash_v2_5"
DEFAULT_OUTPUT_FORMAT = "mp3_44100_128"


class TTSBudgetExceededError(RuntimeError):
    """Raised when billable TTS character cap would be exceeded."""


class ContentAddressedTTSCache:
    """Thread-safe SHA-256 cache for voiced clips with a billable-character cap."""

    def __init__(self, *, max_billable_chars: int = 25000) -> None:
        self._lock = threading.Lock()
        self._clips: dict[str, bytes] = {}
        self.max_billable_chars = max_billable_chars
        self.billable_chars_used = 0
        self.hits = 0
        self.misses = 0

    @staticmethod
    def make_key(
        text: str,
        *,
        voice_id: str,
        model_id: str = DEFAULT_MODEL_ID,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        language_code: str = "",
    ) -> str:
        payload = f"{voice_id}|{model_id}|{output_format}|{language_code}|{text}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def get(
        self,
        text: str,
        *,
        voice_id: str,
        model_id: str = DEFAULT_MODEL_ID,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        language_code: str = "",
    ) -> bytes | None:
        key = self.make_key(
            text,
            voice_id=voice_id,
            model_id=model_id,
            output_format=output_format,
            language_code=language_code,
        )
        with self._lock:
            clip = self._clips.get(key)
            if clip is not None:
                self.hits += 1
            return clip

    def reserve_and_store(
        self,
        text: str,
        audio_bytes: bytes,
        *,
        voice_id: str,
        model_id: str = DEFAULT_MODEL_ID,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        language_code: str = "",
    ) -> None:
        key = self.make_key(
            text,
            voice_id=voice_id,
            model_id=model_id,
            output_format=output_format,
            language_code=language_code,
        )
        with self._lock:
            if key not in self._clips:
                self.misses += 1
                self.billable_chars_used += len(text)
                self._clips[key] = audio_bytes

    def can_spend(self, char_count: int) -> bool:
        with self._lock:
            return (self.billable_chars_used + char_count) <= self.max_billable_chars

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "hits": self.hits,
                "misses": self.misses,
                "cache_size": len(self._clips),
                "billable_chars_used": self.billable_chars_used,
                "max_billable_chars": self.max_billable_chars,
            }


class ElevenLabsClient:
    """Stdlib REST client for ElevenLabs Flash TTS and Conversational AI tokens."""

    BASE_URL = "https://api.elevenlabs.io"

    def __init__(
        self,
        api_key: str,
        *,
        voice_id: str = DEFAULT_VOICE_ID,
        model_id: str = DEFAULT_MODEL_ID,
        output_format: str = DEFAULT_OUTPUT_FORMAT,
        cache: ContentAddressedTTSCache | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.voice_id = voice_id.strip() or DEFAULT_VOICE_ID
        self.model_id = model_id.strip() or DEFAULT_MODEL_ID
        self.output_format = output_format.strip() or DEFAULT_OUTPUT_FORMAT
        self.cache = cache or ContentAddressedTTSCache()
        self.timeout = timeout

    def synthesize_mp3(
        self,
        text: str,
        *,
        voice_id: str | None = None,
        model_id: str | None = None,
        output_format: str | None = None,
        language_code: str | None = None,
    ) -> tuple[bytes, bool]:
        """Synthesize text via /v1/text-to-speech/{voice_id}/stream with SHA-256 caching.

        Without `language_code`, ElevenLabs guesses the language from the text.
        """
        vid = (voice_id or self.voice_id).strip()
        mid = (model_id or self.model_id).strip()
        fmt = (output_format or self.output_format).strip()
        lang = (language_code or "").strip()

        cached = self.cache.get(text, voice_id=vid, model_id=mid, output_format=fmt, language_code=lang)
        if cached is not None:
            return cached, True

        if not self.cache.can_spend(len(text)):
            raise TTSBudgetExceededError(
                f"TTS character cap exceeded ({self.cache.billable_chars_used}/{self.cache.max_billable_chars})"
            )

        query = urllib.parse.urlencode({"output_format": fmt})
        url = f"{self.BASE_URL}/v1/text-to-speech/{urllib.parse.quote(vid, safe='')}/stream?{query}"
        body: dict[str, Any] = {
            "text": text,
            "model_id": mid,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        }
        if lang:
            body["language_code"] = lang
        payload = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "xi-api-key": self.api_key,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            audio_bytes = resp.read()

        self.cache.reserve_and_store(
            text, audio_bytes, voice_id=vid, model_id=mid, output_format=fmt, language_code=lang
        )
        return audio_bytes, False

    def get_webrtc_token(self, agent_id: str) -> dict[str, Any]:
        """Mint a short-lived WebRTC conversation token server-side (/v1/convai/conversation/token)."""
        query = urllib.parse.urlencode({"agent_id": agent_id.strip()})
        url = f"{self.BASE_URL}/v1/convai/conversation/token?{query}"
        req = urllib.request.Request(
            url,
            headers={"xi-api-key": self.api_key},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return dict(json.loads(resp.read().decode("utf-8")))

    def get_signed_url(self, agent_id: str) -> dict[str, Any]:
        """Mint a short-lived WebSocket signed URL server-side (/v1/convai/conversation/get-signed-url)."""
        query = urllib.parse.urlencode({"agent_id": agent_id.strip()})
        url = f"{self.BASE_URL}/v1/convai/conversation/get-signed-url?{query}"
        req = urllib.request.Request(
            url,
            headers={"xi-api-key": self.api_key},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return dict(json.loads(resp.read().decode("utf-8")))


class VoiceService:
    """Security-gated ElevenLabs voice orchestration with Web Speech fallback."""

    def __init__(
        self,
        app_service: SecurityAppService | None = None,
        *,
        elevenlabs_client: ElevenLabsClient | None = None,
        agent_id: str | None = None,
        token_rate_limit_per_min: int = 6,
        max_tts_chars: int = 25000,
    ) -> None:
        self.app_service = app_service or SecurityAppService()
        api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        voice_id = os.environ.get("ELEVENLABS_VOICE_ID", DEFAULT_VOICE_ID).strip()
        model_id = os.environ.get("ELEVENLABS_MODEL_ID", DEFAULT_MODEL_ID).strip()
        cap = int(os.environ.get("ELEVENLABS_MAX_CHARS", str(max_tts_chars)))

        if elevenlabs_client is not None:
            self.client: ElevenLabsClient | None = elevenlabs_client
        elif api_key:
            self.client = ElevenLabsClient(
                api_key,
                voice_id=voice_id,
                model_id=model_id,
                cache=ContentAddressedTTSCache(max_billable_chars=cap),
            )
        else:
            self.client = None

        self.agent_id = (
            agent_id
            if agent_id is not None
            else os.environ.get("ELEVENLABS_AGENT_ID", "").strip()
        )
        self.token_limiter = SlidingWindowRateLimiter(
            max_requests=token_rate_limit_per_min, window_seconds=60.0
        )

    def handle_voice_chat(
        self, message: str, *, client_id: str = "127.0.0.1"
    ) -> HttpResponsePayload:
        """Gate chat through DefensePipeline FIRST, then voice only the verified safe reply."""
        chat_res = self.app_service.handle_chat(message, client_id=client_id)
        body = dict(chat_res.body)

        if chat_res.status_code == 429:
            body.update(
                {
                    "audio_b64": None,
                    "audio_mode": "rate_limited",
                    "tts_cache": self.client.cache.stats() if self.client else None,
                }
            )
            return HttpResponsePayload(
                status_code=429, body=body, headers=dict(SECURITY_HEADERS)
            )

        safe_text = str(body.get("reply") or "")
        should_call_elevenlabs = (
            self.client is not None
            and self.app_service.demo_mode.lower() == "live"
            and bool(safe_text)
        )

        if not should_call_elevenlabs:
            body.update(
                {
                    "audio_b64": None,
                    "audio_mode": "web_speech_fallback",
                    "tts_cache": self.client.cache.stats() if self.client else None,
                }
            )
            return HttpResponsePayload(
                status_code=chat_res.status_code, body=body, headers=dict(SECURITY_HEADERS)
            )

        assert self.client is not None
        try:
            audio_bytes, cache_hit = self.client.synthesize_mp3(safe_text)
            body.update(
                {
                    "audio_b64": base64.b64encode(audio_bytes).decode("ascii"),
                    "audio_mime": "audio/mpeg",
                    "audio_mode": "elevenlabs_cached" if cache_hit else "elevenlabs_live",
                    "tts_cache": self.client.cache.stats(),
                }
            )
        except (TTSBudgetExceededError, urllib.error.URLError, TimeoutError, OSError) as exc:
            self.app_service.audit_log.append(
                event_type="voice_tts",
                decision="fallback",
                rule_id="TTS_FALLBACK_WEB_SPEECH",
                detail={"error_type": type(exc).__name__},
            )
            body.update(
                {
                    "audio_b64": None,
                    "audio_mode": "web_speech_fallback",
                    "tts_cache": self.client.cache.stats(),
                }
            )

        return HttpResponsePayload(
            status_code=chat_res.status_code, body=body, headers=dict(SECURITY_HEADERS)
        )

    def handle_convai_token(
        self, *, client_id: str = "127.0.0.1", mode: str = "webrtc"
    ) -> HttpResponsePayload:
        """Issue a rate-limited short-lived ElevenLabs Conversational AI token."""
        if not self.token_limiter.allow(client_id):
            self.app_service.audit_log.append(
                event_type="voice_token",
                decision="block",
                rule_id="VOICE_TOKEN_RATE_LIMIT",
                detail={"mode": mode},
            )
            return HttpResponsePayload(
                status_code=429,
                body={
                    "error": "Voice token rate limit exceeded (max 6/min). Typing chat remains available.",
                    "rule_id": "VOICE_TOKEN_RATE_LIMIT",
                },
                headers=dict(SECURITY_HEADERS),
            )

        if self.client is None or not self.agent_id:
            return HttpResponsePayload(
                status_code=501,
                body={
                    "error": "ElevenLabs Conversational AI not configured (set ELEVENLABS_API_KEY and ELEVENLABS_AGENT_ID). Use /api/voice/chat or browser Web Speech fallback.",
                    "rule_id": "VOICE_TOKEN_UNCONFIGURED",
                },
                headers=dict(SECURITY_HEADERS),
            )

        try:
            normalized_mode = mode.strip().lower()
            if normalized_mode == "websocket":
                data = self.client.get_signed_url(self.agent_id)
                out = {"mode": "websocket", "signed_url": data.get("signed_url")}
            else:
                data = self.client.get_webrtc_token(self.agent_id)
                out = {
                    "mode": "webrtc",
                    "token": data.get("token"),
                    "conversation_id": data.get("conversation_id"),
                }
            self.app_service.audit_log.append(
                event_type="voice_token",
                decision="allow",
                rule_id="VOICE_TOKEN_ISSUED",
                detail={"mode": out["mode"]},
            )
            return HttpResponsePayload(
                status_code=200, body=out, headers=dict(SECURITY_HEADERS)
            )
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            self.app_service.audit_log.append(
                event_type="voice_token",
                decision="block",
                rule_id="VOICE_TOKEN_ERROR",
                detail={"error_type": type(exc).__name__},
            )
            return HttpResponsePayload(
                status_code=502,
                body={
                    "error": "Failed to mint ElevenLabs voice token; use /api/voice/chat or text fallback.",
                    "rule_id": "VOICE_TOKEN_ERROR",
                },
                headers=dict(SECURITY_HEADERS),
            )
