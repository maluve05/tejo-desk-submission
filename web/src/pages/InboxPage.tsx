import { useCallback, useEffect, useRef, useState } from "react";
import { api, NotFound } from "../api/client";
import type { InboxItem, InboxResponse, Urgency } from "../api/types";
import { PlainText } from "../components/PlainText";
import { SourceList } from "../components/SourceTag";
import { Skeleton } from "../components/Skeleton";
import { Empty, ErrorState } from "../components/States";
import { useToast } from "../components/ToastContext";
import { markSeen } from "../hooks/useUnread";
import type { Key } from "../i18n/en";
import { useT, type T } from "../i18n/LanguageContext";
import { errorText } from "../lib/errors";
import { fmtEur, fmtNumber, fmtShortDate } from "../lib/format";
import { go } from "../router";

const URGENCY_LABEL: Record<Urgency, Key> = { critical: "urgency.critical", high: "urgency.high", normal: "urgency.normal" };
const TOPIC_LABEL: Record<string, Key> = {
  portfolio_down: "topic.portfolio_down",
  withdrawal: "topic.withdrawal",
  leaving: "topic.leaving",
  fees: "topic.fees",
  documents: "topic.documents",
  holdings: "topic.holdings",
  meeting: "topic.meeting",
  other: "topic.other",
};
const CHANNEL_LABEL: Record<string, Key> = {
  whatsapp: "channel.whatsapp",
  email: "channel.email",
  voicemail: "channel.voicemail",
  chat: "channel.chat",
};

const when = fmtShortDate;
function urgencyText(u: string, t: T): string {
  return u in URGENCY_LABEL ? t(URGENCY_LABEL[u as Urgency]) : t("urgency.normal");
}

const POLL_MS = 5000;

function scrollToTop() {
  const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
}

function UrgencyBadge({ urgency }: { urgency: string }) {
  const t = useT();
  const known = urgency in URGENCY_LABEL ? (urgency as Urgency) : "normal";
  return <span className={`urgency urgency--${known}`}>{urgencyText(known, t)}</span>;
}

function Meta({ item }: { item: InboxItem }) {
  const t = useT();
  const topic = TOPIC_LABEL[item.topic];
  const channel = CHANNEL_LABEL[item.channel];
  return (
    <div className="meta">
      <span>{t(topic ?? "topic.other")}</span>
      <span>{channel ? t(channel) : String(item.channel ?? "")}</span>
      <span>{String(item.language ?? "")}</span>
      <span>{when(item.received_at)}</span>
    </div>
  );
}

function Stats({ stats }: { stats: InboxResponse["stats"] | undefined }) {
  const t = useT();
  if (!stats) return null;
  const leaving = typeof stats.leaving_clients === "number" ? stats.leaving_clients : null;
  return (
    <div className="stats">
      {leaving !== null ? (
        <div className={`stat${leaving > 0 ? " stat--alert" : ""}`}>
          <div className="stat__value">{fmtNumber(leaving)}</div>
          <div className="stat__label">{t("inbox.stat.leaving")}</div>
          <div className="caption">
            {typeof stats.leaving_clients_value_eur === "number"
              ? t("inbox.stat.leavingValue", { value: fmtEur(stats.leaving_clients_value_eur) })
              : t("inbox.stat.nowSrc")}
          </div>
        </div>
      ) : null}
      <div className="stat">
        <div className="stat__value">{fmtNumber(stats.open)}</div>
        <div className="stat__label">{t("inbox.stat.open")}</div>
      </div>
      <div className="stat">
        <div className="stat__value">
          {stats.before_median_reply_hours == null
            ? t("inbox.stat.noData")
            : t("unit.hours", { n: fmtNumber(stats.before_median_reply_hours, 1) })}
        </div>
        <div className="stat__label">{t("inbox.stat.before")}</div>
        <div className="caption">{t("inbox.stat.beforeSrc")}</div>
      </div>
      <div className="stat">
        <div className="stat__value">
          {stats.after_median_reply_minutes == null
            ? t("inbox.stat.noReplies")
            : t("unit.minutes", { n: fmtNumber(stats.after_median_reply_minutes, 1) })}
        </div>
        <div className="stat__label">{t("inbox.stat.now")}</div>
        <div className="caption">{t("inbox.stat.nowSrc")}</div>
      </div>
    </div>
  );
}

function Detail({
  itemId,
  initial,
  onSent,
}: {
  itemId: string;
  /** The same message from the list, shown at once while the full one loads. */
  initial?: InboxItem;
  onSent: (clientName: string, sentAt: string) => void;
}) {
  const t = useT();
  const [item, setItem] = useState<InboxItem | null>(initial ?? null);
  const [error, setError] = useState<unknown>(null);
  const [text, setText] = useState(String(initial?.draft ?? ""));
  const [loadingDraft, setLoadingDraft] = useState(true);
  const [busy, setBusy] = useState(false);
  const [sendError, setSendError] = useState("");
  const edited = useRef(false);

  const load = useCallback(async () => {
    setError(null);
    setSendError("");
    setLoadingDraft(true);
    try {
      const data = await api.inboxItem(itemId);
      // Never overwrite a reply someone has started editing.
      if (!edited.current) {
        setItem(data);
        setText(String(data.draft ?? ""));
      }
    } catch (err) {
      setError(err);
    } finally {
      setLoadingDraft(false);
    }
  }, [itemId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function approve() {
    if (!item || busy || !text.trim()) return;
    setBusy(true);
    setSendError("");
    try {
      const res = await api.approve(item.id, text.trim());
      onSent(String(item.client_name ?? item.client_id), String(res.sent_at ?? ""));
    } catch (err) {
      setSendError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  if (error instanceof NotFound) {
    return (
      <div className="panel">
        <Empty title={t("state.notFound.item")}>{t("inbox.pick.body")}</Empty>
      </div>
    );
  }
  if (error && !item) return <ErrorState error={error} onRetry={() => void load()} />;
  if (!item) return <Skeleton kind="detail" label={t("inbox.opening")} />;

  return (
    <article className="detail panel" aria-labelledby="detail-title">
      <a className="btn btn--quiet back-link" href="#/inbox">
        {t("inbox.back")}
      </a>
      <header className="detail__section">
        <div className="inbox__row">
          <h2 id="detail-title">{String(item.client_name ?? "")}</h2>
          <UrgencyBadge urgency={item.urgency} />
        </div>
        <span className="caption">
          {String(item.client_id ?? "")} · {t("inbox.adviser", { name: String(item.adviser ?? "") })}
        </span>
        <Meta item={item} />
      </header>

      <section className="detail__section" aria-label={t("inbox.clientMsg")}>
        <h3>{t("inbox.clientMsgTitle")}</h3>
        <PlainText text={item.text} />
      </section>

      {Array.isArray(item.reasons) && item.reasons.length > 0 ? (
        <section className="detail__section">
          <h3>
            {item.urgency in URGENCY_LABEL
              ? t("inbox.why", { urgency: urgencyText(item.urgency, t).toLowerCase() })
              : t("inbox.whyHere")}
          </h3>
          <ul className="reasons">
            {item.reasons.map((r, i) => (
              <li key={i}>{String(r)}</li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="detail__section">
        <h3>
          <label htmlFor="reply">{t(item.draft_source === "template" ? "inbox.replyTemplate" : "inbox.reply")}</label>
        </h3>
        {loadingDraft && !edited.current ? (
          <p className="caption" role="status">
            {t("inbox.draftLoading")}
          </p>
        ) : null}
        <textarea
          id="reply"
          className="textarea"
          rows={7}
          maxLength={4000}
          value={text}
          onChange={(e) => {
            edited.current = true;
            setText(e.target.value);
          }}
        />
        <SourceList sources={item.sources} />
      </section>

      {sendError ? (
        <p className="notice notice--error" role="alert">
          {sendError}
        </p>
      ) : null}
      <div className="actions">
        <button type="button" className="btn btn--primary" onClick={approve} disabled={busy || !text.trim()}>
          {busy ? t("inbox.sending") : t("inbox.approve")}
        </button>
        <span className="caption">{t("inbox.seen")}</span>
      </div>
    </article>
  );
}

export function InboxPage({ itemId }: { itemId?: string }) {
  const t = useT();
  const toast = useToast();
  const [data, setData] = useState<InboxResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [sent, setSent] = useState("");

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setError(null);
    try {
      const res = await api.inbox();
      const list = Array.isArray(res.items) ? res.items : [];
      setData({ items: list, stats: res.stats });
      markSeen("inbox", list.map((i) => String(i.id)));
    } catch (err) {
      if (!quiet) setError(err);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // Refresh every 5 seconds while the page is visible, so a live message appears by itself.
  // The open reply lives in <Detail>, so a refresh never touches it.
  useEffect(() => {
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void load(true);
    }, POLL_MS);
    return () => window.clearInterval(id);
  }, [load]);

  useEffect(() => {
    if (itemId) setSent("");
  }, [itemId]);

  function onSent(clientName: string, sentAt: string) {
    setSent(when(sentAt) ? t("inbox.sentAt", { name: clientName, time: when(sentAt) }) : t("inbox.sent", { name: clientName }));
    toast(t("inbox.toast"));
    go("#/inbox");
    scrollToTop();
    void load();
  }

  // Keep the server's order: live messages come first.
  const items = data ? data.items : [];
  const openItem = itemId ? items.find((i) => i.id === itemId) : undefined;

  return (
    <section aria-labelledby="inbox-title">
      <div className="page-head">
        <div>
          <h1 id="inbox-title">{t("inbox.title")}</h1>
          <p>{t("inbox.intro")}</p>
        </div>
        <button type="button" className="btn btn--secondary" onClick={() => void load()}>
          {t("inbox.refresh")}
        </button>
      </div>

      {sent ? (
        <p className="notice notice--spaced">
          {sent}
        </p>
      ) : null}

      {error && !data ? (
        <ErrorState error={error} onRetry={() => void load()} />
      ) : !data ? (
        <Skeleton kind="inbox" label={t("inbox.loading")} />
      ) : (
        <>
          <div className={itemId ? "hide-narrow" : undefined}>
            <Stats stats={data.stats} />
          </div>
          <div className={`inbox${itemId ? " has-detail" : ""}`}>
            <div className="inbox__list-wrap">
              {items.length === 0 ? (
                <Empty title={t("inbox.empty.title")}>{t("inbox.empty.body")}</Empty>
              ) : (
                <ul className="inbox__list" aria-label={t("inbox.list")}>
                  {items.map((item) => (
                    <li key={item.id}>
                      <a
                        className="inbox__item"
                        href={`#/inbox/${encodeURIComponent(item.id)}`}
                        aria-current={item.id === itemId ? "true" : undefined}
                      >
                        <span className="inbox__row">
                          <span className="inbox__name">{String(item.client_name ?? "")}</span>
                          <UrgencyBadge urgency={item.urgency} />
                        </span>
                        <span className="inbox__snippet">{String(item.text ?? "")}</span>
                        <Meta item={item} />
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="inbox__detail-wrap">
              {itemId ? (
                <Detail key={itemId} itemId={itemId} initial={openItem} onSent={onSent} />
              ) : (
                <div className="panel">
                  <Empty title={t("inbox.pick.title")}>{t("inbox.pick.body")}</Empty>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
