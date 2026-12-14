"""Packages 1 and 5: client portfolio numbers. Never uses the internet."""

from __future__ import annotations

import json

import pytest

from tejo_desk.data_store import TejoDataStore
from tejo_desk.equibles_client import Price, Prices
from tejo_desk.portfolio import PortfolioService

TOL = 0.01
OCTOBER = ("2026-09-30", "2026-10-31")
NOVEMBER = ("2026-10-31", "2026-11-30")


@pytest.fixture()
def store() -> TejoDataStore:
    return TejoDataStore()


@pytest.fixture()
def service(store: TejoDataStore) -> PortfolioService:
    return PortfolioService(store)


def fund_return(result: dict, fund: str) -> float:
    return next(p["return_pct"] for p in result["parts"] if p["fund"] == fund)


# ---- "Must reproduce" table ---------------------------------------------


def test_fund_returns_year_to_date(service):
    result = service.ytd("PC-001")
    assert fund_return(result, "TIE") == pytest.approx(10.42, abs=TOL)
    assert fund_return(result, "TGQ") == pytest.approx(9.31, abs=TOL)
    assert (result["start"], result["end"]) == ("2026-01-02", "2026-11-30")


@pytest.mark.parametrize(
    ("dates", "tie", "tgq"),
    [(OCTOBER, -0.51, 4.32), (NOVEMBER, 3.86, -0.99)],
)
def test_fund_returns_by_month(service, dates, tie, tgq):
    result = service.period("PC-001", *dates)
    assert fund_return(result, "TIE") == pytest.approx(tie, abs=TOL)
    assert fund_return(result, "TGQ") == pytest.approx(tgq, abs=TOL)


@pytest.mark.parametrize(("client_id", "total"), [("PC-001", 6.85), ("PC-024", 4.59)])
def test_portfolio_total_year_to_date(service, client_id, total):
    result = service.ytd(client_id)
    assert result["total_return_pct"] == pytest.approx(total, abs=TOL)
    assert result["covered_weight_pct"] == 100
    assert result["missing_parts"] == []


def test_pc024_october_shows_only_what_is_known(service):
    result = service.period("PC-024", *OCTOBER)
    assert result["funds_contribution_pct"] == pytest.approx(0.57, abs=TOL)
    assert result["covered_weight_pct"] == 30
    assert result["total_return_pct"] is None
    assert result["missing_parts"] == ["Euro bonds", "Cash"]
    # 31 October was a Saturday, so the price used is from the 30th.
    assert (result["start"], result["end"]) == ("2026-09-30", "2026-10-30")


@pytest.mark.parametrize("claim", [-6, 6, 6.0])
def test_pc024_claimed_six_percent_fall(service, claim):
    result = service.check_claimed_fall("PC-024", claim, *OCTOBER)
    assert result["claimed_return_pct"] == -6
    assert result["known_contribution_pct"] == pytest.approx(0.57, abs=TOL)
    assert result["missing_weight_pct"] == 70
    # (-6 - 0.57) / 0.70. The brief rounds this to 9.4.
    assert result["required_return_of_missing_pct"] == pytest.approx(-9.39, abs=TOL)
    assert result["verdict"] == "cannot_confirm"
    assert result["total_return_pct"] is None


# ---- Missing data is never hidden ---------------------------------------


def test_every_client_gets_no_total_when_bonds_have_no_data(store, service):
    for client_id in store.clients:
        result = service.period(client_id, *OCTOBER)
        assert result["total_return_pct"] is None, client_id
        for part in result["parts"]:
            assert (part["return_pct"] is None) == bool(part["reason"])


def test_period_equal_to_year_to_date_has_a_total(service):
    for start in ("2025-12-31", "2026-01-01", "2026-01-02"):
        result = service.period("PC-001", start, "2026-11-30")
        assert result["total_return_pct"] == pytest.approx(6.85, abs=TOL)
        assert result["start"] == "2026-01-02"


@pytest.mark.parametrize(
    ("start", "end"),
    [("2026-01-05", "2026-11-30"), ("2026-01-02", "2026-11-27")],
)
def test_almost_year_to_date_has_no_total(service, start, end):
    assert service.period("PC-001", start, end)["total_return_pct"] is None


def test_period_before_the_first_price_is_unavailable(service):
    result = service.period("PC-001", "2025-06-01", "2026-11-30")
    assert result["status"] == "unavailable"
    assert "2026-01-02" in result["reason"]


def test_period_after_the_last_price_is_not_a_zero_return(service):
    result = service.period("PC-001", "2026-12-01", "2026-12-14")
    assert result["status"] == "unavailable"
    assert "2026-11-30" in result["reason"]


def test_end_after_the_last_price_says_where_prices_stop(service):
    result = service.period("PC-001", "2026-10-31", "2026-12-14")
    assert result["end"] == "2026-11-30"
    assert any("Prices stop on 2026-11-30" in note for note in result["notes"])
    claim = service.check_claimed_fall("PC-001", 6, "2026-10-31", "2026-12-14")
    assert claim["status"] == "unavailable"


# ---- Claims --------------------------------------------------------------


def test_claim_with_full_data_is_compared_with_the_total(service):
    wrong = service.check_claimed_fall("PC-024", 6, "2026-01-02", "2026-11-30")
    assert wrong["verdict"] == "does_not_match"
    assert wrong["total_return_pct"] == pytest.approx(4.59, abs=TOL)
    assert wrong["required_return_of_missing_pct"] is None


def test_claim_with_full_data_can_match(store):
    # Make both funds fall, so that a real fall is confirmed and not always denied.
    for row in store.nav_history:
        if row["date"] == "2026-11-30":
            row["nav_per_share_eur"] = "10"
    result = PortfolioService(store).check_claimed_fall(
        "PC-024", 5, "2026-01-02", "2026-11-30"
    )
    # 15% x (10/14.3820-1) + 15% x (10/21.6540-1) + 60% x 2.4% + 10% x 1.9%
    assert result["total_return_pct"] == pytest.approx(-11.01, abs=TOL)
    assert result["verdict"] == "does_not_match"
    result = PortfolioService(store).check_claimed_fall(
        "PC-024", 11, "2026-01-02", "2026-11-30"
    )
    assert result["verdict"] == "matches"


def test_claim_that_needs_more_than_a_total_loss_is_impossible(service):
    # PC-003 holds 90% in funds, so the other 10% would have to fall by over 100%.
    result = service.check_claimed_fall("PC-003", 20, *OCTOBER)
    assert result["verdict"] == "impossible"
    assert result["required_return_of_missing_pct"] < -100


@pytest.mark.parametrize("claim", [0, 101, float("nan"), float("inf"), "6", None, True])
def test_bad_claims_are_rejected(service, claim):
    assert service.check_claimed_fall("PC-024", claim, *OCTOBER)["status"] == "error"


# ---- Holdings and exposure ----------------------------------------------


@pytest.mark.parametrize("fund", ["TIE", "TGQ"])
def test_top_holdings_never_more_than_ten(service, fund):
    for n in (10, 11, 1000):
        assert len(service.top_holdings(fund, n)["holdings"]) == 10
    holdings = service.top_holdings(fund)["holdings"]
    weights = [h["weight_pct"] for h in holdings]
    assert weights == sorted(weights, reverse=True)
    assert all(set(h) == {"name", "weight_pct", "source"} for h in holdings)
    assert not any("Cash" in h["name"] for h in holdings)


def test_top_holdings_values(service):
    holdings = service.top_holdings("TIE", 2)["holdings"]
    assert [(h["name"], h["weight_pct"]) for h in holdings] == [
        ("Jerónimo Martins", 10.6),
        ("EDP - Energias de Portugal", 8.4),
    ]


@pytest.mark.parametrize("n", [0, -1, 2.5, "3", None, True])
def test_top_holdings_rejects_bad_n(service, n):
    assert service.top_holdings("TIE", n)["status"] == "error"


def test_fund_exposure_is_an_estimate(service):
    result = service.fund_exposure("PC-024", "TIE")
    assert result["estimated_value_eur"] == pytest.approx(671392 * 0.15)
    assert result["is_estimate"] is True
    assert "Estimate" in result["note"]


# ---- Bad input, sources, rounding, planned trades -----------------------


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-10-31", "2026-09-30"),
        ("2026-10-31", "2026-10-31"),
        ("2026-02-30", "2026-10-31"),
        ("20260930", "2026-10-31"),
        ("last month", "2026-10-31"),
        (None, "2026-10-31"),
    ],
)
def test_bad_dates_are_rejected(service, start, end):
    assert service.period("PC-001", start, end)["status"] == "error"


def test_unknown_client_and_fund(service):
    assert service.ytd("PC-999")["status"] == "error"
    assert service.period("PC-999", *OCTOBER)["status"] == "error"
    assert service.check_claimed_fall("PC-999", 6, *OCTOBER)["status"] == "error"
    assert service.fund_exposure("PC-999", "TIE")["status"] == "error"
    assert service.fund_exposure("PC-001", "XXX")["status"] == "error"
    assert service.top_holdings("XXX")["status"] == "error"


def test_every_result_has_dated_pack_sources(service):
    results = [
        service.ytd("PC-001"),
        service.period("PC-024", *OCTOBER),
        service.check_claimed_fall("PC-024", 6, *OCTOBER),
        service.top_holdings("TIE"),
        service.fund_exposure("PC-001", "TGQ"),
    ]
    for result in results:
        assert result["sources"]
        for source in result["sources"]:
            assert set(source) == {"kind", "label", "date"}
            assert source["kind"] == "pack"
    october = results[1]["sources"]
    assert {"kind": "pack", "label": "nav_history.csv", "date": "2026-09-30"} in october
    assert {"kind": "pack", "label": "nav_history.csv", "date": "2026-10-30"} in october


def test_total_is_not_a_sum_of_rounded_numbers(store, service):
    tie = 15.8806 / 14.3820 - 1
    tgq = 23.6700 / 21.6540 - 1
    for client_id, weights in {
        "PC-001": (30, 30, 35, 5),
        "PC-024": (15, 15, 60, 10),
        "PC-003": (10, 80, 5, 5),
    }.items():
        exact = weights[0] * tie + weights[1] * tgq
        exact += weights[2] * 0.024 + weights[3] * 0.019
        assert service.ytd(client_id)["total_return_pct"] == round(exact, 2)


def test_planned_trades_are_never_read(store):
    class Forbidden:
        def __getattribute__(self, name):
            raise AssertionError("planned trades were read")

        def __iter__(self):
            raise AssertionError("planned trades were read")

    store.planned_trades = Forbidden()
    service = PortfolioService(store)
    json.dumps(
        [
            service.ytd("PC-001"),
            service.period("PC-024", *OCTOBER),
            service.check_claimed_fall("PC-024", 6, *OCTOBER),
            service.top_holdings("TGQ"),
            service.fund_exposure("PC-001", "TIE"),
        ]
    )


# ---- Package 5: estimate since 30 November --------------------------------


class FakeEquibles:
    """Every stock costs 10 on 30 Nov and 11 on 11 Dec, unless changed."""

    def __init__(self, store):
        self.ids = {r["equibles_id"] for r in store.fund_holdings if r["equibles_id"]}
        self.before = {i: 10.0 for i in self.ids}
        self.after = {i: 11.0 for i in self.ids}
        self.after_date = "2026-12-11"
        self.old = False

    def prices_on(self, ids, day):
        assert day == "2026-11-30"
        return self.prices(ids, self.before, day, "/v1/stocks/X/prices")

    def latest_prices(self, ids):
        return self.prices(ids, self.after, self.after_date, "/v1/prices/latest")

    def prices(self, ids, values, day, label):
        source = {"kind": "equibles", "label": f"Equibles {label}", "date": day}
        found = {
            # The plain price is wrong on purpose: only the adjusted one may be used.
            i: Price(i, 999.0, values[i], "EUR", day, 999.0, values[i], source, old=self.old)
            for i in ids
            if i in values
        }
        return Prices(found, {i: "No price" for i in ids if i not in found})


@pytest.fixture()
def equibles(store):
    return FakeEquibles(store)


@pytest.fixture()
def live(store, equibles):
    return PortfolioService(store, equibles)


def stock_value(store, fund, price):
    return sum(float(r["shares"]) * price for r in store.get_holdings(fund) if r["shares"])


def test_fund_change_uses_adjusted_prices_and_cash_does_not_move(store, live):
    stocks, cash = stock_value(store, "TIE", 10), 4_447_583
    result = live.fund_change("TIE")
    assert result["change_pct"] == pytest.approx(stocks * 0.1 / (stocks + cash) * 100, abs=TOL)
    assert result["is_estimate"] is True and result["price_coverage_pct"] == 100
    assert (result["start"], result["end"]) == ("2026-11-30", "2026-12-11")
    assert result["prices_are_old"] is False


def test_fund_change_names_the_stocks_that_moved_it(live, equibles):
    equibles.after |= {"XLIS:JMT": 5.0, "XMAD:ITX": 9.0, "XLIS:BCP": 20.0, "XLIS:GALP": 10.0}
    equibles.after["XLIS:CTT"] = 500.0  # the biggest mover, but not in the top 10
    result = live.fund_change("TIE")
    helped = [m["name"] for m in result["helped_most"]]
    assert helped[0] == "Banco Comercial Português" and len(helped) == 3
    # Only two of the top 10 fell. A stock that rose is never listed as hurting.
    assert [m["name"] for m in result["hurt_most"]] == ["Jerónimo Martins", "Inditex"]
    assert result["hurt_most"][0]["change_pct"] == -50
    assert result["helped_most"][0]["source"]["kind"] == "equibles"


def test_a_missing_price_is_left_out_on_both_dates(store, live, equibles):
    del equibles.after["XSWX:NESN"]
    result = live.fund_change("TGQ")
    assert result["status"] == "ok"
    assert result["price_coverage_pct"] == pytest.approx(97, abs=TOL)
    stocks, cash = stock_value(store, "TGQ", 10) - 44_250 * 10, 2_817_568.80
    assert result["change_pct"] == pytest.approx(stocks * 0.1 / (stocks + cash) * 100, abs=TOL)
    assert "1 of 27 stocks has no price" in result["notes"][1]


@pytest.mark.parametrize("side", ["before", "after"])
def test_no_estimate_below_ninety_percent(live, equibles, side):
    for equibles_id in ("XLIS:JMT", "XLIS:EDP"):  # 19% of the fund
        getattr(equibles, side).pop(equibles_id)
    result = live.fund_change("TIE")
    assert result["status"] == "unavailable" and "81%" in result["reason"]


def test_the_same_date_twice_is_not_no_change(live, equibles):
    equibles.after_date = "2026-11-30"
    assert live.fund_change("TIE")["status"] == "unavailable"


def test_no_estimate_without_equibles(service):
    assert service.fund_change("TIE")["status"] == "unavailable"
    assert service.since_30_nov("PC-024")["status"] == "unavailable"


def test_since_30_nov_for_a_client(live, equibles):
    result = live.since_30_nov("PC-024")
    tie, tgq = live.fund_change("TIE")["change_pct"], live.fund_change("TGQ")["change_pct"]
    assert result["funds_contribution_pct"] == pytest.approx(0.15 * tie + 0.15 * tgq, abs=TOL)
    assert result["covered_weight_pct"] == 30
    assert result["not_included"] == ["Euro bonds", "Cash"]
    assert result["total_return_pct"] is None and result["is_estimate"] is True
    notes = " ".join(result["notes"])
    assert "Estimate" in notes and "30%" in notes and "Euro bonds and Cash" in notes
    assert {"pack", "equibles"} == {s["kind"] for s in result["sources"]}


def test_no_sum_when_one_fund_has_no_estimate(live, equibles):
    del equibles.after["XLIS:JMT"]
    result = live.since_30_nov("PC-024")
    assert result["funds_contribution_pct"] is None and result["covered_weight_pct"] == 15
    assert [f["status"] for f in result["funds"]] == ["unavailable", "ok"]
    del equibles.after["MSFT"], equibles.after["NVDA"], equibles.after["AAPL"]
    assert live.since_30_nov("PC-024")["status"] == "unavailable"


def test_old_prices_are_marked(live, equibles):
    equibles.old = True
    assert live.fund_change("TIE")["prices_are_old"] is True


def test_client_answer_never_names_a_stock_outside_the_top_ten(store, live, equibles):
    del equibles.after["XSWX:NESN"]
    equibles.after |= {"XLIS:CTT": 500.0, "TMO": 0.1}
    text = json.dumps(live.since_30_nov("PC-024"), ensure_ascii=False)
    top = {h["name"] for f in ("TIE", "TGQ") for h in live.top_holdings(f)["holdings"]}
    others = {r["name"] for r in store.fund_holdings if r["equibles_id"]} - top
    assert len(others) > 25
    assert [name for name in others if name in text] == []


def test_unknown_client_or_fund(live):
    assert live.since_30_nov("PC-999")["status"] == "error"
    assert live.fund_change("XYZ")["status"] == "error"
