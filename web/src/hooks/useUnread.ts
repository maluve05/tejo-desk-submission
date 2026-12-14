import { useEffect, useState } from "react";
import { api } from "../api/client";

// Unread badges for Chat and Inbox (top bar). Seen ids live in sessionStorage, so they are
// forgotten when the tab closes. Polls only while the tab is visible and the page isn't open.
export type UnreadKind = "chat" | "inbox";
const STORE = (k: UnreadKind) => `tejo-seen-${k}`;
const EVENT = "tejo-seen";
const POLL_MS: Record<UnreadKind, number> = { chat: 5000, inbox: 15000 };

function readSeen(kind: UnreadKind): Set<string> | null {
  try {
    const raw = window.sessionStorage.getItem(STORE(kind));
    if (raw === null) return null;
    const list: unknown = JSON.parse(raw);
    return new Set(Array.isArray(list) ? list.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return null;
  }
}

/** The open page calls this with every id it is showing. */
export function markSeen(kind: UnreadKind, ids: string[]): void {
  const seen = readSeen(kind) ?? new Set<string>();
  let changed = false;
  for (const id of ids) {
    if (!seen.has(id)) {
      seen.add(id);
      changed = true;
    }
  }
  if (!changed && readSeen(kind) !== null) return;
  try {
    window.sessionStorage.setItem(STORE(kind), JSON.stringify([...seen].slice(-500)));
  } catch {
    /* badge just won't clear across reloads */
  }
  window.dispatchEvent(new CustomEvent(EVENT, { detail: kind }));
}

async function fetchIds(kind: UnreadKind): Promise<string[]> {
  if (kind === "chat") {
    const res = await api.messages();
    const list = Array.isArray(res.messages) ? res.messages : [];
    return list.filter((m) => m.from !== "client").map((m) => String(m.id));
  }
  const res = await api.inbox();
  return (Array.isArray(res.items) ? res.items : []).map((i) => String(i.id));
}

export function useUnread(kind: UnreadKind, enabled: boolean, active: boolean): number {
  const [count, setCount] = useState(0);

  useEffect(() => {
    if (!enabled || active) {
      setCount(0);
      return;
    }
    let stopped = false;
    let latest: string[] = [];
    const recount = () => {
      const seen = readSeen(kind);
      if (seen === null) {
        // First look in this tab: what is there now counts as seen.
        markSeen(kind, latest);
        setCount(0);
      } else {
        setCount(latest.filter((id) => !seen.has(id)).length);
      }
    };
    const poll = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        const ids = await fetchIds(kind);
        if (stopped) return;
        latest = ids;
        recount();
      } catch {
        /* keep the last count; the page itself shows errors */
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), POLL_MS[kind]);
    const onSeen = (e: Event) => {
      if ((e as CustomEvent).detail === kind) recount();
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") void poll();
    };
    window.addEventListener(EVENT, onSeen);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      window.removeEventListener(EVENT, onSeen);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [kind, enabled, active]);

  return count;
}
