import type { ReactNode } from "react";
import { AccessDenied } from "../api/client";
import { useT } from "../i18n/LanguageContext";
import { errorText } from "../lib/errors";

export function Loading({ label }: { label?: string }) {
  const t = useT();
  return (
    <div className="loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label ?? t("state.loading")}…</span>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="state">
      <h2>{title}</h2>
      {children ? <p>{children}</p> : null}
    </div>
  );
}

export function NoAccess() {
  const t = useT();
  return (
    <div className="state" role="alert">
      <h2>{t("state.noAccess.title")}</h2>
      <p>{t("state.noAccess.body")}</p>
    </div>
  );
}

/** Error state with a retry. AccessDenied shows the no-access message. */
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const t = useT();
  if (error instanceof AccessDenied) return <NoAccess />;
  return (
    <div className="state" role="alert">
      <h2>{t("state.error.title")}</h2>
      <p>{errorText(error, t, "err.server")}</p>
      {onRetry ? (
        <button type="button" className="btn btn--secondary" onClick={onRetry}>
          {t("state.error.retry")}
        </button>
      ) : null}
    </div>
  );
}
