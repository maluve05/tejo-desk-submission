import { useEffect, useRef, useState } from "react";
import { PlayIcon, StopIcon } from "../components/Icons";
import { useT } from "../i18n/LanguageContext";
import { playMessage, stopPlayback } from "./speak";

type State = "idle" | "loading" | "playing" | "unavailable";

/** Tap to hear one bot message. Credits are only spent when someone listens. */
export function SpeakButton({ messageId }: { messageId: string }) {
  const t = useT();
  const [state, setState] = useState<State>("idle");
  const playing = useRef(false);
  const [partial, setPartial] = useState(false);

  // Only on unmount: stop this button's own clip if it is still playing.
  useEffect(
    () => () => {
      if (playing.current) stopPlayback();
    },
    [],
  );

  async function onClick() {
    if (state === "playing") {
      stopPlayback();
      return;
    }
    setState("loading");
    try {
      const { truncated } = await playMessage(messageId, () => {
        playing.current = false;
        setState("idle");
      });
      setPartial(truncated);
      playing.current = true;
      setState("playing");
    } catch {
      setState("unavailable");
    }
  }

  if (state === "unavailable") {
    return (
      <span className="caption" role="status">
        {t("voice.unavailable")}
      </span>
    );
  }

  return (
    <>
      <button
        type="button"
        className={`btn btn--quiet speak-btn${state === "playing" ? " speak-btn--playing" : ""}`}
        onClick={onClick}
        disabled={state === "loading"}
        aria-label={state === "playing" ? t("voice.stopRead") : t("voice.read")}
      >
        {state === "playing" ? (
          <>
            <span className="eq-bars" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            <StopIcon />
          </>
        ) : (
          <PlayIcon />
        )}
        <span>{state === "playing" ? t("voice.stop") : state === "loading" ? t("voice.loading") : t("voice.listen")}</span>
      </button>
      {partial ? <span className="caption">{t("voice.partial")}</span> : null}
    </>
  );
}
