"""One small function to ask the staff AI model for text. It never sends tools."""

from __future__ import annotations

import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import httpx

TIMEOUT_SECONDS = 45
SERVER_ERRORS = {500, 502, 503, 504}
SERVER_ERROR_WAIT_SECONDS = 2.0
MAX_ANSWER_TOKENS = 800
DEFAULT_MAX_CALLS = 300
DEFAULT_CALLS_PER_MINUTE = 6
DEFAULT_RETRY_AFTER_SECONDS = 60.0
MAX_RETRY_AFTER_SECONDS = 300.0
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True)
class AIResult:
    """Either ok with text, or not ok with a short reason that is safe to log.

    `busy` means a speed or spending limit was reached, so nothing is wrong with the
    request itself and it can be tried again later.
    """

    ok: bool
    text: str = ""
    reason: str = ""
    total_tokens: int = 0
    busy: bool = False


def _setting(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip())
    except ValueError:
        return default


class CallLimits:
    """How many requests may still be sent. Safe with several threads.

    The AI server allows a fixed number of calls a minute per person, shared with the
    live client chat, so staff drafts only use a small part of it.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._recent: deque[float] = deque()
        self._paused_until = 0.0
        self.used = 0

    def take(self) -> str:
        """Reserve one request. Returns an empty string, or the reason it must wait."""
        with self._lock:
            now = self._clock()
            while self._recent and now - self._recent[0] >= 60:
                self._recent.popleft()
            if self.used >= _setting("AI_STAFF_MAX_CALLS", DEFAULT_MAX_CALLS):
                return "Staff AI call limit reached"
            if now < self._paused_until:
                return "AI server is busy, try again shortly"
            if len(self._recent) >= _setting("AI_STAFF_RPM", DEFAULT_CALLS_PER_MINUTE):
                return "Staff AI calls per minute reached, try again shortly"
            self._recent.append(now)
            self.used += 1
            return ""

    def pause(self, seconds: float) -> None:
        """Send nothing more until the server's Retry-After has passed."""
        with self._lock:
            self._paused_until = max(self._paused_until, self._clock() + seconds)


LIMITS = CallLimits()


def ask_ai(
    messages: list[dict[str, str]],
    *,
    max_tokens: int = MAX_ANSWER_TOKENS,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> AIResult:
    """Send messages to the model. Returns a clear failure and never raises.

    `transport` and `sleep` exist so that tests need no internet and no waiting.
    """
    if os.environ.get("DEMO_MODE", "offline").strip().lower() == "offline":
        return AIResult(False, reason="AI is off (DEMO_MODE is offline)")
    base = os.environ.get("AI_NIGHT_BASE_URL", "").strip().rstrip("/")
    key = os.environ.get("AI_NIGHT_KEY", "").strip()
    if not base or not key:
        return AIResult(False, reason="AI address or key is not set")
    if not base.startswith("https://"):
        return AIResult(False, reason="AI address must use https")

    payload = {
        "model": os.environ.get("AI_NIGHT_STAFF_MODEL", "").strip() or "deepseek",
        "messages": messages,
        "max_tokens": max_tokens,
    }
    # Redirects are not followed, so the key is only ever sent to the address above.
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, transport=transport) as client:
            for attempt in (1, 2):
                # A retry is paid for too, so it counts as a call.
                wait_reason = LIMITS.take()
                if wait_reason:
                    return AIResult(False, reason=wait_reason, busy=True)
                response = client.post(
                    f"{base}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {key}"},
                )
                if response.status_code not in SERVER_ERRORS or attempt == 2:
                    break
                sleep(SERVER_ERROR_WAIT_SECONDS)
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
        # Only the error type: the full message could contain the address.
        return AIResult(False, reason=f"AI request failed ({type(exc).__name__})")

    if response.status_code == 429:
        # Never wait here: a person is looking at the screen.
        LIMITS.pause(_retry_after(response))
        return AIResult(False, reason="AI server is busy, try again shortly", busy=True)
    if response.status_code != 200:
        return AIResult(False, reason=f"AI answered with HTTP {response.status_code}")
    return _read_answer(response)


def _retry_after(response: httpx.Response) -> float:
    try:
        seconds = float(response.headers.get("Retry-After", ""))
    except ValueError:
        return DEFAULT_RETRY_AFTER_SECONDS
    if not seconds >= 0:  # negative, or not a number
        return DEFAULT_RETRY_AFTER_SECONDS
    return min(seconds, MAX_RETRY_AFTER_SECONDS)


def _read_answer(response: httpx.Response) -> AIResult:
    try:
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        cut_off = data["choices"][0].get("finish_reason") == "length"
        tokens = (data.get("usage") or {}).get("total_tokens")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return AIResult(False, reason="AI answer had an unexpected format")
    tokens = tokens if isinstance(tokens, int) else 0
    if cut_off:
        return AIResult(
            False, reason="AI answer was cut off at the length limit", total_tokens=tokens
        )
    if not isinstance(content, str):
        return AIResult(False, reason="AI answer was empty", total_tokens=tokens)
    text = _THINK_RE.sub("", content)
    if "<think>" in text.lower():
        # The answer was cut off while the model was still thinking.
        text = text[: text.lower().index("<think>")]
    text = text.strip()
    if not text:
        return AIResult(False, reason="AI answer was empty", total_tokens=tokens)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # half characters such as "\ud800"
        return AIResult(
            False, reason="AI answer contained invalid characters", total_tokens=tokens
        )
    return AIResult(True, text=text, total_tokens=tokens)
