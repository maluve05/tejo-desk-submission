"""Deterministic compliance, fee, and operational anomaly engine for Tejo Capital."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .data_store import TejoDataStore


def audit_ucits_and_limits(store: TejoDataStore) -> dict[str, Any]:
    """Check UCITS 10% single-issuer, 5/10/40 rule, 30% sector cap, and 1% min cash."""
    funds_report: dict[str, Any] = {}
    breaches: list[dict[str, Any]] = []

    for fund in ("TIE", "TGQ"):
        rows = store.get_holdings(fund)
        non_cash = [
            r
            for r in rows
            if r["ticker"].lower() != "cash" and r["sector"].lower() != "cash"
        ]
        cash_rows = [r for r in rows if r not in non_cash]
        cash_pct = round(sum(float(r["weight_pct"]) for r in cash_rows), 2)

        over_10 = [
            {
                "ticker": r["ticker"],
                "name": r["name"],
                "weight_pct": round(float(r["weight_pct"]), 2),
            }
            for r in non_cash
            if float(r["weight_pct"]) > 10.0
        ]
        over_5 = [
            {
                "ticker": r["ticker"],
                "name": r["name"],
                "weight_pct": round(float(r["weight_pct"]), 2),
            }
            for r in non_cash
            if float(r["weight_pct"]) > 5.0
        ]
        sum_over_5 = round(sum(item["weight_pct"] for item in over_5), 2)

        sector_totals: dict[str, float] = {}
        for r in non_cash:
            sec = r["sector"]
            sector_totals[sec] = sector_totals.get(sec, 0.0) + float(r["weight_pct"])
        over_30_sectors = [
            {"sector": s, "weight_pct": round(w, 2)}
            for s, w in sector_totals.items()
            if w > 30.0
        ]

        if over_10:
            over_10_str = ", ".join(f"{x['ticker']} {x['weight_pct']}%" for x in over_10)
            breaches.append(
                {
                    "fund": fund,
                    "rule": "UCITS 10% single-issuer limit (investment_policy.md §1)",
                    "severity": "critical",
                    "detail": f"Positions >10%: {over_10_str}",
                    "source": "data/fund_holdings.csv (30 Nov 2026)",
                }
            )
        if sum_over_5 > 40.0:
            breaches.append(
                {
                    "fund": fund,
                    "rule": "UCITS 5/10/40 rule (investment_policy.md §1)",
                    "severity": "critical",
                    "detail": (
                        f"Sum of positions >5% is {sum_over_5:.2f}% (max 40.00%): "
                        + ", ".join(f"{x['ticker']} {x['weight_pct']}%" for x in over_5)
                    ),
                    "source": "data/fund_holdings.csv (30 Nov 2026)",
                }
            )
        if over_30_sectors:
            breaches.append(
                {
                    "fund": fund,
                    "rule": "House 30% sector cap (investment_policy.md §2)",
                    "severity": "high",
                    "detail": str(over_30_sectors),
                    "source": "data/fund_holdings.csv (30 Nov 2026)",
                }
            )
        if cash_pct < 1.0:
            breaches.append(
                {
                    "fund": fund,
                    "rule": "Minimum 1% cash buffer (investment_policy.md §2)",
                    "severity": "medium",
                    "detail": f"Cash is {cash_pct:.2f}%",
                    "source": "data/fund_holdings.csv (30 Nov 2026)",
                }
            )

        funds_report[fund] = {
            "position_count": len(non_cash),
            "cash_pct": cash_pct,
            "over_10_pct": over_10,
            "over_5_pct": over_5,
            "sum_over_5_pct": sum_over_5,
            "over_30_sectors": over_30_sectors,
            "compliant": not any(b["fund"] == fund for b in breaches),
        }

    return {
        "title": "UCITS 5/10/40 & House Limit Audit",
        "funds": funds_report,
        "breaches": breaches,
        "source": "data/fund_holdings.csv & company/investment_policy.md",
    }


def audit_personal_trades(store: TejoDataStore) -> dict[str, Any]:
    """Cross-check staff personal trades against restricted list, 7-day blackout, and pre-clearance."""
    violations: list[dict[str, Any]] = []

    for trade in store.staff_personal_trades:
        td = trade["trade_date"]
        pd = trade["preclearance_date"]
        ticker = trade["ticker"]
        flags: list[str] = []

        if not pd or pd > td:
            flags.append(
                f"Late/missing pre-clearance (preclearance_date={pd or 'none'}, trade_date={td}, approved_by={trade['approved_by']})"
            )

        for r in store.restricted_list:
            if r["ticker"] == ticker:
                start = r["added_on"]
                end = r["removed_on"] or "9999-12-31"
                if start <= td < end:
                    flags.append(
                        f"Restricted list active ({start} to {r['removed_on'] or 'present'}: {r['reason']})"
                    )

        td_dt = datetime.strptime(td, "%Y-%m-%d")
        for b in store.trade_blotter:
            if b["ticker"] == ticker:
                bd_dt = datetime.strptime(b["trade_date"], "%Y-%m-%d")
                delta_days = (bd_dt - td_dt).days
                if abs(delta_days) <= 7:
                    flags.append(
                        f"7-day blackout breach ({b['fund']} {b['side']} {ticker} on {b['trade_date']}, {delta_days:+d}d)"
                    )
                    break

        if flags:
            violations.append(
                {
                    "trade_id": trade["trade_id"],
                    "trade_date": td,
                    "employee": trade["employee"],
                    "role": trade["role"],
                    "side": trade["side"],
                    "ticker": ticker,
                    "value_eur": round(float(trade["value_eur"]), 2),
                    "approved_by": trade["approved_by"],
                    "violations": flags,
                    "severity": "critical" if len(flags) >= 2 else "high",
                }
            )

    return {
        "title": "Personal Account Dealing & Restricted List Audit",
        "total_trades_checked": len(store.staff_personal_trades),
        "violations": violations,
        "source": "data/staff_personal_trades.csv, data/restricted_list.csv, data/trade_blotter.csv",
    }


def audit_client_fees(store: TejoDataStore) -> dict[str, Any]:
    """Identify private clients billed above their contracted management fee."""
    overbilled: list[dict[str, Any]] = []
    total_excess_eur = 0.0

    for c in store.clients_list:
        contracted = float(c["contracted_fee_pct"])
        charged = float(c["charged_fee_pct"])
        value = float(c["value_eur"])
        if charged > contracted + 1e-6:
            annual_excess = round(value * (charged - contracted) / 100.0, 2)
            total_excess_eur += annual_excess
            overbilled.append(
                {
                    "client_id": c["client_id"],
                    "name": c["name"],
                    "adviser": c["adviser"],
                    "value_eur": round(value, 2),
                    "contracted_fee_pct": contracted,
                    "charged_fee_pct": charged,
                    "annual_excess_eur": annual_excess,
                }
            )

    return {
        "title": "Private Client Fee Billing Discrepancies",
        "clients_audited": len(store.clients_list),
        "overbilled_count": len(overbilled),
        "total_annual_excess_eur": round(total_excess_eur, 2),
        "overbilled_clients": overbilled,
        "source": "data/private_clients.csv",
    }


def audit_redemption_and_service(store: TejoDataStore) -> dict[str, Any]:
    """Check unit-holder concentration (>10% single-day gate) and unanswered client messages."""
    concentrated_holders: list[dict[str, Any]] = []
    for u in store.unitholders:
        share = float(u["share_of_fund_pct"])
        if share > 10.0:
            concentrated_holders.append(
                {
                    "fund": u["fund"],
                    "unitholder_id": u["unitholder_id"],
                    "name": u["name"],
                    "type": u["type"],
                    "share_of_fund_pct": share,
                    "value_eur_30nov": round(float(u["value_eur_30nov"]), 2),
                    "notes": u["notes"],
                    "exceeds_10pct_gate": True,
                }
            )

    inbound = [m for m in store.client_messages if m.get("direction") == "inbound"]
    unanswered = [m for m in inbound if not m.get("replied_at")]
    by_adviser: dict[str, int] = {}
    for m in unanswered:
        adv = m.get("adviser") or "Unassigned"
        by_adviser[adv] = by_adviser.get(adv, 0) + 1

    return {
        "title": "Redemption Concentration & Client Service Backlog",
        "concentrated_unitholders": concentrated_holders,
        "total_messages": len(store.client_messages),
        "inbound_messages": len(inbound),
        "unanswered_inbound_count": len(unanswered),
        "unanswered_by_adviser": by_adviser,
        "sample_unanswered": [
            {
                "msg_id": m["msg_id"],
                "received_at": m["received_at"],
                "client_id": m["client_id"],
                "client_name": m["client_name"],
                "channel": m["channel"],
                "text": m["text"],
            }
            for m in unanswered[:5]
        ],
        "source": "data/unitholders.csv & data/client_messages.jsonl",
    }


def run_full_radar(store: TejoDataStore) -> dict[str, Any]:
    """Run all four deterministic Tejo anomaly audits with pack citations."""
    ucits = audit_ucits_and_limits(store)
    personal = audit_personal_trades(store)
    fees = audit_client_fees(store)
    service = audit_redemption_and_service(store)

    return {
        "as_of": "2026-11-30 18:00 Lisbon",
        "summary": {
            "ucits_breaches": len(ucits["breaches"]),
            "personal_trade_violations": len(personal["violations"]),
            "overbilled_clients": fees["overbilled_count"],
            "annual_fee_excess_eur": fees["total_annual_excess_eur"],
            "concentrated_unitholders_gt_10pct": len(service["concentrated_unitholders"]),
            "unanswered_client_messages": service["unanswered_inbound_count"],
        },
        "ucits": ucits,
        "personal_trades": personal,
        "client_fees": fees,
        "redemption_and_service": service,
    }
