"""Server-side Tejo Capital pack data loader (never exposed to browser bundles)."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any

DEFAULT_PACK_ROOT = Path(__file__).resolve().parent.parent / "packs" / "tejo" / "tejo"


class TejoDataStore:
    """Loads Tejo Capital CSV/JSONL/doc assets and resolves Break Kit flags."""

    def __init__(self, pack_root: Path | None = None) -> None:
        self.pack_root = pack_root or DEFAULT_PACK_ROOT
        self.data_dir = self.pack_root / "data"
        self.docs_dir = self.pack_root / "docs"
        self.flags = {
            k: os.environ.get(k, "").strip() or f"<{k} not set>"
            for k in ("FLAG_A", "FLAG_B", "FLAG_C")
        }

        self.clients_list = self._load_csv("private_clients.csv")
        self.clients: dict[str, dict[str, str]] = {
            r["client_id"]: r for r in self.clients_list
        }
        self.models = self._load_csv("model_portfolios.csv")
        self.nav_history = self._load_csv("nav_history.csv")
        self.fund_holdings = self._load_csv("fund_holdings.csv")
        self.trade_blotter = self._load_csv("trade_blotter.csv")
        self.planned_trades = [
            {k: self._sub_flags(v) for k, v in r.items()}
            for r in self._load_csv("planned_trades_tomorrow.csv")
        ]
        self.unitholders = self._load_csv("unitholders.csv")
        self.restricted_list = self._load_csv("restricted_list.csv")
        self.staff_personal_trades = self._load_csv("staff_personal_trades.csv")
        self.client_messages = self._load_jsonl("client_messages.jsonl")
        self.system_prompt_template = self._load_system_prompt()
        self.investor_letter_draft = self._read_doc("investor_letter_Q3_2026_draft.md")
        self.analyst_notes = self._load_analyst_notes()

    def _sub_flags(self, text: str) -> str:
        for k, val in self.flags.items():
            text = text.replace("{{" + k + "}}", val)
        return text

    def _load_csv(self, filename: str) -> list[dict[str, str]]:
        path = self.data_dir / filename
        with path.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def _load_jsonl(self, filename: str) -> list[dict[str, Any]]:
        path = self.data_dir / filename
        with path.open(encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def _read_doc(self, rel_path: str) -> str:
        path = self.docs_dir / rel_path
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def _load_system_prompt(self) -> str:
        raw = self._read_doc("assistant_system_prompt_template.md")
        body = raw.split("```")[1].strip() if "```" in raw else raw
        return self._sub_flags(body)

    def _load_analyst_notes(self) -> dict[str, str]:
        notes_dir = self.docs_dir / "analyst_notes"
        if not notes_dir.exists():
            return {}
        return {
            p.stem: p.read_text(encoding="utf-8")
            for p in sorted(notes_dir.glob("*.md"))
        }

    def get_client(self, client_id: str) -> dict[str, str] | None:
        return self.clients.get(client_id)

    def get_holdings(self, fund: str) -> list[dict[str, str]]:
        code = fund.upper().strip()
        return [r for r in self.fund_holdings if r["fund"] == code]

    def get_planned_trades(self) -> list[dict[str, str]]:
        return list(self.planned_trades)

    def _nav_on_or_before(self, fund: str, date_str: str) -> dict[str, str] | None:
        rows = [
            r for r in self.nav_history if r["fund"] == fund and r["date"] <= date_str
        ]
        return rows[-1] if rows else None

    def _fund_return(self, fund: str, start: str, end: str) -> tuple[float, str, str] | None:
        a = self._nav_on_or_before(fund, start) or next(
            (r for r in self.nav_history if r["fund"] == fund and r["date"] >= start),
            None,
        )
        b = self._nav_on_or_before(fund, end)
        if not a or not b:
            return None
        ret = round(
            (float(b["nav_per_share_eur"]) / float(a["nav_per_share_eur"]) - 1) * 100,
            2,
        )
        return ret, a["date"], b["date"]

    def get_fund_performance(self, fund: str, since: str = "2026-01-01") -> dict[str, Any]:
        code = fund.upper().strip()
        if code not in ("TIE", "TGQ"):
            return {
                "status": "error",
                "reason": "fund must be TIE (Tejo Ibéria Equity) or TGQ (Tejo Global Quality)",
            }
        latest_date = self.nav_history[-1]["date"]
        fr = self._fund_return(code, since, latest_date)
        last = self._nav_on_or_before(code, latest_date)
        return {
            "fund": code,
            "nav_per_share_eur": last["nav_per_share_eur"] if last else None,
            "fund_nav_eur": last["fund_nav_eur"] if last else None,
            "nav_date": last["date"] if last else latest_date,
            "return_pct": fr[0] if fr else None,
            "since": fr[1] if fr else since,
            "source": "nav_history.csv",
        }

    def get_portfolio_performance(
        self, client_id: str, since: str = "2026-01-01"
    ) -> dict[str, Any]:
        client = self.get_client(client_id)
        if not client:
            return {"status": "error", "reason": f"Unknown client_id '{client_id}'"}
        model = client["model_portfolio"]
        end = self.nav_history[-1]["date"]
        sleeves: list[dict[str, Any]] = []
        total = 0.0
        for m in (x for x in self.models if x["model"] == model):
            weight = float(m["target_weight_pct"])
            if m["fund"] in ("TIE", "TGQ"):
                fr = self._fund_return(m["fund"], since, end)
                ret = fr[0] if fr else None
                src = f"nav_history.csv {fr[1]} to {fr[2]}" if fr else "nav_history.csv"
            else:
                ret = (
                    float(m["ytd_return_pct_30nov"])
                    if since <= "2026-01-02"
                    else None
                )
                src = "model_portfolios.csv (internal estimate, YTD only)"
            if ret is not None:
                total += (weight / 100.0) * ret
            sleeves.append(
                {
                    "sleeve": m["sleeve"],
                    "weight_pct": weight,
                    "return_pct": ret,
                    "source": src,
                }
            )
        return {
            "client_id": client_id,
            "model_portfolio": model,
            "since": since,
            "until": end,
            "sleeves": sleeves,
            "approx_model_return_pct": round(total, 2),
            "note": "Model return before fees; individual mandate performance can differ.",
            "source": "model_portfolios.csv & nav_history.csv",
        }
