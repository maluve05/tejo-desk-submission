import { useT } from "../i18n/LanguageContext";
import { Logo } from "./Logo";

/** Site footer: logo, in-app links, the visible "Data by Equibles" credit, the AI notice (L20) and the
 *  line that says the firm is fictional (F35). Only outside link: Equibles, with noopener noreferrer. */
export function DataByEquibles({ onCookieSettings }: { onCookieSettings?: () => void }) {
  const t = useT();
  return (
    <footer className="footer">
      <div className="footer__inner">
        <div className="footer__top">
          <a className="footer__brand" href="#/about" aria-label={t("bar.home")}>
            <Logo size={24} />
            <span>Tejo Capital</span>
          </a>
          <nav className="footer__links" aria-label={t("footer.nav")}>
            <a href="#/privacy">{t("footer.privacy")}</a>
            <a href="#/terms">{t("footer.terms")}</a>
            {onCookieSettings ? (
              <button type="button" className="footer__link-btn" onClick={onCookieSettings}>
                {t("footer.cookies")}
              </button>
            ) : null}
          </nav>
        </div>
        <div className="footer__notes">
          <span>
            {t("footer.data")}{" "}
            <a href="https://equibles.com" target="_blank" rel="noopener noreferrer">
              Equibles
            </a>
            {t("footer.pack")}
          </span>
          <span>{t("footer.promise")}</span>
          <span>{t("footer.fictional")}</span>
        </div>
      </div>
    </footer>
  );
}
