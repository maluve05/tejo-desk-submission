import { useLang, type Lang } from "../i18n/LanguageContext";

const LANGS: Lang[] = ["en", "pt"];

/** EN | PT segmented switch. The active highlight slides between the two (off under reduced motion). */
export function LanguageToggle() {
  const { lang, setLang, t } = useLang();
  return (
    <div className="segmented" role="group" aria-label={t("lang.label")} data-active={lang}>
      <span className="segmented__thumb" aria-hidden="true" />
      {LANGS.map((l) => (
        <button
          key={l}
          type="button"
          className="segmented__btn"
          aria-pressed={lang === l}
          onClick={() => lang !== l && setLang(l)}
          lang={l === "pt" ? "pt-PT" : "en"}
          title={t(l === "pt" ? "lang.pt" : "lang.en")}
        >
          <span aria-hidden="true">{l.toUpperCase()}</span>
          <span className="visually-hidden">{t(l === "pt" ? "lang.pt" : "lang.en")}</span>
        </button>
      ))}
    </div>
  );
}
