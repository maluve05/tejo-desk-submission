import { useEffect, useRef } from "react";
import type { ChatMessage } from "../api/types";
import { ArrowLeftIcon, SendIcon, StopIcon } from "../components/Icons";
import { PlainText } from "../components/PlainText";
import { SourceList } from "../components/SourceTag";
import { useLang } from "../i18n/LanguageContext";
import { LiveWaveform } from "./LiveWaveform";
import { SpeakButton } from "./SpeakButton";
import { VoiceOrb } from "./VoiceOrb";
import type { AudioSample, VoicePhase } from "./audioMeter";

export interface VoiceStageProps {
  phase: VoicePhase;
  statusText: string;
  getSample: () => AudioSample;
  onOrbClick: () => void;
  orbDisabled: boolean;
  onClose: () => void;
  timerText: string | null;
  canCancelVoice: boolean;
  onCancelVoice: () => void;
  slow: boolean;
  onStopWaiting: () => void;
  draft: string;
  sending: boolean;
  onSendDraft: () => void;
  onEditDraft: () => void;
  latestReply: ChatMessage | null;
}

export function VoiceStage(props: VoiceStageProps) {
  const { t } = useLang();
  const {
    phase,
    statusText,
    getSample,
    onOrbClick,
    orbDisabled,
    onClose,
    timerText,
    canCancelVoice,
    onCancelVoice,
    slow,
    onStopWaiting,
    draft,
    sending,
    onSendDraft,
    onEditDraft,
    latestReply,
  } = props;

  const backRef = useRef<HTMLButtonElement>(null);
  const hasDraft = draft.trim().length > 0;

  useEffect(() => {
    backRef.current?.focus();
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="voice-stage">
      <button
        ref={backRef}
        type="button"
        className="btn btn--quiet voice-stage__back"
        onClick={onClose}
      >
        <ArrowLeftIcon />
        <span>{t("chat.voiceStage.close")}</span>
      </button>

      <VoiceOrb
        className="voice-stage__orb"
        phase={phase}
        getSample={getSample}
        size={196}
        onClick={onOrbClick}
        disabled={orbDisabled}
        ariaLabel={statusText}
        ariaPressed={phase === "listening"}
      />

      <LiveWaveform
        className="voice-stage__wave"
        phase={phase}
        getSample={getSample}
        bars={32}
        height={44}
      />

      <p className="voice-stage__status" role="status">
        {statusText}
      </p>

      {timerText ? (
        <span className="voice-stage__timer">{timerText}</span>
      ) : null}

      {(canCancelVoice || slow) && (
        <div className="voice-stage__actions">
          {canCancelVoice && (
            <button
              type="button"
              className="btn btn--secondary"
              onClick={onCancelVoice}
            >
              <StopIcon />
              <span>{t("chat.voiceStage.cancel")}</span>
            </button>
          )}
          {slow && (
            <button
              type="button"
              className="btn btn--quiet"
              onClick={onStopWaiting}
            >
              {t("chat.stop")}
            </button>
          )}
        </div>
      )}

      {hasDraft ? (
        <div className="voice-stage__caption voice-stage__caption--reply">
          <div className="msg__header">{t("chat.voiceStage.draftLabel")}</div>
          <PlainText as="div" text={draft} />
          <div className="voice-stage__actions">
            <button
              type="button"
              className="btn btn--primary"
              onClick={onSendDraft}
              disabled={sending}
            >
              <SendIcon />
              <span>{t("chat.send")}</span>
            </button>
            <button
              type="button"
              className="btn btn--quiet"
              onClick={onEditDraft}
            >
              {t("chat.voiceStage.editDraft")}
            </button>
          </div>
        </div>
      ) : latestReply ? (
        <div className="voice-stage__caption">
          <div className="msg__header">
            {latestReply.from === "adviser" ? t("chat.adviser") : t("chat.bot")}
          </div>
          <PlainText as="div" text={latestReply.text} />
          <SourceList sources={latestReply.sources} />
          {latestReply.from === "bot" && (
            <div className="msg__tools">
              <SpeakButton messageId={latestReply.id} />
            </div>
          )}
        </div>
      ) : (
        <div className="voice-stage__caption">
          {t("chat.voiceStage.captionEmpty")}
        </div>
      )}
    </div>
  );
}
