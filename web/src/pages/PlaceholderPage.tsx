import { useT } from "../i18n/LanguageContext";

/** #/privacy and #/terms until the real texts exist. Public, calls no API. */
export function PlaceholderPage({ page }: { page: "privacy" | "terms" }) {
  const t = useT();
  return (
    <main className="main main--read placeholder" id="main">
      <h1>{t(page === "privacy" ? "page.privacy" : "page.terms")}</h1>
      <p className="placeholder__soon">{t("page.soon")}</p>
      <p className="muted">{t("page.soonBody")}</p>
      <a className="btn btn--secondary" href="#/">
        {t("login.back")}
      </a>
    </main>
  );
}
