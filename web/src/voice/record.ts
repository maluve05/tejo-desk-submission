// Records a short question with MediaRecorder. Must be started from inside a click handler
// (iOS only allows the microphone after a user gesture). Hard limits: 30 s and 1 MB.
import { createStreamMeter, type AudioSample } from "./audioMeter";

export const MAX_RECORD_MS = 30_000;
export const MAX_AUDIO_BYTES = 1_000_000;

const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];

export function voiceSupported(): boolean {
  return typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";
}

function pickType(): string | undefined {
  return TYPES.find((t) => MediaRecorder.isTypeSupported?.(t));
}

export class RecordingTooLarge extends Error {}

export interface Recording {
  /** Stops and returns the audio. Rejects with RecordingTooLarge over 1 MB. */
  stop(): Promise<Blob>;
  /** Stops and throws the audio away. */
  cancel(): void;
  /** Returns live normalized RMS level and 28 frequency bands from the mic stream. */
  sample(): AudioSample;
}

export async function startRecording(onAutoStop: () => void): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const meter = createStreamMeter(stream);
  const type = pickType();
  const recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  const chunks: Blob[] = [];
  let size = 0;
  let tooLarge = false;

  recorder.ondataavailable = (e) => {
    if (!e.data || e.data.size === 0) return;
    size += e.data.size;
    if (size > MAX_AUDIO_BYTES) tooLarge = true;
    else chunks.push(e.data);
  };

  const stopped = new Promise<Blob>((resolve, reject) => {
    recorder.onstop = () => {
      meter.close();
      stream.getTracks().forEach((t) => t.stop());
      if (tooLarge) reject(new RecordingTooLarge("Recording too long"));
      else resolve(new Blob(chunks, { type: (recorder.mimeType || type || "audio/webm").split(";")[0] }));
    };
    recorder.onerror = () => {
      meter.close();
      stream.getTracks().forEach((t) => t.stop());
      reject(new Error("Recording failed"));
    };
  });

  const timer = window.setTimeout(() => {
    if (recorder.state === "recording") onAutoStop();
  }, MAX_RECORD_MS);

  recorder.start(1000);

  return {
    stop() {
      window.clearTimeout(timer);
      if (recorder.state !== "inactive") recorder.stop();
      return stopped;
    },
    cancel() {
      window.clearTimeout(timer);
      meter.close();
      stopped.catch(() => undefined);
      if (recorder.state !== "inactive") recorder.stop();
      else stream.getTracks().forEach((t) => t.stop());
    },
    sample() {
      return meter.sample();
    },
  };
}
