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
import { LiveWaveform } from "../voice/LiveWaveform";
import { SpeakButton } from "../voice/SpeakButton";
import { VoiceOrb } from "../voice/VoiceOrb";
import { VoicePill } from "../voice/VoicePill";
import { VoiceStage } from "../voice/VoiceStage";
import { SILENT_SAMPLE, type AudioSample, type VoicePhase } from "../voice/audioMeter";
import { stopPlayback, subscribePlayback } from "../voice/speak";
import { useVoiceRecorder } from "../voice/useVoiceRecorder";

const POLL_MS = 5000;
const MAX_LEN = 2000;
const SLOW_MS = 10_000;
const WHO: Record<ChatMessage["from"], Key> = {
  client: "chat.you",
  bot: "chat.bot",
  adviser: "chat.adviser",
};
const QUICK_PROMPTS: readonly Key[] = ["chat.prompt.1", "chat.prompt.2", "chat.prompt.3"];

function fmtTimer(sec: number, maxSec: number): string {
  const fmt = (n: number) => `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`;
  return `${fmt(sec)} / ${fmt(maxSec)}`;
}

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
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const [voiceStageOpen, setVoiceStageOpen] = useState(false);

  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const voiceModeBtnRef = useRef<HTMLButtonElement>(null);
  const lastCount = useRef(0);
  // Ids shown at first load: only messages that arrive later fade in (and only those animate).
  const firstIds = useRef<Set<string> | null>(null);
  const playbackSampleRef = useRef<() => AudioSample>(() => SILENT_SAMPLE);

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

  useEffect(() => {
    return subscribePlayback(({ messageId, sample }) => {
      setSpeakingId(messageId);
      playbackSampleRef.current = sample;
    });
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
  }, [hasList, voiceStageOpen]);

  // Jump to the newest message when the list grows.
  useEffect(() => {
    const count = messages?.length ?? 0;
    if (count > lastCount.current && !voiceStageOpen) endRef.current?.scrollIntoView({ block: "end" });
    lastCount.current = count;
  }, [messages, voiceStageOpen]);

  const onTranscript = useCallback((text: string) => {
    setDraft((prev) => (prev ? `${prev} ${text}` : text).slice(0, MAX_LEN));
    inputRef.current?.focus();
  }, []);

  const recorder = useVoiceRecorder({ disabled: sending, onTranscript, onNote: setVoiceNote });

  const voicePhase: VoicePhase =
    recorder.state === "listening"
      ? "listening"
      : recorder.state === "sending"
        ? "transcribing"
        : sending
          ? "thinking"
          : speakingId !== null
            ? "speaking"
            : "idle";

  const phaseStatusText = t(
    voicePhase === "listening"
      ? "chat.voiceStage.listening"
      : voicePhase === "transcribing"
        ? "chat.voiceStage.transcribing"
        : voicePhase === "thinking"
          ? "chat.voiceStage.thinking"
          : voicePhase === "speaking"
            ? "chat.voiceStage.speaking"
            : "chat.voiceStage.ready",
  );

  const getSample = useCallback((): AudioSample => {
    if (voicePhase === "listening") return recorder.getSample();
    if (voicePhase === "speaking") return playbackSampleRef.current();
    return SILENT_SAMPLE;
  }, [voicePhase, recorder]);

  const onOrbAction = useCallback(() => {
    if (voicePhase === "speaking") stopPlayback();
    else if (recorder.supported && !sending) void recorder.toggle();
  }, [voicePhase, recorder, sending]);

  const sendText = useCallback(
    async (raw: string) => {
      const text = raw.trim();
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
    },
    [load, sending, t],
  );

  function send(e?: FormEvent) {
    e?.preventDefault();
    void sendText(draft);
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
      send();
    }
  }

  if (messages === null && loadError) return <ErrorState error={loadError} onRetry={() => void load()} />;
  if (messages === null) return <Loading label={t("chat.loading")} />;

  const latestReply = [...messages].reverse().find((m) => m.from !== "client") ?? null;
  const listening = recorder.state === "listening";
  const canCancelVoice = listening || recorder.state === "sending";
  const timerText = listening ? fmtTimer(recorder.elapsedSec, recorder.maxSec) : null;

  return (
    <section className="chat" aria-labelledby="chat-title">
      <div className="page-head">
        <div>
          <h1 id="chat-title">{t("chat.title")}</h1>
          <p>{t("chat.intro")}</p>
          <p className="caption">{t("chat.demo")}</p>
        </div>
      </div>

      {voiceStageOpen ? (
        <VoiceStage
          phase={voicePhase}
          statusText={phaseStatusText}
          getSample={getSample}
          onOrbClick={onOrbAction}
          orbDisabled={!recorder.supported && voicePhase !== "speaking"}
          onClose={() => {
            setVoiceStageOpen(false);
            window.setTimeout(() => voiceModeBtnRef.current?.focus(), 0);
          }}
          timerText={timerText}
          canCancelVoice={canCancelVoice}
          onCancelVoice={recorder.cancel}
          slow={slow}
          onStopWaiting={() => inFlight.current?.abort()}
          draft={draft}
          sending={sending}
          onSendDraft={() => void sendText(draft)}
          onEditDraft={() => {
            setVoiceStageOpen(false);
            window.setTimeout(() => inputRef.current?.focus(), 0);
          }}
          latestReply={latestReply}
        />
      ) : (
        <>
          <div className="voice-dock glass">
            <VoiceOrb
              className="voice-dock__orb"
              phase={voicePhase}
              getSample={getSample}
              size={56}
              onClick={onOrbAction}
              disabled={!recorder.supported && voicePhase !== "speaking"}
              ariaLabel={phaseStatusText}
              ariaPressed={listening}
            />
            <div className="voice-dock__meta">
              <div className="voice-dock__status" role="status">
                <span className="voice-dock__dot" data-phase={voicePhase} aria-hidden="true" />
                <span>{phaseStatusText}</span>
              </div>
              <div className="voice-dock__wave">
                <LiveWaveform phase={voicePhase} getSample={getSample} bars={24} height={28} compact />
                {timerText ? <span className="voice-dock__timer">{timerText}</span> : null}
              </div>
            </div>
            <div className="voice-dock__actions">
              {canCancelVoice ? (
                <button type="button" className="btn btn--quiet btn--small" onClick={recorder.cancel}>
                  {t("chat.voiceStage.cancel")}
                </button>
              ) : null}
              <button
                ref={voiceModeBtnRef}
                type="button"
                className="btn btn--secondary btn--small"
                onClick={() => setVoiceStageOpen(true)}
              >
                {t("chat.voiceStage.open")}
              </button>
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
                const avatar = from === "client" ? "You" : from === "adviser" ? "AD" : "TD";
                const roleClass = from === "client" ? "msg--user msg--client" : `msg--${from}`;
                return (
                  <li
                    key={m.id}
                    className={`msg ${roleClass}${isNew ? " msg--new" : ""}${m.id === speakingId ? " msg--speaking" : ""}`}
                  >
                    <div className="msg__avatar" aria-hidden="true">
                      {avatar}
                    </div>
                    <div className="msg__body">
                      <div className="msg__header">
                        <span className="msg__who">
                          {t(WHO[from])}
                          {fmtClock(m.at) ? ` · ${fmtClock(m.at)}` : ""}
                        </span>
                      </div>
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
                    </div>
                  </li>
                );
              })}
              {sending ? (
                <li className="msg msg--bot msg--thinking" aria-live="polite">
                  <div className="msg__avatar" aria-hidden="true">
                    TD
                  </div>
                  <div className="msg__body">
                    <div className="msg__header">
                      <span className="msg__who">{t("chat.bot")}</span>
                    </div>
                    <div className="msg__bubble">
                      <span className="thinking-dots" aria-hidden="true">
                        <span />
                        <span />
                        <span />
                      </span>
                      <span>{slow ? t("chat.slow") : t("chat.answering")}</span>
                    </div>
                  </div>
                </li>
              ) : null}
            </ol>
          )}
          {!sending ? (
            <div className="chat-prompts">
              {QUICK_PROMPTS.map((key) => (
                <button key={key} type="button" className="chat-prompt" onClick={() => void sendText(t(key))}>
                  {t(key)}
                </button>
              ))}
            </div>
          ) : null}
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
              <label htmlFor="chat-input" className="visually-hidden">
                {t("chat.input")}
              </label>
              <textarea
                id="chat-input"
                ref={inputRef}
                className="composer__input"
                rows={1}
                maxLength={MAX_LEN}
                placeholder={t("chat.placeholder")}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={onKeyDown}
              />
              <VoicePill disabled={sending} controller={recorder} />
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
        </>
      )}
    </section>
  );
}
