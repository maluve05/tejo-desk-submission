import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setNotLoggedInHandler } from "../api/client";
import type { Me } from "../api/types";
import { go } from "../router";

type Status = "loading" | "ready";

interface Session {
  status: Status;
  me: Me | null;
  login: (username: string, password: string) => Promise<Me>;
  guest: () => Promise<Me>;
  logout: () => Promise<void>;
}

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    setNotLoggedInHandler(() => {
      setMe(null);
      go("#/login", true);
    });
    api
      .me()
      .then(setMe)
      .catch(() => setMe(null))
      .finally(() => setStatus("ready"));

    // A page restored from the back-forward cache could show a signed-out user's screen.
    const onPageShow = (e: PageTransitionEvent) => {
      if (e.persisted) window.location.reload();
    };
    window.addEventListener("pageshow", onPageShow);
    return () => window.removeEventListener("pageshow", onPageShow);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const user = await api.login(username, password);
    setMe(user);
    return user;
  }, []);

  const guest = useCallback(async () => {
    const user = await api.guest();
    setMe(user);
    return user;
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // Signed out locally either way; the server session expires on its own.
    }
    setMe(null);
    go("#/login", true);
  }, []);

  const value = useMemo(() => ({ status, me, login, guest, logout }), [status, me, login, guest, logout]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Session {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession outside SessionProvider");
  return ctx;
}
