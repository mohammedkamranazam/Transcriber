/**
 * Global Zustand store.
 * Segments, job status, settings, and UI state all live here.
 */
import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";
import type { AudioDevice, DiagLog, InputSource, Job, Segment, Settings } from "../types";

interface TranscriptState {
  // ── Segments (file transcription — timestamped cards) ─────────────────────
  segments:   Segment[];
  addSegment: (seg: Segment) => void;
  setSegments:(segs: Segment[]) => void;
  editSegment:(id: string, text: string) => void;
  clearSegments: () => void;

  // ── Live segments (mic/loopback — timestamped cards, same as file mode) ────
  liveSegments:    Segment[];
  addLiveSegment:  (seg: Segment) => void;
  reviseLiveSegment: (id: string, seg: Segment) => void;
  clearLiveSegments: () => void;

  // ── Live text (legacy fallback — kept for ExportModal liveOnly path) ────────
  liveText:    string;
  appendLive:  (text: string) => void;
  clearLive:   () => void;

  // ── Job ───────────────────────────────────────────────────────────────────
  job:    Job | null;
  setJob: (job: Job | null) => void;

  // ── Input ─────────────────────────────────────────────────────────────────
  source:       InputSource;
  setSource:    (s: InputSource) => void;
  filePath:     string | null;
  setFilePath:  (p: string | null) => void;
  selectedDevice: AudioDevice | null;
  setDevice:    (d: AudioDevice | null) => void;

  // ── Recording ─────────────────────────────────────────────────────────────
  isRecording:     boolean;
  setRecording:    (v: boolean) => void;

  // ── Settings ──────────────────────────────────────────────────────────────
  settings:       Settings;
  setSettings:    (s: Partial<Settings>) => void;

  // ── Diagnostic logs ───────────────────────────────────────────────────────
  diagLogs:      DiagLog[];
  addDiagLog:    (log: DiagLog) => void;
  clearDiagLogs: () => void;

  // ── UI ────────────────────────────────────────────────────────────────────
  settingsOpen:       boolean;
  toggleSettings:     () => void;
  exportOpen:         boolean;
  toggleExport:       () => void;
  diagOpen:           boolean;
  toggleDiag:         () => void;
  progress:           number;
  setProgress:        (v: number) => void;
}

const DEFAULT_SETTINGS: Settings = {
  model:           "large-v3",
  beam_size:       5,
  noise_reduction: "standard",
  language_mode:   "auto",
  urdu_script:     "nastaliq",
  domain:          "general_multilingual",
  normalize_audio: true,
  device:          "auto",
  compute_type:    "auto",
  diarize:         false,
  llm_correction:  false,
};

export const useStore = create<TranscriptState>()(
  persist(
    (set) => ({
      // Segments
      segments:   [],
      addSegment: (seg) => set((s) => ({ segments: [...s.segments, seg] })),
      setSegments:(segs) => set({ segments: segs }),
      editSegment:(id, text) =>
        set((s) => ({
          segments: s.segments.map((seg) =>
            seg.id === id ? { ...seg, text, is_edited: true } : seg,
          ),
        })),
      clearSegments: () => set({ segments: [], job: null, progress: 0, liveText: "", liveSegments: [], diagLogs: [] }),

      // Live segments
      liveSegments:    [],
      addLiveSegment:  (seg) => set((s) => ({ liveSegments: [...s.liveSegments, seg] })),
      reviseLiveSegment: (id, seg) => set((s) => ({
        liveSegments: s.liveSegments.some((x) => x.id === id)
          ? s.liveSegments.map((x) => x.id === id ? seg : x)
          : [...s.liveSegments, seg],
      })),
      clearLiveSegments: () => set({ liveSegments: [] }),

      // Live text (legacy)
      liveText:   "",
      appendLive: (text) => set((s) => ({
        liveText: s.liveText ? s.liveText + " " + text : text,
      })),
      clearLive:  () => set({ liveText: "" }),

      // Job
      job:    null,
      setJob: (job) => set({ job }),

      // Input
      source:         "file",
      setSource:      (source) => set({ source }),
      filePath:       null,
      setFilePath:    (filePath) => set({ filePath }),
      selectedDevice: null,
      setDevice:      (selectedDevice) => set({ selectedDevice }),

      // Recording
      isRecording:  false,
      setRecording: (isRecording) => set({ isRecording }),

      // Settings
      settings:    DEFAULT_SETTINGS,
      setSettings: (patch) =>
        set((s) => ({ settings: { ...s.settings, ...patch } })),

      // Diagnostic logs
      diagLogs:      [],
      addDiagLog:    (log) => set((s) => ({ diagLogs: [...s.diagLogs, log] })),
      clearDiagLogs: () => set({ diagLogs: [] }),

      // UI
      settingsOpen:    false,
      toggleSettings:  () => set((s) => ({ settingsOpen: !s.settingsOpen })),
      exportOpen:      false,
      toggleExport:    () => set((s) => ({ exportOpen: !s.exportOpen })),
      diagOpen:        false,
      toggleDiag:      () => set((s) => ({ diagOpen: !s.diagOpen })),
      progress:        0,
      setProgress:     (progress) => set({ progress }),
    }),
    {
      name:    "transcriber-settings",
      storage: createJSONStorage(() => localStorage),
      // Only persist user settings — everything else resets on launch
      partialize: (state) => ({ settings: state.settings }),
      // Merge persisted settings with DEFAULT_SETTINGS so new keys added
      // in future app versions get their defaults rather than being undefined
      merge: (persisted: unknown, current) => ({
        ...current,
        settings: {
          ...DEFAULT_SETTINGS,
          ...((persisted as { settings?: Partial<Settings> })?.settings ?? {}),
        },
      }),
    }
  )
);
