import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { api, ApiError, Cancelled } from "../api/client";
import type { ChatMessage } from "../api/types";
import { SendIcon } from "../components/Icons";
import { PlainText } from "../components/PlainText";
import { SourceList } from "../components/SourceTag";
import { ErrorState, Loading } from "../components/States";
import { markSeen } from "../hooks/useUnread";
import type { Key } from "../i18n/en";
import { useLang } from "../i18n/LanguageContext";
import { errorText } from "../lib/errors";
import { fmtClock, fmtNumber } from "../lib/format";
import { SpeakButton } from "../voice/SpeakButton";
import { VoiceOrb } from "../voice/VoiceOrb";
import { VoicePill } from "../voice/VoicePill";

const POLL_MS = 5000;
const MAX_LEN = 2000;
const SLOW_MS = 10_000;
const WHO: Record<ChatMessage["from"], Key> = {
  client: "chat.you",
  bot: "chat.bot",
  adviser: "chat.adviser",
};

export function ChatPage() {
  const { t } = useLang();
  const [messages, setMessages] = useState<ChatMessage[] | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [voiceNote, setVoiceNote] = useState("");
  const [slow, setSlow] = useState(false);
  const inFlight = useRef<AbortController | null>(null);
  // Bot messages passed to the adviser in this visit; the server's handed_off flag covers refreshes.
  const [handedOff, setHandedOff] = useState<Set<string>>(() => new Set());
  const [asking, setAsking] = useState("");
  const [askError, setAskError] = useState<{ id: string; text: string } | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const lastCount = useRef(0);
  // Ids shown at first load: only messages that arrive later fade in (and only those animate).
  const firstIds = useRef<Set<string> | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api.messages();
      const list = Array.isArray(data.messages) ? data.messages : [];
      if (firstIds.current === null) firstIds.current = new Set(list.map((m) => String(m.id)));
      setMessages(list);
      setLoadError(null);
      markSeen("chat", list.filter((m) => m.from !== "client").map((m) => String(m.id)));
    } catch (err) {
      // Keep showing the last list if a background refresh fails.
      setMessages((prev) => {
        if (prev === null) setLoadError(err);
        return prev;
      });
    }
  }, []);

  // Poll every 5 s while the tab is visible, so the adviser's reply appears by itself.
  useEffect(() => {
    void load();
    let timer = 0;
    const start = () => {
      window.clearInterval(timer);
      if (document.visibilityState === "visible") timer = window.setInterval(load, POLL_MS);
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") void load();
      start();
    };
    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [load]);

  // Track the sticky composer's height, so the newest message scrolls clear of it.
  const hasList = messages !== null;
  useEffect(() => {
    const form = formRef.current;
    if (!form || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => {
      form.parentElement?.style.setProperty("--composer-h", `${Math.ceil(form.getBoundingClientRect().height)}px`);
    });
    ro.observe(form);
    return () => ro.disconnect();
  }, [hasList]);

  // Jump (no animation) to the newest message when the list grows.
  useEffect(() => {
    const count = messages?.length ?? 0;
    if (count > lastCount.current) endRef.current?.scrollIntoView({ block: "end" });
    lastCount.current = count;
  }, [messages]);

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    setSending(true);
    setSendError("");
    const ctrl = new AbortController();
    inFlight.current = ctrl;
    const slowTimer = window.setTimeout(() => setSlow(true), SLOW_MS);
    try {
      const reply = await api.chat(text.slice(0, MAX_LEN), ctrl.signal);
      setDraft("");
      if (reply.handed_off && reply.message_id) {
        setHandedOff((prev) => new Set(prev).add(String(reply.message_id)));
      }
      await load();
    } catch (err) {
      if (err instanceof Cancelled) {
        setDraft("");
        setSendError(t("chat.stopped"));
      } else {
        setSendError(errorText(err, t, "err.generic"));
      }
    } finally {
      window.clearTimeout(slowTimer);
      inFlight.current = null;
      setSlow(false);
      setSending(false);
      inputRef.current?.focus();
    }
  }

  /** "Ask my adviser": sends the client's own question (the one before this answer) to their adviser. */
  async function askAdviser(botId: string, question: string) {
    if (asking || !question) return;
    setAsking(botId);
    setAskError(null);
    try {
      await api.handoff(question.slice(0, MAX_LEN));
      setHandedOff((prev) => new Set(prev).add(botId));
    } catch (err) {
      const text =
        err instanceof ApiError && err.status === 400 ? t("chat.askFull") : errorText(err, t, "err.generic");
      setAskError({ id: botId, text });
    } finally {
      setAsking("");
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
  }

  function onTranscript(text: string) {
    setDraft((prev) => (prev ? `${prev} ${text}` : text).slice(0, MAX_LEN));
    inputRef.current?.focus();
  }

  if (messages === null && loadError) return <ErrorState error={loadError} onRetry={() => void load()} />;
  if (messages === null) return <Loading label={t("chat.loading")} />;

  return (
    <section className="chat" aria-labelledby="chat-title">
      <div className="page-head">
        <div>
          <h1 id="chat-title">{t("chat.title")}</h1>
          <p>{t("chat.intro")}</p>
        </div>
      </div>

      {messages.length === 0 ? (
        <div className="state">
          <h2>{t("chat.empty.title")}</h2>
          <p>{t("chat.empty.body")}</p>
        </div>
      ) : (
        <ol className="chat__list" aria-label={t("chat.list")} aria-live="polite" aria-relevant="additions">
          {messages.map((m, idx) => {
            const from = m.from === "client" || m.from === "adviser" ? m.from : "bot";
            const sentToAdviser = m.handed_off === true || handedOff.has(m.id);
            let question = "";
            if (from === "bot") {
              for (let j = idx - 1; j >= 0; j--) {
                if (messages[j].from === "client") {
                  question = String(messages[j].text ?? "");
                  break;
                }
              }
            }
            const isNew = firstIds.current !== null && !firstIds.current.has(String(m.id));
            return (
              <li key={m.id} className={`msg msg--${from}${isNew ? " msg--new" : ""}`}>
                <span className="msg__who">
                  {t(WHO[from])}
                  {fmtClock(m.at) ? ` · ${fmtClock(m.at)}` : ""}
                </span>
                <PlainText as="div" className="msg__bubble" text={m.text} />
                <SourceList sources={m.sources} />
                {from === "bot" ? (
                  <div className="msg__tools">
                    <SpeakButton messageId={m.id} />
                    {sentToAdviser ? (
                      <span className="handoff">{t("chat.handoff")}</span>
                    ) : question ? (
                      <button
                        type="button"
                        className="btn btn--quiet btn--small"
                        disabled={asking !== ""}
                        onClick={() => void askAdviser(m.id, question)}
                      >
                        {asking === m.id ? t("chat.asking") : t("chat.ask")}
                      </button>
                    ) : null}
                    {askError?.id === m.id ? (
                      <span className="handoff handoff--error" role="alert">
                        {askError.text}
                      </span>
                    ) : null}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
      )}
      <div ref={endRef} className="chat__end" />

      <form ref={formRef} className="composer glass" onSubmit={send}>
        {sending ? (
          <div className="composer__status">
            <p className="composer__note" role="status">
              {slow ? t("chat.slow") : t("chat.answering")}
            </p>
            {slow ? (
              <button type="button" className="btn btn--quiet" onClick={() => inFlight.current?.abort()}>
                {t("chat.stop")}
              </button>
            ) : null}
          </div>
        ) : null}
        {sendError ? (
          <p className="composer__note composer__note--error" role="alert">
            {sendError}
          </p>
        ) : null}
        {voiceNote && !sendError ? (
          <p className="composer__note" role="status">
            {voiceNote}
          </p>
        ) : null}
        {draft.length > MAX_LEN - 200 ? (
          <p className="composer__note" aria-live="polite">
            {t("chat.count", { n: fmtNumber(draft.length), max: fmtNumber(MAX_LEN) })}
            {draft.length >= MAX_LEN ? t("chat.limit") : ""}
          </p>
        ) : null}
        <div className="composer__row">
          <VoiceOrb thinking={sending} />
          <label htmlFor="chat-input" className="visually-hidden">
            {t("chat.input")}
          </label>
          <textarea
            id="chat-input"
            ref={inputRef}
            rows={1}
            maxLength={MAX_LEN}
            placeholder={t("chat.placeholder")}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
          />
          <VoicePill disabled={sending} onTranscript={onTranscript} onNote={setVoiceNote} />
          <button
            type="submit"
            className="btn btn--primary btn--icon"
            disabled={sending || !draft.trim()}
            aria-label={t("chat.send")}
          >
            <SendIcon />
          </button>
        </div>
      </form>
    </section>
  );
}
