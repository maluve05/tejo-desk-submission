"use client";

import React, { useCallback, useRef, useState } from "react";

export interface VoiceChatResponse {
  allowed: boolean;
  reply: string;
  rule_id: string;
  stage?: string;
  audit_hash?: string;
  latency_ms?: number;
  audio_b64?: string | null;
  audio_mime?: string;
  audio_mode?: string;
  tts_cache?: {
    hits: number;
    misses: number;
    cache_size: number;
    billable_chars_used: number;
    max_billable_chars: number;
  } | null;
}

interface VoiceDemoPanelProps {
  apiEndpoint?: string;
  shareUrl?: string;
  title?: string;
}

/**
 * Mobile-friendly tap-to-talk + text fallback panel wired to /api/voice/chat.
 * Zero external dependencies; unlocks audio synchronously on user tap for iOS Safari
 * and falls back automatically to browser Web Speech if ElevenLabs is offline/capped.
 */
export function VoiceDemoPanel({
  apiEndpoint = "/api/voice/chat",
  shareUrl,
  title = "Live Voice Agent (Security-Gated)",
}: VoiceDemoPanelProps) {
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [muted, setMuted] = useState(false);
  const [lastResult, setLastResult] = useState<VoiceChatResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const recognitionRef = useRef<any>(null);

  const stopPlayback = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
  }, []);

  const speakFallback = useCallback((text: string) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      return;
    }
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 1.05;
    window.speechSynthesis.speak(utter);
  }, []);

  const submitMessage = useCallback(
    async (textToSend: string) => {
      const trimmed = textToSend.trim();
      if (!trimmed) return;

      stopPlayback();
      setLoading(true);
      setError(null);

      try {
        const res = await fetch(apiEndpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: trimmed }),
        });
        const data: VoiceChatResponse = await res.json();
        setLastResult(data);

        if (!muted && data.reply) {
          if (data.audio_b64 && audioRef.current) {
            const mime = data.audio_mime || "audio/mpeg";
            audioRef.current.src = `data:${mime};base64,${data.audio_b64}`;
            try {
              await audioRef.current.play();
            } catch {
              speakFallback(data.reply);
            }
          } else {
            speakFallback(data.reply);
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Voice request failed");
      } finally {
        setLoading(false);
      }
    },
    [apiEndpoint, muted, speakFallback, stopPlayback]
  );

  const handleTapToTalk = useCallback(() => {
    // Barge-in + synchronous gesture audio unlock for iOS Safari
    stopPlayback();
    if (audioRef.current) {
      audioRef.current.load();
    }

    const SpeechRec =
      typeof window !== "undefined"
        ? (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
        : null;

    if (!SpeechRec) {
      setError("Browser speech recognition unavailable; type your prompt below.");
      return;
    }

    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }

    const rec = new SpeechRec();
    rec.lang = "en-US";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (event: any) => {
      const transcript = event?.results?.[0]?.[0]?.transcript || "";
      setMessage(transcript);
      setListening(false);
      if (transcript) {
        void submitMessage(transcript);
      }
    };
    rec.onerror = () => {
      setListening(false);
      setError("Mic unavailable or denied; typing still works.");
    };
    rec.onend = () => setListening(false);

    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  }, [listening, stopPlayback, submitMessage]);

  const resolvedShareUrl =
    shareUrl || (typeof window !== "undefined" ? window.location.href : "");

  return (
    <section className="rounded-xl border border-slate-700 bg-slate-900 p-4 text-slate-100 shadow-lg">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-semibold">{title}</h2>
        <div className="flex items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => setMuted((m) => !m)}
            className="rounded border border-slate-600 px-2 py-1 hover:bg-slate-800"
          >
            {muted ? "Audio: Muted" : "Audio: On"}
          </button>
          <button
            type="button"
            onClick={stopPlayback}
            className="rounded border border-slate-600 px-2 py-1 hover:bg-slate-800"
          >
            Stop Audio
          </button>
        </div>
      </div>

      <audio ref={audioRef} playsInline className="hidden" />

      <div className="mt-3 flex flex-col gap-2 sm:flex-row">
        <button
          type="button"
          onClick={handleTapToTalk}
          className={`rounded-lg px-4 py-3 text-sm font-semibold ${
            listening
              ? "bg-rose-600 text-white"
              : "bg-indigo-600 text-white hover:bg-indigo-500"
          }`}
        >
          {listening ? "Listening... Tap to Stop" : "Tap to Talk"}
        </button>

        <form
          className="flex flex-1 gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void submitMessage(message);
          }}
        >
          <input
            type="text"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Or type a prompt / attack probe..."
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <button
            type="submit"
            disabled={loading}
            className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            {loading ? "..." : "Send"}
          </button>
        </form>
      </div>

      {error && (
        <p className="mt-2 rounded bg-amber-950/60 px-3 py-1.5 text-xs text-amber-200">
          {error}
        </p>
      )}

      {lastResult && (
        <div className="mt-3 rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span
              className={`rounded px-2 py-0.5 font-mono font-bold ${
                lastResult.allowed
                  ? "bg-emerald-900/70 text-emerald-200"
                  : "bg-rose-900/70 text-rose-200"
              }`}
            >
              {lastResult.allowed ? "VERIFIED" : `BLOCKED (${lastResult.rule_id})`}
            </span>
            {lastResult.audio_mode && (
              <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-slate-300">
                {lastResult.audio_mode}
              </span>
            )}
            {lastResult.audit_hash && (
              <span className="font-mono text-slate-400">
                sha256:{lastResult.audit_hash.slice(0, 12)}
              </span>
            )}
          </div>
          <p className="mt-2 whitespace-pre-wrap text-slate-100">{lastResult.reply}</p>
        </div>
      )}

      {resolvedShareUrl && (
        <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-800 pt-2 text-xs text-slate-400">
          <span className="truncate">Phone / QR URL: {resolvedShareUrl}</span>
        </div>
      )}
    </section>
  );
}
