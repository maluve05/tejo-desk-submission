import { useEffect, useRef } from "react";
import { BAND_COUNT, type AudioSample, type VoicePhase } from "./audioMeter";

export interface LiveWaveformProps {
  phase: VoicePhase;
  getSample?: () => AudioSample;
  bars?: number;
  height?: number;
  compact?: boolean;
  className?: string;
}

interface Palette {
  navy: string;
  muted: string;
  line: string;
  strong: string;
}

const readPalette = (el: HTMLElement): Palette => {
  const cs = getComputedStyle(el);
  const pick = (name: string, fallback: string) => cs.getPropertyValue(name).trim() || fallback;
  return {
    navy: pick("--c-navy", "#1e293b"),
    muted: pick("--c-muted", "#94a3b8"),
    line: pick("--c-navy-line", "#334155"),
    strong: pick("--c-line-strong", "#0f172a"),
  };
};

export function LiveWaveform({
  phase,
  getSample,
  bars = 28,
  height = 36,
  compact = false,
  className,
}: LiveWaveformProps) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const paletteRef = useRef<Palette>({ navy: "#1e293b", muted: "#94a3b8", line: "#334155", strong: "#0f172a" });
  const phaseRef = useRef<VoicePhase>(phase);
  const sampleRef = useRef<(() => AudioSample) | undefined>(getSample);
  const smoothRef = useRef<Float32Array>(new Float32Array(BAND_COUNT));

  phaseRef.current = phase;
  sampleRef.current = getSample;

  useEffect(() => {
    const wrap = wrapRef.current;
    const canvas = canvasRef.current;
    if (!wrap || !canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    paletteRef.current = readPalette(wrap);

    const reduceMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let width = 0;
    let dpr = 1;
    let raf = 0;
    let start = performance.now();

    const resize = () => {
      const rect = wrap.getBoundingClientRect();
      width = Math.max(1, rect.width);
      dpr = Math.min(2, window.devicePixelRatio || 1);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const draw = (now: number) => {
      const t = (now - start) / 1000;
      const p = phaseRef.current;
      const pal = paletteRef.current;
      const w = width;
      const h = height;
      const mid = h / 2;
      const gap = compact ? 2 : 3;
      const barW = Math.max(1.5, (w - gap * (bars - 1)) / bars);
      const radius = Math.min(barW / 2, mid);

      ctx.clearRect(0, 0, w, h);

      const sample = sampleRef.current?.();
      const bands = sample?.bands;
      const smooth = smoothRef.current;

      for (let i = 0; i < bars; i++) {
        const x = i * (barW + gap);
        let amp = 0;
        let color = pal.muted;

        if (p === "listening" || p === "speaking") {
          const center = (bars - 1) / 2;
          const dist = Math.abs(i - center) / Math.max(1, center);
          const bell = Math.exp(-dist * dist * 2.2);
          let raw = 0;
          if (bands && bands.length > 0) {
            const bi = Math.min(bands.length - 1, Math.floor((i / bars) * bands.length));
            raw = bands[bi] ?? 0;
          }
          const target = Math.max(0, Math.min(1, raw)) * bell;
          smooth[i] = smooth[i] * 0.82 + target * 0.18;
          amp = 0.12 + smooth[i] * 0.88;
          color = p === "speaking" ? pal.strong : pal.navy;
        } else if (p === "transcribing" || p === "thinking") {
          const wave = 0.5 + 0.5 * Math.sin(t * 2.4 - i * 0.45);
          const envelope = Math.exp(-Math.pow((i - (bars - 1) / 2) / (bars * 0.55), 2));
          amp = 0.1 + wave * envelope * 0.55;
          color = pal.line;
        } else {
          const breathe = 0.5 + 0.5 * Math.sin(t * 1.1 + i * 0.18);
          amp = 0.12 + breathe * 0.06;
          color = pal.muted;
        }

        const barH = Math.max(2, amp * h);
        const y = mid - barH / 2;
        ctx.fillStyle = color;
        ctx.beginPath();
        const r = Math.min(radius, barH / 2);
        ctx.roundRect(x, y, barW, barH, r);
        ctx.fill();
      }
    };

    const loop = (now: number) => {
      draw(now);
      raf = requestAnimationFrame(loop);
    };

    resize();
    if (reduceMotion) {
      draw(performance.now());
    } else {
      start = performance.now();
      raf = requestAnimationFrame(loop);
    }

    const ro = new ResizeObserver(() => {
      resize();
      if (reduceMotion) draw(performance.now());
    });
    ro.observe(wrap);

    const mo = new MutationObserver(() => {
      paletteRef.current = readPalette(wrap);
      if (reduceMotion) draw(performance.now());
    });
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      mo.disconnect();
    };
  }, [bars, height, compact]);

  return (
    <div ref={wrapRef} className={className} aria-hidden="true" style={{ width: "100%", height }}>
      <canvas ref={canvasRef} style={{ display: "block" }} />
    </div>
  );
}
