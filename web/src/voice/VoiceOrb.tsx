import { useEffect, useRef, useSyncExternalStore } from "react";
import { VoiceOrb as Orb } from "../vendor/voice-orb/voice-orb.js";
import { getPlayback, onPlaybackChange } from "./speak";

/** A small ball that moves with the AI's voice. Decoration only: it never uses the microphone,
 *  and if it cannot be drawn, the chat and the voice work as before. */
export function VoiceOrb({ thinking }: { thinking: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const orbRef = useRef<Orb | null>(null);
  const playback = useSyncExternalStore(onPlaybackChange, getPlayback);

  useEffect(() => {
    if (!canvasRef.current) return;
    let orb: Orb;
    try {
      orb = new Orb(canvasRef.current, { broadcast: false });
      orb.setState({ phase: "active", activity: "idle" });
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        orb.setPreview({ timeMs: 2000 }); // one still picture
      } else {
        orb.start();
        orbRef.current = orb;
      }
    } catch {
      return;
    }
    return () => {
      orbRef.current = null;
      void orb.dispose().catch(() => {});
    };
  }, []);

  useEffect(() => {
    const orb = orbRef.current;
    if (!orb) return;
    orb.setState({ phase: "active", activity: playback ? "speaking" : thinking ? "thinking" : "idle" });
    orb.attachOutputStream(playback?.stream ?? null).catch(() => {});
  }, [playback, thinking]);

  return <canvas className="voice-orb" ref={canvasRef} aria-hidden="true" />;
}
