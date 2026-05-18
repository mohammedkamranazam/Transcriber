import { motion, AnimatePresence } from "framer-motion";
import { X, DownloadIcon } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, useEffect, useRef } from "react";
import { useStore } from "../../store/transcriptStore";
import { updateSettings, listModels, openModelDownloadSocket } from "../../api/client";
import { useOllamaStatus } from "../../hooks/useOllamaStatus";
import type { OllamaStatus } from "../../hooks/useOllamaStatus";
import type { ModelInfo } from "../../types";

function OllamaStatusBadge({ status }: { status: OllamaStatus }) {
  const { phase, message, pct } = status;

  const dot =
    phase === "ready"    ? "bg-green-500" :
    phase === "error"    ? "bg-red-500"   :
    phase === "pulling"  ? "bg-yellow-400 animate-pulse" :
                           "bg-slate-500 animate-pulse";

  return (
    <div className="mt-2 rounded-lg bg-surface-raised border border-border/40 px-3 py-2 space-y-1">
      <div className="flex items-center gap-2">
        <span className={`w-2 h-2 rounded-full flex-shrink-0 ${dot}`} />
        <span className="text-[11px] text-slate-400 leading-tight">{message}</span>
      </div>
      {phase === "pulling" && pct !== undefined && (
        <div className="h-1 rounded-full bg-white/10 overflow-hidden">
          {/* CSS custom property drives width via .model-dl-bar { width: var(--dl-pct) } */}
          {/* eslint-disable-next-line react/forbid-dom-props */}
          <div
            className="model-dl-bar h-full rounded-full bg-yellow-400 transition-all duration-300"
            style={{ "--dl-pct": `${pct}%` } as React.CSSProperties}
          />
        </div>
      )}
    </div>
  );
}

const MODELS = [
  { id: "large-v3",       label: "Large v3 (Best accuracy)" },
  { id: "large-v3-turbo", label: "Large v3 Turbo (Balanced)" },
  { id: "medium",         label: "Medium (Faster)" },
  { id: "small",          label: "Small (Fastest)" },
];

const NOISE_OPTS = [
  { id: "off",        label: "Off" },
  { id: "standard",   label: "Standard (noisereduce)" },
  { id: "aggressive", label: "Aggressive (DeepFilterNet)" },
];

const LANGUAGE_OPTS = [
  { id: "auto", label: "Auto detect" },
  { id: "en",   label: "English only" },
  { id: "ar",   label: "Arabic only" },
  { id: "ur",   label: "Urdu only" },
];

function SectionTitle({ children }: { children: React.ReactNode }) {
  return (
    <p className="text-[11px] font-semibold uppercase tracking-widest text-slate-600 mt-4 mb-2 first:mt-0">
      {children}
    </p>
  );
}

function Select({ value, onChange, options, title }: {
  value: string;
  onChange: (v: string) => void;
  options: { id: string; label: string }[];
  title: string;
}) {
  return (
    <select
      value={value}
      title={title}
      aria-label={title}
      onChange={(e) => onChange(e.target.value)}
      className="w-full bg-surface-raised border border-border/60 rounded-lg px-3 py-2 text-sm text-slate-300 focus:outline-none focus:ring-1 focus:ring-accent"
    >
      {options.map((o) => (
        <option key={o.id} value={o.id}>{o.label}</option>
      ))}
    </select>
  );
}

function Toggle({ value, onChange, label }: { value: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex items-center justify-between cursor-pointer">
      <span className="text-sm text-slate-300">{label}</span>
      <button
        type="button"
        title={label}
        aria-label={label}
        aria-pressed={value ? "true" : "false"}
        onClick={() => onChange(!value)}
        className={`relative w-9 h-5 rounded-full transition-colors duration-200 focus:outline-none ${value ? "bg-accent" : "bg-slate-700"}`}
      >
        <span className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full bg-white shadow-sm transition-transform duration-200 ${value ? "translate-x-4" : ""}`} />
      </button>
    </label>
  );
}

interface DownloadState {
  pct:           number;
  downloaded_mb: number;
  total_mb:      number;
}

function ModelRow({ model, isSelected }: { model: ModelInfo; isSelected: boolean }) {
  const qc = useQueryClient();
  const [dl, setDl]       = useState<DownloadState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const wsRef             = useRef<WebSocket | null>(null);

  // Clean up socket on unmount
  useEffect(() => () => { wsRef.current?.close(); }, []);

  function startDownload() {
    if (wsRef.current) return;
    setDl({ pct: 0, downloaded_mb: 0, total_mb: 0 });
    setError(null);

    openModelDownloadSocket(model.id).then((ws) => {
      wsRef.current = ws;
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data as string);
        if (msg.type === "progress") {
          setDl(msg.payload as DownloadState);
        } else if (msg.type === "done") {
          setDl(null);
          wsRef.current = null;
          // Refresh model list so the ✓ ready badge appears
          qc.invalidateQueries({ queryKey: ["models"] });
        } else if (msg.type === "error") {
          setError((msg.payload as { message: string }).message);
          setDl(null);
          wsRef.current = null;
        }
      };
      ws.onerror = () => {
        setError("Connection error");
        setDl(null);
        wsRef.current = null;
      };
    }).catch((e: unknown) => {
      setError(e instanceof Error ? e.message : "Failed to connect");
      setDl(null);
    });
  }

  const isDownloading = dl !== null;

  return (
    <div className="py-1.5 space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className={isSelected ? "text-accent font-medium" : "text-slate-400"}>
          {model.name}
        </span>
        {model.downloaded ? (
          <span className="text-green-500">✓ ready</span>
        ) : isDownloading ? (
          <span className="text-slate-500 tabular-nums">{dl!.pct.toFixed(0)}%</span>
        ) : (
          <button
            type="button"
            onClick={startDownload}
            title={`Download ${model.name} (${model.size_gb} GB)`}
            className="flex items-center gap-1 text-slate-500 hover:text-accent transition-colors"
          >
            <DownloadIcon className="w-3 h-3" />
            {model.size_gb} GB
          </button>
        )}
      </div>

      {isDownloading && (
        <div className="h-1 rounded-full bg-white/10 overflow-hidden">
          {/* eslint-disable-next-line react/forbid-dom-props */}
          <div
            className="model-dl-bar h-full rounded-full bg-accent transition-all duration-300"
            style={{ "--dl-pct": `${dl!.pct}%` } as React.CSSProperties}
          />
        </div>
      )}
      {isDownloading && dl!.total_mb > 0 && (
        <p className="text-[10px] text-slate-600 tabular-nums">
          {dl!.downloaded_mb.toFixed(0)} / {dl!.total_mb.toFixed(0)} MB
        </p>
      )}
      {error && (
        <p className="text-[10px] text-red-400">{error}</p>
      )}
    </div>
  );
}

export function SettingsPanel() {
  const ollamaStatus = useOllamaStatus();
  const { settingsOpen, toggleSettings, settings, setSettings } = useStore((s) => ({
    settingsOpen: s.settingsOpen, toggleSettings: s.toggleSettings,
    settings: s.settings, setSettings: s.setSettings,
  }));

  const { data: models } = useQuery({ queryKey: ["models"], queryFn: listModels });

  function patch(key: string, value: unknown) {
    setSettings({ [key]: value });
    updateSettings({ ...settings, [key]: value }).catch(console.error);
  }

  return (
    <AnimatePresence>
      {settingsOpen && (
        <>
          {/* Backdrop */}
          <motion.div
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/40 z-30"
            onClick={toggleSettings}
          />

          {/* Drawer */}
          <motion.aside
            initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }}
            transition={{ type: "spring", stiffness: 300, damping: 30 }}
            className="fixed right-0 top-0 bottom-0 w-72 z-40 bg-[#111827] border-l border-border flex flex-col"
          >
            {/* Header */}
            <div className="flex items-center justify-between px-5 py-4 border-b border-border">
              <h2 className="font-semibold text-slate-200">Settings</h2>
              <button type="button" title="Close settings" aria-label="Close settings" onClick={toggleSettings} className="text-slate-500 hover:text-slate-300 transition-colors">
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Content */}
            <div className="flex-1 overflow-y-auto px-5 py-4 space-y-1">

              <SectionTitle>Model</SectionTitle>
              <Select
                title="Whisper model"
                value={settings.model}
                onChange={(v) => patch("model", v)}
                options={MODELS}
              />

              {models && (
                <div className="mt-2 divide-y divide-border/30">
                  {models.map((m) => (
                    <ModelRow key={m.id} model={m} isSelected={m.id === settings.model} />
                  ))}
                </div>
              )}

              <SectionTitle>Transcription</SectionTitle>
              <label htmlFor="beam-size" className="text-xs text-slate-500">Beam Size (higher = more accurate)</label>
              <input
                id="beam-size"
                type="range" min={1} max={10} step={1}
                value={settings.beam_size}
                onChange={(e) => patch("beam_size", Number(e.target.value))}
                className="w-full accent-accent mt-1"
              />
              <div className="text-right text-xs text-slate-500">{settings.beam_size}</div>

              <SectionTitle>Audio</SectionTitle>
              <Select
                title="Noise reduction"
                value={settings.noise_reduction}
                onChange={(v) => patch("noise_reduction", v)}
                options={NOISE_OPTS}
              />
              <div className="mt-2">
                <Toggle
                  value={settings.normalize_audio}
                  onChange={(v) => patch("normalize_audio", v)}
                  label="Normalize loudness"
                />
              </div>

              <SectionTitle>Language</SectionTitle>
              <label className="text-xs text-slate-500 block mb-1">Recognition language</label>
              <Select
                title="Recognition language"
                value={settings.language_mode}
                onChange={(v) => patch("language_mode", v)}
                options={LANGUAGE_OPTS}
              />
              <p className="text-[11px] text-slate-600 mt-1 mb-3">
                Auto keeps the current multilingual detection. A locked language forces Whisper to decode only that language.
              </p>
              <label className="text-xs text-slate-500 block mb-1">Urdu output script</label>
              <div className="flex gap-2">
                {["nastaliq", "roman"].map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => patch("urdu_script", s)}
                    className={`flex-1 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                      settings.urdu_script === s
                        ? "bg-accent text-white"
                        : "bg-surface-raised text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {s.charAt(0).toUpperCase() + s.slice(1)}
                  </button>
                ))}
              </div>

              <SectionTitle>Advanced</SectionTitle>
              <Toggle
                value={settings.diarize}
                onChange={(v) => patch("diarize", v)}
                label="Speaker diarization"
              />
              <p className="text-[11px] text-slate-600 mt-1 mb-3">
                Identifies who is speaking. Requires pyannote.audio. Adds several minutes to processing time.
              </p>
              <Toggle
                value={settings.llm_correction}
                onChange={(v) => patch("llm_correction", v)}
                label="LLM correction (Ollama)"
              />
              <p className="text-[11px] text-slate-600 mt-1">
                Fixes contextual ASR errors using a local Ollama model (qwen2.5:7b). File mode corrects after transcription; live mode corrects after recording stops.
              </p>
              <OllamaStatusBadge status={ollamaStatus} />

              <SectionTitle>Domain</SectionTitle>
              <Select
                title="Domain context"
                value={settings.domain}
                onChange={(v) => patch("domain", v)}
                options={[
                  { id: "general_multilingual", label: "General" },
                  { id: "meeting",              label: "Meeting / Tech Talk" },
                  { id: "islamic_lecture",      label: "Islamic Lecture" },
                  { id: "quran_recitation",     label: "Quran Recitation" },
                ]}
              />
            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
