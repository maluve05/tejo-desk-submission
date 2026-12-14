"""Package 5: fund limits. Uses pack or fake prices, never the internet."""

from __future__ import annotations

import json
import random

import pytest

from tejo_desk.data_store import TejoDataStore
from tejo_desk.equibles_client import Price, Prices
from tejo_desk.limits import (
    FundView,
    LimitsService,
    Position,
    check_rules,
    combined_sales,
    large_position_sales,
)

PACK = {"kind": "pack", "label": "fund_holdings.csv", "date": "2026-11-30"}


class FakeEquibles:
    def __init__(self, found=None, missing=None):
        self.prices = Prices(found or {}, missing or {})
        self.calls = 0

    def latest_prices(self, _ids):
        self.calls += 1
        return self.prices


@pytest.fixture(scope="module")
def store():
    return TejoDataStore()


@pytest.fixture()
def pack(store):
    return LimitsService(store, FakeEquibles())


def price(equibles_id, value_eur, currency="EUR", old=False):
    source = {"kind": "equibles", "label": "Equibles /v1/prices/latest", "date": "2026-12-11"}
    return Price(
        equibles_id, value_eur, value_eur, currency, "2026-12-11", value_eur, value_eur,
        source, old=old,
    )  # fmt: skip


def fund(weights, cash=None, sector="Any"):
    """A fund worth 100, so that euros and percent are the same number."""
    cash = 100 - sum(weights) if cash is None else cash
    positions = [
        Position(f"T{n}", f"Stock {n}", f"{sector} {n}", w, w, PACK)
        for n, w in enumerate(weights)
    ]
    return FundView(positions, cash)


def rule(rules, name):
    return next(r for r in rules if name in r["rule"])


def names(sales):
    return {s["name"]: s["sell_eur"] for s in sales}


# ---- "Must reproduce" table, with pack prices -----------------------------


def test_fund_values(pack):
    assert pack.view("TIE").value_eur == pytest.approx(148_250_000, abs=1)
    assert pack.view("TGQ").value_eur == pytest.approx(117_400_000, abs=1)


def test_tie_jeronimo_martins_is_over_ten_percent(pack):
    found = rule(check_rules(pack.view("TIE")), "10%")
    assert (found["actual_pct"], found["ok"]) == (10.6, False)
    assert found["sell_to_comply_eur"] == pytest.approx(889_448, abs=1)
    assert "Jerónimo Martins" in found["calculation"]


def test_tie_positions_above_five_percent(pack):
    found = rule(check_rules(pack.view("TIE")), "5/10/40")
    assert found["positions_above_5_pct"] == 7
    assert (found["actual_pct"], found["ok"]) == (50.7, False)
    assert found["sell_to_comply_eur"] == pytest.approx(1_778_784, abs=1)
    sales = names(found["example_sales"])
    assert sales == {
        "Iberdrola": pytest.approx(1_037_420, abs=1),
        "NOS SGPS": pytest.approx(741_364, abs=1),
    }
    for sale in found["example_sales"]:
        assert sale["left_eur"] == pytest.approx(148_250_000 * 0.05, abs=1)


def test_tie_both_rules_together(pack):
    assert sum(s.sell_eur for s in combined_sales(pack.view("TIE"))) == pytest.approx(
        2_668_232, abs=1
    )


def test_tie_edp_group(pack):
    found = rule(check_rules(pack.view("TIE")), "group")
    assert (found["actual_pct"], found["ok"], found["sell_to_comply_eur"]) == (12.3, True, 0)


def test_tgq_passes_everything(pack):
    rules = check_rules(pack.view("TGQ"))
    assert all(r["ok"] for r in rules)
    assert all(r["sell_to_comply_eur"] == 0 for r in rules)
    assert rule(rules, "5/10/40")["positions_above_5_pct"] == 0
    assert rule(rules, "sector")["actual_pct"] == 27.6
    assert combined_sales(pack.view("TGQ")) == []


# ---- The 40% rule ---------------------------------------------------------


def sum_above_five(values):
    return sum(v for v in values if v > 5 + 1e-7)


def cheapest_by_trying_everything(weights, cap):
    """Independent check in whole percent: the best result for each possible sum."""
    best = {0: 0}
    for weight in weights:
        step = {}
        for total, cost in best.items():
            for left in range(min(weight, cap) + 1):
                new = total + (left if left > 5 else 0)
                if new <= 40:
                    paid = cost + weight - left
                    step[new] = min(step.get(new, 10**9), paid)
        best = step
    return min(best.values())


def test_smallest_sale_matches_an_independent_search():
    rng = random.Random(7)
    broken = 0
    for _ in range(300):
        weights = [rng.randint(1, 16) for _ in range(rng.randint(3, 9))]
        if sum(weights) > 99:
            continue
        view = fund(weights)
        for sales, cap in (
            (large_position_sales(view), 100),
            (combined_sales(view), 10),
        ):
            total = sum(s.sell_eur for s in sales)
            assert total == pytest.approx(cheapest_by_trying_everything(weights, cap))
            left = {p.equibles_id: p.value_eur for p in view.positions}
            for sale in sales:
                assert sale.sell_eur > 0
                assert left[sale.position.equibles_id] - sale.sell_eur == pytest.approx(
                    sale.left_eur
                )
                left[sale.position.equibles_id] = sale.left_eur
            assert sum_above_five(left.values()) <= 40 + 1e-6
            assert max(left.values()) <= cap + 1e-6
            broken += bool(sales)
    assert broken > 100  # the test really covers funds that break the rules


def test_slightly_over_forty_needs_only_the_difference():
    assert large_position_sales(fund([10, 10, 10, 10])) == []
    # Cutting any of these to 5% would cost at least 5. Selling 0.5 is enough.
    view = fund([10, 10.5, 10, 10])
    assert sum(s.sell_eur for s in large_position_sales(view)) == pytest.approx(0.5)


# ---- The edges of each rule -----------------------------------------------


def test_exactly_on_a_limit_is_fine():
    weights = [10, 10, 10, 10] + [5] * 11 + [4]
    rules = check_rules(fund(weights, cash=1))
    assert rule(rules, "10% single")["ok"] and rule(rules, "10% single")["actual_pct"] == 10
    assert rule(rules, "5/10/40")["ok"] and rule(rules, "5/10/40")["actual_pct"] == 40
    assert rule(rules, "5/10/40")["positions_above_5_pct"] == 4
    assert rule(rules, "cash")["ok"]


def test_group_sector_and_cash_breaches():
    positions = [
        Position("XLIS:EDP", "EDP", "Utilities", 15, 15, PACK),
        Position("XLIS:EDPR", "EDPR", "Utilities", 8, 8, PACK),
        Position("IBE", "Iberdrola", "Utilities", 9, 9, PACK),
        Position("X", "Other", "Energy", 67.75, 67.75, PACK),
    ]
    rules = check_rules(FundView(positions, 0.25))
    group, sector, cash = rule(rules, "group"), rule(rules, "sector"), rule(rules, "cash")
    assert (group["ok"], group["actual_pct"]) == (False, 23)
    assert group["sell_to_comply_eur"] == pytest.approx(3)
    assert sector["actual_pct"] == 67.75  # the largest; both are over
    assert "Utilities" in sector["calculation"] and "Energy" in sector["calculation"]
    assert sector["sell_to_comply_eur"] == pytest.approx(2 + 37.75)
    assert (cash["ok"], cash["actual_pct"]) == (False, 0.25)
    assert cash["sell_to_comply_eur"] == pytest.approx(0.75)


def test_cash_is_not_a_position_or_a_sector():
    rules = check_rules(fund([4, 4], cash=92))
    assert all(r["ok"] for r in rules)


# ---- Live prices ----------------------------------------------------------


def all_at_pack_price(store, **changes):
    found = {
        r["equibles_id"]: price(r["equibles_id"], float(r["price_30nov_eur"]))
        for r in store.fund_holdings
        if r["equibles_id"]
    }
    return {**found, **{k.replace("_", ":"): v for k, v in changes.items()}}


def test_both_dates_side_by_side(store):
    found = all_at_pack_price(store, XLIS_JMT=price("XLIS:JMT", 10.0))
    equibles = FakeEquibles(found)
    out = LimitsService(store, equibles).limits()
    tie = out["funds"][0]
    assert equibles.calls == 1
    value = 148_250_000 - 734_320 * 11.4
    assert tie["market_value_eur"] == pytest.approx(value, abs=1)
    assert tie["pack_value_eur"] == pytest.approx(148_250_000, abs=1)
    assert tie["difference_pct"] == pytest.approx((value / 148_250_000 - 1) * 100, abs=0.01)
    assert (tie["price_date"], tie["pack"]["price_date"]) == ("2026-12-11", "2026-11-30")
    assert rule(tie["rules"], "10% single")["ok"] is True
    assert rule(tie["pack"]["rules"], "10% single")["ok"] is False
    jmt = next(p for p in tie["positions"] if p["equibles_id"] == "XLIS:JMT")
    assert jmt["source"]["kind"] == "equibles" and jmt["price_eur"] == 10.0
    assert jmt["weight_pct"] == pytest.approx(7_343_200 / value * 100, abs=0.01)
    assert tie["pack"]["positions"][0]["source"] == PACK
    assert (tie["price_status"], tie["missing_prices"]) == ("latest", [])
    assert "no trades" in out["notes"][0] and "not an order" in out["notes"][1]


def test_missing_price_uses_the_pack_and_says_so(store):
    found = all_at_pack_price(store)
    del found["XSWX:NESN"]
    reason = "Equibles has no price for this stock"
    out = LimitsService(store, FakeEquibles(found, {"XSWX:NESN": reason})).limits()
    tgq = out["funds"][1]
    assert tgq["market_value_eur"] == pytest.approx(117_400_000, abs=1)
    assert tgq["missing_prices"] == [
        {
            "equibles_id": "XSWX:NESN",
            "name": "Nestlé",
            "reason": reason,
            "used_instead": "Pack price of 2026-11-30",
        }
    ]
    nestle = next(p for p in tgq["positions"] if p["equibles_id"] == "XSWX:NESN")
    assert nestle["source"] == PACK
    assert out["funds"][0]["missing_prices"] == []


def test_old_prices_are_marked(store):
    found = all_at_pack_price(store, XLIS_EDP=price("XLIS:EDP", 3.92, old=True))
    tie = LimitsService(store, FakeEquibles(found)).limits()["funds"][0]
    assert tie["price_status"] == "old"
    assert [p["name"] for p in tie["positions"] if p["old"]] == ["EDP - Energias de Portugal"]


def test_without_any_live_price_nothing_looks_live(pack):
    for found in pack.limits()["funds"]:
        assert found["price_status"] == "pack_prices_only"
        assert found["price_date"] == "2026-11-30"
        assert len(found["missing_prices"]) == len(found["positions"])
        assert found["market_value_eur"] == found["pack_value_eur"]


def test_answer_holds_no_clients_investors_or_planned_trades(pack, store):
    text = json.dumps(pack.limits(), ensure_ascii=False)
    for word in ("PC-0", "UH-", "planned", "FLAG"):
        assert word not in text
