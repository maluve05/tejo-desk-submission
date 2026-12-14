"""Package 2: the staff AI call. Uses fake answers, never the internet."""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from tejo_desk import ai_client
from tejo_desk.ai_client import ask_ai

KEY = "fake-key-for-tests"
MESSAGES = [{"role": "user", "content": "hello"}]


@pytest.fixture(autouse=True)
def live_settings(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "live")
    monkeypatch.setenv("AI_NIGHT_BASE_URL", "https://ai.invalid/llm/v1/")
    monkeypatch.setenv("AI_NIGHT_KEY", KEY)
    monkeypatch.delenv("AI_NIGHT_STAFF_MODEL", raising=False)
    monkeypatch.delenv("AI_STAFF_MAX_CALLS", raising=False)
    monkeypatch.setenv("AI_STAFF_RPM", "1000")
    monkeypatch.setattr(ai_client, "LIMITS", ai_client.CallLimits())


def answer(content, status=200, **headers):
    body = {"choices": [{"message": {"content": content}}], "usage": {"total_tokens": 7}}
    return httpx.Response(status, json=body, headers=headers)


class FakeServer:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []
        self.waits: list[float] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.responses[min(len(self.requests), len(self.responses)) - 1]
        if isinstance(response, Exception):
            raise response
        return response

    def ask(self):
        return ask_ai(
            MESSAGES, transport=httpx.MockTransport(self), sleep=self.waits.append
        )


def test_sends_the_right_request_and_never_tools():
    server = FakeServer(answer("Hi"))
    result = server.ask()
    assert (result.ok, result.text, result.total_tokens) == (True, "Hi", 7)
    request = server.requests[0]
    assert str(request.url) == "https://ai.invalid/llm/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    sent = json.loads(request.content)
    assert sent["model"] == "deepseek"
    assert "tools" not in sent and "functions" not in sent
    assert sent["max_tokens"] == 800
    assert request.extensions["timeout"]["read"] == 45


def test_model_can_be_changed(monkeypatch):
    monkeypatch.setenv("AI_NIGHT_STAFF_MODEL", "kimi")
    server = FakeServer(answer("Hi"))
    server.ask()
    assert json.loads(server.requests[0].content)["model"] == "kimi"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DEMO_MODE", "offline"),
        ("DEMO_MODE", None),
        ("AI_NIGHT_KEY", None),
        ("AI_NIGHT_KEY", " "),
        ("AI_NIGHT_BASE_URL", None),
        ("AI_NIGHT_BASE_URL", "http://ai.invalid/llm/v1"),
    ],
)
def test_makes_no_call_when_off_or_not_set_up(monkeypatch, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    server = FakeServer(answer("Hi"))
    result = server.ask()
    assert not result.ok and result.reason
    assert server.requests == []


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_one_retry_then_success(status):
    server = FakeServer(answer("", status), answer("Hi"))
    assert server.ask().text == "Hi"
    assert len(server.requests) == 2
    assert server.waits == [2]


def test_only_one_retry():
    server = FakeServer(answer("", 503))
    result = server.ask()
    assert not result.ok and "503" in result.reason
    assert len(server.requests) == 2


def test_no_retry_on_a_client_error():
    server = FakeServer(answer("", 401))
    assert not server.ask().ok
    assert len(server.requests) == 1


def test_key_is_not_sent_to_a_redirect():
    server = FakeServer(httpx.Response(302, headers={"Location": "https://evil.invalid/"}))
    assert not server.ask().ok
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    ("content", "text"),
    [
        ("<think>secret plan</think>Hello", "Hello"),
        ("<THINK>a\nb</THINK>\n Hello ", "Hello"),
        ("Hello<think>cut off", "Hello"),
    ],
)
def test_thinking_is_removed(content, text):
    assert FakeServer(answer(content)).ask().text == text


@pytest.mark.parametrize(
    "response",
    [
        httpx.ConnectTimeout(f"slow {KEY}"),
        httpx.ConnectError(f"no route {KEY}"),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={}),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"choices": []}),
        answer(None),
        answer("<think>only thinking</think>"),
        answer("<think>never finished"),
    ],
)
def test_bad_answers_become_a_clear_failure_without_the_key(response):
    result = FakeServer(response).ask()
    assert not result.ok
    assert result.reason
    assert KEY not in result.reason


# ---- Spending cap ---------------------------------------------------------


def test_no_call_above_the_limit(monkeypatch):
    monkeypatch.setenv("AI_STAFF_MAX_CALLS", "2")
    server = FakeServer(answer("Hi"))
    assert [server.ask().ok for _ in range(4)] == [True, True, False, False]
    assert len(server.requests) == 2
    assert "limit" in server.ask().reason


def test_a_retry_counts_as_a_call(monkeypatch):
    monkeypatch.setenv("AI_STAFF_MAX_CALLS", "1")
    server = FakeServer(answer("", 503), answer("Hi"))
    result = server.ask()
    assert not result.ok and "limit" in result.reason
    assert len(server.requests) == 1


def test_calls_that_are_never_made_are_not_counted(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "offline")
    FakeServer(answer("Hi")).ask()
    assert ai_client.LIMITS.used == 0


@pytest.mark.parametrize(
    ("value", "limit"), [("", 300), ("abc", 300), (" 50 ", 50), ("0", 0), ("-1", 0)]
)
def test_limit_setting(monkeypatch, value, limit):
    monkeypatch.setenv("AI_STAFF_MAX_CALLS", value)
    limits = ai_client.CallLimits()
    allowed = sum(limits.take() == "" for _ in range(400))
    assert allowed == limit


def test_limit_holds_with_many_threads(monkeypatch):
    monkeypatch.setenv("AI_STAFF_MAX_CALLS", "50")
    server = FakeServer(answer("Hi"))
    results = []
    threads = [
        threading.Thread(target=lambda: results.extend(server.ask().ok for _ in range(10)))
        for _ in range(20)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 200
    assert results.count(True) == 50
    assert len(server.requests) == 50


# ---- Speed limit ----------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture()
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(ai_client, "LIMITS", ai_client.CallLimits(clock))
    return clock


def test_six_calls_a_minute_by_default(monkeypatch, clock):
    monkeypatch.delenv("AI_STAFF_RPM")
    server = FakeServer(answer("Hi"))
    results = [server.ask() for _ in range(8)]
    assert [r.ok for r in results] == [True] * 6 + [False] * 2
    assert results[-1].busy and "minute" in results[-1].reason
    assert len(server.requests) == 6
    clock.now += 59
    assert not server.ask().ok
    clock.now += 1
    assert server.ask().ok


def test_calls_per_minute_can_be_changed(monkeypatch, clock):
    monkeypatch.setenv("AI_STAFF_RPM", "2")
    server = FakeServer(answer("Hi"))
    assert [server.ask().ok for _ in range(3)] == [True, True, False]


def test_busy_server_is_not_retried_and_nobody_waits(clock):
    server = FakeServer(answer("", 429, **{"Retry-After": "30"}), answer("Hi"))
    result = server.ask()
    assert result.busy and not result.ok
    assert len(server.requests) == 1 and server.waits == []
    # Nothing is sent until Retry-After has passed.
    clock.now += 29
    assert server.ask().busy
    assert len(server.requests) == 1
    clock.now += 1
    assert server.ask().text == "Hi"


@pytest.mark.parametrize(
    ("header", "seconds"), [("9999", 300), ("soon", 60), ("-5", 60), ("nan", 60), (None, 60)]
)
def test_odd_retry_after_values(clock, header, seconds):
    headers = {} if header is None else {"Retry-After": header}
    server = FakeServer(answer("", 429, **headers), answer("Hi"))
    server.ask()
    clock.now += seconds - 1
    assert server.ask().busy
    clock.now += 1
    assert server.ask().ok


def test_cut_off_answer_is_a_clear_failure():
    body = {"choices": [{"message": {"content": "Half an ans"}, "finish_reason": "length"}]}
    result = FakeServer(httpx.Response(200, json=body)).ask()
    assert not result.ok and not result.busy
    assert "cut off" in result.reason


def test_answer_with_broken_characters_is_a_clear_failure():
    body = b'{"choices": [{"message": {"content": "hello \\ud800"}}], "usage": {"total_tokens": 7}}'
    result = FakeServer(httpx.Response(200, content=body)).ask()
    assert not result.ok and "invalid characters" in result.reason
    assert result.text == "" and result.total_tokens == 7
