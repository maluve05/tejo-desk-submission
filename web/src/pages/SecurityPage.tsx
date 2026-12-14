import { useCallback, useEffect, useRef, useState } from "react";
import { api, Cancelled } from "../api/client";
import type { AuditVerify, SecurityTelemetry } from "../api/types";
import { Empty, ErrorState, Loading } from "../components/States";
import { useT } from "../i18n/LanguageContext";
import { errorText } from "../lib/errors";
import { fmtNumber, fmtSeconds } from "../lib/format";

export function SecurityPage() {
  const t = useT();
  const [data, setData] = useState<SecurityTelemetry | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [check, setCheck] = useState<AuditVerify | null>(null);
  const [checkError, setCheckError] = useState("");
  const [checking, setChecking] = useState(false);
  const inFlight = useRef<AbortController | null>(null);

  const load = useCallback(async () => {
    inFlight.current?.abort();
    const ctrl = new AbortController();
    inFlight.current = ctrl;
    setError(null);
    setStopped(false);
    setBusy(true);
    try {
      const res = await api.telemetry(ctrl.signal);
      setData({
        total_requests: Number(res.total_requests ?? 0),
        allowed_count: Number(res.allowed_count ?? 0),
        blocked_count: Number(res.blocked_count ?? 0),
        fallback_count: Number(res.fallback_count ?? 0),
        by_rule: res.by_rule ?? {},
        audit_chain_valid: res.audit_chain_valid === true,
        head_hash: String(res.head_hash ?? ""),
        recent: Array.isArray(res.recent) ? res.recent : [],
      });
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

  async function verify() {
    if (checking) return;
    setChecking(true);
    setCheckError("");
    try {
      setCheck(await api.auditVerify());
    } catch (err) {
      setCheckError(errorText(err, t, "err.server"));
    } finally {
      setChecking(false);
    }
  }

  const rules = data ? Object.entries(data.by_rule).sort((a, b) => b[1] - a[1]) : [];

  return (
    <section aria-labelledby="security-title">
      <div className="page-head">
        <div>
          <h1 id="security-title">{t("sec.title")}</h1>
          <p>{t("sec.intro")}</p>
        </div>
        <div className="actions">
          <button type="button" className="btn btn--secondary" onClick={() => void load()} disabled={busy}>
            {busy ? `${t("state.loading")}…` : t("inbox.refresh")}
          </button>
          <button type="button" className="btn btn--primary" onClick={() => void verify()} disabled={checking}>
            {checking ? t("sec.checking") : t("sec.check")}
          </button>
        </div>
      </div>

      {check ? (
        <p className={`notice notice--spaced${check.valid ? "" : " notice--error"}`} role="status">
          {check.valid
            ? t("sec.valid", { n: fmtNumber(Number(check.count ?? 0)), hash: String(check.head_hash ?? "").slice(0, 12) })
            : t("sec.broken", { n: Number(check.broken_index ?? 0) + 1 })}
        </p>
      ) : (
        <p className="notice notice--spaced" role="note">
          {t("sec.hint")}
        </p>
      )}
      {checkError ? (
        <p className="notice notice--error notice--spaced" role="alert">
          {checkError}
        </p>
      ) : null}

      {error ? (
        <ErrorState error={error} onRetry={() => void load()} />
      ) : stopped && !data ? (
        <Empty title={t("state.stopped")}>{t("sec.stopped")}</Empty>
      ) : !data ? (
        <Loading label={t("sec.loading")} />
      ) : (
        <>
          <div className="stats">
            <div className="stat">
              <div className="stat__value">{fmtNumber(data.total_requests)}</div>
              <div className="stat__label">{t("sec.seen")}</div>
            </div>
            <div className="stat">
              <div className="stat__value">{fmtNumber(data.allowed_count)}</div>
              <div className="stat__label">{t("sec.allowed")}</div>
            </div>
            <div className="stat">
              <div className="stat__value">{fmtNumber(data.blocked_count)}</div>
              <div className="stat__label">{t("sec.blocked")}</div>
            </div>
            <div className="stat">
              <div className="stat__value">{data.audit_chain_valid ? t("sec.ok") : t("sec.bad")}</div>
              <div className="stat__label">{t("sec.chain")}</div>
              <div className="caption">{t("sec.hash")} {data.head_hash.slice(0, 12)}</div>
            </div>
          </div>

          {rules.length > 0 ? (
            <article className="panel check-panel">
              <h2>{t("sec.byRule")}</h2>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">{t("comp.rule")}</th>
                      <th scope="col" className="num">{t("sec.count")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rules.map(([rule, count]) => (
                      <tr key={rule}>
                        <td>{rule}</td>
                        <td className="num">{fmtNumber(Number(count))}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </article>
          ) : null}

          <article className="panel check-panel">
            <h2>{t("sec.recent")}</h2>
            {data.recent.length === 0 ? (
              <Empty title={t("sec.none")}>{t("sec.none.body")}</Empty>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">#</th>
                      <th scope="col">{t("sec.time")}</th>
                      <th scope="col">{t("sec.event")}</th>
                      <th scope="col">{t("sec.decision")}</th>
                      <th scope="col">{t("comp.rule")}</th>
                      <th scope="col">{t("sec.hash")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent.map((e, i) => (
                      <tr key={`${e.index}-${i}`}>
                        <td>{Number(e.index ?? i) + 1}</td>
                        <td>{fmtSeconds(e.timestamp)}</td>
                        <td>{String(e.event_type ?? "")}</td>
                        <td>
                          <span className={`status ${e.decision === "block" ? "status--over" : "status--ok"}`}>
                            {e.decision === "block" ? t("sec.d.block") : e.decision === "allow" ? t("sec.d.allow") : String(e.decision ?? "")}
                          </span>
                        </td>
                        <td>{String(e.rule_id ?? "")}</td>
                        <td className="mono">{String(e.entry_hash ?? "").slice(0, 12)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>
        </>
      )}
    </section>
  );
}
