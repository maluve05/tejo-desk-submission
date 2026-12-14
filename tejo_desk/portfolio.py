"""Client portfolio numbers. Code does the maths; nothing is guessed.

Everything up to 30 November comes from the pack. `fund_change` and `since_30_nov` are
estimates from Equibles prices, and never mix a pack price with an Equibles price.

Bonds and cash only have a year-to-date return in the pack. For any other period
those parts are reported as missing and the total is None: a partial sum is never
presented as the whole portfolio.

Calculations use unrounded values. Public methods round to 2 decimals only in the
dictionary they return.

Permissions are not checked here. Callers must pass the client id of the logged-in
user, never one taken from a request body or a chat message.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any

from .data_store import TejoDataStore
from .equibles_client import EquiblesClient

FUND_NAMES = {"TIE": "Tejo Ibéria Equity", "TGQ": "Tejo Global Quality"}
PACK_DATE = "2026-11-30"
MAX_TOP_HOLDINGS = 10
# Clients round what they say ("fell 6%"), so half a point still counts as a match.
CLAIM_TOLERANCE_PCT = 0.5
# Below this, the stocks with prices say too little about the whole fund.
MIN_PRICE_COVERAGE_PCT = 90.0
MOVERS_SHOWN = 3
# The pack measures year to date from its first price, 2 January. Asking from these
# dates means the same thing. Anything earlier has no data.
_YTD_START_ALIASES = ("2025-12-31", "2026-01-01")

_MODEL_NOTE = (
    "Model portfolio return at target weights, before fees. "
    "The client's own result can differ."
)


def pack_source(filename: str, day: str = PACK_DATE) -> dict[str, str]:
    return {"kind": "pack", "label": filename, "date": day}


def _round(value: float | None) -> float | None:
    # "+ 0.0" turns -0.0 into 0.0
    return None if value is None else round(value, 2) + 0.0


def _failure(status: str, reason: str) -> dict[str, Any]:
    return {"status": status, "reason": reason}


def _is_iso_date(text: Any) -> bool:
    if not isinstance(text, str):
        return False
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


@dataclass(frozen=True)
class _Part:
    """One part of a model portfolio. return_pct is exact, or None if there is no data."""

    name: str
    fund: str
    weight_pct: float
    return_pct: float | None
    reason: str
    sources: list[dict[str, str]]

    @property
    def contribution_pct(self) -> float | None:
        if self.return_pct is None:
            return None
        return self.weight_pct * self.return_pct / 100.0


class PortfolioService:
    """Returns, claims, holdings and exposure for one client.

    `equibles` is only needed for the estimates since 30 November.
    """

    def __init__(
        self, store: TejoDataStore, equibles: EquiblesClient | None = None
    ) -> None:
        self._store = store
        self._equibles = equibles
        self._navs: dict[str, list[tuple[str, float]]] = {
            fund: sorted(
                (r["date"], float(r["nav_per_share_eur"]))
                for r in store.nav_history
                if r["fund"] == fund
            )
            for fund in FUND_NAMES
        }
        self.first_date = max(rows[0][0] for rows in self._navs.values())
        self.last_date = min(rows[-1][0] for rows in self._navs.values())

    # ---- public methods -------------------------------------------------

    def ytd(self, client_id: str) -> dict[str, Any]:
        """Return from the first price of 2026 to 30 Nov, by part and in total."""
        return self.period(client_id, self.first_date, self.last_date)

    def period(self, client_id: str, start: str, end: str) -> dict[str, Any]:
        """What each part did between two dates, and the total only if all parts have data."""
        problem = self._check_request(client_id, start, end)
        if problem:
            return problem
        parts = self._parts(client_id, start, end)
        if all(p.return_pct is None for p in parts):
            return _failure("unavailable", parts[0].reason)

        funds = [p for p in parts if p.fund]
        missing = [p for p in parts if p.return_pct is None]
        notes = [_MODEL_NOTE]
        if missing:
            notes.append(
                "No total: there is no data for this period for "
                + " and ".join(p.name for p in missing)
                + "."
            )
        if end > self.last_date:
            notes.append(
                f"Prices stop on {self.last_date}. Nothing after that date is included."
            )
        return {
            "status": "ok",
            "client_id": client_id,
            "model_portfolio": self._store.clients[client_id]["model_portfolio"],
            "requested_start": start,
            "requested_end": end,
            "start": self._price_date(start),
            "end": self._price_date(end),
            "parts": [
                {
                    "name": p.name,
                    "fund": p.fund or None,
                    "weight_pct": _round(p.weight_pct),
                    "return_pct": _round(p.return_pct),
                    "contribution_pct": _round(p.contribution_pct),
                    "reason": p.reason or None,
                    "sources": p.sources,
                }
                for p in parts
            ],
            "funds_contribution_pct": _round(self._known_contribution(funds)),
            "funds_weight_pct": _round(sum(p.weight_pct for p in funds)),
            "covered_weight_pct": _round(
                sum(p.weight_pct for p in parts if p.return_pct is not None)
            ),
            "missing_parts": [p.name for p in missing],
            "total_return_pct": (
                None if missing else _round(self._known_contribution(parts))
            ),
            "notes": notes,
            "sources": self._merge_sources(parts),
        }

    def check_claimed_fall(
        self, client_id: str, claimed_pct: float, start: str, end: str
    ) -> dict[str, Any]:
        """Compare "my portfolio fell 6%" with the pack. Both 6 and -6 mean a 6% fall."""
        if (
            isinstance(claimed_pct, bool)
            or not isinstance(claimed_pct, (int, float))
            or not math.isfinite(claimed_pct)
            or not 0 < abs(claimed_pct) <= 100
        ):
            return _failure("error", "claimed_pct must be a fall between 0 and 100")
        problem = self._check_request(client_id, start, end)
        if problem:
            return problem
        if end > self.last_date:
            return _failure(
                "unavailable",
                f"The claim runs to {end}, but prices stop on {self.last_date}.",
            )
        parts = self._parts(client_id, start, end)
        known = [p for p in parts if p.return_pct is not None]
        missing = [p for p in parts if p.return_pct is None]
        if not known:
            return _failure("unavailable", parts[0].reason)

        claimed = -abs(float(claimed_pct))
        contribution = self._known_contribution(known)
        missing_weight = sum(p.weight_pct for p in missing)
        total = needed = None
        if missing:
            needed = (claimed - contribution) / missing_weight * 100.0
            # Bonds and cash cannot lose more than everything.
            verdict = "impossible" if needed < -100 else "cannot_confirm"
        else:
            total = contribution
            close = abs(total - claimed) <= CLAIM_TOLERANCE_PCT
            verdict = "matches" if close else "does_not_match"

        return {
            "status": "ok",
            "client_id": client_id,
            "start": self._price_date(start),
            "end": self._price_date(end),
            "claimed_return_pct": _round(claimed),
            "verdict": verdict,
            "known_contribution_pct": _round(contribution),
            "covered_weight_pct": _round(sum(p.weight_pct for p in known)),
            "missing_parts": [p.name for p in missing],
            "missing_weight_pct": _round(missing_weight),
            "required_return_of_missing_pct": _round(needed),
            "total_return_pct": _round(total),
            "notes": [_MODEL_NOTE],
            "sources": self._merge_sources(parts),
        }

    def top_holdings(self, fund: str, n: int = MAX_TOP_HOLDINGS) -> dict[str, Any]:
        """Largest positions of a fund, without cash. Clients never see more than 10."""
        if fund not in FUND_NAMES:
            return _failure("error", "fund must be TIE or TGQ")
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            return _failure("error", "n must be a whole number of at least 1")
        rows = self._stocks(fund)
        source = pack_source("fund_holdings.csv")
        return {
            "status": "ok",
            "fund": fund,
            "fund_name": FUND_NAMES[fund],
            "holdings": [
                {
                    "name": r["name"],
                    "weight_pct": float(r["weight_pct"]),
                    "source": source,
                }
                for r in rows[: min(n, MAX_TOP_HOLDINGS)]
            ],
            "sources": [source],
        }

    def fund_exposure(self, client_id: str, fund: str) -> dict[str, Any]:
        """Estimated euros a client has in a fund: portfolio value x target weight."""
        client = self._store.get_client(client_id)
        if not client:
            return _failure("error", "Unknown client")
        if fund not in FUND_NAMES:
            return _failure("error", "fund must be TIE or TGQ")
        weight = sum(
            float(m["target_weight_pct"])
            for m in self._model_rows(client_id)
            if m["fund"] == fund
        )
        value = float(client["value_eur"])
        return {
            "status": "ok",
            "client_id": client_id,
            "fund": fund,
            "fund_name": FUND_NAMES[fund],
            "portfolio_value_eur": _round(value),
            "target_weight_pct": _round(weight),
            "estimated_value_eur": _round(value * weight / 100.0),
            "is_estimate": True,
            "note": "Estimate from the model's target weight, not the client's actual units.",
            "sources": [
                pack_source("private_clients.csv"),
                pack_source("model_portfolios.csv"),
            ],
        }

    def fund_change(self, fund: str) -> dict[str, Any]:
        """Estimated change of a fund since 30 Nov, from Equibles prices on both dates.

        Safe to show to a client: only stocks from the fund's top 10 are ever named.
        """
        return self._rounded_change(self._fund_change(fund))

    def since_30_nov(self, client_id: str) -> dict[str, Any]:
        """Estimated effect on a client's portfolio since 30 Nov, from the two funds only."""
        if not self._store.get_client(client_id):
            return _failure("error", "Unknown client")
        rows = self._model_rows(client_id)
        not_included = [r["sleeve"] for r in rows if not r["fund"]]
        funds, contributions, failed = [], [], []
        for row in rows:
            if not row["fund"]:
                continue
            weight = float(row["target_weight_pct"])
            change = self._fund_change(row["fund"])
            entry = {"fund": row["fund"], "name": row["sleeve"], "weight_pct": _round(weight)}
            if change["status"] == "ok":
                contribution = weight * change["change_pct"] / 100.0
                contributions.append(contribution)
                entry["contribution_pct"] = _round(contribution)
            else:
                failed.append(change["reason"])
            entry |= self._rounded_change(change)
            funds.append(entry)
        if not contributions:
            return _failure(
                "unavailable", failed[0] if failed else "This portfolio has no funds."
            )

        covered = sum(f["weight_pct"] for f in funds if f["status"] == "ok")
        notes = [
            f"Estimate, not a result. It covers {covered:g}% of the portfolio.",
            "Assumes the funds made no trades since 30 November 2026, at target weights "
            "and before fees.",
        ]
        if not_included:
            notes.append(
                "Not included, because there is no data since 30 November: "
                + " and ".join(not_included)
                + "."
            )
        if failed:
            notes.append("No sum: one of the funds has no estimate.")
        sources = [pack_source("private_clients.csv"), pack_source("model_portfolios.csv")]
        for entry in funds:
            sources += [s for s in entry.get("sources", []) if s not in sources]
        return {
            "status": "ok",
            "client_id": client_id,
            "model_portfolio": self._store.clients[client_id]["model_portfolio"],
            "is_estimate": True,
            "start": PACK_DATE,
            "end": max(f["end"] for f in funds if f["status"] == "ok"),
            "funds": funds,
            # A partial sum is never shown as if it were both funds.
            "funds_contribution_pct": None if failed else _round(sum(contributions)),
            "covered_weight_pct": _round(covered),
            "not_included": not_included,
            "total_return_pct": None,
            "notes": notes,
            "sources": sources,
        }

    # ---- internals (exact values, no rounding) --------------------------

    def _stocks(self, fund: str) -> list[dict[str, str]]:
        """A fund's positions without cash, largest first at the pack's weights."""
        rows = [r for r in self._store.get_holdings(fund) if r["ticker"] != "CASH"]
        rows.sort(key=lambda r: float(r["weight_pct"]), reverse=True)
        return rows

    @staticmethod
    def _rounded_change(change: dict[str, Any]) -> dict[str, Any]:
        numbers = ("change_pct", "price_coverage_pct")
        return {k: _round(v) if k in numbers else v for k, v in change.items()}

    def _fund_change(self, fund: str) -> dict[str, Any]:
        """The estimate with exact numbers. Public methods round them."""
        if fund not in FUND_NAMES:
            return _failure("error", "fund must be TIE or TGQ")
        if self._equibles is None:
            return _failure("unavailable", "Equibles prices are not connected.")
        stocks = self._stocks(fund)
        ids = [r["equibles_id"] for r in stocks]
        before = self._equibles.prices_on(ids, PACK_DATE).found
        after = self._equibles.latest_prices(ids).found
        # The same date twice would look like "no change", so it counts as no price.
        priced = [
            r
            for r in stocks
            if (i := r["equibles_id"]) in before
            and i in after
            and before[i].date < after[i].date
        ]
        cash = sum(
            float(r["market_value_eur"])
            for r in self._store.get_holdings(fund)
            if r["ticker"] == "CASH"
        )
        # Pack values are only used here, to see how much of the fund has prices.
        in_pack = sum(float(r["market_value_eur"]) for r in stocks) + cash
        covered = sum(float(r["market_value_eur"]) for r in priced) + cash
        coverage = covered / in_pack * 100.0
        if not priced or coverage < MIN_PRICE_COVERAGE_PCT:
            return _failure(
                "unavailable",
                f"Equibles prices cover only {coverage:.0f}% of {FUND_NAMES[fund]}, and at "
                f"least {MIN_PRICE_COVERAGE_PCT:.0f}% is needed for an estimate.",
            )

        moves = {}
        start_value = cash  # cash does not move
        for row in priced:
            shares, i = float(row["shares"]), row["equibles_id"]
            start_value += shares * before[i].adjusted_eur
            moves[i] = shares * (after[i].adjusted_eur - before[i].adjusted_eur)
        top = [r for r in stocks[:MAX_TOP_HOLDINGS] if r["equibles_id"] in moves]
        top.sort(key=lambda r: moves[r["equibles_id"]])

        def mover(row: dict[str, str]) -> dict[str, Any]:
            i = row["equibles_id"]
            return {
                "name": row["name"],
                "change_pct": _round(
                    (after[i].adjusted_eur / before[i].adjusted_eur - 1) * 100.0
                ),
                "fund_contribution_pct": _round(moves[i] / start_value * 100.0),
                "source": after[i].source,
            }

        used = [after[r["equibles_id"]] for r in priced]
        end = max(p.date for p in used)
        sources = [
            pack_source("fund_holdings.csv"),
            # Without stock names, because clients may only see the top 10.
            {
                "kind": "equibles",
                "label": "Equibles /v1/stocks/{ticker}/prices",
                "date": PACK_DATE,
            },
            {"kind": "equibles", "label": "Equibles /v1/prices/latest", "date": end},
        ]
        for prices in (before, after):
            for row in priced:
                rate = prices[row["equibles_id"]].rate_source
                if rate and rate not in sources:
                    sources.append(rate)
        unpriced = len(stocks) - len(priced)
        notes = [
            "Estimate from stock prices in euros, corrected for dividends. "
            "Assumes no trades since 30 November 2026. Cash does not move."
        ]
        if unpriced:
            notes.append(
                f"{unpriced} of {len(stocks)} stocks "
                f"{'has' if unpriced == 1 else 'have'} no price and "
                f"{'is' if unpriced == 1 else 'are'} left out."
            )
        return {
            "status": "ok",
            "fund": fund,
            "fund_name": FUND_NAMES[fund],
            "is_estimate": True,
            "start": PACK_DATE,
            "end": end,
            "oldest_end": min(p.date for p in used),
            "prices_are_old": any(p.old for p in used),
            "change_pct": sum(moves.values()) / start_value * 100.0,
            "price_coverage_pct": coverage,
            "helped_most": [
                mover(r) for r in reversed(top[-MOVERS_SHOWN:]) if moves[r["equibles_id"]] > 0
            ],
            "hurt_most": [
                mover(r) for r in top[:MOVERS_SHOWN] if moves[r["equibles_id"]] < 0
            ],
            "notes": notes,
            "sources": sources,
        }

    def _check_request(
        self, client_id: str, start: str, end: str
    ) -> dict[str, Any] | None:
        if not self._store.get_client(client_id):
            return _failure("error", "Unknown client")
        if not (_is_iso_date(start) and _is_iso_date(end)):
            return _failure("error", "Dates must look like 2026-10-31")
        if start >= end:
            return _failure("error", "The start date must be before the end date")
        return None

    def _model_rows(self, client_id: str) -> list[dict[str, str]]:
        model = self._store.clients[client_id]["model_portfolio"]
        return [m for m in self._store.models if m["model"] == model]

    def _price(self, fund: str, day: str) -> tuple[str, float] | None:
        """Last price on or before a day."""
        if day in _YTD_START_ALIASES:
            day = self.first_date
        rows = [row for row in self._navs[fund] if row[0] <= day]
        return rows[-1] if rows else None

    def _price_date(self, day: str) -> str | None:
        """The date of the price used for a day. Both funds price on the same days."""
        found = self._price("TIE", day)
        return found[0] if found else None

    def _parts(self, client_id: str, start: str, end: str) -> list[_Part]:
        return [
            self._fund_part(m, start, end) if m["fund"] else self._other_part(m, start, end)
            for m in self._model_rows(client_id)
        ]

    def _fund_part(self, row: dict[str, str], start: str, end: str) -> _Part:
        fund = row["fund"]
        first, last = self._price(fund, start), self._price(fund, end)
        ret, reason = None, ""
        sources = [pack_source("model_portfolios.csv")]
        if first is None or last is None:
            reason = f"Prices in the pack start on {self.first_date}."
        elif first[0] == last[0]:
            reason = (
                f"There are no two different prices in this period "
                f"(the last one is from {last[0]})."
            )
        else:
            ret = (last[1] / first[1] - 1.0) * 100.0
            sources += [
                pack_source("nav_history.csv", first[0]),
                pack_source("nav_history.csv", last[0]),
            ]
        return _Part(
            row["sleeve"], fund, float(row["target_weight_pct"]), ret, reason, sources
        )

    def _other_part(self, row: dict[str, str], start: str, end: str) -> _Part:
        """Bonds and cash: the pack only has their return from 2 Jan to 30 Nov."""
        ret, reason = None, ""
        raw = row["ytd_return_pct_30nov"].strip()
        is_ytd = (
            self._price_date(start) == self.first_date
            and self._price_date(end) == self.last_date
        )
        if not raw:
            reason = "The pack has no return for this part."
        elif is_ytd:
            ret = float(raw)
        else:
            reason = (
                f"Only a year-to-date return ({float(raw):+.2f}% to {PACK_DATE}) "
                "is available for this part."
            )
        return _Part(
            row["sleeve"],
            "",
            float(row["target_weight_pct"]),
            ret,
            reason,
            [pack_source("model_portfolios.csv")],
        )

    @staticmethod
    def _known_contribution(parts: list[_Part]) -> float:
        return sum(p.contribution_pct for p in parts if p.contribution_pct is not None)

    @staticmethod
    def _merge_sources(parts: list[_Part]) -> list[dict[str, str]]:
        # The client's model portfolio comes from private_clients.csv.
        merged = [pack_source("private_clients.csv")]
        for part in parts:
            for source in part.sources:
                if source not in merged:
                    merged.append(source)
        return merged
