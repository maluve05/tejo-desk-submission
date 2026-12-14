import { useCallback, useEffect, useRef, useState } from "react";
import { api, Cancelled } from "../api/client";
import { useT } from "../i18n/LanguageContext";
import { SILENT_SAMPLE, type AudioSample } from "./audioMeter";
import {
  MAX_RECORD_MS,
  RecordingTooLarge,
  startRecording,
  voiceSupported,
  type Recording,
} from "./record";

export type RecorderState = "idle" | "listening" | "sending";

export interface UseVoiceRecorderOptions {
  disabled?: boolean;
  onTranscript: (text: string) => void;
  onNote: (note: string) => void;
}

export interface VoiceRecorderController {
  supported: boolean;
  state: RecorderState;
  elapsedSec: number;
  maxSec: number;
  toggle: () => Promise<void>;
  cancel: () => void;
  getSample: () => AudioSample;
}

const MAX_SEC = Math.floor(MAX_RECORD_MS / 1000);
const TICK_MS = 250;

export function useVoiceRecorder(
  options: UseVoiceRecorderOptions,
): VoiceRecorderController {
  const { disabled = false, onTranscript, onNote } = options;
  const t = useT();

  const [state, setState] = useState<RecorderState>("idle");
  const [elapsedSec, setElapsedSec] = useState<number>(0);

  const recRef = useRef<Recording | null>(null);
  const inFlightRef = useRef<AbortController | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const startedAtRef = useRef<number>(0);
  const mountedRef = useRef<boolean>(true);

  const supported = voiceSupported();

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const resetToIdle = useCallback(() => {
    clearTimer();
    recRef.current = null;
    startedAtRef.current = 0;
    setElapsedSec(0);
    setState("idle");
  }, [clearTimer]);

  const finish = useCallback(async () => {
    const rec = recRef.current;
    clearTimer();
    if (!rec) {
      resetToIdle();
      return;
    }
    setState("sending");

    let audio: Blob;
    try {
      audio = await rec.stop();
    } catch (err) {
      if (mountedRef.current) {
        onNote(err instanceof RecordingTooLarge ? t("voice.tooLong") : t("voice.unavailable"));
        resetToIdle();
      }
      return;
    }

    if (audio.size === 0) {
      if (mountedRef.current) {
        onNote(t("voice.nothing"));
        resetToIdle();
      }
      return;
    }

    const ctrl = new AbortController();
    inFlightRef.current = ctrl;

    try {
      const result = await api.listen(audio, ctrl.signal);
      const clean = result.text.trim().slice(0, 1000);
      if (mountedRef.current) {
        if (clean.length > 0) {
          onTranscript(clean);
          onNote(t("voice.check"));
        } else {
          onNote(t("voice.unheard"));
        }
      }
    } catch (err) {
      if (!mountedRef.current) return;
      if (err instanceof Cancelled) {
        onNote(t("voice.cancelled"));
      } else if (err instanceof RecordingTooLarge) {
        onNote(t("voice.tooLong"));
      } else {
        onNote(t("voice.unavailable"));
      }
    } finally {
      if (inFlightRef.current === ctrl) {
        inFlightRef.current = null;
      }
      if (mountedRef.current) {
        resetToIdle();
      }
    }
  }, [clearTimer, onNote, onTranscript, resetToIdle, t]);

  const start = useCallback(async () => {
    if (disabled || !voiceSupported()) return;
    onNote("");
    try {
      const rec = await startRecording(() => {
        void finish();
      });
      if (!mountedRef.current) {
        rec.cancel();
        return;
      }
      recRef.current = rec;
      startedAtRef.current = Date.now();
      setElapsedSec(0);
      setState("listening");
      clearTimer();
      timerRef.current = setInterval(() => {
        const elapsed = Math.floor((Date.now() - startedAtRef.current) / 1000);
        const clamped = Math.min(elapsed, MAX_SEC);
        setElapsedSec(clamped);
        if (clamped >= MAX_SEC) {
          void finish();
        }
      }, TICK_MS);
    } catch {
      if (mountedRef.current) {
        onNote(t("voice.noMic"));
        resetToIdle();
      }
    }
  }, [clearTimer, disabled, finish, onNote, resetToIdle, t]);

  const toggle = useCallback(async () => {
    if (state === "idle") {
      await start();
    } else if (state === "listening") {
      await finish();
    } else if (state === "sending") {
      inFlightRef.current?.abort();
    }
  }, [finish, start, state]);

  const cancel = useCallback(() => {
    if (state === "listening") {
      const rec = recRef.current;
      recRef.current = null;
      clearTimer();
      try {
        rec?.cancel();
      } catch {
        // ignore
      }
      startedAtRef.current = 0;
      setElapsedSec(0);
      setState("idle");
      onNote(t("voice.cancelled"));
    } else if (state === "sending") {
      inFlightRef.current?.abort();
    }
  }, [clearTimer, onNote, state, t]);

  const getSample = useCallback((): AudioSample => {
    if (state === "listening") {
      const rec = recRef.current;
      if (rec) {
        try {
          return rec.sample();
        } catch {
          return SILENT_SAMPLE;
        }
      }
    }
    return SILENT_SAMPLE;
  }, [state]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      clearTimer();
      const rec = recRef.current;
      recRef.current = null;
      try {
        rec?.cancel();
      } catch {
        // ignore
      }
      inFlightRef.current?.abort();
      inFlightRef.current = null;
    };
  }, [clearTimer]);

  return {
    supported,
    state,
    elapsedSec,
    maxSec: MAX_SEC,
    toggle,
    cancel,
    getSample,
  };
}
