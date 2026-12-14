"""Fund values and investment limits, at 30 November prices and at the latest prices.

Limits come from investment_policy.md, sections 1 and 2, and are always a share of the
fund's value. "Sell to comply" is a calculation, never an order: it says how large a sale
would bring the fund back within a limit. Sale money becomes cash, so the fund's value
stays the same.

This file is for staff only. Clients may not see a full list of holdings.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

from .data_store import TejoDataStore
from .equibles_client import EquiblesClient, Price
from .portfolio import FUND_NAMES, PACK_DATE, pack_source

ISSUER_LIMIT_PCT = 10.0
LARGE_POSITION_PCT = 5.0
LARGE_POSITIONS_LIMIT_PCT = 40.0
GROUP_LIMIT_PCT = 20.0
SECTOR_LIMIT_PCT = 30.0
MIN_CASH_PCT = 1.0
GROUPS = {"EDP group": ("XLIS:EDP", "XLIS:EDPR")}
_TINY = 1e-9  # absorbs floating point noise, so that exactly 10% is not "over 10%"

NOTES = [
    "Holdings are as of 30 November 2026. Assumes no trades since then.",
    "Sale figures are a calculation, not an order and not advice.",
]


@dataclass(frozen=True)
class Position:
    equibles_id: str
    name: str
    sector: str
    value_eur: float
    price_eur: float
    source: dict[str, str]
    currency: str = "EUR"
    rate_source: dict[str, str] | None = None
    old: bool = False


@dataclass(frozen=True)
class Sale:
    """A calculated sale and what it leaves. Not an order."""

    position: Position
    sell_eur: float
    left_eur: float


@dataclass(frozen=True)
class FundView:
    """One fund at one set of prices."""

    positions: list[Position]
    cash_eur: float
    missing: list[dict[str, str]] = field(default_factory=list)

    @property
    def value_eur(self) -> float:
        return sum(p.value_eur for p in self.positions) + self.cash_eur

    def pct(self, value_eur: float) -> float:
        return value_eur / self.value_eur * 100.0

    def eur(self, pct: float) -> float:
        return self.value_eur * pct / 100.0


# ---- The calculation ------------------------------------------------------


def issuer_sales(view: FundView) -> list[Sale]:
    """Cut every position above 10% to exactly 10%."""
    top = view.eur(ISSUER_LIMIT_PCT)
    return [
        Sale(p, p.value_eur - top, top)
        for p in view.positions
        if view.pct(p.value_eur) > ISSUER_LIMIT_PCT + _TINY
    ]


def large_position_sales(view: FundView, after: list[Sale] | None = None) -> list[Sale]:
    """The smallest sale that brings positions above 5% to at most 40% together.

    A position cut to exactly 5% leaves the sum completely, so the obvious answer (sell
    everything above 40%) is usually far too much. Every combination of positions to cut
    to 5% is tried. If a combination is not quite enough, the rest is taken from the other
    large positions, which stay above 5%. `after` holds sales that are already planned.
    """
    planned = {s.position.equibles_id: s.left_eur for s in after or []}
    floor = view.eur(LARGE_POSITION_PCT)
    limit = view.eur(LARGE_POSITIONS_LIMIT_PCT)
    tiny = view.eur(_TINY)
    large = []
    for position in view.positions:
        value = planned.get(position.equibles_id, position.value_eur)
        if value > floor + tiny:
            large.append((position, value))
    large.sort(key=lambda item: -item[1])
    total = sum(value for _, value in large)
    if total <= limit + tiny:
        return []

    best: tuple[float, list[Sale]] | None = None
    for size in range(len(large) + 1):
        for chosen in combinations(range(len(large)), size):
            left = total - sum(large[i][1] for i in chosen)
            rest = max(0.0, left - limit)
            others = [large[i] for i in range(len(large)) if i not in chosen]
            if rest >= sum(value - floor for _, value in others) and rest > tiny:
                continue  # the others would fall to 5% too: that is another combination
            cost = sum(large[i][1] - floor for i in chosen) + rest
            if best is not None and cost >= best[0] - tiny:
                continue
            sales = [Sale(large[i][0], large[i][1] - floor, floor) for i in chosen]
            for position, value in others:
                part = min(rest, value - floor)
                if part > tiny:
                    sales.append(Sale(position, part, value - part))
                    rest -= part
            best = (cost, sales)
    return best[1] if best else []


def _total(sales: list[Sale]) -> float:
    return sum(s.sell_eur for s in sales)


def _eur(value: float) -> str:
    return f"EUR {value:,.0f}"


def _rule(
    name: str,
    limit: float,
    actual: float,
    ok: bool,
    calculation: str,
    sell: float,
    sales: list[Sale] | None = None,
) -> dict[str, Any]:
    return {
        "rule": name,
        "limit_pct": limit,
        "actual_pct": round(actual, 2) + 0.0,
        "ok": ok,
        "calculation": calculation,
        "sell_to_comply_eur": round(sell, 2) + 0.0,
        "example_sales": _sales_view(sales or []),
    }


def _sales_view(sales: list[Sale]) -> list[dict[str, Any]]:
    return [
        {
            "equibles_id": s.position.equibles_id,
            "name": s.position.name,
            "sell_eur": round(s.sell_eur, 2),
            "left_eur": round(s.left_eur, 2),
        }
        for s in sorted(sales, key=lambda s: -s.sell_eur)
    ]


def check_rules(view: FundView) -> list[dict[str, Any]]:
    """All five limits for one fund at one set of prices."""
    return [
        _issuer_rule(view),
        _large_positions_rule(view),
        _largest_sum_rule(
            view,
            "20% single group",
            GROUP_LIMIT_PCT,
            {
                name: [p for p in view.positions if p.equibles_id in members]
                for name, members in GROUPS.items()
            },
            "No position in a listed group",
        ),
        _largest_sum_rule(
            view,
            "30% single sector",
            SECTOR_LIMIT_PCT,
            {
                sector: [p for p in view.positions if p.sector == sector]
                for sector in sorted({p.sector for p in view.positions})
            },
            "No positions",
        ),
        _cash_rule(view),
    ]


def _issuer_rule(view: FundView) -> dict[str, Any]:
    sales = issuer_sales(view)
    shown = [s.position for s in sales]
    if not shown and view.positions:
        shown = [max(view.positions, key=lambda p: p.value_eur)]
    calculation = "; ".join(
        f"{p.name}: {_eur(p.value_eur)} of {_eur(view.value_eur)} = "
        f"{view.pct(p.value_eur):.2f}%"
        for p in shown
    )
    largest = max((view.pct(p.value_eur) for p in shown), default=0.0)
    return _rule(
        "10% single issuer",
        ISSUER_LIMIT_PCT,
        largest,
        not sales,
        calculation or "No positions",
        _total(sales),
        sales,
    )


def _large_positions_rule(view: FundView) -> dict[str, Any]:
    large = [
        p for p in view.positions if view.pct(p.value_eur) > LARGE_POSITION_PCT + _TINY
    ]
    large.sort(key=lambda p: -p.value_eur)
    actual = sum(view.pct(p.value_eur) for p in large)
    sales = large_position_sales(view)
    if large:
        parts = " + ".join(f"{p.name} {view.pct(p.value_eur):.2f}%" for p in large)
        count = f"{len(large)} position{'s' if len(large) > 1 else ''}"
        calculation = f"{count} above 5%: {parts} = {actual:.2f}%"
    else:
        calculation = "No position is above 5%"
    return {
        **_rule(
            "5/10/40",
            LARGE_POSITIONS_LIMIT_PCT,
            actual,
            actual <= LARGE_POSITIONS_LIMIT_PCT + _TINY,
            calculation,
            _total(sales),
            sales,
        ),
        "positions_above_5_pct": len(large),
    }


def _largest_sum_rule(
    view: FundView,
    rule: str,
    limit: float,
    members: dict[str, list[Position]],
    nothing: str,
) -> dict[str, Any]:
    sums = {
        name: sum(p.value_eur for p in positions)
        for name, positions in members.items()
        if positions
    }
    if not sums:
        return _rule(rule, limit, 0.0, True, nothing, 0.0)
    over = {n: v for n, v in sums.items() if view.pct(v) > limit + _TINY}
    largest = max(sums, key=lambda n: sums[n])
    calculation = "; ".join(
        f"{name}: {' + '.join(p.name for p in members[name])} = {view.pct(sums[name]):.2f}%"
        for name in (over or [largest])
    )
    sell = sum(v - view.eur(limit) for v in over.values())
    return _rule(rule, limit, view.pct(sums[largest]), not over, calculation, sell)


def _cash_rule(view: FundView) -> dict[str, Any]:
    actual = view.pct(view.cash_eur)
    short = max(0.0, view.eur(MIN_CASH_PCT) - view.cash_eur)
    ok = actual >= MIN_CASH_PCT - _TINY
    return {
        **_rule(
            "1% minimum cash",
            MIN_CASH_PCT,
            actual,
            ok,
            f"Cash {_eur(view.cash_eur)} of {_eur(view.value_eur)} = {actual:.2f}%",
            0.0 if ok else short,
        ),
        "limit_is_minimum": True,
    }


def combined_sales(view: FundView) -> list[Sale]:
    """One smallest set of sales that fixes the 10% and the 40% rules together."""
    first = issuer_sales(view)
    second = large_position_sales(view, after=first)
    merged = {s.position.equibles_id: s for s in first}
    for sale in second:
        earlier = merged.get(sale.position.equibles_id)
        sold = sale.sell_eur + (earlier.sell_eur if earlier else 0.0)
        merged[sale.position.equibles_id] = Sale(sale.position, sold, sale.left_eur)
    return list(merged.values())


# ---- Prices and the answer for the screen ---------------------------------


class LimitsService:
    """Fund limits for the CIO and Compliance. Permissions are checked by the router."""

    def __init__(self, store: TejoDataStore, equibles: EquiblesClient) -> None:
        self._store = store
        self._equibles = equibles

    def limits(self) -> dict[str, Any]:
        """Both funds, at the pack's prices and at the latest Equibles prices."""
        ids = [
            r["equibles_id"]
            for fund in FUND_NAMES
            for r in self._store.get_holdings(fund)
            if r["equibles_id"]
        ]
        latest = self._equibles.latest_prices(ids)  # one request for both funds
        return {"funds": [self._fund(fund, latest) for fund in FUND_NAMES], "notes": NOTES}

    def view(
        self,
        fund: str,
        prices: dict[str, Price] | None = None,
        why_missing: Callable[[str], str] = lambda _id: "No price",
    ) -> FundView:
        """One fund at pack prices, or at the given prices with pack prices for any gap."""
        positions, missing, cash = [], [], 0.0
        pack = pack_source("fund_holdings.csv")
        for row in self._store.get_holdings(fund):
            if row["ticker"] == "CASH":
                cash += float(row["market_value_eur"])
                continue
            equibles_id = row["equibles_id"]
            price = (prices or {}).get(equibles_id)
            price_eur = price.value_eur if price else float(row["price_30nov_eur"])
            if prices is not None and price is None:
                missing.append(
                    {
                        "equibles_id": equibles_id,
                        "name": row["name"],
                        "reason": why_missing(equibles_id),
                        "used_instead": f"Pack price of {PACK_DATE}",
                    }
                )
            positions.append(
                Position(
                    equibles_id=equibles_id,
                    name=row["name"],
                    sector=row["sector"],
                    value_eur=float(row["shares"]) * price_eur,
                    price_eur=price_eur,
                    source=price.source if price else pack,
                    currency=price.currency if price else "EUR",
                    rate_source=price.rate_source if price else None,
                    old=bool(price and price.old),
                )
            )
        return FundView(positions, cash, missing)

    def _fund(self, fund: str, latest: Any) -> dict[str, Any]:
        pack = self.view(fund)
        live = self.view(
            fund, latest.found, lambda i: latest.missing.get(i, "No price from Equibles")
        )
        priced = [p for p in live.positions if p.source["kind"] == "equibles"]
        dates = sorted({p.source["date"] for p in priced})
        if not priced:
            price_status = "pack_prices_only"
        elif any(p.old for p in priced):
            price_status = "old"
        else:
            price_status = "latest"
        return {
            "fund": fund,
            "name": FUND_NAMES[fund],
            "price_date": dates[-1] if dates else PACK_DATE,
            "oldest_price_date": dates[0] if dates else PACK_DATE,
            "price_status": price_status,
            "pack_value_eur": round(pack.value_eur, 2),
            "difference_pct": round((live.value_eur / pack.value_eur - 1) * 100, 2) + 0.0,
            **self._side(live),
            "missing_prices": live.missing,
            "pack": {"price_date": PACK_DATE, **self._side(pack)},
        }

    @staticmethod
    def _side(view: FundView) -> dict[str, Any]:
        """The same fields for both dates, so the screen can put them side by side."""
        combined = combined_sales(view)
        return {
            "market_value_eur": round(view.value_eur, 2),
            "cash_eur": round(view.cash_eur, 2),
            "rules": check_rules(view),
            "company_and_40_pct_rules_together": {
                "sell_to_comply_eur": round(_total(combined), 2) + 0.0,
                "example_sales": _sales_view(combined),
            },
            "positions": [
                {
                    "equibles_id": p.equibles_id,
                    "name": p.name,
                    "sector": p.sector,
                    "weight_pct": round(view.pct(p.value_eur), 2),
                    "price_eur": round(p.price_eur, 4),
                    "market_value_eur": round(p.value_eur, 2),
                    "currency": p.currency,
                    "source": p.source,
                    "rate_source": p.rate_source,
                    "old": p.old,
                }
                for p in sorted(view.positions, key=lambda p: -p.value_eur)
            ],
        }
