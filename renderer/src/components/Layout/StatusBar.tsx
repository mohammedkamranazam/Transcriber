/**
 * Application status bar — fixed footer showing the health of every
 * background service the app depends on.
 *
 * Services shown (left → right):
 *   API     — Python FastAPI backend (polled via /health every 5 s)
 *   VAD     — Silero voice-activity model (reported by /health prewarm state)
 *   Whisper — large-v3-turbo ASR model  (reported by /health prewarm state)
 *   Ollama  — local LLM service (IPC events from main process)
 *   Qwen    — qwen2.5:7b model inside Ollama (part of Ollama IPC events)
 *   Live    — mic/loopback recording indicator (store)
 */
import { useEffect, useRef, useState } from "react";
import { checkHealth } from "../../api/client";
import { useStore } from "../../store/transcriptStore";
import { useOllamaStatus, type OllamaStatus } from "../../hooks/useOllamaStatus";

// ── Types ─────────────────────────────────────────────────────────────────────

type Dot = "ok" | "loading" | "error" | "off" | "live";

interface ChipProps {
  dot:     Dot;
  label:   string;
  detail?: string;
  title?:  string;
}

// ── Dot colours ───────────────────────────────────────────────────────────────

const DOT: Record<Dot, string> = {
  ok:      "bg-green-500",
  loading: "bg-amber-400 animate-pulse",
  error:   "bg-red-500",
  off:     "bg-slate-600",
  live:    "bg-red-500 animate-pulse",
};

// ── Single chip ───────────────────────────────────────────────────────────────

function Chip({ dot, label, detail, title }: ChipProps) {
  return (
    <span className="flex items-center gap-1.5 text-[10px] tabular-nums" title={title}>
      <span className={`w-1.5 h-1.5 rounded-full flex-shrink-0 ${DOT[dot]}`} />
      <span className={dot === "error" ? "text-red-400" : dot === "live" ? "text-red-400 font-medium" : "text-slate-500"}>
        {label}
        {detail && <span className="text-slate-700 ml-1">{detail}</span>}
      </span>
    </span>
  );
}

// ── Divider ───────────────────────────────────────────────────────────────────

function Sep() {
  return <span className="text-slate-800 select-none">·</span>;
}

// ── Health poll hook ──────────────────────────────────────────────────────────

interface HealthState {
  api:     "ok" | "loading" | "error";
  vad:     "ready" | "loading" | "error";
  whisper: "ready" | "loading" | "error";
  ollama:  "ready" | "loading" | "error";
  qwen:    "ready" | "missing" | "loading" | "error";
}

function useHealth(): HealthState {
  const [state, setState] = useState<HealthState>({
    api: "loading", vad: "loading", whisper: "loading", ollama: "loading", qwen: "loading",
  });
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const data = await checkHealth() as {
          status: string; vad?: string; whisper?: string; ollama?: string; qwen?: string;
        };
        if (cancelled) return;
        setState({
          api:     data.status === "ok" ? "ok" : "error",
          vad:     (data.vad     === "ready" ? "ready" : data.vad === "error" ? "error" : "loading"),
          whisper: (data.whisper === "ready" ? "ready" : data.whisper === "error" ? "error" : "loading"),
          ollama:  (data.ollama  === "ready" ? "ready" : data.ollama === "error" ? "error" : "loading"),
          qwen:    (data.qwen    === "ready" ? "ready" : data.qwen === "missing" ? "missing" : data.qwen === "error" ? "error" : "loading"),
        });
      } catch {
        if (!cancelled) setState((s) => ({ ...s, api: "error" }));
      }
    }

    void poll();
    timerRef.current = setInterval(poll, 5_000);
    return () => {
      cancelled = true;
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, []);

  return state;
}

// ── StatusBar ─────────────────────────────────────────────────────────────────

export function StatusBar() {
  const { isRecording, source } = useStore((s) => ({
    isRecording: s.isRecording,
    source:      s.source,
  }));

  const health  = useHealth();
  const ollama  = useOllamaStatus();

  // Map health states to Dot
  const apiDot:     Dot = health.api     === "ok"    ? "ok"      : health.api     === "error" ? "error" : "loading";
  const vadDot:     Dot = health.vad     === "ready" ? "ok"      : health.vad     === "error" ? "error" : "loading";
  const whisperDot: Dot = health.whisper === "ready" ? "ok"      : health.whisper === "error" ? "error" : "loading";

  // Ollama → two chips: service + model
  // IPC events drive phase transitions; health poll provides ground-truth override.
  let ollamaDot:  Dot    = "loading";
  let ollamaDetail       = "";
  let qwenDot:    Dot    = "loading";
  let qwenDetail         = "";

  // If health poll already confirmed Ollama is ready, promote from IPC "checking"/"starting"
  const effectivePhase = (
    health.ollama === "ready" && (ollama.phase === "checking" || ollama.phase === "starting")
  ) ? "ready" : ollama.phase;

  switch (effectivePhase) {
    case "ready":
      ollamaDot    = "ok";
      ollamaDetail = "running";
      qwenDot      = health.qwen === "ready" ? "ok" : health.qwen === "missing" ? "error" : "ok";
      qwenDetail   = health.qwen === "missing" ? "not found" : "ready";
      break;
    case "pulling":
      ollamaDot    = "ok";
      ollamaDetail = "running";
      qwenDot      = "loading";
      qwenDetail   = ollama.pct !== undefined ? `${ollama.pct.toFixed(0)}%` : "downloading…";
      break;
    case "starting":
      ollamaDot    = "loading";
      ollamaDetail = "starting…";
      qwenDot      = "off";
      qwenDetail   = "waiting";
      break;
    case "installing":
      ollamaDot    = "loading";
      ollamaDetail = "installing…";
      qwenDot      = "off";
      qwenDetail   = "waiting";
      break;
    case "error":
      ollamaDot    = "error";
      ollamaDetail = "error";
      qwenDot      = "error";
      qwenDetail   = "unavailable";
      break;
    default: // "checking"
      ollamaDot    = health.ollama === "error" ? "error" : "loading";
      ollamaDetail = health.ollama === "error" ? "unreachable" : "checking…";
      qwenDot      = "loading";
      qwenDetail   = "";
  }

  const isLive = isRecording && (source === "mic" || source === "loopback");

  return (
    <footer className="flex-shrink-0 h-6 border-t border-border/60 bg-surface/80 backdrop-blur-sm px-4 flex items-center gap-3 overflow-hidden">
      {/* Live recording — shown first and prominent when active */}
      {isLive && (
        <>
          <Chip dot="live" label={source === "mic" ? "Mic live" : "System audio live"} />
          <Sep />
        </>
      )}

      <Chip dot={apiDot}     label="API" />
      <Sep />
      <Chip dot={vadDot}     label="VAD" />
      <Sep />
      <Chip dot={whisperDot} label="Whisper" />
      <Sep />
      <Chip dot={ollamaDot}  label="Ollama" detail={ollamaDetail} title={ollama.message} />
      <Sep />
      <Chip dot={qwenDot}    label="qwen2.5:7b" detail={qwenDetail} title={`phase: ${ollama.phase}`} />

      {/* Right-aligned version */}
      <span className="ml-auto text-[10px] text-slate-800 select-none">
        v{typeof window.transcriber !== "undefined" ? window.transcriber.appVersion : ""}
      </span>
    </footer>
  );
}
