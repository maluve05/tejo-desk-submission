import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

// The cookie notice. The only cookie is the one that keeps you signed in, so there is nothing to
// choose: we only remember, in localStorage as "tejo-consent", that the notice was read.
// If any other cookie or tracker is ever added, it needs a real choice before it loads.
const KEY = "tejo-consent";
const VERSION = 1;

function wasRead(): boolean {
  try {
    const c: unknown = JSON.parse(window.localStorage.getItem(KEY) ?? "null");
    return !!c && typeof c === "object" && (c as Record<string, unknown>).v === VERSION;
  } catch {
    return false;
  }
}

function markRead(): void {
  const record = { v: VERSION, necessary: true, at: new Date().toISOString() };
  try {
    window.localStorage.setItem(KEY, JSON.stringify(record));
  } catch {
    /* storage blocked: the notice stays closed for this visit only */
  }
}

interface ConsentValue {
  open: boolean;
  /** True when opened from the footer, so the notice takes focus and scrolls into view. */
  reopened: boolean;
  close: () => void;
  reopen: () => void;
}

const Ctx = createContext<ConsentValue | null>(null);

export function ConsentProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(() => !wasRead());
  const [reopened, setReopened] = useState(false);

  const close = useCallback(() => {
    markRead();
    setOpen(false);
    setReopened(false);
  }, []);

  const reopen = useCallback(() => {
    setReopened(true);
    setOpen(true);
  }, []);

  const value = useMemo(() => ({ open, reopened, close, reopen }), [open, reopened, close, reopen]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useConsent(): ConsentValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useConsent outside ConsentProvider");
  return v;
}
