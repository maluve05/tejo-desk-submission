export type VoicePhase = "idle" | "listening" | "transcribing" | "thinking" | "speaking";

export interface AudioSample {
  level: number;
  bands: number[];
}

export interface AudioMeter {
  sample(): AudioSample;
  close(): void;
}

export const BAND_COUNT = 28;

export const SILENT_SAMPLE: AudioSample = {
  level: 0,
  bands: Array.from({ length: BAND_COUNT }, () => 0),
};

const FFT_SIZE = 128;
const SMOOTHING = 0.78;

function clamp01(v: number): number {
  if (!Number.isFinite(v)) return 0;
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

function noopMeter(): AudioMeter {
  return { sample: () => SILENT_SAMPLE, close: () => undefined };
}

function computeBands(freq: Uint8Array): number[] {
  const bands: number[] = [];
  const usable = Math.max(1, Math.floor(freq.length * 0.75));
  const per = usable / BAND_COUNT;
  for (let i = 0; i < BAND_COUNT; i++) {
    const start = Math.floor(i * per);
    const end = Math.max(start + 1, Math.floor((i + 1) * per));
    let sum = 0;
    for (let j = start; j < end && j < freq.length; j++) sum += freq[j];
    bands.push(clamp01(sum / ((end - start) * 255)));
  }
  return bands;
}

function computeRms(time: Uint8Array): number {
  let sum = 0;
  for (let i = 0; i < time.length; i++) {
    const v = (time[i] - 128) / 128;
    sum += v * v;
  }
  return clamp01(Math.sqrt(sum / Math.max(1, time.length)));
}

function buildMeter(ctx: AudioContext, analyser: AnalyserNode, disconnect: () => void): AudioMeter {
  const freq = new Uint8Array(analyser.frequencyBinCount);
  const time = new Uint8Array(analyser.fftSize);
  return {
    sample(): AudioSample {
      analyser.getByteFrequencyData(freq);
      analyser.getByteTimeDomainData(time);
      return { level: computeRms(time), bands: computeBands(freq) };
    },
    close(): void {
      try {
        disconnect();
      } catch {
        /* ignore */
      }
      try {
        void ctx.close();
      } catch {
        /* ignore */
      }
    },
  };
}

export function createStreamMeter(stream: MediaStream): AudioMeter {
  try {
    const Ctor: typeof AudioContext | undefined =
      typeof window !== "undefined"
        ? window.AudioContext ??
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
        : undefined;
    if (!Ctor) return noopMeter();
    const ctx = new Ctor();
    if (ctx.state === "suspended") void ctx.resume().catch(() => undefined);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = FFT_SIZE;
    analyser.smoothingTimeConstant = SMOOTHING;
    const source = ctx.createMediaStreamSource(stream);
    source.connect(analyser);
    return buildMeter(ctx, analyser, () => {
      source.disconnect();
      analyser.disconnect();
    });
  } catch {
    return noopMeter();
  }
}

export function createElementMeter(audio: HTMLAudioElement): AudioMeter {
  try {
    const Ctor: typeof AudioContext | undefined =
      typeof window !== "undefined"
        ? window.AudioContext ??
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
        : undefined;
    if (!Ctor) return noopMeter();
    const ctx = new Ctor();
    if (ctx.state === "suspended") void ctx.resume().catch(() => undefined);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = FFT_SIZE;
    analyser.smoothingTimeConstant = SMOOTHING;
    const source = ctx.createMediaElementSource(audio);
    source.connect(analyser);
    analyser.connect(ctx.destination);
    const base = buildMeter(ctx, analyser, () => {
      source.disconnect();
      analyser.disconnect();
    });
    let phase = 0;
    return {
      sample(): AudioSample {
        const real = base.sample();
        const playing = !audio.paused && !audio.ended;
        if (playing && real.level < 0.02) {
          phase += 0.18;
          const env = 0.35 + 0.3 * Math.sin(phase) + 0.15 * Math.sin(phase * 2.7);
          const level = clamp01(env);
          const bands = Array.from({ length: BAND_COUNT }, (_, i) => {
            const w = Math.sin(phase + i * 0.45) * 0.5 + 0.5;
            return clamp01(level * (0.4 + 0.6 * w));
          });
          return { level, bands };
        }
        return real;
      },
      close: base.close,
    };
  } catch {
    return noopMeter();
  }
}
