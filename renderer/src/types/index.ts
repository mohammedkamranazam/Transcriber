// ── Core domain types (mirror api/models.py) ─────────────────────────────────

export type Language = "en" | "ar" | "ur" | "unk";
export type SubType  = "quran" | "hadith" | null;

export interface Word {
  text:        string;
  start_ms:    number;
  end_ms:      number;
  probability: number;
}

export interface Segment {
  id:         string;
  start_ms:   number;
  end_ms:     number;
  text:       string;
  language:   Language;
  sub_type:   SubType;
  confidence: number;
  speaker:    string | null;
  words:      Word[];
  is_edited?: boolean;
}

// ── Job / transcription ───────────────────────────────────────────────────────

export type JobStatus = "queued" | "processing" | "done" | "error";

export interface Job {
  job_id:   string;
  status:   JobStatus;
  progress: number;
  error:    string | null;
}

// ── Settings ──────────────────────────────────────────────────────────────────

export interface Settings {
  model:           string;
  beam_size:       number;
  noise_reduction: "off" | "standard" | "aggressive";
  language_mode:   "auto" | "en" | "ar" | "ur";
  urdu_script:     "roman" | "nastaliq";
  domain:          string;
  normalize_audio: boolean;
  device:          string;
  compute_type:    string;
  diarize:         boolean;
  llm_correction:  boolean;
}

// ── Audio devices ─────────────────────────────────────────────────────────────

export interface AudioDevice {
  id:       string;
  name:     string;
  channels: number;
  type:     "mic" | "loopback" | "output";
}

// ── Model info ────────────────────────────────────────────────────────────────

export interface ModelInfo {
  id:          string;
  name:        string;
  size_gb:     number;
  downloaded:  boolean;
  recommended: boolean;
}

// ── Input source ──────────────────────────────────────────────────────────────

export type InputSource = "file" | "mic" | "loopback";

// ── Export ────────────────────────────────────────────────────────────────────

export type ExportFormat = "txt" | "srt" | "vtt" | "json";

// ── WS events ─────────────────────────────────────────────────────────────────

export type WsEventType = "segment" | "progress" | "done" | "error" | "status" | "log";

export interface WsEvent {
  type:    WsEventType;
  payload: Record<string, unknown>;
}

// ── Diagnostic log ────────────────────────────────────────────────────────────

export type LogLevel = "DEBUG" | "INFO" | "WARNING" | "ERROR";

export interface DiagLog {
  ts:      string;   // ISO timestamp
  level:   LogLevel;
  logger:  string;   // Python logger name (e.g. "src.transcription.mlx_engine")
  message: string;
}
