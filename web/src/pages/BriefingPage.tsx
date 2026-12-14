import { useCallback, useEffect, useRef, useState } from "react";
import { api, Cancelled } from "../api/client";
import type { Briefing } from "../api/types";
import type { Key } from "../i18n/en";
import { PlainText } from "../components/PlainText";
import { SourceList } from "../components/SourceTag";
import { Skeleton } from "../components/Skeleton";
import { Empty, ErrorState } from "../components/States";
import { useT } from "../i18n/LanguageContext";
import { fmtDateTime } from "../lib/format";

const TITLES: Record<string, Key> = {
  "Markets overnight": "brief.s.markets",
  Currencies: "brief.s.currencies",
  "Upcoming results": "brief.s.results",
  "Not included": "brief.s.left",
};
const MOVERS = "Biggest movers in ";

export function BriefingPage() {
  const t = useT();
  /** The server's fixed section titles, in the interface language. The lines stay as sent. */
  const title = (value: unknown): string => {
    const text = String(value ?? "");
    const key = TITLES[text];
    if (key) return t(key);
    return text.startsWith(MOVERS) ? t("brief.s.movers", { fund: text.slice(MOVERS.length) }) : text;
  };
  const [data, setData] = useState<Briefing | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [stopped, setStopped] = useState(false);
  const inFlight = useRef<AbortController | null>(null);

  const load = useCallback(async (refresh: boolean) => {
    inFlight.current?.abort();
    const ctrl = new AbortController();
    inFlight.current = ctrl;
    setBusy(true);
    setStopped(false);
    setError(null);
    try {
      const res = await api.briefing(refresh, ctrl.signal);
      setData({ generated_at: res.generated_at, sections: Array.isArray(res.sections) ? res.sections : [] });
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
    void load(false);
    return () => inFlight.current?.abort();
  }, [load]);

  return (
    <section aria-labelledby="briefing-title">
      <div className="page-head">
        <div>
          <h1 id="briefing-title">{t("brief.title")}</h1>
          <p>
            {data && fmtDateTime(data.generated_at)
              ? t("brief.prepared", { time: fmtDateTime(data.generated_at) })
              : t("brief.intro")}
          </p>
        </div>
        {busy ? (
          <button type="button" className="btn btn--secondary" onClick={() => inFlight.current?.abort()}>
            {t("limits.cancel")}
          </button>
        ) : (
          <button type="button" className="btn btn--secondary" onClick={() => void load(true)}>
            {t("inbox.refresh")}
          </button>
        )}
      </div>

      {error ? (
        <ErrorState error={error} onRetry={() => void load(false)} />
      ) : busy ? (
        <Skeleton kind="briefing" label={data ? t("brief.refreshing") : t("brief.preparing")} />
      ) : stopped && !data ? (
        <Empty title={t("state.stopped")}>{t("brief.stopped")}</Empty>
      ) : !data ? (
        <Skeleton kind="briefing" label={t("brief.preparing")} />
      ) : data.sections.length === 0 ? (
        <Empty title={t("brief.empty.title")}>{t("brief.empty.body")}</Empty>
      ) : (
        data.sections.map((s, i) => (
          <article key={i} className="panel">
            <h2>{title(s.title)}</h2>
            <div className="stack" aria-label={title(s.title)}>
              {(Array.isArray(s.lines) ? s.lines : []).map((line, j) => (
                <div key={j} className="briefing-line">
                  <PlainText text={line.text} />
                  {line.ai === true ? <span className="caption">{t("brief.ai")}</span> : null}
                  <SourceList sources={line.sources} />
                </div>
              ))}
            </div>
          </article>
        ))
      )}
    </section>
  );
}
