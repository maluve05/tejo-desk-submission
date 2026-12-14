"""The morning briefing for analysts and the CIO.

Route: GET /api/analyst/briefing?refresh=0
Roles: analyst, cio (others get 403, visitors 401, both as {"error": "..."})
refresh=1 makes a new one, at most once a minute. Otherwise it is kept for 15 minutes.
A new one usually takes a few seconds, but up to a minute if the AI is slow. Example answer, shortened:

    {"generated_at": "2026-12-14T17:42:17Z",
     "sections": [
       {"title": "Markets overnight", "lines": [
         {"text": "US markets fell.", "sources": [], "ai": true},
         {"text": "S&P 500: -0.56% so far on 14 Dec 2026, measured by SPY, a fund that tracks the index.",
          "sources": [{"kind": "equibles", "label": "Equibles /v1/indexes/levels", "date": "2026-12-14"}]}]},
       {"title": "Biggest movers in Tejo Ibéria Equity", "lines": [
         {"text": "Galp Energia: -4.67% on 11 Dec 2026, compared with 10 Dec 2026.",
          "sources": [{"kind": "equibles", "label": "Equibles /v1/stocks/XLIS:GALP/prices", "date": "2026-12-11"},
                      {"kind": "pack", "label": "fund_holdings.csv", "date": "2026-11-30"}]}]},
       {"title": "Not included", "lines": [
         {"text": "European and Asian indexes: the Equibles index list has only US ones.", "sources": []}]}]}

- Sections, in this order: Markets overnight, Biggest movers in (each of the two funds),
  Currencies, Upcoming results, Not included. One without data is missing, and
  "Not included" says why.
- `ai` is only there, and true, on a sentence written by the AI. It has no sources. Show it
  as AI text. Many sections have none.

Code reads Equibles and writes every line and every number, each with its source. The AI
only sees those finished lines. It may add one linking sentence per section, which is left
out if it names a company, gives a number or a cause, or points the wrong way.

The only pack data used are the names of the companies our funds hold. This file must never
read clients, fund investors, staff trades, planned trades or fund limits: analysts may not
see those.
"""

from __future__ import annotations

import math
import re
import threading
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .ai_client import AIResult, ask_ai
from .auth import UserSession
from .data_store import TejoDataStore
from .earnings import (
    _CAUSE_RE,
    _DOWN_RE,
    _NOT_YET_RE,
    _UP_RE,
    ROLES,
    _fmt_day,
    _iso_day,
    _read_json,
    check_wording,
    clean_text,
)
from .equibles_client import RATE_NOTE, EquiblesClient
from .inbox import InboxError
from .portfolio import FUND_NAMES, pack_source

KEEP_FOR = timedelta(minutes=15)
REFRESH_AT_MOST_EVERY = timedelta(minutes=1)
MAX_PARALLEL_REQUESTS = 8
MOVERS_PER_SIDE = 2
LOOK_BACK_DAYS = 14
MAX_AGE_DAYS = 6  # older prices are not news
DAY_IS_OVER_HOUR = 22  # UTC: by then every exchange we use has closed
RESULTS_WITHIN_DAYS = 60
MAX_RESULTS = 8
MAX_SENTENCE_CHARS = 200
INDEXES = {
    "sp-500": "S&P 500",
    "nasdaq-100": "Nasdaq-100",
    "dow-jones": "Dow Jones",
    "russell-2000": "Russell 2000 (smaller US companies)",
}
CURRENCIES = ("USD", "GBP", "CHF")

# The AI sentence may not explain, judge or look ahead, or say when: the lines give dates.
_REASON_RE = re.compile(
    r"\b(?:because|since|amid|after|following|as|on the back|suggest\w*|signal\w*|reflect\w*"
    r"|sentiment|worr\w+|fear\w*|hope\w*|concern\w*|investors?|clients?|trad(?:e|es|ers?)"
    r"|limits?|breach\w*|overnight|today|yesterday|tomorrow|morning|week\w*|closed?)\b",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[^\W\d_]{2,}")
_ALL_RE = re.compile(
    r"\b(?:all|every|each|most|mostly|only|none|no|not|never|broad\w*|across the board|both"
    r"|mixed|sharp\w*|steep\w*|big|large\w*|small\w*|slight\w*|modest\w*)\b",
    re.IGNORECASE,
)


@dataclass
class Section:
    """One part of the briefing. `moves` holds the changes behind its lines."""

    title: str
    lines: list[dict[str, Any]] = field(default_factory=list)
    moves: list[float] = field(default_factory=list)

    def add(self, text: str, sources: list[dict[str, str]], move: float | None = None) -> None:
        self.lines.append({"text": text, "sources": sources})
        if move is not None:
            self.moves.append(move)


def _source(path: str, day: str, note: str = "") -> dict[str, str]:
    label = f"Equibles /v1{path}" + (f" ({note})" if note else "")
    return {"kind": "equibles", "label": label, "date": day}


def _positive(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value > 0 else None


def _pct(change: float) -> str:
    """With a sign, and never "-0.00%"."""
    rounded = round(change, 2)
    return f"{rounded:+.2f}%" if rounded else "0.00%"


def _rows(reply: dict[str, Any], name: str) -> list[dict[str, Any]]:
    data = reply["data"].get(name) if reply["status"] == "ok" else None
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def check_sentence(sentence: str, section: Section) -> str:
    """The AI's linking sentence, or "" if it says anything the lines do not prove."""
    text = clean_text(sentence)
    if (
        check_wording(text, "", MAX_SENTENCE_CHARS)
        or re.search(r"[.!?]\s", text)
        or any(p.search(text) for p in (_REASON_RE, _CAUSE_RE, _NOT_YET_RE, _ALL_RE))
    ):
        return ""
    # Names stay in the lines, next to their own number and source.
    if any(w[0].isupper() for w in _WORD_RE.findall(text)[1:]):
        return ""
    known = {w.lower() for line in section.lines for w in _WORD_RE.findall(line["text"])}
    if _WORD_RE.findall(text)[0].lower() in known - {"our", "the", "us"}:
        return ""
    if _UP_RE.search(text) and not (section.moves and min(section.moves) > 0):
        return ""
    if _DOWN_RE.search(text) and not (section.moves and max(section.moves) < 0):
        return ""
    return text.rstrip(".!?") + "."


class Briefing:
    """Today's briefing, shared by everyone who may see it and kept for 15 minutes."""

    def __init__(
        self,
        store: TejoDataStore,
        equibles: EquiblesClient,
        *,
        ask: Callable[..., AIResult] = ask_ai,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    ) -> None:
        # Only names and ids are kept, so nothing else can ever reach a line or a prompt.
        self._funds = {
            fund: {
                r["equibles_id"]: r["name"]
                for r in store.get_holdings(fund)
                if r["ticker"] != "CASH"
            }
            for fund in FUND_NAMES
        }
        self._equibles = equibles
        self._ask = ask
        self._now = now
        self._lock = threading.Lock()
        self._made_at: datetime | None = None
        self._last: dict[str, Any] = {}

    def get(self, user: UserSession, refresh: bool = False) -> dict[str, Any]:
        """The briefing. `refresh` makes a new one, but at most once a minute."""
        if user.role not in ROLES:
            raise InboxError(403, "Not allowed")
        with self._lock:  # two people at the same moment share one
            keep = REFRESH_AT_MOST_EVERY if refresh else KEEP_FOR
            if self._made_at is None or self._now() - self._made_at >= keep:
                self._last = self._write()
                self._made_at = self._now()
            return self._last

    # ---- writing ---------------------------------------------------------

    def _write(self) -> dict[str, Any]:
        left_out: list[str] = []
        sections = [self._markets(left_out)]
        sections += self._movers(left_out)
        sections.append(self._currencies(left_out))
        sections.append(self._results(left_out))
        sections = [s for s in sections if s.lines]
        linked = self._link(sections)
        out = []
        for section, sentence in zip(sections, linked, strict=True):
            first = [{"text": sentence, "sources": [], "ai": True}] if sentence else []
            out.append({"title": section.title, "lines": first + section.lines})
        if left_out:
            out.append(
                {
                    "title": "Not included",
                    "lines": [{"text": text, "sources": []} for text in left_out],
                }
            )
        return {
            "generated_at": self._now().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sections": out,
        }

    def _is_news(self, day: str | None) -> bool:
        today = self._now().date()
        return bool(day) and 0 <= (today - date.fromisoformat(day)).days <= MAX_AGE_DAYS

    def _markets(self, left_out: list[str]) -> Section:
        section = Section("Markets overnight")
        reply = self._equibles.get_index_levels()
        by_slug = {r.get("slug"): r for r in _rows(reply, "data") if _is_text(r.get("slug"))}
        for slug, name in INDEXES.items():
            row = by_slug.get(slug) or next(
                (r for r in by_slug.values() if str(r.get("name")).startswith(name)), {}
            )
            price, before = _positive(row.get("price")), _positive(row.get("previousClose"))
            day, fund = _iso_day(row.get("sessionDate")), row.get("etfTicker")
            if not (
                price
                and before
                and self._is_news(day)
                and _is_text(fund)
                and re.fullmatch(r"[A-Z]{1,6}", fund)
            ):
                continue
            change = (price / before - 1) * 100
            so_far = "so far " if row.get("basis") == "live" else ""
            section.add(
                f"{name}: {_pct(change)} {so_far}on {_fmt_day(day)}, measured by {fund}, a fund "
                "that tracks the index.",
                [_source("/indexes/levels", day)],
                change,
            )
        if not section.lines:
            reason = reply.get("reason") or "Equibles sent no recent index prices"
            left_out.append(f"Markets overnight: {reason}.")
        else:
            left_out.append("European and Asian indexes: the Equibles index list has only US ones.")
        return section

    def _movers(self, left_out: list[str]) -> list[Section]:
        ids = sorted({i for stocks in self._funds.values() for i in stocks})
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REQUESTS) as pool:
            moves = dict(zip(ids, pool.map(self._last_move, ids), strict=True))
        sections = []
        for fund, stocks in self._funds.items():
            title = f"Biggest movers in {FUND_NAMES[fund]}"
            section = Section(title)
            found = {i: moves[i] for i in stocks if moves[i]}
            if not found:
                left_out.append(f"{title}: Equibles sent no recent prices.")
                continue
            # Changes are only compared if they happened on the same day.
            days = Counter(m[1] for m in found.values())
            day = max(days, key=lambda d: (days[d], d))
            same_day = {i: m for i, m in found.items() if m[1] == day}
            ranked = sorted(same_day, key=lambda i: same_day[i][0])
            up = [i for i in reversed(ranked) if round(same_day[i][0], 2) > 0]
            down = [i for i in ranked if round(same_day[i][0], 2) < 0]
            for i in up[:MOVERS_PER_SIDE] + down[:MOVERS_PER_SIDE]:
                change, _, previous = same_day[i]
                section.add(
                    f"{stocks[i]}: {_pct(change)} on {_fmt_day(day)}, compared with "
                    f"{_fmt_day(previous)}.",
                    [_source(f"/stocks/{i}/prices", day), pack_source("fund_holdings.csv")],
                    change,
                )
            others = [stocks[i] for i in stocks if i not in same_day]
            if others:
                left_out.append(
                    f"{title}: no closing price for {_fmt_day(day)} from "
                    f"{', '.join(others[:5])}"
                    + (f" and {len(others) - 5} more." if len(others) > 5 else ".")
                )
            if not section.lines:
                left_out.append(f"{title}: no price moved on {_fmt_day(day)}.")
            sections.append(section)
        return sections

    def _last_move(self, equibles_id: str) -> tuple[float, str, str] | None:
        """Change on the last finished trading day in %, that day, and the day before it."""
        now = self._now()
        start = (now.date() - timedelta(days=LOOK_BACK_DAYS)).isoformat()
        prices = {}
        for row in _rows(self._equibles.get_prices(equibles_id, start), "data"):
            day, close = _iso_day(row.get("date")), _positive(row.get("adjustedClose"))
            if day and close and self._is_over(day):
                prices[day] = close
        days = sorted(prices)
        if len(days) < 2 or not self._is_news(days[-1]):
            return None
        return (prices[days[-1]] / prices[days[-2]] - 1) * 100, days[-1], days[-2]

    def _is_over(self, day: str) -> bool:
        now = self._now()
        today = now.date().isoformat()
        return day < today or (day == today and now.hour >= DAY_IS_OVER_HOUR)

    def _currencies(self, left_out: list[str]) -> Section:
        section = Section("Currencies")
        start = (self._now().date() - timedelta(days=LOOK_BACK_DAYS)).isoformat()
        for currency in CURRENCIES:
            path = f"/forex/EUR{currency}/prices"
            reply = self._equibles.get_exchange_rates("EUR", currency, start)
            rates = {}
            data = reply.get("data") or {}
            if (data.get("baseCurrency"), data.get("quoteCurrency")) == ("EUR", currency):
                for row in _rows(reply, "candles"):
                    day, rate = _iso_day(row.get("time")), _positive(row.get("close"))
                    # This exchange also trades at weekends, when markets are closed.
                    if day and rate and date.fromisoformat(day).weekday() < 5:
                        rates[day] = rate
            days = sorted(d for d in rates if d <= self._now().date().isoformat())
            if len(days) < 2 or not self._is_news(days[-1]):
                left_out.append(f"Euro against {currency}: Equibles has no recent rate.")
                continue
            change = (rates[days[-1]] / rates[days[-2]] - 1) * 100
            so_far = "" if self._is_over(days[-1]) else "so far "
            section.add(
                f"1 euro = {rates[days[-1]]:.4f} {currency}. The euro moved {_pct(change)} "
                f"{so_far}on {_fmt_day(days[-1])}, compared with {_fmt_day(days[-2])}.",
                [_source(path, days[-1], RATE_NOTE)],
                change,
            )
        return section

    def _results(self, left_out: list[str]) -> Section:
        section = Section("Upcoming results")
        names = {i: n for stocks in self._funds.values() for i, n in stocks.items()}
        ids = sorted(names)
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REQUESTS) as pool:
            replies = dict(zip(ids, pool.map(self._equibles.get_earnings_calls, ids), strict=True))
        today = self._now().date()
        last = (today + timedelta(days=RESULTS_WITHIN_DAYS)).isoformat()
        coming = []
        for i, reply in replies.items():
            days = [
                day
                for event in _rows(reply, "data")
                if (day := _iso_day(event.get("callDate")))
                and event.get("status") == "Scheduled"
                and event.get("callDateIsPeriodEnd") is not True
                and today.isoformat() <= day <= last
            ]
            if days:
                coming.append((min(days), names[i], i))
        for day, name, i in sorted(coming)[:MAX_RESULTS]:
            section.add(
                f"{name}: earnings call planned for {_fmt_day(day)}.",
                [_source(f"/stocks/{i}/investor-events", today.isoformat())],
            )
        if all(reply["status"] != "ok" for reply in replies.values()):
            left_out.append("Upcoming results: Equibles could not be asked.")
        else:
            left_out.append(
                f"Upcoming results: Equibles has a date in the next {RESULTS_WITHIN_DAYS} days "
                f"for {len(coming)} of our {len(names)} companies. The others may also report."
            )
        return section

    # ---- the AI ----------------------------------------------------------

    def _link(self, sections: list[Section]) -> list[str]:
        """One checked sentence per section, or "". The briefing never depends on it."""
        if not sections:
            return []
        system = (
            "You write linking sentences for a morning market briefing. For each section you "
            "get its finished lines. Write ONE plain English sentence of at most 20 words that "
            "introduces the section.\n"
            "Rules:\n"
            "- No numbers, no names of companies, indexes, funds or currencies, and no causes, "
            "opinions, forecasts or advice. Do not say when: no \"overnight\" or \"today\".\n"
            "- Say that things rose or fell only if every line of the section went that way.\n"
            'Answer with JSON only: {"sentences": ["...", "..."]}, in the order of the sections.'
        )
        listed = "\n\n".join(
            f"Section {n}: {s.title}\n" + "\n".join(f"- {line['text']}" for line in s.lines)
            for n, s in enumerate(sections, 1)
        )
        answer = self._ask(
            [{"role": "system", "content": system}, {"role": "user", "content": listed}],
            max_tokens=800,
        )
        written = _read_json(answer.text).get("sentences") if answer.ok else None
        if not isinstance(written, list) or len(written) != len(sections):
            return [""] * len(sections)
        return [check_sentence(s, section) for s, section in zip(written, sections, strict=True)]


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value)
