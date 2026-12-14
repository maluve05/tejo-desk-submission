import { useEffect, useRef, useState } from "react";
import { api, Cancelled } from "../api/client";
import { MicIcon, StopIcon } from "../components/Icons";
import { useT } from "../i18n/LanguageContext";
import { RecordingTooLarge, startRecording, voiceSupported, type Recording } from "./record";

type State = "idle" | "listening" | "sending";

interface Props {
  disabled?: boolean;
  /** The transcript goes into the text box for the client to check; it is never sent by itself. */
  onTranscript: (text: string) => void;
  onNote: (note: string) => void;
}

/** The glass mic pill, the page's one showpiece: its shape eases while listening. */
export function VoicePill({ disabled, onTranscript, onNote }: Props) {
  const t = useT();
  const [state, setState] = useState<State>("idle");
  const rec = useRef<Recording | null>(null);
  const inFlight = useRef<AbortController | null>(null);

  useEffect(
    () => () => {
      rec.current?.cancel();
      inFlight.current?.abort();
    },
    [],
  );

  if (!voiceSupported()) return null;

  async function finish() {
    const r = rec.current;
    rec.current = null;
    if (!r) return;
    setState("sending");
    try {
      const audio = await r.stop();
      if (audio.size === 0) {
        onNote(t("voice.nothing"));
        return;
      }
      const ctrl = new AbortController();
      inFlight.current = ctrl;
      const { text } = await api.listen(audio, ctrl.signal);
      const clean = text.trim().slice(0, 1000);
      if (clean) {
        onTranscript(clean);
        onNote(t("voice.check"));
      } else {
        onNote(t("voice.unheard"));
      }
    } catch (err) {
      if (err instanceof Cancelled) {
        onNote(t("voice.cancelled"));
        return;
      }
      onNote(err instanceof RecordingTooLarge ? t("voice.tooLong") : t("voice.unavailable"));
    } finally {
      inFlight.current = null;
      setState("idle");
    }
  }

  async function onClick() {
    if (state === "listening") {
      void finish();
      return;
    }
    if (state === "sending") {
      inFlight.current?.abort();
      return;
    }
    if (state !== "idle") return;
    onNote("");
    try {
      rec.current = await startRecording(() => void finish());
      setState("listening");
    } catch {
      rec.current = null;
      onNote(t("voice.noMic"));
    }
  }

  const label =
    state === "listening" ? t("voice.stopAndSend") : state === "sending" ? t("voice.sending") : t("voice.ask");

  return (
    <button
      type="button"
      className="voice-pill glass"
      data-state={state}
      onClick={onClick}
      disabled={disabled && state === "idle"}
      aria-label={label}
      aria-pressed={state === "listening"}
    >
      {state === "listening" ? <StopIcon /> : state === "sending" ? <span className="spinner" aria-hidden="true" /> : <MicIcon />}
      {state === "listening" ? <span className="voice-pill__label">{t("voice.listening")}</span> : null}
      {state === "sending" ? <span className="voice-pill__label">{t("voice.writing")}</span> : null}
    </button>
  );
}
