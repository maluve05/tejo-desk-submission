import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type Theme = "light" | "dark";
const KEY = "tejo-theme";

function savedTheme(): Theme | null {
  try {
    const v = window.localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

function systemTheme(): Theme {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function reducedMotion(): boolean {
  return !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** Runs `change` inside a View Transition when the browser has one and motion is allowed.
 *  "theme" is a ~250 ms crossfade, "page" a ~180 ms one (durations live in motion.css). */
export function withTransition(change: () => void, kind: "theme" | "page" = "theme"): void {
  type VT = { ready?: Promise<unknown>; finished?: Promise<unknown>; updateCallbackDone?: Promise<unknown> };
  const doc = document as Document & { startViewTransition?: (cb: () => void) => VT | undefined };
  if (typeof doc.startViewTransition === "function" && !reducedMotion()) {
    try {
      document.documentElement.setAttribute("data-vt", kind);
      const vt = doc.startViewTransition(change);
      // A skipped transition (fast clicks, hidden tab) rejects these; the change itself still applies.
      const quiet = () => {};
      vt?.ready?.catch(quiet);
      vt?.finished?.catch(quiet);
      vt?.updateCallbackDone?.catch(quiet);
      return;
    } catch {
      /* fall through to an instant change */
    }
  }
  change();
}

function apply(theme: Theme) {
  document.documentElement.setAttribute("data-theme", theme);
}

interface ThemeValue {
  theme: Theme;
  setTheme: (t: Theme) => void;
  toggle: () => void;
}

const Ctx = createContext<ThemeValue | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(() => {
    const attr = document.documentElement.getAttribute("data-theme");
    return attr === "dark" || attr === "light" ? attr : (savedTheme() ?? systemTheme());
  });

  // While nothing is saved, follow the device setting as it changes.
  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!mq) return;
    const onChange = () => {
      if (savedTheme()) return;
      const next = mq.matches ? "dark" : "light";
      apply(next);
      setThemeState(next);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const setTheme = useCallback((t: Theme) => {
    try {
      window.localStorage.setItem(KEY, t);
    } catch {
      /* the choice just won't be remembered */
    }
    withTransition(() => {
      apply(t);
      setThemeState(t);
    });
  }, []);

  const value = useMemo<ThemeValue>(
    () => ({ theme, setTheme, toggle: () => setTheme(theme === "dark" ? "light" : "dark") }),
    [theme, setTheme],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useTheme(): ThemeValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useTheme outside ThemeProvider");
  return v;
}
