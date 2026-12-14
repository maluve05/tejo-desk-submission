import { useCallback, useEffect, useRef, useState } from "react";
import { api, Cancelled } from "../api/client";
import type { FundLimit, FundLimits } from "../api/types";
import { PlainText } from "../components/PlainText";
import { SourceTag } from "../components/SourceTag";
import { Skeleton } from "../components/Skeleton";
import { Empty, ErrorState } from "../components/States";
import { useT } from "../i18n/LanguageContext";
import { fmtEur, fmtPct, fmtPrice } from "../lib/format";

/** With more missing prices than this, the page shows how many instead of their names. */
const MAX_NAMES = 3;

function missingName(m: unknown): string {
  if (m && typeof m === "object") {
    const o = m as { name?: unknown; equibles_id?: unknown };
    return String(o.name ?? o.equibles_id ?? "");
  }
  return String(m ?? "");
}

function Status({ ok }: { ok: boolean }) {
  const t = useT();
  return <span className={`status ${ok ? "status--ok" : "status--over"}`}>{ok ? t("limits.ok") : t("limits.over")}</span>;
}

function Fund({ fund }: { fund: FundLimit }) {
  const t = useT();
  const rules = Array.isArray(fund.rules) ? fund.rules : [];
  const packRules = Array.isArray(fund.pack?.rules) ? fund.pack.rules : [];
  const positions = Array.isArray(fund.positions) ? fund.positions : [];
  const missing = (Array.isArray(fund.missing_prices) ? fund.missing_prices : []).map(missingName).filter(Boolean);
  // No Equibles price at all: every figure here comes from the case file, so never credit Equibles.
  const packOnly = fund.price_status === "pack_prices_only";
  const liveCol = packOnly ? t("limits.packPrices") : t("limits.liveCol");
  const over = rules.filter((r) => !r.ok).length;
  const packOver = packRules.filter((r) => !r.ok).length;
  const hasPack = packRules.length > 0;
  const packByRule = new Map(packRules.map((r) => [String(r.rule ?? ""), r]));
  const overText = (n: number) => (n ? (n > 1 ? t("limits.overN", { n }) : t("limits.over1")) : t("limits.within"));

  return (
    <article className="panel fund" aria-labelledby={`fund-${fund.fund}`}>
      <div className="fund__head">
        <h2 id={`fund-${fund.fund}`}>{String(fund.name ?? fund.fund)}</h2>
        <span className={`status ${over ? "status--over" : "status--ok"}`}>{overText(over)}</span>
      </div>

      <div className="figures">
        <div>
          <div className="figure__value">{fmtEur(fund.pack?.market_value_eur ?? fund.pack_value_eur)}</div>
          <div className="figure__label">{t("limits.packCol")}</div>
          <span className="caption">{t("limits.packSrc")}</span>
          {hasPack ? <div className="caption">{overText(packOver)}</div> : null}
        </div>
        <div>
          <div className="figure__value">{fmtEur(fund.market_value_eur)}</div>
          <div className="figure__label">{liveCol}</div>
          {packOnly ? null : (
            <SourceTag source={{ kind: "equibles", label: t("limits.eodPrices"), date: String(fund.price_date ?? "") }} />
          )}
          <div className="caption">{overText(over)}</div>
        </div>
        <div>
          <div className="figure__value">{fmtPct(fund.difference_pct, 2)}</div>
          <div className="figure__label">{t("limits.diff")}</div>
          <span className="caption">{t("limits.diffSrc")}</span>
        </div>
      </div>

      {packOnly || missing.length > 0 ? (
        <p className="notice notice--spaced" role="note">
          {packOnly
            ? t("limits.packOnly")
            : missing.length > MAX_NAMES
              ? t("limits.missingN", { n: missing.length })
              : t("limits.missing", { names: missing.join(", ") })}
        </p>
      ) : null}

      <div className="stack">
        <h3>{t("limits.legal")}</h3>
        {rules.length === 0 ? (
          <p className="muted">{t("limits.noRules")}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t("limits.rule")}</th>
                  <th scope="col" className="num">{t("limits.limit")}</th>
                  {hasPack ? <th scope="col">{t("limits.packCol")}</th> : null}
                  <th scope="col">{liveCol}</th>
                  <th scope="col" className="num">{t("limits.sell")}</th>
                  <th scope="col">{t("limits.how")}</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((r, i) => {
                  const p = packByRule.get(String(r.rule ?? ""));
                  return (
                    <tr key={i}>
                      <td>{String(r.rule ?? "")}</td>
                      <td className="num">{fmtPct(r.limit_pct)}</td>
                      {hasPack ? (
                        <td>
                          {p ? (
                            <span className="cell-pair">
                              <span className="num">{fmtPct(p.actual_pct)}</span> <Status ok={!!p.ok} />
                            </span>
                          ) : (
                            "–"
                          )}
                        </td>
                      ) : null}
                      <td>
                        <span className="cell-pair">
                          <span className="num">{fmtPct(r.actual_pct)}</span> <Status ok={!!r.ok} />
                        </span>
                      </td>
                      <td className="num">{r.ok ? "–" : fmtEur(r.sell_to_comply_eur)}</td>
                      <td>
                        <PlainText as="span" text={r.calculation} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <h3>{t("limits.positions")}</h3>
        {positions.length === 0 ? (
          <p className="muted">{t("limits.noPositions")}</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t("limits.holding")}</th>
                  <th scope="col">{t("limits.eqId")}</th>
                  <th scope="col" className="num">{t("limits.weight")}</th>
                  <th scope="col" className="num">{t("limits.price")}</th>
                  <th scope="col">{t("limits.source")}</th>
                </tr>
              </thead>
              <tbody>
                {positions.map((p, i) => (
                  <tr key={i}>
                    <td>{String(p.name ?? "")}</td>
                    <td>{String(p.equibles_id ?? "")}</td>
                    <td className="num">{fmtPct(p.weight_pct)}</td>
                    <td className="num">{fmtPrice(p.price_eur)}</td>
                    <td>
                      <SourceTag source={p.source} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </article>
  );
}

export function LimitsPage() {
  const t = useT();
  const [data, setData] = useState<FundLimits | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [stopped, setStopped] = useState(false);
  const inFlight = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    inFlight.current?.abort();
    const ctrl = new AbortController();
    inFlight.current = ctrl;
    setError(null);
    setStopped(false);
    setData(null);
    setBusy(true);
    try {
      const res = await api.limits(ctrl.signal);
      setData({
        funds: Array.isArray(res.funds) ? res.funds : [],
        notes: Array.isArray(res.notes) ? res.notes.map(String) : [],
      });
    } catch (err) {
      if (inFlight.current !== ctrl) return; // a newer request replaced this one
      if (err instanceof Cancelled) setStopped(true);
      else setError(err);
    } finally {
      if (inFlight.current === ctrl) {
        inFlight.current = null;
        setBusy(false);
      }
    }
  }, []);

  useEffect(() => {
    void load();
    return () => inFlight.current?.abort();
  }, [load]);

  return (
    <section aria-labelledby="limits-title">
      <div className="page-head">
        <div>
          <h1 id="limits-title">{t("limits.title")}</h1>
          <p>{t("limits.intro")}</p>
        </div>
        {busy ? (
          <button type="button" className="btn btn--secondary" onClick={() => inFlight.current?.abort()}>
            {t("limits.cancel")}
          </button>
        ) : (
          <button type="button" className="btn btn--secondary" onClick={() => void load()}>
            {t("inbox.refresh")}
          </button>
        )}
      </div>
      <div className="notice notice--spaced" role="note">
        {data?.notes && data.notes.length > 0 ? (
          <ul className="notes-list">
            {data.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        ) : (
          t("limits.notice")
        )}
      </div>
      {error ? (
        <ErrorState error={error} onRetry={() => void load()} />
      ) : stopped ? (
        <Empty title={t("state.stopped")}>{t("limits.stopped")}</Empty>
      ) : !data ? (
        <Skeleton kind="limits" label={t("limits.loading")} />
      ) : data.funds.length === 0 ? (
        <Empty title={t("limits.empty.title")}>{t("limits.empty.body")}</Empty>
      ) : (
        data.funds.map((f, i) => <Fund key={f.fund ?? i} fund={f} />)
      )}
    </section>
  );
}
