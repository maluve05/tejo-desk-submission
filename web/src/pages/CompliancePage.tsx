import { useCallback, useEffect, useRef, useState } from "react";
import { api, Cancelled } from "../api/client";
import type { ComplianceRadar } from "../api/types";
import type { Key } from "../i18n/en";
import { PlainText } from "../components/PlainText";
import { Empty, ErrorState, Loading } from "../components/States";
import { useT } from "../i18n/LanguageContext";
import { fmtEur, fmtPct, fmtShortDate } from "../lib/format";

const LEVELS: Record<string, Key> = {
  critical: "urgency.critical",
  high: "urgency.high",
  medium: "comp.medium",
};

const CHANNELS: Record<string, Key> = {
  whatsapp: "channel.whatsapp",
  email: "channel.email",
  voicemail: "channel.voicemail",
  chat: "channel.chat",
};

function Level({ value }: { value: unknown }) {
  const t = useT();
  const level = String(value ?? "");
  const key = LEVELS[level];
  const look = level === "critical" || level === "high" ? level : "normal";
  return <span className={`urgency urgency--${look}`}>{key ? t(key) : level}</span>;
}

function Cards({ data }: { data: ComplianceRadar }) {
  const t = useT();
  const s: Partial<ComplianceRadar["summary"]> = data.summary ?? {};
  return (
    <div className="stats">
      <div className="stat">
        <div className="stat__value">{Number(s.ucits_breaches ?? 0)}</div>
        <div className="stat__label">{t("comp.stat.ucits")}</div>
      </div>
      <div className="stat">
        <div className="stat__value">{Number(s.personal_trade_violations ?? 0)}</div>
        <div className="stat__label">{t("comp.stat.trades")}</div>
      </div>
      <div className="stat">
        <div className="stat__value">{Number(s.overbilled_clients ?? 0)}</div>
        <div className="stat__label">{t("comp.stat.fees")}</div>
        <div className="caption">{t("comp.stat.feesValue", { value: fmtEur(s.annual_fee_excess_eur) })}</div>
      </div>
      <div className="stat">
        <div className="stat__value">{Number(s.concentrated_unitholders_gt_10pct ?? 0)}</div>
        <div className="stat__label">{t("comp.stat.holders")}</div>
      </div>
      <div className="stat">
        <div className="stat__value">{Number(s.unanswered_client_messages ?? 0)}</div>
        <div className="stat__label">{t("comp.stat.unanswered")}</div>
      </div>
    </div>
  );
}

export function CompliancePage() {
  const t = useT();
  const [data, setData] = useState<ComplianceRadar | null>(null);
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
    setBusy(true);
    try {
      const res = await api.radar(ctrl.signal);
      setData(res);
    } catch (err) {
      if (inFlight.current !== ctrl) return;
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

  const channelName = (c: unknown) => {
    const key = CHANNELS[String(c ?? "")];
    return key ? t(key) : String(c ?? "");
  };
  const ucits = data?.ucits?.breaches ?? [];
  const trades = data?.personal_trades?.violations ?? [];
  const fees = data?.client_fees?.overbilled_clients ?? [];
  const holders = data?.redemption_and_service?.concentrated_unitholders ?? [];
  const unanswered = data?.redemption_and_service?.sample_unanswered ?? [];

  return (
    <section aria-labelledby="compliance-title">
      <div className="page-head">
        <div>
          <h1 id="compliance-title">{t("comp.title")}</h1>
          <p>
            {t("comp.intro")}
          </p>
        </div>
        {busy ? (
          <button type="button" className="btn btn--secondary" onClick={() => inFlight.current?.abort()}>
            {t("limits.cancel")}
          </button>
        ) : (
          <button type="button" className="btn btn--secondary" onClick={() => void load()}>
            {t("comp.run")}
          </button>
        )}
      </div>

      {data?.as_of ? <p className="caption">{t("comp.asOf", { date: String(data.as_of) })}</p> : null}

      {error ? (
        <ErrorState error={error} onRetry={() => void load()} />
      ) : stopped && !data ? (
        <Empty title={t("state.stopped")}>{t("comp.stopped")}</Empty>
      ) : !data ? (
        <Loading label={t("comp.loading")} />
      ) : (
        <>
          <Cards data={data} />

          <article className="panel check-panel">
            <h2>{t("comp.ucits")}</h2>
            <p className="caption">{t("comp.source", { file: String(data.ucits?.source ?? "") })}</p>
            {ucits.length === 0 ? (
              <Empty title={t("comp.noBreach")}>{t("comp.noBreach.body")}</Empty>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">{t("comp.fund")}</th>
                      <th scope="col">{t("comp.rule")}</th>
                      <th scope="col">{t("comp.level")}</th>
                      <th scope="col">{t("comp.detail")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ucits.map((b, i) => (
                      <tr key={i}>
                        <td>{String(b.fund ?? "")}</td>
                        <td>{String(b.rule ?? "")}</td>
                        <td>
                          <Level value={b.severity} />
                        </td>
                        <td className="cell-long">
                          <PlainText as="span" text={b.detail} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>

          <article className="panel check-panel">
            <h2>{t("comp.trades")}</h2>
            <p className="caption">
              {t("comp.tradesChecked", { n: Number(data.personal_trades?.total_trades_checked ?? 0) })} ·{" "}
              {t("comp.source", { file: String(data.personal_trades?.source ?? "") })}
            </p>
            {trades.length === 0 ? (
              <Empty title={t("comp.noTrades")}>{t("comp.noTrades.body")}</Empty>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">{t("comp.date")}</th>
                      <th scope="col">{t("comp.employee")}</th>
                      <th scope="col">{t("comp.side")}</th>
                      <th scope="col">{t("comp.ticker")}</th>
                      <th scope="col" className="num">{t("comp.value")}</th>
                      <th scope="col">{t("comp.violations")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {trades.map((trade, i) => (
                      <tr key={i}>
                        <td>{String(trade.trade_date ?? "")}</td>
                        <td>{String(trade.employee ?? "")}</td>
                        <td>{String(trade.side ?? "")}</td>
                        <td>{String(trade.ticker ?? "")}</td>
                        <td className="num">{fmtEur(trade.value_eur)}</td>
                        <td className="cell-long">{(Array.isArray(trade.violations) ? trade.violations : []).map(String).join("; ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>

          <article className="panel check-panel">
            <h2>{t("comp.fees")}</h2>
            <p className="caption">
              {t("comp.clientsChecked", { n: Number(data.client_fees?.clients_audited ?? 0) })} ·{" "}
              {t("comp.source", { file: String(data.client_fees?.source ?? "") })}
            </p>
            {fees.length === 0 ? (
              <Empty title={t("comp.noFees")}>{t("comp.noFees.body")}</Empty>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">{t("comp.client")}</th>
                      <th scope="col">{t("comp.adviser")}</th>
                      <th scope="col" className="num">{t("comp.contracted")}</th>
                      <th scope="col" className="num">{t("comp.charged")}</th>
                      <th scope="col" className="num">{t("comp.excess")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {fees.map((f, i) => (
                      <tr key={i}>
                        <td>
                          {String(f.name ?? "")}
                          <div className="caption">{String(f.client_id ?? "")}</div>
                        </td>
                        <td>{String(f.adviser ?? "")}</td>
                        <td className="num">{fmtPct(f.contracted_fee_pct, 2)}</td>
                        <td className="num">{fmtPct(f.charged_fee_pct, 2)}</td>
                        <td className="num">{fmtEur(f.annual_excess_eur)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>

          <article className="panel check-panel">
            <h2>{t("comp.service")}</h2>
            <p className="caption">
              {t("comp.messages", {
                n: Number(data.redemption_and_service?.inbound_messages ?? 0),
                open: Number(data.redemption_and_service?.unanswered_inbound_count ?? 0),
              })}{" "}
              · {t("comp.source", { file: String(data.redemption_and_service?.source ?? "") })}
            </p>
            {holders.length > 0 ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">{t("comp.fund")}</th>
                      <th scope="col">{t("comp.holder")}</th>
                      <th scope="col" className="num">{t("comp.share")}</th>
                      <th scope="col" className="num">{t("comp.value30")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {holders.map((h, i) => (
                      <tr key={i}>
                        <td>{String(h.fund ?? "")}</td>
                        <td>
                          {String(h.name ?? "")}
                          <div className="caption">{String(h.type ?? "")}</div>
                        </td>
                        <td className="num">{fmtPct(h.share_of_fund_pct, 2)}</td>
                        <td className="num">{fmtEur(h.value_eur_30nov)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted">{t("comp.noHolders")}</p>
            )}

            <h3>{t("comp.oldest")}</h3>
            {unanswered.length === 0 ? (
              <p className="muted">{t("comp.noUnanswered")}</p>
            ) : (
              <ul className="stack waiting">
                {unanswered.map((m, i) => (
                  <li key={i}>
                    <span className="caption">
                      {String(m.client_name ?? "")} · {channelName(m.channel)} · {fmtShortDate(m.received_at)}
                    </span>
                    <PlainText text={m.text} />
                  </li>
                ))}
              </ul>
            )}
          </article>
        </>
      )}
    </section>
  );
}
