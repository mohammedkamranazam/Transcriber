import { useEffect, useRef, useState } from "react";
import { SearchIcon, XIcon } from "lucide-react";
import { useStore } from "../../store/transcriptStore";
import { SegmentItem } from "./SegmentItem";
import { EmptyState } from "./EmptyState";
import { ProgressBar } from "../ui/ProgressBar";
import { WaveformViz } from "./WaveformViz";

interface TranscriptPanelProps {
  liveStream: MediaStream | null;
}

export function TranscriptPanel({ liveStream }: TranscriptPanelProps) {
  const segments     = useStore((s) => s.segments);
  const liveSegments = useStore((s) => s.liveSegments);
  const liveText     = useStore((s) => s.liveText);
  const job          = useStore((s) => s.job);
  const progress     = useStore((s) => s.progress);
  const isRecording  = useStore((s) => s.isRecording);
  const source       = useStore((s) => s.source);
  const bottomRef    = useRef<HTMLDivElement | null>(null);
  const searchRef    = useRef<HTMLInputElement | null>(null);

  const [query, setQuery] = useState("");

  const isLiveMode  = source === "mic" || source === "loopback";
  const displaySegs = isLiveMode ? liveSegments : segments;

  const filteredSegs = query.trim()
    ? displaySegs.filter((s) => s.text.toLowerCase().includes(query.toLowerCase()))
    : displaySegs;

  // Auto-scroll to bottom only when not searching
  useEffect(() => {
    if (!query) bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [displaySegs.length, liveText, query]);

  // Cmd/Ctrl+F to focus search
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "f" && displaySegs.length > 0) {
        e.preventDefault();
        searchRef.current?.focus();
      }
      if (e.key === "Escape" && query) {
        setQuery("");
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [displaySegs.length, query]);

  const isProcessing = job?.status === "processing" || job?.status === "queued";
  const hasError     = job?.status === "error";
  const isFlushing   = isLiveMode && isProcessing && !isRecording;

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* "Processing buffered audio" banner — live mode after stop */}
      {isFlushing && (
        <div className="px-4 pt-3 pb-1 flex-shrink-0">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-xs text-slate-400 flex items-center gap-1.5">
              <span className="inline-block w-1.5 h-1.5 rounded-full bg-accent animate-pulse" />
              Processing recorded audio…
            </span>
            {progress > 0 && (
              <span className="text-xs text-slate-500 tabular-nums">{Math.round(progress * 100)}%</span>
            )}
          </div>
          {progress > 0 && <ProgressBar value={progress} />}
        </div>
      )}
      {/* Progress bar — file transcription only */}
      {isProcessing && !isRecording && !isLiveMode && (
        <div className="px-4 pt-3 pb-1 flex-shrink-0">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-xs text-slate-500">Transcribing…</span>
            <span className="text-xs text-slate-500 tabular-nums">{Math.round(progress * 100)}%</span>
          </div>
          <ProgressBar value={progress} />
        </div>
      )}

      {/* Error banner */}
      {hasError && (
        <div className="mx-4 mt-3 px-3 py-2 rounded-lg bg-red-900/20 border border-red-700/30 text-red-400 text-xs flex-shrink-0">
          Error: {job?.error || "Unknown error"}
        </div>
      )}

      {/* Waveform — live recording only */}
      {isLiveMode && isRecording && (
        <div className="px-4 pt-3 pb-1 flex-shrink-0">
          <WaveformViz stream={liveStream} isActive={isRecording} />
        </div>
      )}

      {/* Search bar — shown when there are segments */}
      {displaySegs.length > 0 && (
        <div className="px-4 pt-3 pb-2 flex-shrink-0">
          <div className="relative flex items-center">
            <SearchIcon className="absolute left-2.5 w-3.5 h-3.5 text-slate-500 pointer-events-none" />
            <input
              ref={searchRef}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search transcript…"
              className="w-full bg-surface-raised border border-border/60 rounded-lg pl-8 pr-8 py-1.5 text-xs text-slate-300 placeholder:text-slate-600 focus:outline-none focus:ring-1 focus:ring-accent"
            />
            {query && (
              <button
                type="button"
                title="Clear search"
                onClick={() => setQuery("")}
                className="absolute right-2.5 text-slate-500 hover:text-slate-300"
              >
                <XIcon className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          {query && (
            <p className="mt-1 text-[11px] text-slate-600 tabular-nums">
              {filteredSegs.length} of {displaySegs.length} segments match
            </p>
          )}
        </div>
      )}

      {/* Content area */}
      <div className="flex-1 overflow-y-auto px-4 pb-4 scroll-smooth">
        {filteredSegs.length === 0 && !isProcessing ? (
          query ? (
            <p className="text-xs text-slate-600 text-center mt-8">No segments match "{query}"</p>
          ) : (
            <EmptyState />
          )
        ) : (
          <div className="space-y-2">
            {filteredSegs.map((seg, i) => (
              <SegmentItem
                key={seg.id}
                segment={seg}
                isLast={!query && i === filteredSegs.length - 1}
                isLive={isLiveMode}
                highlight={query}
              />
            ))}
            {/* Blinking cursor at end while recording */}
            {isLiveMode && isRecording && filteredSegs.length > 0 && !query && (
              <span className="inline-block w-0.5 h-4 bg-accent ml-1 align-middle animate-pulse" />
            )}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Footer */}
      {displaySegs.length > 0 && (
        <div className="flex-shrink-0 px-4 py-2 border-t border-border/50 flex items-center justify-between">
          <span className="text-xs text-slate-600">
            {`${displaySegs.length} segment${displaySegs.length !== 1 ? "s" : ""}`}
          </span>
          <div className="flex gap-3 text-[11px] text-slate-600">
            {["en", "ar", "ur"].map((lang) => {
              const count = displaySegs.filter((s) => s.language === lang).length;
              return count > 0 ? <span key={lang}>{lang.toUpperCase()} {count}</span> : null;
            })}
          </div>
        </div>
      )}
    </div>
  );
}
