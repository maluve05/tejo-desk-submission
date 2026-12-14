import { MicIcon, StopIcon } from "../components/Icons";
import { useT } from "../i18n/LanguageContext";
import { useVoiceRecorder, type VoiceRecorderController } from "./useVoiceRecorder";

interface Props {
  disabled?: boolean;
  /** The transcript goes into the text box for the client to check; it is never sent by itself. */
  onTranscript?: (text: string) => void;
  onNote?: (note: string) => void;
  /** Optional shared controller so an external orb and the composer pill drive one recorder. */
  controller?: VoiceRecorderController;
}

/** The glass mic pill: its shape eases while listening and stays synced with any shared recorder. */
export function VoicePill({ disabled, onTranscript, onNote, controller }: Props) {
  const t = useT();
  const internal = useVoiceRecorder({
    disabled,
    onTranscript: onTranscript ?? (() => {}),
    onNote: onNote ?? (() => {}),
  });
  const active = controller ?? internal;

  if (!active.supported) return null;

  const { state } = active;
  const label =
    state === "listening" ? t("voice.stopAndSend") : state === "sending" ? t("voice.sending") : t("voice.ask");

  return (
    <button
      type="button"
      className="voice-pill glass"
      data-state={state}
      onClick={() => void active.toggle()}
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
