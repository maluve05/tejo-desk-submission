// Plays one stored bot message, by id, through our server. One clip at a time; the blob URL
// is freed as soon as playback ends or is stopped.
import { api } from "../api/client";
import { createElementMeter, createStreamMeter, SILENT_SAMPLE, type AudioMeter, type AudioSample } from "./audioMeter";

let current: { messageId: string; audio: HTMLAudioElement; url: string; meter: AudioMeter; onEnd: () => void } | null = null;

/** What is playing now, for the orb and waveform. */
export interface Playback {
  messageId: string;
  stream: MediaStream | null;
}

export interface PlaybackSnapshot {
  messageId: string | null;
  sample: () => AudioSample;
}

let playback: Playback | null = null;
const listeners = new Set<() => void>();
const snapshotListeners = new Set<(snap: PlaybackSnapshot) => void>();

export const getPlayback = () => playback;
export function onPlaybackChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

function getSnapshot(): PlaybackSnapshot {
  return current
    ? { messageId: current.messageId, sample: () => current?.meter.sample() ?? SILENT_SAMPLE }
    : { messageId: null, sample: () => SILENT_SAMPLE };
}

export function subscribePlayback(listener: (snap: PlaybackSnapshot) => void): () => void {
  snapshotListeners.add(listener);
  listener(getSnapshot());
  return () => {
    snapshotListeners.delete(listener);
  };
}

function setPlayback(next: Playback | null): void {
  if (next === playback) return;
  playback = next;
  for (const listener of listeners) listener();
  const snap = getSnapshot();
  for (const listener of snapshotListeners) listener(snap);
}

let shared: { context: AudioContext; tap: MediaStreamAudioDestinationNode } | null = null;

// iPhones mute an AudioContext when the ringer switch is off, so there the voice plays the normal way.
const isIOS = () =>
  /iP(hone|ad|od)/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);

/** Call this inside the click, before any waiting: browsers only let a click start sound. */
async function wakeContext(): Promise<void> {
  try {
    if (isIOS() || typeof AudioContext === "undefined") return;
    if (!shared) {
      const context = new AudioContext();
      shared = { context, tap: context.createMediaStreamDestination() };
    }
    if (shared.context.state !== "running") await shared.context.resume();
  } catch {
    /* the voice plays the normal way */
  }
}

/** The audio element, through the AudioContext if that is running, or else a plain one.
 *  The voice must always be heard, so any problem means a plain one. */
function makeAudio(): { audio: HTMLAudioElement; stream: MediaStream | null } {
  if (shared?.context.state === "running") {
    try {
      const audio = new Audio();
      const source = shared.context.createMediaElementSource(audio);
      source.connect(shared.context.destination);
      source.connect(shared.tap);
      return { audio, stream: shared.tap.stream };
    } catch {
      /* fall through to a new, plain element */
    }
  }
  return { audio: new Audio(), stream: null };
}

export function stopPlayback(): void {
  if (!current) return;
  const { audio, url, meter, onEnd } = current;
  current = null;
  meter.close();
  setPlayback(null);
  audio.pause();
  audio.removeAttribute("src");
  URL.revokeObjectURL(url);
  onEnd();
}

/** Resolves once playback has started, with whether only the first part is read.
 *  Throws VoiceUnavailable (or a play error) on failure. */
export async function playMessage(messageId: string, onEnd: () => void): Promise<{ truncated: boolean }> {
  stopPlayback();
  const awake = wakeContext();
  const { audio: blob, truncated } = await api.speak(messageId);
  await Promise.race([awake, new Promise((done) => setTimeout(done, 300))]);
  const url = URL.createObjectURL(blob);
  const { audio, stream } = makeAudio();
  const meter = stream ? createStreamMeter(stream) : createElementMeter(audio);
  current = { messageId, audio, url, meter, onEnd };
  audio.onended = () => {
    if (current?.audio === audio) stopPlayback();
  };
  audio.onerror = () => {
    if (current?.audio === audio) stopPlayback();
  };
  audio.src = url;
  try {
    await audio.play();
  } catch (err) {
    if (current?.audio === audio) stopPlayback();
    throw err;
  }
  if (current?.audio === audio) setPlayback({ messageId, stream });
  return { truncated };
}
