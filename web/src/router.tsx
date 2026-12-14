import { useEffect, useState } from "react";
import { flushSync } from "react-dom";
import type { Me } from "./api/types";
import type { Key } from "./i18n/en";
import { withTransition } from "./theme/ThemeContext";

// Hash routes (#/chat, #/inbox, #/inbox/M-0123, ...). Hiding a page here is for looks only:
// the server checks every request. "about", "login", "privacy" and "terms" are public and never call a private API.
export const KNOWN_PAGES = ["chat", "inbox", "limits", "earnings", "briefing", "compliance", "security"] as const;
export type KnownPage = (typeof KNOWN_PAGES)[number];
export const PUBLIC_PAGES = ["", "about", "login", "privacy", "terms"] as const;

export const PAGE_LABELS: Record<KnownPage, Key> = {
  chat: "nav.chat",
  inbox: "nav.inbox",
  limits: "nav.limits",
  earnings: "nav.earnings",
  briefing: "nav.briefing",
  compliance: "nav.compliance",
  security: "nav.security",
};

export interface Route {
  page: string;
  param?: string;
}

const SAFE_PARAM = /^[A-Za-z0-9_-]{1,64}$/;

export function parseHash(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/");
  const page = (parts[0] ?? "").toLowerCase();
  let param: string | undefined;
  if (parts[1]) {
    try {
      const decoded = decodeURIComponent(parts[1]);
      if (SAFE_PARAM.test(decoded)) param = decoded;
    } catch {
      param = undefined;
    }
  }
  return { page, param };
}

/** Current route. Page changes crossfade (View Transitions, ~180 ms) when motion is allowed. */
export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => {
      const next = parseHash(window.location.hash);
      withTransition(() => flushSync(() => setRoute(next)), "page");
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

/** The pages this account may see, in a fixed order. Unknown keys from the server are ignored. */
export function visiblePages(me: Me): KnownPage[] {
  const allowed = new Set(Array.isArray(me.pages) ? me.pages : []);
  return KNOWN_PAGES.filter((p) => allowed.has(p));
}

export function isKnownPage(page: string): page is KnownPage {
  return (KNOWN_PAGES as readonly string[]).includes(page);
}

export function go(hash: string, replace = false): void {
  if (replace) window.location.replace(hash);
  else window.location.hash = hash;
}
