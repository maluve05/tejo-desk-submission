import { useT } from "../i18n/LanguageContext";
import { useTheme } from "../theme/ThemeContext";
import { MoonIcon, SunIcon } from "./Icons";

/** Sun/moon switch. The icon swaps with a short blur (F22); the key forces the new icon to animate in. */
export function ThemeToggle() {
  const { theme, toggle } = useTheme();
  const t = useT();
  const dark = theme === "dark";
  return (
    <button
      type="button"
      className="btn btn--quiet btn--round toggle-theme"
      onClick={toggle}
      aria-label={dark ? t("theme.toLight") : t("theme.toDark")}
      title={dark ? t("theme.toLight") : t("theme.toDark")}
    >
      <span key={theme} className="toggle-theme__icon">
        {dark ? <MoonIcon /> : <SunIcon />}
      </span>
    </button>
  );
}
