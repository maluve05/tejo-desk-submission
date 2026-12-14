import { useEffect, useRef } from "react";
import { type AudioSample, type VoicePhase } from "./audioMeter";

export interface VoiceOrbProps {
  phase: VoicePhase;
  getSample?: () => AudioSample;
  size?: number;
  onClick?: () => void;
  disabled?: boolean;
  ariaLabel: string;
  ariaPressed?: boolean;
  className?: string;
}

const VERT = `attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}`;
const FRAG = `precision mediump float;
uniform vec2 uRes;uniform float uTime,uLevel,uEnergy,uRim;uniform vec3 uA,uB;
float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float v=0.,a=.5;for(int i=0;i<3;i++){v+=a*n(p);p*=2.03;a*=.5;}return v;}
void main(){vec2 uv=(gl_FragCoord.xy*2.-uRes)/min(uRes.x,uRes.y);
float r=length(uv);float t=uTime;
vec2 q=uv*2.2+vec2(fbm(uv*1.5+t*.15),fbm(uv*1.5-t*.12));
float w=fbm(q+vec2(t*.2,-t*.17)+uLevel*.6);
float sphere=smoothstep(1.,.82,r);
float fres=pow(1.-clamp(r,0.,1.),2.5);
vec3 col=mix(uA,uB,clamp(w*.9+uLevel*.35,0.,1.));
col+=uB*fres*uRim*(.6+uEnergy*.8);
col*=sphere;
float alpha=sphere*(.92+.08*fres);
gl_FragColor=vec4(col,alpha);}`;

function compile(gl: WebGLRenderingContext, type: number, src: string) {
  const s = gl.createShader(type)!;
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error("shader");
  return s;
}

const PHASE_ENERGY: Record<VoicePhase, number> = {
  idle: 0.18,
  listening: 0.85,
  transcribing: 0.6,
  thinking: 0.45,
  speaking: 0.92,
};

const PALETTES: Record<VoicePhase, [string, string]> = {
  idle: ["#14233D", "#34568B"],
  listening: ["#1E4FB8", "#7EC8FF"],
  transcribing: ["#1B6FA8", "#2E5BD6"],
  thinking: ["#D69E36", "#14233D"],
  speaking: ["#2864E6", "#A6E1FF"],
};

function hex(c: string): [number, number, number] {
  const v = parseInt(c.slice(1), 16);
  return [((v >> 16) & 255) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255];
}

export function VoiceOrb({
  phase, getSample, size = 96, onClick, disabled, ariaLabel, ariaPressed, className,
}: VoiceOrbProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const phaseRef = useRef(phase);
  phaseRef.current = phase;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let dark = document.documentElement.getAttribute("data-theme") === "dark";
    const obs = new MutationObserver(() => {
      dark = document.documentElement.getAttribute("data-theme") === "dark";
    });
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: false });
    let raf = 0;
    let cleanup: () => void = () => {};

    const state = { level: 0, energy: 0, a: hex(PALETTES[phase][0]), b: hex(PALETTES[phase][1]) };

    const draw2D = (ctx: CanvasRenderingContext2D, t: number) => {
      const w = canvas.width, h = canvas.height, cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2;
      ctx.clearRect(0, 0, w, h);
      const [a, b] = PALETTES[phaseRef.current];
      const g = ctx.createRadialGradient(cx, cy, R * 0.1, cx, cy, R);
      g.addColorStop(0, b);
      g.addColorStop(1, a);
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy, R * 0.92, 0, Math.PI * 2);
      ctx.fill();
      for (let i = 0; i < 3; i++) {
        const p = (t * 0.4 + i / 3) % 1;
        ctx.strokeStyle = b;
        ctx.globalAlpha = (1 - p) * 0.5;
        ctx.lineWidth = 2 * dpr;
        ctx.beginPath();
        ctx.arc(cx, cy, R * (0.3 + p * 0.6), 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    };

    if (!gl) {
      const ctx = canvas.getContext("2d");
      if (ctx) {
        if (reduced) draw2D(ctx, 0);
        else {
          const loop = (ts: number) => { draw2D(ctx, ts / 1000); raf = requestAnimationFrame(loop); };
          raf = requestAnimationFrame(loop);
        }
      }
      cleanup = () => { cancelAnimationFrame(raf); obs.disconnect(); };
      return cleanup;
    }

    try {
      const prog = gl.createProgram()!;
      gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, VERT));
      gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, FRAG));
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error("link");
      gl.useProgram(prog);
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(prog, "p");
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      const U = (n: string) => gl.getUniformLocation(prog, n);
      const uRes = U("uRes"), uTime = U("uTime"), uLevel = U("uLevel"),
        uEnergy = U("uEnergy"), uRim = U("uRim"), uA = U("uA"), uB = U("uB");
      gl.viewport(0, 0, canvas.width, canvas.height);

      const render = (t: number) => {
        const s = getSample?.();
        const target = s?.level ?? 0;
        const p = phaseRef.current;
        state.level += (target - state.level) * 0.15;
        state.energy += (PHASE_ENERGY[p] - state.energy) * 0.1;
        const [ta, tb] = PALETTES[p];
        const [ha, hb] = [hex(ta), hex(tb)];
        for (let i = 0; i < 3; i++) {
          state.a[i] += (ha[i] - state.a[i]) * 0.08;
          state.b[i] += (hb[i] - state.b[i]) * 0.08;
        }
        gl.uniform2f(uRes, canvas.width, canvas.height);
        gl.uniform1f(uTime, t);
        gl.uniform1f(uLevel, state.level);
        gl.uniform1f(uEnergy, state.energy);
        gl.uniform1f(uRim, dark ? 1.15 : 0.85);
        gl.uniform3fv(uA, state.a);
        gl.uniform3fv(uB, state.b);
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      };

      if (reduced) render(0);
      else {
        const loop = (ts: number) => { render(ts / 1000); raf = requestAnimationFrame(loop); };
        raf = requestAnimationFrame(loop);
      }
      cleanup = () => {
        cancelAnimationFrame(raf);
        obs.disconnect();
        gl.deleteBuffer(buf);
        gl.deleteProgram(prog);
      };
    } catch {
      const ctx = canvas.getContext("2d");
      if (ctx) {
        if (reduced) draw2D(ctx, 0);
        else {
          const loop = (ts: number) => { draw2D(ctx, ts / 1000); raf = requestAnimationFrame(loop); };
          raf = requestAnimationFrame(loop);
        }
      }
      cleanup = () => { cancelAnimationFrame(raf); obs.disconnect(); };
    }
    return cleanup;
  }, [size, getSample]);

  return (
    <button
      type="button"
      className={`voice-orb ${className ?? ""}`}
      data-phase={phase}
      onClick={onClick}
      disabled={disabled}
      aria-label={ariaLabel}
      aria-pressed={ariaPressed}
      style={{ width: size, height: size }}
    >
      <span className="voice-orb__ring" aria-hidden="true" />
      <span className="voice-orb__ring voice-orb__ring--outer" aria-hidden="true" />
      <canvas ref={canvasRef} aria-hidden="true" style={{ width: size, height: size }} />
    </button>
  );
}
