import { useEffect, useState } from "react";
import type { Me } from "../api/types";
import { useUnread, type UnreadKind } from "../hooks/useUnread";
import { useT } from "../i18n/LanguageContext";
import { PAGE_LABELS, visiblePages, type KnownPage, type Route } from "../router";
import { LanguageToggle } from "./LanguageToggle";
import { Logo } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";

function Badge({ count }: { count: number }) {
  const t = useT();
  if (count <= 0) return null;
  return (
    <>
      <span className="badge" aria-hidden="true">
        {count > 9 ? "9+" : count}
      </span>
      <span className="visually-hidden">, {t("nav.unread", { n: count })}</span>
    </>
  );
}

function NavLink({ page, route, count }: { page: KnownPage; route: Route; count: number }) {
  const t = useT();
  return (
    <a href={`#/${page}`} aria-current={route.page === page ? "page" : undefined}>
      {t(PAGE_LABELS[page])}
      <Badge count={count} />
    </a>
  );
}

/** Sticky glass top bar. After 24px of scroll it gets smaller and quieter (E9).
 *  Visitors (me = null) see the logo, the toggles and Sign in. */
export function GlassBar({ me, route, onLogout }: { me: Me | null; route: Route; onLogout?: () => void }) {
  const t = useT();
  const [compact, setCompact] = useState(false);

  useEffect(() => {
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => setCompact(window.scrollY > 24));
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
    };
  }, []);

  const pages = me ? visiblePages(me) : [];
  const has = (k: UnreadKind) => pages.includes(k);
  const chatNew = useUnread("chat", has("chat"), route.page === "chat");
  const inboxNew = useUnread("inbox", has("inbox"), route.page === "inbox");
  const counts: Partial<Record<KnownPage, number>> = { chat: chatNew, inbox: inboxNew };
  const showNav = pages.length > 1 || (pages.length === 1 && route.page !== pages[0]);

  return (
    <header className={`topbar glass${compact ? " is-compact" : ""}`}>
      <div className="topbar__inner">
        <a className="wordmark" href="#/about" aria-label={t("bar.home")}>
          <Logo size={32} />
          <span className="wordmark__name">Tejo Capital</span>
          <span className="wordmark__product">Desk</span>
        </a>
        {me ? (
          <nav className="nav" aria-label={t("nav.label")}>
            {showNav ? pages.map((p) => <NavLink key={p} page={p} route={route} count={counts[p] ?? 0} />) : null}
          </nav>
        ) : (
          <span className="nav" />
        )}
        <div className="account">
          <LanguageToggle />
          <ThemeToggle />
          {me ? (
            <>
              <span className="account__name">{me.name}</span>
              <button type="button" className="btn btn--quiet" onClick={onLogout}>
                {t("bar.signOut")}
              </button>
            </>
          ) : route.page !== "login" ? (
            <a className="btn btn--primary btn--small" href="#/login">
              {t("bar.signIn")}
            </a>
          ) : null}
        </div>
      </div>
    </header>
  );
}
