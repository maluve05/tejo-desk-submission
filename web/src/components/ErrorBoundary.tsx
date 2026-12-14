import { Component, type ReactNode } from "react";
import { useT } from "../i18n/LanguageContext";

function CrashMessage() {
  const t = useT();
  return (
    <div className="state" role="alert">
      <h2>{t("state.crash.title")}</h2>
      <p>{t("state.crash.body")}</p>
      <button type="button" className="btn btn--secondary" onClick={() => window.location.reload()}>
        {t("state.crash.reload")}
      </button>
    </div>
  );
}

/** If a page fails to render, show a short message instead of a blank screen (R4). */
/** `fallback` replaces the default message, e.g. null for decoration that may simply disappear. */
export class ErrorBoundary extends Component<
  { children: ReactNode; resetKey: string; fallback?: ReactNode },
  { failed: boolean; key: string }
> {
  state = { failed: false, key: this.props.resetKey };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  static getDerivedStateFromProps(props: { resetKey: string }, state: { failed: boolean; key: string }) {
    return props.resetKey !== state.key ? { failed: false, key: props.resetKey } : null;
  }

  render() {
    if (this.state.failed) {
      return this.props.fallback !== undefined ? this.props.fallback : <CrashMessage />;
    }
    return this.props.children;
  }
}
