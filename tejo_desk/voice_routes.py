"""Voice routes for Tejo Desk: speak a stored bot message, and transcribe a short recording.

The ElevenLabs key is read from the environment here and never leaves the server. Both routes:

1. need a logged-in ``client`` (401 / 403), identity from the session only;
2. need the ``X-Tejo-CSRF: 1`` header (403);
3. are rate-limited per username (speak 10/min, listen 6/min; 429).

Speak takes a ``message_id``, never free text, and only for that client's own bot message.
Every failure returns ``503 {"fallback": "text"}`` so the chat keeps working as text.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Callable

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from defense_starter.app import SlidingWindowRateLimiter
from defense_starter.elevenlabs_voice import (
    ContentAddressedTTSCache,
    ElevenLabsClient,
    TTSBudgetExceededError,
)

GetUser = Callable[[Request], "dict[str, Any] | None"]  # {"username", "role"} from the session, or None
GetBotMessage = Callable[[str, str], "str | None"]  # (message_id, username) -> that client's bot text, or None

ALICE_VOICE_ID = "Xb7hH8MSUJpSbSDYk0k2"  # ElevenLabs premade voice "Alice" (checked 14 Dec 2026); not a secret
ALICE_VOICE_ID_ENV = "ELEVENLABS_VOICE_ID"
VOICE_ID_EN_ENV = "ELEVENLABS_VOICE_ID_EN"
VOICE_ID_PT_ENV = "ELEVENLABS_VOICE_ID_PT"
TTS_MODEL_ID = "eleven_flash_v2_5"
OUTPUT_FORMAT = "mp3_22050_32"
STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"
STT_MODEL_ID = "scribe_v2"
STT_TIMEOUT_SECONDS = 20.0

MAX_SPEAK_CHARS = 1000
MAX_TRANSCRIPT_CHARS = 1000
MAX_AUDIO_BYTES = 1_000_000
MAX_JSON_BYTES = 4096
ALLOWED_AUDIO = {"audio/webm", "audio/mp4", "audio/mpeg", "audio/ogg", "audio/wav"}
SPEAK_PER_MINUTE = 10
LISTEN_PER_MINUTE = 6

_MESSAGE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_AUDIO_EXT = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/ogg": "ogg", "audio/wav": "wav"}
# Words that are normal in one language and rare in the other. Left out because they exist in
# both: a, as, do, no, me, e.
_PT_WORDS = frozenset(
    "olá bom boa dia tarde noite carteira portfólio portefólio gestor gestora fundo fundos valor vale "
    "seu sua seus suas não nao obrigado obrigada encaminhei responderá está estão foi são ser tem mês "
    "ano para com pelo pela de da dos das em na nos nas um uma o os que se por mas mais ao à é desde "
    "até sobre subiu desceu caiu comissão comissões posso pode janeiro fevereiro março abril maio junho "
    "julho agosto setembro outubro novembro dezembro este esta cerca antes depois".split()
)
_EN_WORDS = frozenset(
    "the your you is are was were of and to in for we it has have had with by from this that on at not "
    "can will would be been an or our my i portfolio fund funds value fee fees since about which its "
    "but up down more than as before after adviser hi hello".split()
)
_FILE_OR_LINK_RE = re.compile(r"`[^`]*`|https?://\S+|\S*[\w)][._/]\w\S*")
_NAME_RE = re.compile(r"[A-ZÀ-Ý][\w'-]*(?:\s+(?:(?:de|da|do|dos|das|e)\s+)?[A-ZÀ-Ý][\w'-]*)+")


def _pick_language(text: str) -> str:
    """"en" or "pt" for a reply. English, unless Portuguese is clear without counting names."""
    text = _FILE_OR_LINK_RE.sub(" ", text or "")
    text = _NAME_RE.sub(" ", text)  # "Tejo Ibéria Equity", "Maria da Silva"
    words = re.findall(r"[^\W\d_]+", text.lower())
    portuguese = sum(w in _PT_WORDS for w in words)
    english = sum(w in _EN_WORDS for w in words)
    return "pt" if portuguese >= 3 and portuguese > english else "en"


def _pick_voice_id(language: str) -> str:
    """Choose the PT or EN ElevenLabs voice when configured, falling back to default Alice."""
    lang_env = VOICE_ID_PT_ENV if language == "pt" else VOICE_ID_EN_ENV
    return (
        os.environ.get(lang_env, "").strip()
        or os.environ.get(ALICE_VOICE_ID_ENV, "").strip()
        or ALICE_VOICE_ID
    )

logger = logging.getLogger("tejo_desk.voice")


def _error(status: int, body: dict[str, Any]) -> JSONResponse:
    return JSONResponse(status_code=status, content=body, headers={"Cache-Control": "no-store"})


def _fallback() -> JSONResponse:
    return _error(503, {"fallback": "text"})


def _looks_like_audio(content_type: str, data: bytes) -> bool:
    """Check the first bytes match the declared audio type (S17), not just the header."""
    head = data[:16]
    if content_type == "audio/webm":
        return head.startswith(b"\x1a\x45\xdf\xa3")  # EBML (Matroska/WebM)
    if content_type == "audio/mp4":
        return head[4:8] == b"ftyp"
    if content_type == "audio/mpeg":
        return head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)
    if content_type == "audio/ogg":
        return head.startswith(b"OggS")
    if content_type == "audio/wav":
        return head.startswith(b"RIFF") and head[8:12] == b"WAVE"
    return False


def _voice_enabled() -> str | None:
    """The API key when voice may run, else None (no key, or DEMO_MODE offline/unset)."""
    api_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    demo_mode = os.environ.get("DEMO_MODE", "offline").strip().lower()
    if not api_key or demo_mode == "offline":
        return None
    return api_key


async def _read_limited(request: Request, limit: int) -> bytes | None:
    """Read at most ``limit`` bytes of the body; None if it is larger."""
    declared = request.headers.get("content-length", "").strip()
    if declared.isdigit() and int(declared) > limit:
        return None
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def create_voice_router(
    get_user: GetUser,
    get_bot_message: GetBotMessage,
    tts_cache: ContentAddressedTTSCache,
    scrubber: Any,
    *,
    audit_log: Any = None,
) -> APIRouter:
    """Build the /api/voice router. ``scrubber.inspect(text)`` returns ``(decision, safe_text)``."""
    router = APIRouter()
    speak_limiter = SlidingWindowRateLimiter(max_requests=SPEAK_PER_MINUTE, window_seconds=60.0)
    listen_limiter = SlidingWindowRateLimiter(max_requests=LISTEN_PER_MINUTE, window_seconds=60.0)

    def audit(event: str, decision: str, rule_id: str, detail: dict[str, Any] | None = None) -> None:
        # Never log message text, transcripts or keys: only the outcome and sizes.
        if audit_log is not None:
            try:
                audit_log.append(event, decision, rule_id, detail or {})
                return
            except Exception:  # pragma: no cover - the audit log must never break voice
                pass
        logger.info("%s %s %s %s", event, decision, rule_id, detail or {})

    def gate(request: Request, limiter: SlidingWindowRateLimiter, event: str) -> tuple[str | None, JSONResponse | None]:
        """Rules 1 to 3 in order. Returns (username, None) or (None, error response)."""
        try:
            user = get_user(request)
        except HTTPException:
            user = None
        except Exception:
            logger.exception("voice: get_user failed")
            user = None
        if not user or not str(user.get("username") or "").strip():
            return None, _error(401, {"error": "not logged in"})
        if user.get("role") != "client":
            audit(event, "block", "VOICE_ROLE_DENIED", {"role": str(user.get("role"))})
            return None, _error(403, {"error": "not allowed"})
        if request.headers.get("x-tejo-csrf") != "1":
            audit(event, "block", "VOICE_CSRF_MISSING", {})
            return None, _error(403, {"error": "not allowed"})
        username = str(user["username"]).strip()
        if not limiter.allow(username):
            audit(event, "block", "VOICE_RATE_LIMIT", {})
            return None, _error(429, {"error": "slow down", "fallback": "text"})
        return username, None

    @router.post("/api/voice/speak")
    async def voice_speak(request: Request) -> Response:
        username, denied = gate(request, speak_limiter, "voice_tts")
        if denied is not None:
            return denied
        assert username is not None

        raw = await _read_limited(request, MAX_JSON_BYTES)
        message_id = ""
        if raw is not None:
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
                if isinstance(body, dict):
                    message_id = str(body.get("message_id") or "").strip()
            except (ValueError, UnicodeDecodeError):
                message_id = ""
        if not _MESSAGE_ID_RE.fullmatch(message_id):
            return _error(400, {"error": "bad request"})

        # Same 404 for a missing id and for another client's message (S15).
        try:
            text = get_bot_message(message_id, username)
        except Exception as exc:  # fail closed: nothing is spoken
            audit("voice_tts", "fallback", "VOICE_LOOKUP_ERROR", {"error_type": type(exc).__name__})
            return _fallback()
        if not text or not str(text).strip():
            audit("voice_tts", "block", "VOICE_MESSAGE_NOT_FOUND", {})
            return _error(404, {"error": "not found"})

        try:
            decision, safe_text = scrubber.inspect(str(text))
        except Exception as exc:  # fail closed: an unchecked text is never spoken
            audit("voice_tts", "block", "VOICE_SCRUBBER_ERROR", {"error_type": type(exc).__name__})
            return _fallback()
        if not getattr(decision, "allowed", False):
            audit("voice_tts", "block", str(getattr(decision, "rule_id", "VOICE_SCRUBBED")), {})
            return _fallback()

        api_key = _voice_enabled()
        if api_key is None:
            audit("voice_tts", "fallback", "VOICE_DISABLED", {})
            return _fallback()

        spoken = str(safe_text)[:MAX_SPEAK_CHARS]
        language = _pick_language(spoken)
        voice_id = _pick_voice_id(language)
        client = ElevenLabsClient(
            api_key,
            voice_id=voice_id,
            model_id=TTS_MODEL_ID,
            output_format=OUTPUT_FORMAT,
            cache=tts_cache,
        )
        try:
            audio, cache_hit = await run_in_threadpool(
                client.synthesize_mp3, spoken, language_code=language
            )
        except TTSBudgetExceededError:
            audit("voice_tts", "fallback", "VOICE_BUDGET_USED", {"chars": len(spoken)})
            return _fallback()
        except Exception as exc:
            audit("voice_tts", "fallback", "VOICE_TTS_ERROR", {"error_type": type(exc).__name__})
            return _fallback()

        audit("voice_tts", "allow", "TTS_CACHE_HIT" if cache_hit else "TTS_LIVE", {"chars": len(spoken)})
        headers = {"Cache-Control": "no-store"}
        if len(str(safe_text)) > MAX_SPEAK_CHARS:
            headers["X-Tejo-Voice-Truncated"] = "1"  # the page says only the first part is read (R16)
        return Response(content=audio, media_type="audio/mpeg", headers=headers)

    @router.post("/api/voice/listen")
    async def voice_listen(request: Request) -> Response:
        username, denied = gate(request, listen_limiter, "voice_stt")
        if denied is not None:
            return denied

        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type not in ALLOWED_AUDIO:
            audit("voice_stt", "block", "VOICE_BAD_TYPE", {})
            return _error(415, {"error": "unsupported audio type"})

        audio = await _read_limited(request, MAX_AUDIO_BYTES)
        if audio is None:
            audit("voice_stt", "block", "VOICE_TOO_LARGE", {})
            return _error(413, {"error": "recording too large"})
        if not audio:
            return _error(400, {"error": "bad request"})
        if not _looks_like_audio(content_type, audio):
            audit("voice_stt", "block", "VOICE_BAD_AUDIO", {})
            return _error(415, {"error": "unsupported audio type"})

        api_key = _voice_enabled()
        if api_key is None:
            audit("voice_stt", "fallback", "VOICE_DISABLED", {})
            return _fallback()

        try:
            async with httpx.AsyncClient(timeout=STT_TIMEOUT_SECONDS) as http:
                resp = await http.post(
                    STT_URL,
                    headers={"xi-api-key": api_key},
                    data={"model_id": STT_MODEL_ID},
                    files={"file": (f"question.{_AUDIO_EXT[content_type]}", audio, content_type)},
                )
            if resp.status_code != 200:
                audit("voice_stt", "fallback", "VOICE_STT_HTTP", {"status": resp.status_code})
                return _fallback()
            data = resp.json()
        except Exception as exc:
            audit("voice_stt", "fallback", "VOICE_STT_ERROR", {"error_type": type(exc).__name__})
            return _fallback()

        text = str(data.get("text") or "").strip()[:MAX_TRANSCRIPT_CHARS] if isinstance(data, dict) else ""
        language = str(data.get("language_code") or "")[:8] if isinstance(data, dict) else ""
        audit("voice_stt", "allow", "STT_OK", {"bytes": len(audio), "chars": len(text)})
        return JSONResponse(
            content={"text": text, "language": language},
            headers={"Cache-Control": "no-store"},
        )

    return router
