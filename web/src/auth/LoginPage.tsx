import { useEffect, useRef, useState, type FormEvent } from "react";
import { NotLoggedIn, RateLimited } from "../api/client";
import { useT } from "../i18n/LanguageContext";
import { go, visiblePages } from "../router";
import { useSession } from "./SessionContext";
import { useGuest } from "./useGuest";

/** #/login asks who you are; #/login/staff is the username and password form. */
export function LoginPage({ staff }: { staff: boolean }) {
  const mainRef = useRef<HTMLElement>(null);
  const first = useRef(staff);
  // Moving between the two views puts the keyboard at the top of the new one.
  useEffect(() => {
    if (first.current === staff) return;
    first.current = staff;
    mainRef.current?.querySelector("h1")?.focus();
  }, [staff]);
  return (
    <main className="login" id="main" ref={mainRef}>
      {staff ? <StaffForm /> : <Choice />}
    </main>
  );
}

function Choice() {
  const t = useT();
  const { openChat, busy, error } = useGuest();
  return (
    <div className="login__card">
      <h1 tabIndex={-1}>{t("start.title")}</h1>
      <div className="choices">
        <button type="button" className="choice choice--main" onClick={() => void openChat()} aria-disabled={busy} aria-busy={busy}>
          <span className="choice__title">{busy ? t("start.opening") : t("start.client")}</span>
          <span className="choice__text">{t("start.clientText")}</span>
        </button>
        <a className="choice" href="#/login/staff">
          <span className="choice__title">{t("start.staff")}</span>
          <span className="choice__text">{t("start.staffText")}</span>
        </a>
      </div>
      {error ? (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      ) : null}
      <a className="btn btn--quiet login__back" href="#/">
        {t("login.back")}
      </a>
    </div>
  );
}

/** Same message for any wrong username or password (S9). Never lists accounts. */
function StaffForm() {
  const { login } = useSession();
  const t = useT();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const me = await login(username.trim(), password);
      setPassword("");
      const first = visiblePages(me)[0];
      go(first ? `#/${first}` : "#/", true);
    } catch (err) {
      setPassword("");
      if (err instanceof NotLoggedIn) setError(t("login.wrong"));
      else if (err instanceof RateLimited) setError(t("err.rate"));
      else setError(t("login.down"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login__card">
      <div className="login__brand">
        <h1 tabIndex={-1}>{t("login.title")}</h1>
        <p>{t("login.intro")}</p>
      </div>
      <form onSubmit={onSubmit} noValidate>
        <div className="field">
          <label htmlFor="username">{t("login.username")}</label>
          <input
            id="username"
            className="input"
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="password">{t("login.password")}</label>
          <input
            id="password"
            className="input"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        {error ? (
          <p className="notice notice--error" role="alert">
            {error}
          </p>
        ) : null}
        <button type="submit" className="btn btn--primary" disabled={busy || !username || !password}>
          {busy ? t("login.busy") : t("login.title")}
        </button>
      </form>
      <a className="btn btn--quiet login__back" href="#/login">
        {t("start.back")}
      </a>
    </div>
  );
}
