"""Package 4: Equibles prices. Uses fake answers, never the internet."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone

import httpx
import pytest

from tejo_desk.equibles_client import EquiblesClient

KEY = "fake-key-for-tests"
NOON = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc).timestamp()


class FakeEquibles:
    """Answers like the real API did on 14 Dec 2026, with a few stocks."""

    def __init__(self):
        self.latest = {
            "XLIS:EDP": ("EUR", "2026-12-11", 5.066),
            "XMAD:ITX": ("EUR", "2026-12-11", 50.0),
            "MSFT": ("USD", "2026-12-11", 440.0),
            "XSWX:ABC": ("CHF", "2026-12-11", 93.0),
        }
        self.history = {
            "XLIS:EDP": ("EUR", {"2026-11-27": 4.9, "2026-11-30": 5.0}),
            "MSFT": ("USD", {"2026-11-27": 480.0}),
        }
        self.rates = {
            "EURUSD": {
                "2026-11-27": 1.2, "2026-11-30": 1.25, "2026-12-10": 1.05, "2026-12-11": 1.1,
                "2026-12-14": 9.9,
            },
            "EURCHF": {"2026-12-11": 0.93},
        }  # fmt: skip
        self.requests: list[httpx.Request] = []
        self.override = None
        self.headers = {"X-RateLimit-Remaining": "99000"}
        self.lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        with self.lock:
            self.requests.append(request)
        if self.override:
            answer = self.override(request)
            if isinstance(answer, Exception):
                raise answer
            if answer is not None:
                return answer
        path, params = request.url.path, request.url.params
        if path == "/v1/prices/latest":
            asked = params["tickers"].split(",")
            rows = [
                {"ticker": t, "currency": c, "date": d, "close": p, "adjustedClose": p}
                for t, (c, d, p) in self.latest.items()
                if t in asked
            ]
            return self.ok({"data": rows, "notFound": [t for t in asked if t not in self.latest]})
        if path.startswith("/v1/stocks/"):
            ticker = path.split("/")[3]
            if ticker not in self.history:
                return httpx.Response(404, json={"error": "no"}, headers=self.headers)
            currency, days = self.history[ticker]
            rows = [
                {"date": d, "close": p, "adjustedClose": p * 0.9}
                for d, p in sorted(days.items(), reverse=True)
            ]
            return self.ok({"ticker": ticker, "currency": currency, "data": rows})
        pair = path.split("/")[3]
        if pair not in self.rates:
            return httpx.Response(404, json={"error": "no"}, headers=self.headers)
        candles = [
            {"time": f"{d}T00:00:00+00:00", "close": r} for d, r in self.rates[pair].items()
        ]
        return self.ok(
            {"baseCurrency": pair[:3], "quoteCurrency": pair[3:], "candles": candles}
        )

    def ok(self, body) -> httpx.Response:
        return httpx.Response(200, json=body, headers=self.headers)


class Clock:
    def __init__(self):
        self.time = NOON

    def __call__(self):
        return self.time


@pytest.fixture()
def server():
    return FakeEquibles()


@pytest.fixture()
def clock():
    return Clock()


@pytest.fixture()
def make(server, clock, tmp_path):
    return lambda: EquiblesClient(
        KEY, transport=httpx.MockTransport(server), clock=clock, cache_dir=tmp_path / "eq"
    )


@pytest.fixture()
def client(make):
    return make()


def paths(server):
    return [r.url.path for r in server.requests]


# ---- Latest prices --------------------------------------------------------


def test_latest_prices_in_one_request_and_in_euros(client, server):
    prices = client.latest_prices(["XLIS:EDP", "MSFT", "XSWX:NESN"])
    assert paths(server) == ["/v1/prices/latest", "/v1/forex/EURUSD/prices"]
    edp, msft = prices.found["XLIS:EDP"], prices.found["MSFT"]
    assert (edp.value, edp.currency, edp.value_eur, edp.rate) == (5.066, "EUR", 5.066, None)
    assert edp.source == {
        "kind": "equibles",
        "label": "Equibles /v1/prices/latest",
        "date": "2026-12-11",
    }
    # Dollars per euro, so divide. The rate of the price's own date, not today's.
    assert msft.value_eur == pytest.approx(440 / 1.1)
    assert (msft.value, msft.currency, msft.rate_date) == (440.0, "USD", "2026-12-11")
    assert "not an official rate" in msft.rate_source["label"]
    assert not msft.old
    assert prices.missing == {"XSWX:NESN": "Equibles has no price for this stock"}
    assert client.requests_sent == 2


def test_the_key_is_sent_in_the_header_only(client, server):
    client.latest_prices(["MSFT"])
    for request in server.requests:
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert str(request.url).startswith("https://api.equibles.com/v1/")
        assert KEY not in str(request.url)


def test_key_is_not_sent_to_a_redirect(client, server):
    server.override = lambda r: httpx.Response(302, headers={"Location": "https://evil.test/"})
    assert client.latest_prices(["MSFT"]).found == {}
    assert len(server.requests) == 1


def test_more_than_100_stocks_are_split(client, server):
    client.latest_prices([f"T{n}" for n in range(150)])
    sizes = [len(r.url.params["tickers"].split(",")) for r in server.requests]
    assert sizes == [100, 50]


def test_latest_prices_are_kept_for_15_minutes(client, server, clock):
    ids = ["XLIS:EDP", "XSWX:NESN"]
    client.latest_prices(ids)
    clock.time += 14 * 60
    client.latest_prices(ids)
    assert len(server.requests) == 1  # a stock that was not found is not asked again either
    clock.time += 2 * 60
    server.latest["XLIS:EDP"] = ("EUR", "2026-12-14", 6.0)
    assert client.latest_prices(ids).found["XLIS:EDP"].value == 6.0
    assert len(server.requests) == 2


def test_many_people_at_once_cost_one_request(client, server):
    threads = [
        threading.Thread(target=client.latest_prices, args=(["XLIS:EDP"],)) for _ in range(12)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(server.requests) == 1


# ---- Currencies -----------------------------------------------------------


def test_rate_from_the_last_day_before_the_price(client, server):
    del server.rates["EURUSD"]["2026-12-11"]
    price = client.latest_prices(["MSFT"]).found["MSFT"]
    assert (price.rate_date, price.rate) == ("2026-12-10", 1.05)
    assert price.value_eur == pytest.approx(440 / 1.05)


def test_each_price_uses_the_rate_of_its_own_date(client, server):
    server.latest["NVDA"] = ("USD", "2026-12-10", 100.0)
    found = client.latest_prices(["MSFT", "NVDA"]).found
    assert (found["MSFT"].rate_date, found["NVDA"].rate_date) == ("2026-12-11", "2026-12-10")
    assert found["NVDA"].value_eur == pytest.approx(100 / 1.05)


def test_francs_use_the_direct_pair_when_there_is_one(client, server):
    price = client.latest_prices(["XSWX:ABC"]).found["XSWX:ABC"]
    assert price.value_eur == pytest.approx(100)
    assert "EURCHF" in price.rate_source["label"]
    assert "dollar" not in price.rate_source["label"]


def test_francs_go_through_the_dollar_without_a_direct_pair(client, server):
    del server.rates["EURCHF"]
    server.rates["USDCHF"] = {"2026-12-11": 0.8}
    price = client.latest_prices(["XSWX:ABC"]).found["XSWX:ABC"]
    assert price.value_eur == pytest.approx(93 / (1.1 * 0.8))
    assert "through the dollar" in price.rate_source["label"]


@pytest.mark.parametrize("problem", ["no pair", "server error", "too old", "wrong way round"])
def test_no_euro_value_without_a_rate(client, server, problem):
    if problem == "no pair":
        server.rates = {}
    elif problem == "server error":
        server.override = lambda r: httpx.Response(500) if "/forex/" in r.url.path else None
    elif problem == "too old":
        server.rates["EURUSD"] = {"2026-11-20": 1.1}
    else:
        body = {"baseCurrency": "USD", "quoteCurrency": "EUR", "candles": []}
        server.override = lambda r: server.ok(body) if "/forex/" in r.url.path else None
    prices = client.latest_prices(["MSFT", "XLIS:EDP"])
    assert set(prices.found) == {"XLIS:EDP"}
    assert prices.missing["MSFT"] == "No exchange rate from USD to euros"


# ---- Past prices ----------------------------------------------------------


def test_past_price_is_the_last_one_on_or_before_the_day(client):
    prices = client.prices_on(["XLIS:EDP", "MSFT", "XSWX:NESN"], "2026-11-30")
    edp, msft = prices.found["XLIS:EDP"], prices.found["MSFT"]
    assert (edp.date, edp.value, edp.adjusted) == ("2026-11-30", 5.0, 4.5)
    assert edp.source["label"] == "Equibles /v1/stocks/XLIS:EDP/prices"
    assert (msft.date, msft.rate_date) == ("2026-11-27", "2026-11-27")
    assert msft.value_eur == pytest.approx(480 / 1.2)
    assert msft.adjusted_eur == pytest.approx(432 / 1.2)
    assert set(prices.missing) == {"XSWX:NESN"}


def test_past_prices_are_fetched_once_even_after_a_restart(client, make, server):
    first = client.prices_on(["XLIS:EDP", "MSFT"], "2026-11-30")
    count = len(server.requests)
    assert client.prices_on(["XLIS:EDP", "MSFT"], "2026-11-30") == first
    assert make().prices_on(["XLIS:EDP", "MSFT"], "2026-11-30") == first
    assert len(server.requests) == count


def test_only_the_failed_stock_is_fetched_again(client, server, clock):
    server.override = lambda r: httpx.Response(500) if "MSFT" in r.url.path else None
    prices = client.prices_on(["XLIS:EDP", "MSFT"], "2026-11-30")
    assert prices.missing == {"MSFT": "Equibles HTTP 500"}
    server.override = None
    server.requests.clear()
    client.prices_on(["XLIS:EDP", "MSFT"], "2026-11-30")
    assert server.requests == []  # a short break after a failure
    clock.time += 61
    assert client.prices_on(["XLIS:EDP", "MSFT"], "2026-11-30").missing == {}
    assert paths(server) == ["/v1/stocks/MSFT/prices", "/v1/forex/EURUSD/prices"]


def test_never_more_than_eight_requests_at_once(client, server):
    running, most, lock = 0, 0, threading.Lock()

    def slow(_request):
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.02)
        with lock:
            running -= 1

    server.override = slow
    client.prices_on([f"T{n}" for n in range(30)], "2026-11-30")
    assert most == 8


@pytest.mark.parametrize("day", ["2026-12-13", "2027-01-01", "30/11/2026", "../latest", ""])
def test_only_settled_days_can_be_saved(client, server, day):
    with pytest.raises(ValueError):
        client.prices_on(["MSFT"], day)
    assert server.requests == []


# ---- When Equibles fails --------------------------------------------------


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("no network"),
        httpx.ReadTimeout("slow"),
        httpx.Response(500),
        httpx.Response(401),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=["not", "expected"]),
    ],
    ids=["network", "timeout", "500", "401", "html", "list"],
)
def test_failure_uses_the_last_saved_price_marked_old(client, make, server, clock, failure):
    client.latest_prices(["XLIS:EDP"])
    clock.time += 16 * 60
    server.override = lambda r: failure
    for someone in (client, make()):  # also after a restart
        price = someone.latest_prices(["XLIS:EDP"]).found["XLIS:EDP"]
        assert (price.old, price.value, price.date) == (True, 5.066, "2026-12-11")
        missing = someone.latest_prices(["XMAD:ITX"]).missing["XMAD:ITX"]
        assert missing.startswith("Equibles") and KEY not in missing
    server.override = None
    clock.time += 61
    assert client.latest_prices(["XLIS:EDP"]).found["XLIS:EDP"].old is False


def test_no_request_without_a_key(server, tmp_path, monkeypatch):
    monkeypatch.delenv("EQUIBLES_API_KEY", raising=False)
    client = EquiblesClient(transport=httpx.MockTransport(server), cache_dir=tmp_path)
    prices = client.latest_prices(["MSFT"])
    assert prices.missing == {"MSFT": "EQUIBLES_API_KEY not set on server"}
    assert client.get_prices("MSFT")["status"] == "unavailable"
    assert server.requests == []


def test_stops_calling_when_few_requests_are_left(client, server, clock):
    server.headers = {"X-RateLimit-Remaining": "9", "X-RateLimit-Reset": str(int(NOON) + 600)}
    client.latest_prices(["XLIS:EDP"])
    assert "limit" in client.latest_prices(["XMAD:ITX"]).missing["XMAD:ITX"]
    assert client.get_prices("MSFT")["status"] == "error"
    assert len(server.requests) == 1
    clock.time += 601
    server.headers = {"X-RateLimit-Remaining": "99000"}
    assert client.latest_prices(["XMAD:ITX"]).missing == {}


def test_ten_requests_left_is_still_fine(client, server):
    server.headers = {"X-RateLimit-Remaining": "10"}
    client.latest_prices(["XLIS:EDP"])
    client.latest_prices(["XMAD:ITX"])
    assert len(server.requests) == 2


@pytest.mark.parametrize(("header", "seconds"), [("120", 120), ("soon", 60), (None, 60)])
def test_too_many_requests_waits_as_asked(client, server, clock, header, seconds):
    headers = {} if header is None else {"Retry-After": header}
    server.override = lambda r: httpx.Response(429, headers=headers)
    client.get_prices("MSFT")
    server.override = None
    clock.time += seconds - 1
    assert client.get_prices("MSFT")["status"] == "error"
    clock.time += 1
    assert client.get_prices("MSFT")["status"] == "ok"
    assert len(server.requests) == 2


# ---- Untrusted answers and files ------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"close": 0},
        {"close": -5},
        {"close": None},
        {"close": "440"},
        {"close": True},
        {"adjustedClose": None},
        {"date": "2026-12-15"},
        {"date": "yesterday"},
        {"date": None},
        {"currency": None},
        {"currency": "GBp"},
        {"currency": "US/../D"},
        {"ticker": "NVDA"},
        {"ticker": ["MSFT"]},
    ],
    ids=str,
)
def test_strange_rows_are_never_used(client, server, change):
    row = {
        "ticker": "MSFT", "currency": "USD", "date": "2026-12-11",
        "close": 440.0, "adjustedClose": 440.0, **change,
    }  # fmt: skip
    body = {"data": [row, "text", None], "notFound": None}
    server.override = lambda r: server.ok(body) if "latest" in r.url.path else None
    prices = client.latest_prices(["MSFT"])
    assert prices.found == {} and set(prices.missing) == {"MSFT"}


def test_infinite_numbers_are_never_used(client, server):
    text = (
        '{"data": [{"ticker": "MSFT", "currency": "EUR", "date": "2026-12-11",'
        ' "close": Infinity, "adjustedClose": NaN}]}'
    )
    server.override = lambda r: httpx.Response(200, text=text)
    assert client.latest_prices(["MSFT"]).found == {}


def test_bad_ids_are_never_sent(client, server):
    prices = client.latest_prices(["", "..", "MSFT&x=1", "XLIS:EDP/../x", None])
    assert prices.found == {} and len(prices.missing) == 5
    assert client.get_prices("..")["status"] == "error"
    assert server.requests == []


def test_saved_files_hold_prices_only(client, tmp_path):
    client.latest_prices(["MSFT"])
    client.prices_on(["MSFT"], "2026-11-30")
    files = {p.name: p.read_text(encoding="utf-8") for p in (tmp_path / "eq").iterdir()}
    assert set(files) == {"latest.json", "2026-11-30.json"}
    for text in files.values():
        assert KEY not in text and "uthorization" not in text
        assert set(json.loads(text)) == {"MSFT"}


@pytest.mark.parametrize("content", ["", "{", "[]", '{"MSFT": {}}', '{"MSFT": 5}', "null"])
def test_damaged_files_are_ignored(client, tmp_path, content):
    (tmp_path / "eq").mkdir()
    (tmp_path / "eq" / "latest.json").write_text(content, encoding="utf-8")
    assert client.latest_prices(["MSFT"]).found["MSFT"].old is False


def test_works_when_nothing_can_be_saved(server, clock, tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("", encoding="utf-8")
    client = EquiblesClient(
        KEY, transport=httpx.MockTransport(server), clock=clock, cache_dir=blocked
    )
    assert client.latest_prices(["MSFT"]).found


# ---- The older methods keep their shape -----------------------------------


def test_older_methods_still_work(client, server, clock):
    out = client.get_prices("xlis:edp", start_date="2026-11-24")
    assert out["status"] == "ok"
    assert out["source"].startswith(
        "Equibles /v1/stocks/XLIS:EDP/prices (startDate 2026-11-24), fetched "
    )
    assert out["data"]["ticker"] == "XLIS:EDP"
    assert dict(server.requests[0].url.params) == {"startDate": "2026-11-24"}
    client.get_prices("XLIS:EDP", start_date="2026-11-24")
    assert len(server.requests) == 1
    server.override = lambda r: httpx.Response(500)
    assert client.get_profile("MSFT") == {
        "status": "error",
        "reason": "Equibles HTTP 500",
        "source": "Equibles /v1/stocks/MSFT",
    }
    clock.time += 301
    old = client.get_prices("XLIS:EDP", start_date="2026-11-24")
    assert old["old"] is True and old["data"] == out["data"]
