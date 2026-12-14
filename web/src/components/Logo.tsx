import { useT } from "../i18n/LanguageContext";

const SRC = `${import.meta.env.BASE_URL}tejo-logo.png`;

/** Tejo Capital badge (navy square, serif T, oxblood river). One file for both themes; in dark
 *  mode CSS adds a faint light ring so it doesn't sink into the bar (F6). Size is set (F33). */
export function Logo({ size = 32, decorative = true }: { size?: number; decorative?: boolean }) {
  const t = useT();
  return (
    <img
      className="logo"
      src={SRC}
      width={size}
      height={size}
      alt={decorative ? "" : t("logo.alt")}
      decoding="async"
      draggable={false}
    />
  );
}
