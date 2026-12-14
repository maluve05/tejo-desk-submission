import { useEffect, useRef, type RefObject } from "react";
import { useTheme } from "../theme/ThemeContext";

// The front page's one showpiece: a world map of small dots with Lisbon marked. The pointer pushes
// the dots away and they spring back. Decoration only: aria-hidden, and the hero listens for the
// pointer, so links and buttons keep working. If anything fails, the hero's gradient stays.
// The map picture (world.png) is drawn from Natural Earth data, which is public domain.

const MAP_TOP = 84; // the picture runs from 84 N to 57 S, all the way round
const MAP_LATS = 141;
const LISBON = { x: (180 - 9.14) / 360, y: (MAP_TOP - 38.72) / MAP_LATS };
const REACH = 80;
const PUSH = 9;
const MAX_DOTS = 15000;
const WIDE = 900; // same breakpoint as .hero__inner

interface Dots {
  homeX: Float32Array;
  homeY: Float32Array;
  x: Float32Array;
  y: Float32Array;
  speedX: Float32Array;
  speedY: Float32Array;
  bend: Float32Array;
  size: Uint8Array;
  colour: Uint32Array;
}

const smooth = (from: number, to: number, v: number) => {
  const t = Math.min(1, Math.max(0, (v - from) / (to - from)));
  return t * t * (3 - 2 * t);
};

function startMap(host: HTMLElement, canvas: HTMLCanvasElement, visual: HTMLElement, dark: boolean): () => void {
  const ctx = canvas.getContext("2d");
  if (!ctx) return () => {};
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  const stop = new AbortController();
  const { signal } = stop;
  const image = new Image();
  const ink = dark ? [205, 217, 240] : [17, 17, 17];
  const lisbonColour = getComputedStyle(host).getPropertyValue("--c-oxblood").trim() || "#7A2230";
  const pointer = { on: false, x: 0, y: 0 };
  let dots: Dots | null = null;
  let buffer: ImageData | null = null;
  let pixels = new Uint32Array(0);
  let scale = 1;
  let lisbon = { x: 0, y: 0 };
  let frame = 0;
  let onScreen = true;

  function build() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height || !ctx) return;
    const wide = width >= WIDE;
    const hostBox = canvas.getBoundingClientRect();
    const band = visual.getBoundingClientRect();
    const bandTop = band.top - hostBox.top;

    // Where the map sits: Lisbon right of the title, or in the middle of the band under the buttons.
    const mapW = wide ? Math.max(width * 1.2, (height * 360) / MAP_LATS) : 820;
    const mapH = (mapW * MAP_LATS) / 360;
    lisbon = wide ? { x: width * 0.72, y: height * 0.43 } : { x: width * 0.5, y: bandTop + band.height * 0.45 };
    const left = lisbon.x - LISBON.x * mapW;
    const top = lisbon.y - LISBON.y * mapH;

    // One pixel per dot, so each dot knows how far inside the land it is.
    let spread = wide ? 1 : 1.15;
    let spots: number[] = [];
    for (; ; spread *= 1.15) {
      const stepX = 5.4 * spread;
      const stepY = 8.6 * spread;
      const columns = Math.floor(width / stepX);
      const rows = Math.floor(height / stepY);
      const small = document.createElement("canvas");
      small.width = columns;
      small.height = rows;
      const pen = small.getContext("2d", { willReadFrequently: true });
      if (!pen) return;
      pen.drawImage(image, left / stepX, top / stepY, mapW / stepX, mapH / stepY);
      const data = pen.getImageData(0, 0, columns, rows).data;
      spots = [];
      for (let row = 0; row < rows; row++) {
        for (let column = 0; column < columns; column++) {
          const at = (row * columns + column) * 4;
          const land = ((data[at] ?? 0) / 255) * ((data[at + 3] ?? 0) / 255);
          if (land < 0.3) continue;
          const x = (column + 0.5) * stepX;
          const y = (row + 0.5) * stepY;
          const edges = Math.min(smooth(0, 70, x), smooth(0, 70, width - x), smooth(40, 120, y), smooth(0, 70, height - y));
          const text = wide ? 0.07 + 0.93 * smooth(width * 0.45, width * 0.62, x) : smooth(bandTop - 10, bandTop + 50, y);
          const alpha = (0.3 + 0.7 * land * land) * (0.7 + 0.3 * Math.random()) * Math.min(1, edges) * text;
          if (alpha > 0.03) spots.push(x, y, 1 + 2 * land * land, alpha);
        }
      }
      if (spots.length / 4 <= MAX_DOTS) break;
    }

    scale = Math.min(window.devicePixelRatio || 1, 2);
    const count = spots.length / 4;
    const of = (k: number) => Float32Array.from({ length: count }, (_, i) => spots[i * 4 + k] ?? 0);
    const homeX = of(0);
    const homeY = of(1);
    const size = of(2);
    const alpha = of(3);
    dots = {
      homeX,
      homeY,
      x: homeX.slice(),
      y: homeY.slice(),
      speedX: new Float32Array(count),
      speedY: new Float32Array(count),
      bend: new Float32Array(count).map(() => Math.random() - 0.5), // a slightly different angle each, so none get stuck
      size: Uint8Array.from(size, (s) => Math.max(1, Math.round(s * scale))),
      colour: Uint32Array.from(alpha, (a) => ((Math.round(a * 255) << 24) | (ink[2]! << 16) | (ink[1]! << 8) | ink[0]!) >>> 0),
    };
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    buffer = ctx.createImageData(canvas.width, canvas.height);
    pixels = new Uint32Array(buffer.data.buffer);
    draw();
  }

  function draw() {
    if (!ctx || !dots || !buffer) return;
    const w = canvas.width;
    const h = canvas.height;
    pixels.fill(0);
    const { x, y, size, colour } = dots;
    for (let i = 0; i < x.length; i++) {
      const s = size[i]!;
      const left = (x[i]! * scale - s / 2) | 0;
      const top = (y[i]! * scale - s / 2) | 0;
      if (left < 0 || top < 0 || left + s > w || top + s > h) continue;
      for (let line = 0; line < s; line++) {
        const start = (top + line) * w + left;
        pixels.fill(colour[i]!, start, start + s);
      }
    }
    ctx.putImageData(buffer, 0, 0);
    // Lisbon, on top and never pushed away.
    ctx.fillStyle = lisbonColour;
    for (const [radius, opacity] of [[8, 0.18], [3.6, 1]] as const) {
      ctx.globalAlpha = opacity;
      ctx.beginPath();
      ctx.arc(lisbon.x * scale, lisbon.y * scale, radius * scale, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  function tick() {
    frame = 0;
    if (!dots) return;
    const { homeX, homeY, x, y, speedX, speedY, bend } = dots;
    let moving = false;
    for (let i = 0; i < x.length; i++) {
      if (pointer.on) {
        const dx = x[i]! - pointer.x;
        const dy = y[i]! - pointer.y;
        const distance = Math.hypot(dx, dy) || 0.01;
        if (distance < REACH) {
          const force = (1 - distance / REACH) ** 2 * PUSH;
          speedX[i]! += ((dx - dy * bend[i]!) / distance) * force;
          speedY[i]! += ((dy + dx * bend[i]!) / distance) * force;
        }
      }
      speedX[i] = (speedX[i]! + (homeX[i]! - x[i]!) * 0.045) * 0.86;
      speedY[i] = (speedY[i]! + (homeY[i]! - y[i]!) * 0.045) * 0.86;
      x[i]! += speedX[i]!;
      y[i]! += speedY[i]!;
      if (!moving && Math.abs(speedX[i]!) + Math.abs(speedY[i]!) > 0.05) moving = true;
    }
    if (!moving && !pointer.on) {
      x.set(homeX);
      y.set(homeY);
      speedX.fill(0);
      speedY.fill(0);
    }
    draw();
    if (moving && onScreen) frame = requestAnimationFrame(tick);
  }

  const run = () => {
    if (!frame && onScreen) frame = requestAnimationFrame(tick);
  };
  const push = (event: PointerEvent) => {
    if (still.matches) return;
    const box = canvas.getBoundingClientRect();
    pointer.x = event.clientX - box.left;
    pointer.y = event.clientY - box.top;
    pointer.on = true;
    run();
  };
  const leave = () => {
    pointer.on = false;
    run();
  };

  const resize = new ResizeObserver(build);
  const seen = new IntersectionObserver((entries) => {
    onScreen = entries.some((e) => e.isIntersecting);
    if (onScreen) run();
  });
  image.src = `${import.meta.env.BASE_URL}world.png`;
  image
    .decode()
    .then(() => {
      if (signal.aborted) return;
      resize.observe(canvas); // also makes the first build
      seen.observe(canvas);
      host.addEventListener("pointermove", push, { signal, passive: true });
      host.addEventListener("pointerdown", push, { signal, passive: true });
      for (const name of ["pointerleave", "pointercancel"] as const) host.addEventListener(name, leave, { signal });
      host.addEventListener("pointerup", (e) => e.pointerType !== "mouse" && leave(), { signal });
    })
    .catch(() => {}); // the plain hero stays

  return () => {
    stop.abort();
    cancelAnimationFrame(frame);
    resize.disconnect();
    seen.disconnect();
  };
}

/** `host` is the whole hero (it listens for the pointer); `visual` is the empty space kept for the map. */
export function DotMap({ host, visual }: { host: RefObject<HTMLElement | null>; visual: RefObject<HTMLElement | null> }) {
  const { theme } = useTheme();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!host.current || !visual.current || !canvasRef.current) return;
    return startMap(host.current, canvasRef.current, visual.current, theme === "dark");
  }, [theme, host, visual]);
  return <canvas className="dot-map" ref={canvasRef} aria-hidden="true" />;
}
