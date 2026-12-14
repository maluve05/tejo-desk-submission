import { useEffect, useRef } from "react";
import { useConsent } from "../consent/ConsentContext";
import { useT } from "../i18n/LanguageContext";

/** One solid line above the top bar. It takes its own space, so it never covers the page. */
export function CookieBanner() {
  const t = useT();
  const { open, reopened, close } = useConsent();
  const okRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (open && reopened) okRef.current?.focus(); // also scrolls up to it
  }, [open, reopened]);

  if (!open) return null;
  return (
    <div className="cookie" role="region" aria-label={t("cookie.title")}>
      <p className="cookie__text">{t("cookie.text")}</p>
      <button type="button" className="btn btn--secondary cookie__btn" ref={okRef} onClick={close}>
        {t("cookie.ok")}
      </button>
    </div>
  );
}
