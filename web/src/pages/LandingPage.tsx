import { useRef } from "react";
import { useGuest } from "../auth/useGuest";
import { DotMap } from "../components/DotMap";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { Logo } from "../components/Logo";
import { QuestionStepper } from "../components/QuestionStepper";
import { useLang } from "../i18n/LanguageContext";
import type { KnownPage } from "../router";

/** Public front page (#/ and #/about). Its only requests are the /api/me check and, on a click, /api/guest. */
export function LandingPage({ signedIn, firstPage }: { signedIn: boolean; firstPage?: KnownPage }) {
  const { t, locale } = useLang();
  const { openChat, busy, error } = useGuest();
  const heroRef = useRef<HTMLElement>(null);
  const visualRef = useRef<HTMLDivElement>(null);
  // The only figures on the page; each is in the company profile of the case pack (L22).
  // en-GB writes "€420m"; the house style is "€420M", so English uses the en-IE compact form (also euro-first).
  const aum = new Intl.NumberFormat(locale === "en-GB" ? "en-IE" : locale, {
    style: "currency",
    currency: "EUR",
    notation: "compact",
    maximumFractionDigits: 0,
  }).format(420_000_000);
  const num = (n: number) => new Intl.NumberFormat(locale).format(n);

  return (
    <main className="landing" id="main">
      <section className="hero" aria-labelledby="hero-title" ref={heroRef}>
        <ErrorBoundary resetKey="map" fallback={null}>
          <DotMap host={heroRef} visual={visualRef} />
        </ErrorBoundary>
        <div className="hero__inner">
          <div className="hero__text">
            <Logo size={48} />
            <h1 id="hero-title" className="hero__title">
              {t("land.promise")}
            </h1>
            <p className="hero__lead">{t("land.lead")}</p>
            <div className="hero__actions">
              {signedIn ? (
                <a className="btn btn--primary" href={firstPage ? `#/${firstPage}` : "#/"}>
                  {t("bar.openApp")}
                </a>
              ) : (
                <>
                  <button type="button" className="btn btn--primary" onClick={() => void openChat()} aria-disabled={busy} aria-busy={busy}>
                    {busy ? t("start.opening") : t("land.openChat")}
                  </button>
                  <a className="btn btn--secondary" href="#/login/staff">
                    {t("land.staff")}
                  </a>
                </>
              )}
            </div>
            {error ? (
              <p className="notice notice--error" role="alert">
                {error}
              </p>
            ) : null}
          </div>
          <div className="hero__visual" ref={visualRef} />
        </div>
      </section>

      <div className="landing__body">
        <QuestionStepper />

        <section className="about" aria-labelledby="about-title">
          <h2 id="about-title">{t("about.title")}</h2>
          <div className="about__story">
            <p>{t("about.p1")}</p>
            <p>{t("about.p2")}</p>
          </div>
          <dl className="facts" aria-label={t("about.facts")}>
            <div className="fact">
              <dt className="fact__label">{t("about.fact.aum")}</dt>
              <dd className="fact__value">{aum}</dd>
            </div>
            <div className="fact">
              <dt className="fact__label">{t("about.fact.funds")}</dt>
              <dd className="fact__value">{num(2)}</dd>
            </div>
            <div className="fact">
              <dt className="fact__label">{t("about.fact.clients")}</dt>
              <dd className="fact__value">~{num(180)}</dd>
            </div>
          </dl>
          <p className="caption">{t("about.source")}</p>
        </section>
      </div>
    </main>
  );
}
