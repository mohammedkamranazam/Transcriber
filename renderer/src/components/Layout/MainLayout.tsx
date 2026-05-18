import { useCallback, useEffect, useState } from "react";
import { DownloadIcon, Settings2Icon, TerminalIcon, Trash2Icon } from "lucide-react";
import { useStore } from "../../store/transcriptStore";
import { InputPanel } from "../InputPanel/InputPanel";
import { TranscriptPanel } from "../TranscriptPanel/TranscriptPanel";
import { SettingsPanel } from "../SettingsPanel/SettingsPanel";
import { ExportModal } from "../ExportPanel/ExportModal";
import { DiagPanel } from "../DiagPanel/DiagPanel";
import { StatusBar } from "./StatusBar";
import { Button } from "../ui/Button";
import { useLiveTranscription } from "../../hooks/useLiveTranscription";
import { useAutoSave } from "../../hooks/useAutoSave";
import type { Segment } from "../../types";

export function MainLayout() {
  const { toggleSettings, toggleExport, toggleDiag, diagOpen, clearSegments, clearLive, segments, liveSegments, liveText, job } = useStore((s) => ({
    toggleSettings: s.toggleSettings, toggleExport: s.toggleExport,
    toggleDiag: s.toggleDiag, diagOpen: s.diagOpen,
    clearSegments: s.clearSegments, clearLive: s.clearLive,
    segments: s.segments, liveSegments: s.liveSegments, liveText: s.liveText, job: s.job,
  }));

  const { start, stop, liveStream } = useLiveTranscription();

  const setSegments = useStore((s) => s.setSegments);
  const [restorable, setRestorable] = useState<{ savedAt: string; segments: Segment[] } | null>(null);

  const onRestoreAvailable = useCallback((session: { savedAt: string; segments: Segment[] }) => {
    setRestorable(session);
  }, []);
  useAutoSave(onRestoreAvailable);

  function restoreSession() {
    if (!restorable) return;
    setSegments(restorable.segments);
    setRestorable(null);
  }

  const { source, isRecording, clearSegments: clearSegs } = useStore((s) => ({
    source:        s.source,
    isRecording:   s.isRecording,
    clearSegments: s.clearSegments,
  }));

  // Cmd+R (Mac) / Ctrl+R (Win/Linux) — toggle recording when in live mode
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "r") {
        const isLiveSource = source === "mic" || source === "loopback";
        if (!isLiveSource) return;
        // Don't intercept if focus is inside an input/textarea
        const tag = (e.target as HTMLElement).tagName;
        if (tag === "INPUT" || tag === "TEXTAREA") return;
        e.preventDefault();
        if (isRecording) {
          stop();
        } else {
          clearSegs();
          void start();
        }
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [source, isRecording, start, stop, clearSegs]);

  const hasContent   = segments.length > 0 || liveSegments.length > 0 || liveText.trim().length > 0;
  const isProcessing = job?.status === "processing" || job?.status === "queued";

  return (
    <div className="flex h-screen bg-base text-slate-100 overflow-hidden">

      {/* ── Left sidebar ─────────────────────────────────────────── */}
      <aside className="w-64 flex-shrink-0 border-r border-border flex flex-col bg-surface/50">
        {/* macOS traffic-light spacer — drag region, no content */}
        {window.transcriber?.platform === "darwin" && (
          <div className="drag flex-shrink-0 h-12 border-b border-border/60" />
        )}

        {/* Logo */}
        <div className="drag flex-shrink-0 border-b border-border/60 select-none flex items-center gap-2 px-5 py-4">
          <div className="w-7 h-7 rounded-lg bg-accent/20 border border-accent/30 flex items-center justify-center">
            <span className="text-accent text-sm font-bold">T</span>
          </div>
          <div>
            <p className="font-semibold text-slate-200 text-sm leading-none">Transcriber</p>
            <p className="text-[10px] text-slate-600 mt-0.5">Multilingual · Offline</p>
          </div>
        </div>

        {/* Input controls */}
        <div className="flex-1 overflow-y-auto px-4 py-4">
          <InputPanel liveStart={start} liveStop={stop} />
        </div>

        {/* Sidebar footer */}
        <div className="px-4 pb-4 border-t border-border/50 pt-3 space-y-2">
          {hasContent && (
            <Button
              variant="ghost"
              size="sm"
              className="w-full justify-start text-slate-500 hover:text-red-400"
              icon={<Trash2Icon className="w-4 h-4" />}
              onClick={() => { clearSegments(); clearLive(); }}
              disabled={isProcessing}
            >
              Clear session
            </Button>
          )}
          <div className="text-[10px] text-slate-700 text-center">
            English · Arabic · اردو
          </div>
        </div>
      </aside>

      {/* ── Main content ──────────────────────────────────────────── */}
      <main className="flex-1 flex flex-col min-w-0 overflow-hidden">

        {/* Top bar */}
        <header className="drag flex-shrink-0 h-12 border-b border-border flex items-center px-4 gap-3">
          {/* macOS traffic light spacer */}
          {typeof window.transcriber !== "undefined" && window.transcriber.platform === "darwin" && (
            <div className="w-16 flex-shrink-0" />
          )}

          {/* Status indicator — non-interactive, drag region is fine here */}
          <div className="flex items-center gap-2 flex-1">
            {isProcessing && (
              <span className="flex items-center gap-1.5 text-xs text-amber-400">
                <span className="w-2 h-2 rounded-full bg-amber-400 animate-pulse" />
                Processing…
              </span>
            )}
            {job?.status === "done" && (
              <span className="flex items-center gap-1.5 text-xs text-green-400">
                <span className="w-2 h-2 rounded-full bg-green-400" />
                Done — {(segments.length || liveSegments.length)} segments
              </span>
            )}
            {(source === "mic" || source === "loopback") && !isProcessing && job?.status !== "done" && (
              <span className="text-[10px] text-slate-700 select-none">
                {typeof window.transcriber !== "undefined" && window.transcriber.platform === "darwin" ? "⌘R" : "Ctrl+R"} to record
              </span>
            )}
          </div>

          {/* Action buttons */}
          <div className="no-drag flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              icon={<DownloadIcon className="w-4 h-4" />}
              onClick={toggleExport}
              disabled={!hasContent}
            >
              Export
            </Button>
            <Button
              variant="ghost"
              size="sm"
              icon={<TerminalIcon className={`w-4 h-4 ${diagOpen ? "text-accent" : ""}`} />}
              onClick={toggleDiag}
              title="Diagnostic console"
              className={diagOpen ? "bg-surface-raised" : ""}
            />
            <Button
              variant="ghost"
              size="sm"
              icon={<Settings2Icon className="w-4 h-4" />}
              onClick={toggleSettings}
            />
          </div>
        </header>

        {/* Restore session banner */}
        {restorable && (
          <div className="flex-shrink-0 mx-4 mt-3 px-4 py-2.5 rounded-xl bg-accent/10 border border-accent/30 flex items-center justify-between gap-3">
            <div>
              <p className="text-xs text-accent font-medium">Restore last session?</p>
              <p className="text-[11px] text-slate-500 mt-0.5">
                {restorable.segments.length} segments · saved {new Date(restorable.savedAt).toLocaleTimeString()}
              </p>
            </div>
            <div className="flex items-center gap-2 flex-shrink-0">
              <button
                type="button"
                onClick={restoreSession}
                className="text-xs text-accent hover:text-white font-medium transition-colors"
              >
                Restore
              </button>
              <button
                type="button"
                onClick={() => setRestorable(null)}
                className="text-xs text-slate-600 hover:text-slate-400 transition-colors"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        {/* Transcript + DiagPanel side by side */}
        <div className="flex flex-1 overflow-hidden">
          <div className="flex-1 overflow-hidden">
            <TranscriptPanel liveStream={liveStream} />
          </div>
          <DiagPanel />
        </div>

        <StatusBar />
      </main>

      {/* Panels (slide over) */}
      <SettingsPanel />
      <ExportModal />
    </div>
  );
}
