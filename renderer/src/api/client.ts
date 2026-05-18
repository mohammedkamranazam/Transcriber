/**
 * Typed API client for the FastAPI backend.
 * The base URL is discovered at runtime via window.transcriber.getApiBase().
 */
import type { AudioDevice, ExportFormat, Job, ModelInfo, Segment, Settings } from "../types";

let _base: string = "";

export async function getApiBase(): Promise<string> {
  if (_base) return _base;
  if (typeof window.transcriber !== "undefined") {
    _base = await window.transcriber.getApiBase();
  } else {
    // Dev fallback when running renderer outside Electron
    _base = (import.meta as { env?: { VITE_API_BASE?: string } }).env?.VITE_API_BASE ?? "http://127.0.0.1:7432";
  }
  return _base;
}

async function get<T>(path: string): Promise<T> {
  const base = await getApiBase();
  const res  = await fetch(`${base}${path}`);
  if (!res.ok) throw new Error(`GET ${path} → ${res.status}`);
  return res.json() as Promise<T>;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const base = await getApiBase();
  const res  = await fetch(`${base}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`POST ${path} → ${res.status}: ${await res.text()}`);
  return res.json() as Promise<T>;
}

// ── Health ────────────────────────────────────────────────────────────────────

export const checkHealth = () => get<{ status: string }>("/health");

// ── Devices ───────────────────────────────────────────────────────────────────

export const listDevices = () => get<AudioDevice[]>("/api/devices");

// ── Models ────────────────────────────────────────────────────────────────────

export const listModels = () => get<ModelInfo[]>("/api/models");

// ── Settings ──────────────────────────────────────────────────────────────────

export const getSettings    = () => get<Settings>("/api/settings");
export const updateSettings = (s: Partial<Settings>) => post<Settings>("/api/settings", s);

// ── Transcription (REST polling) ──────────────────────────────────────────────

export interface TranscribeFileOpts {
  file_path:       string;
  model?:          string;
  beam_size?:      number;
  noise_reduction?: string;
  language_mode?:  string;
  domain?:         string;
}

export const transcribeFile = (opts: TranscribeFileOpts) =>
  post<Job>("/api/transcribe/file", { model: "large-v3", beam_size: 5,
                                       noise_reduction: "standard", language_mode: "auto",
                                       domain: "islamic_lecture",
                                       ...opts });

export const pollJob     = (id: string) => get<Job>(`/api/jobs/${id}`);
export const getSegments = (id: string) => get<Segment[]>(`/api/jobs/${id}/segments`);

// ── Export ────────────────────────────────────────────────────────────────────

export interface ExportOpts {
  segments:        Segment[];
  format:          ExportFormat;
  show_timestamps: boolean;
  show_lang:       boolean;
}

export const exportTranscript = (opts: ExportOpts) =>
  post<{ content: string | object; mime: string }>("/api/export", opts);

// ── WebSocket helper ──────────────────────────────────────────────────────────

export async function openTranscribeSocket(): Promise<WebSocket> {
  const base = await getApiBase();
  const wsBase = base.replace(/^http/, "ws");
  return new WebSocket(`${wsBase}/api/ws/transcribe`);
}

export async function openModelDownloadSocket(modelId: string): Promise<WebSocket> {
  const base = await getApiBase();
  const wsBase = base.replace(/^http/, "ws");
  return new WebSocket(`${wsBase}/api/ws/models/${modelId}/download`);
}
