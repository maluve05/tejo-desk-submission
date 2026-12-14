"""Server-side Equibles REST API client with caching and explicit source citations.

Two kinds of answer:
- `get_prices` and `get_profile` pass on what Equibles sent, for the chat tools.
- `latest_prices` and `prices_on` return checked prices with their value in euros, for
  our own calculations. A price that cannot be found is listed with a reason. It is
  never replaced by a guess.

Everything from Equibles is untrusted data, so each value is checked before it is used.
The key is only ever sent to EQUIBLES_BASE_URL, and is never saved or logged.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

EQUIBLES_BASE_URL = "https://api.equibles.com/v1"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "equibles"
TIMEOUT_SECONDS = 15
MAX_PARALLEL_REQUESTS = 8
MAX_TICKERS_PER_REQUEST = 100
LATEST_TTL_SECONDS = 15 * 60
RETRY_WAIT_SECONDS = 60  # after a failed request, use saved prices for this long
MIN_REQUESTS_LEFT = 10
MAX_PAUSE_SECONDS = 24 * 3600
SETTLED_AFTER_DAYS = 5  # by then every exchange has published that day's prices
LOOK_BACK_DAYS = 10  # enough to find the last price before a weekend or holiday
RATE_NOTE = "one exchange, not an official rate"

_TICKER_RE = re.compile(r"^(?:[A-Z]{2,5}:[A-Z0-9.\-]{1,12}|[A-Z0-9.\-]{1,12})$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True)
class Price:
    """One closing price, with its value in euros at the rate of the same date."""

    equibles_id: str
    value: float
    adjusted: float  # corrected for dividends and splits, to compare two dates
    currency: str
    date: str
    value_eur: float
    adjusted_eur: float
    source: dict[str, str]
    rate: float | None = None  # units of `currency` for one euro
    rate_date: str | None = None
    rate_source: dict[str, str] | None = None
    old: bool = False  # Equibles could not be asked again, so this is the last saved one


@dataclass(frozen=True)
class Prices:
    """Prices that were found, and the reason for each one that was not."""

    found: dict[str, Price] = field(default_factory=dict)
    missing: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _Reply:
    status: int  # 0 if no request was sent or no answer came back
    data: dict[str, Any] = field(default_factory=dict)
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status == 200


def _number(value: Any) -> float | None:
    """A normal number above zero, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) and number > 0 else None


def _day(value: Any) -> str | None:
    """The date at the start of "2026-12-11" or "2026-12-11T00:00:00+00:00", or None."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def _days_before(day: str, days: int) -> str:
    return (date.fromisoformat(day) - timedelta(days=days)).isoformat()


def _source(label: str, day: str) -> dict[str, str]:
    return {"kind": "equibles", "label": f"Equibles {label}", "date": day}


class EquiblesClient:
    """Thin cached wrapper over Equibles REST endpoints. Safe with several threads.

    `transport`, `clock` and `cache_dir` exist so that tests need no internet, no waiting
    and no shared folder.
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        ttl_seconds: int = 300,
        cache_dir: Path | None = None,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._explicit_key = api_key
        self.ttl_seconds = ttl_seconds
        self.requests_sent = 0
        self._cache_dir = cache_dir or DEFAULT_CACHE_DIR
        self._transport = transport
        self._clock = clock
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._http: httpx.Client | None = None
        self._slots = threading.BoundedSemaphore(MAX_PARALLEL_REQUESTS)
        self._paused_until = 0.0
        # One thread refreshes prices at a time. The others wait and use its result.
        self._price_lock = threading.Lock()
        self._saved: dict[str, dict[str, Price]] = {}  # file name -> prices
        self._fetched_at: dict[str, float] = {}  # latest prices: when each was fetched
        self._not_found: dict[tuple[str, str], float] = {}
        self._retry_at: dict[str, float] = {}
        self._failure: dict[str, str] = {}

    @property
    def api_key(self) -> str:
        if self._explicit_key is not None:
            return self._explicit_key.strip()
        return os.environ.get("EQUIBLES_API_KEY", "").strip()

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    @staticmethod
    def validate_id(equibles_id: str) -> str:
        cleaned = (equibles_id or "").strip().upper()
        # Dots alone would change the web address instead of naming a stock.
        if not _TICKER_RE.fullmatch(cleaned) or not re.search(r"[A-Z0-9]", cleaned):
            raise ValueError("equibles_id must look like XLIS:EDP or MSFT")
        return cleaned

    # ---- requests --------------------------------------------------------

    def _call(self, path: str) -> _Reply:
        """Send one GET. Never raises, and never sends when a limit was reached."""
        key = self.api_key
        if not key:
            return _Reply(0, reason="EQUIBLES_API_KEY not set on server")
        with self._slots:
            with self._lock:
                if self._clock() < self._paused_until:
                    return _Reply(0, reason="Equibles request limit reached, try again later")
                self.requests_sent += 1
                if self._http is None:
                    # Redirects are not followed, so the key stays with Equibles.
                    self._http = httpx.Client(
                        timeout=TIMEOUT_SECONDS, transport=self._transport
                    )
            try:
                response = self._http.get(
                    f"{EQUIBLES_BASE_URL}{path}",
                    headers={
                        "Authorization": f"Bearer {key}",
                        "Accept": "application/json",
                        "User-Agent": "TejoDeskAI/1.0",
                    },
                )
            except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
                return _Reply(0, reason=f"Equibles request failed ({type(exc).__name__})")
            self._respect_limits(response)
        if response.status_code != 200:
            return _Reply(response.status_code, reason=f"Equibles HTTP {response.status_code}")
        try:
            data = response.json()
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            return _Reply(0, reason="Equibles sent an unexpected answer")
        return _Reply(200, data)

    def _respect_limits(self, response: httpx.Response) -> None:
        def header(name: str) -> float | None:
            try:
                number = float(response.headers.get(name, ""))
            except ValueError:
                return None
            return number if math.isfinite(number) and number >= 0 else None

        now = self._clock()
        wait = 0.0
        if response.status_code == 429:
            seconds = header("Retry-After")
            wait = RETRY_WAIT_SECONDS if seconds is None else seconds
        left = header("X-RateLimit-Remaining")
        if left is not None and left < MIN_REQUESTS_LEFT:
            reset = header("X-RateLimit-Reset")  # seconds since 1970
            wait = max(wait, reset - now if reset and reset > now else 3600)
        if wait > 0:
            with self._lock:
                self._paused_until = max(
                    self._paused_until, now + min(wait, MAX_PAUSE_SECONDS)
                )

    def _get_json(self, path: str, source_label: str) -> dict[str, Any]:
        now = self._clock()
        with self._lock:
            cached = self._cache.get(path)
        if cached and (now - cached[0]) < self.ttl_seconds:
            return dict(cached[1])

        if not self.configured:
            return {
                "status": "unavailable",
                "reason": "EQUIBLES_API_KEY not set on server",
                "source": source_label,
            }
        reply = self._call(path)
        if not reply.ok:
            if cached:
                # The label already says on which day this was fetched.
                return {**cached[1], "old": True}
            return {"status": "error", "reason": reply.reason, "source": source_label}

        out = {
            "status": "ok",
            "source": f"{source_label}, fetched {date.today().isoformat()}",
            "data": reply.data,
        }
        with self._lock:
            self._cache[path] = (now, out)
        return dict(out)

    # ---- raw answers, for the chat tools ---------------------------------

    def get_prices(self, equibles_id: str, start_date: str = "") -> dict[str, Any]:
        try:
            ticker = self.validate_id(equibles_id)
        except ValueError as exc:
            return {"status": "error", "reason": str(exc)}

        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", (start_date or "").strip()):
            start = start_date.strip()
        else:
            start = date.fromordinal(date.today().toordinal() - 14).isoformat()

        encoded = urllib.parse.quote(ticker, safe=":")
        path = f"/stocks/{encoded}/prices?startDate={start}"
        return self._get_json(path, f"Equibles /v1/stocks/{ticker}/prices (startDate {start})")

    def get_profile(self, equibles_id: str) -> dict[str, Any]:
        try:
            ticker = self.validate_id(equibles_id)
        except ValueError as exc:
            return {"status": "error", "reason": str(exc)}

        encoded = urllib.parse.quote(ticker, safe=":")
        path = f"/stocks/{encoded}"
        return self._get_json(path, f"Equibles /v1/stocks/{ticker}")

    # ---- raw answers about earnings calls --------------------------------

    def get_earnings_calls(self, equibles_id: str) -> dict[str, Any]:
        path = f"/stocks/{self._encoded(equibles_id)}/investor-events"
        return self._get_json(f"{path}?eventType=EarningsCall&limit=25", f"Equibles /v1{path}")

    def get_earnings_call(self, equibles_id: str, year: int, quarter: int) -> dict[str, Any]:
        path = f"/stocks/{self._encoded(equibles_id)}/earnings-calls/{year:d}/{quarter:d}"
        return self._get_json(path, f"Equibles /v1{path}")

    def get_call_speakers(
        self, equibles_id: str, year: int, quarter: int, offset: int = 0
    ) -> dict[str, Any]:
        stock = self._encoded(equibles_id)
        path = f"/stocks/{stock}/earnings-calls/{year:d}/{quarter:d}/speakers"
        return self._get_json(f"{path}?limit=200&offset={offset:d}", f"Equibles /v1{path}")

    def get_income_statement(self, equibles_id: str) -> dict[str, Any]:
        path = f"/stocks/{self._encoded(equibles_id)}/financial-statements/income"
        return self._get_json(path, f"Equibles /v1{path}")

    # ---- raw answers for the morning briefing ----------------------------

    def get_index_levels(self) -> dict[str, Any]:
        return self._get_json("/indexes/levels", "Equibles /v1/indexes/levels")

    def get_exchange_rates(self, base: str, quote: str, start: str) -> dict[str, Any]:
        """Daily rates since a date, newest day included even if it is not over."""
        if not (_CURRENCY_RE.fullmatch(base) and _CURRENCY_RE.fullmatch(quote) and _day(start)):
            return {"status": "error", "reason": "Not a valid currency pair or date"}
        path = f"/forex/{base}{quote}/prices"
        return self._get_json(f"{path}?startDate={_day(start)}", f"Equibles /v1{path}")

    def _encoded(self, equibles_id: str) -> str:
        return urllib.parse.quote(self.validate_id(equibles_id), safe=":")

    # ---- checked prices in euros, for our own calculations ---------------

    def latest_prices(self, equibles_ids: Iterable[str]) -> Prices:
        """The last closing price of each stock. Kept for 15 minutes.

        If Equibles fails, the last saved price is returned with `old` set and its real
        date, also after a restart.
        """
        ids, missing = self._clean_ids(equibles_ids)
        with self._price_lock:
            now = self._clock()
            wanted = [
                i
                for i in ids
                if not self._is_recent(self._fetched_at.get(i), now)
                and not self._is_recent(self._not_found.get(("latest", i)), now)
            ]
            if wanted and now >= self._retry_at.get("latest", 0):
                self._refresh_latest(wanted, now)
            saved = self._load("latest")
            found = {
                i: replace(saved[i], old=not self._is_recent(self._fetched_at.get(i), now))
                for i in ids
                if i in saved
            }
            missing.update(
                {i: self._why_missing("latest", i) for i in ids if i not in saved}
            )
        return Prices(found, missing)

    def prices_on(self, equibles_ids: Iterable[str], day: str) -> Prices:
        """Each stock's last closing price on or before a past day.

        These do not change any more, so each one is fetched once and then read from disk.
        """
        if _day(day) != day or day > _days_before(self._today(), SETTLED_AFTER_DAYS):
            raise ValueError(f"day must be a date at least {SETTLED_AFTER_DAYS} days ago")
        ids, missing = self._clean_ids(equibles_ids)
        with self._price_lock:
            now = self._clock()
            saved = self._load(day)
            wanted = [
                i
                for i in ids
                if i not in saved
                and not self._is_recent(self._not_found.get((day, i)), now)
            ]
            if wanted and now >= self._retry_at.get(day, 0):
                self._fetch_day(wanted, day, now)
                saved = self._load(day)
            found = {i: saved[i] for i in ids if i in saved}
            missing.update({i: self._why_missing(day, i) for i in ids if i not in saved})
        return Prices(found, missing)

    # ---- internals -------------------------------------------------------

    def _today(self) -> str:
        return datetime.fromtimestamp(self._clock(), timezone.utc).date().isoformat()

    @staticmethod
    def _is_recent(moment: float | None, now: float) -> bool:
        return moment is not None and now - moment < LATEST_TTL_SECONDS

    def _clean_ids(self, equibles_ids: Iterable[str]) -> tuple[list[str], dict[str, str]]:
        ids, missing = [], {}
        for equibles_id in dict.fromkeys(equibles_ids):
            try:
                ids.append(self.validate_id(equibles_id))
            except (ValueError, AttributeError):
                missing[str(equibles_id)] = "Not a valid Equibles id"
        return list(dict.fromkeys(ids)), missing

    def _why_missing(self, name: str, equibles_id: str) -> str:
        if (name, equibles_id) in self._not_found:
            return "Equibles has no price for this stock"
        return self._failure.get(name) or "Equibles sent no price that can be used"

    def _failed(self, name: str, reason: str, now: float) -> None:
        self._failure[name] = reason
        self._retry_at[name] = now + RETRY_WAIT_SECONDS

    def _refresh_latest(self, ids: list[str], now: float) -> None:
        self._failure.pop("latest", None)
        rows = []
        for at in range(0, len(ids), MAX_TICKERS_PER_REQUEST):
            batch = ids[at : at + MAX_TICKERS_PER_REQUEST]
            tickers = urllib.parse.quote(",".join(batch), safe=":,")
            reply = self._call(f"/prices/latest?tickers={tickers}")
            if not reply.ok:
                self._failed("latest", reply.reason, now)
                continue
            not_found = reply.data.get("notFound")
            for equibles_id in not_found if isinstance(not_found, list) else []:
                if equibles_id in batch:
                    self._not_found[("latest", equibles_id)] = now
            data = reply.data.get("data")
            for row in data if isinstance(data, list) else []:
                if isinstance(row, dict) and row.get("ticker") in batch:
                    label = "/v1/prices/latest"
                    rows.append((row["ticker"], row.get("currency"), row, label))
        new = self._in_euros("latest", rows, now)
        for equibles_id in new:
            self._fetched_at[equibles_id] = now
            self._not_found.pop(("latest", equibles_id), None)
        self._save("latest", new)

    def _fetch_day(self, ids: list[str], day: str, now: float) -> None:
        self._failure.pop(day, None)
        start = _days_before(day, LOOK_BACK_DAYS)

        def fetch(equibles_id: str) -> _Reply:
            encoded = urllib.parse.quote(equibles_id, safe=":")
            return self._call(f"/stocks/{encoded}/prices?startDate={start}&endDate={day}")

        with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REQUESTS) as pool:
            replies = dict(zip(ids, pool.map(fetch, ids), strict=True))
        rows = []
        for equibles_id, reply in replies.items():
            if reply.status == 404:
                self._not_found[(day, equibles_id)] = now
                continue
            if not reply.ok:
                self._failed(day, reply.reason, now)
                continue
            data = reply.data.get("data")
            days = [
                row
                for row in (data if isinstance(data, list) else [])
                if isinstance(row, dict) and start <= (_day(row.get("date")) or "") <= day
            ]
            if days and reply.data.get("ticker") == equibles_id:
                row = max(days, key=lambda r: r["date"])
                label = f"/v1/stocks/{equibles_id}/prices"
                rows.append((equibles_id, reply.data.get("currency"), row, label))
            else:
                self._not_found[(day, equibles_id)] = now
        self._save(day, self._in_euros(day, rows, now))

    def _in_euros(
        self, name: str, rows: list[tuple[str, Any, dict[str, Any], str]], now: float
    ) -> dict[str, Price]:
        """Check each row and add its value in euros. Rows that cannot be used are left out."""
        checked = []
        for equibles_id, currency, row, label in rows:
            value, adjusted = _number(row.get("close")), _number(row.get("adjustedClose"))
            day = _day(row.get("date"))
            if (
                value is None
                or adjusted is None
                or day is None
                or day > self._today()
                or not isinstance(currency, str)
                or not _CURRENCY_RE.fullmatch(currency)
            ):
                continue
            checked.append((equibles_id, value, adjusted, currency, day, _source(label, day)))

        rates = {}
        for currency in sorted({c[3] for c in checked} - {"EUR"}):
            days = [c[4] for c in checked if c[3] == currency]
            rates[currency] = self._rates(currency, min(days), max(days))

        prices = {}
        for equibles_id, value, adjusted, currency, day, source in checked:
            if currency == "EUR":
                prices[equibles_id] = Price(
                    equibles_id, value, adjusted, currency, day, value, adjusted, source
                )
                continue
            by_day, label = rates[currency]
            earliest = _days_before(day, LOOK_BACK_DAYS)
            rate_day = max((d for d in by_day if earliest <= d <= day), default=None)
            if rate_day is None:
                self._failed(name, f"No exchange rate from {currency} to euros", now)
                continue
            rate = by_day[rate_day]  # foreign units for one euro, so divide
            prices[equibles_id] = Price(
                equibles_id,
                value,
                adjusted,
                currency,
                day,
                value / rate,
                adjusted / rate,
                source,
                rate,
                rate_day,
                _source(label, rate_day),
            )
        return prices

    def _rates(self, currency: str, first: str, last: str) -> tuple[dict[str, float], str]:
        """Units of a currency for one euro, by date, and where that comes from."""
        start = _days_before(first, LOOK_BACK_DAYS)
        rates, no_pair = self._pair("EUR", currency, start, last)
        if rates or not no_pair or currency == "USD":
            return rates, f"/v1/forex/EUR{currency}/prices ({RATE_NOTE})"
        dollars, _ = self._pair("EUR", "USD", start, last)
        per_dollar, _ = self._pair("USD", currency, start, last)
        return (
            {d: dollars[d] * per_dollar[d] for d in dollars.keys() & per_dollar.keys()},
            f"/v1/forex/EURUSD/prices and /v1/forex/USD{currency}/prices "
            f"({currency} through the dollar; {RATE_NOTE})",
        )

    def _pair(
        self, base: str, quote: str, start: str, end: str
    ) -> tuple[dict[str, float], bool]:
        """Daily rates of one pair, and whether Equibles says the pair does not exist."""
        reply = self._call(f"/forex/{base}{quote}/prices?startDate={start}&endDate={end}")
        if not reply.ok:
            return {}, reply.status in (400, 404)
        if (reply.data.get("baseCurrency"), reply.data.get("quoteCurrency")) != (base, quote):
            return {}, False
        rates = {}
        candles = reply.data.get("candles")
        for candle in candles if isinstance(candles, list) else []:
            if isinstance(candle, dict):
                day, rate = _day(candle.get("time")), _number(candle.get("close"))
                if day and rate and start <= day <= end:
                    rates[day] = rate
        return rates, not rates

    # ---- saved prices ----------------------------------------------------

    def _load(self, name: str) -> dict[str, Price]:
        """Saved prices by id. `name` is "latest" or a checked date, never user text."""
        if name not in self._saved:
            prices = {}
            try:
                text = (self._cache_dir / f"{name}.json").read_text(encoding="utf-8")
                for equibles_id, row in json.loads(text).items():
                    price = Price(**row)
                    numbers = (price.value, price.adjusted, price.value_eur, price.adjusted_eur)
                    if _day(price.date) and all(_number(n) for n in numbers):
                        prices[equibles_id] = price
            except (OSError, ValueError, TypeError, AttributeError):
                prices = {}  # no file yet, or a damaged one: fetch again
            self._saved[name] = prices
        return self._saved[name]

    def _save(self, name: str, new: dict[str, Price]) -> None:
        """Only prices are written: never the key, headers or the raw answer."""
        if not new:
            return
        prices = {**self._load(name), **new}
        self._saved[name] = prices
        path = self._cache_dir / f"{name}.json"
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            draft = path.with_suffix(f".{os.getpid()}.tmp")
            rows = {i: asdict(p) for i, p in prices.items()}
            draft.write_text(json.dumps(rows, indent=1), encoding="utf-8")
            os.replace(draft, path)
        except OSError:
            pass  # a read-only disk must not stop the app: memory still has them
