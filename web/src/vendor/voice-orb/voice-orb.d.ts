// Only the parts Tejo Desk uses.
export interface VoiceOrbState {
  phase?: "inactive" | "starting" | "active" | "stopping";
  activity?: "idle" | "listening" | "thinking" | "speaking";
}
export class VoiceOrb {
  constructor(canvas: HTMLCanvasElement, options?: { broadcast?: boolean });
  setState(state: VoiceOrbState): this;
  /** A fixed time shows one still picture. */
  setPreview(preview: { level?: number; timeMs?: number | null }): this;
  attachOutputStream(stream: MediaStream | null): Promise<this>;
  start(): this;
  dispose(): Promise<void>;
}
