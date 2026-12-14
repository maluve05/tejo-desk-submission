import { useEffect } from "react";
import { LoginPage } from "./auth/LoginPage";
import { useSession } from "./auth/SessionContext";
import { CookieBanner } from "./components/CookieBanner";
import { DataByEquibles } from "./components/DataByEquibles";
import { useConsent } from "./consent/ConsentContext";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { GlassBar } from "./components/GlassBar";
import { Empty, Loading, NoAccess } from "./components/States";
import { useT } from "./i18n/LanguageContext";
import { BriefingPage } from "./pages/BriefingPage";
import { ChatPage } from "./pages/ChatPage";
import { CompliancePage } from "./pages/CompliancePage";
import { EarningsNotePage } from "./pages/EarningsNotePage";
import { InboxPage } from "./pages/InboxPage";
import { LandingPage } from "./pages/LandingPage";
import { LimitsPage } from "./pages/LimitsPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { SecurityPage } from "./pages/SecurityPage";
import { go, isKnownPage, useRoute, visiblePages, type KnownPage, type Route } from "./router";

function PageFor({ page, route }: { page: KnownPage; route: Route }) {
  switch (page) {
    case "chat":
      return <ChatPage />;
    case "inbox":
      return <InboxPage itemId={route.param} />;
    case "limits":
      return <LimitsPage />;
    case "earnings":
      return <EarningsNotePage />;
    case "briefing":
      return <BriefingPage />;
    case "compliance":
      return <CompliancePage />;
    case "security":
      return <SecurityPage />;
  }
}

/** The cookie notice sits in its own boundary: if it fails, the page still works. */
function Consent() {
  return (
    <ErrorBoundary resetKey="consent" fallback={null}>
      <CookieBanner />
    </ErrorBoundary>
  );
}

export function App() {
  const t = useT();
  const { reopen } = useConsent();
  const { status, me, logout } = useSession();
  const route = useRoute();
  const pages = me ? visiblePages(me) : [];
  const isPublic = route.page === "" || route.page === "about";
  const isInfo = route.page === "privacy" || route.page === "terms";
  // Signed in: "#/" and "#/login" go to the first page. Visitors: anything private goes to the login page.
  const needsRedirect = !!me && pages.length > 0 && (route.page === "" || route.page === "login");
  const visitorRedirect = status === "ready" && !me && !isPublic && !isInfo && route.page !== "login";

  useEffect(() => {
    if (needsRedirect) go(`#/${pages[0]}`, true);
  }, [needsRedirect, pages]);

  useEffect(() => {
    if (visitorRedirect) go("#/login", true);
  }, [visitorRedirect]);

  if (status === "loading") return <Loading label={t("app.opening")} />;

  if (!me) {
    return (
      <div className="app">
        <Consent />
        <GlassBar me={null} route={route} />
        {isPublic ? (
          <LandingPage signedIn={false} />
        ) : isInfo ? (
          <PlaceholderPage page={route.page as "privacy" | "terms"} />
        ) : (
          <LoginPage staff={route.param === "staff"} />
        )}
        <DataByEquibles onCookieSettings={reopen} />
      </div>
    );
  }

  if (route.page === "about" || isInfo) {
    return (
      <div className="app">
        <Consent />
        <GlassBar me={me} route={route} onLogout={logout} />
        {isInfo ? (
          <PlaceholderPage page={route.page as "privacy" | "terms"} />
        ) : (
          <LandingPage signedIn firstPage={pages[0]} />
        )}
        <DataByEquibles onCookieSettings={reopen} />
      </div>
    );
  }

  let content;
  if (pages.length === 0) {
    content = <Empty title={t("state.noPages.title")}>{t("state.noPages.body")}</Empty>;
  } else if (needsRedirect) {
    content = <Loading />;
  } else if (isKnownPage(route.page) && pages.includes(route.page)) {
    content = <PageFor page={route.page} route={route} />;
  } else {
    content = <NoAccess />;
  }

  return (
    <div className="app">
      <Consent />
      <GlassBar me={me} route={route} onLogout={logout} />
      <main className={route.page === "chat" ? "main main--read" : "main"} id="main">
        <ErrorBoundary resetKey={`${route.page}/${route.param ?? ""}`}>{content}</ErrorBoundary>
      </main>
      <DataByEquibles onCookieSettings={reopen} />
    </div>
  );
}
