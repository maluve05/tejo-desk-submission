import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { withTransition } from "../theme/ThemeContext";
import { fmtDateTime, fmtEur, fmtNumber, setLocale } from "../lib/format";
import { en, type Dict, type Key } from "./en";
import { pt } from "./pt";

export type Lang = "en" | "pt";
const KEY = "tejo-lang";
const DICTS: Record<Lang, Dict> = { en, pt };
export const LOCALE: Record<Lang, string> = { en: "en-GB", pt: "pt-PT" };

function initialLang(): Lang {
  try {
    return window.localStorage.getItem(KEY) === "pt" ? "pt" : "en";
  } catch {
    return document.documentElement.lang === "pt-PT" ? "pt" : "en";
  }
}

export type T = (key: Key, vars?: Record<string, string | number>) => string;

function translate(dict: Dict, key: Key, vars?: Record<string, string | number>): string {
  const text = dict[key] ?? en[key];
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (m, name: string) => (name in vars ? String(vars[name]) : m));
}

interface LangValue {
  lang: Lang;
  locale: string;
  setLang: (l: Lang) => void;
  t: T;
  formatNumber: typeof fmtNumber;
  formatMoney: typeof fmtEur;
  formatDate: typeof fmtDateTime;
}

const Ctx = createContext<LangValue | null>(null);

function applyLang(l: Lang) {
  document.documentElement.setAttribute("lang", l === "pt" ? "pt-PT" : "en");
  setLocale(LOCALE[l]);
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => {
    const l = initialLang();
    applyLang(l);
    return l;
  });

  const setLang = useCallback((l: Lang) => {
    try {
      window.localStorage.setItem(KEY, l);
    } catch {
      /* not remembered */
    }
    withTransition(() => {
      applyLang(l);
      setLangState(l);
    });
  }, []);

  const value = useMemo<LangValue>(() => {
    const dict = DICTS[lang];
    return {
      lang,
      locale: LOCALE[lang],
      setLang,
      t: (key, vars) => translate(dict, key, vars),
      formatNumber: fmtNumber,
      formatMoney: fmtEur,
      formatDate: fmtDateTime,
    };
  }, [lang, setLang]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLang(): LangValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useLang outside LanguageProvider");
  return v;
}

export function useT(): T {
  return useLang().t;
}
