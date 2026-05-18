import { useEffect, useRef } from "react";
import { useStore } from "../../store/transcriptStore";
import type { DiagLog, LogLevel } from "../../types";

const LEVEL_STYLES: Record<LogLevel, string> = {
  DEBUG:   "text-zinc-500",
  INFO:    "text-slate-300",
  WARNING: "text-amber-400",
  ERROR:   "text-red-400",
};

const LEVEL_BADGE: Record<LogLevel, string> = {
  DEBUG:   "bg-zinc-700 text-zinc-400",
  INFO:    "bg-slate-700 text-slate-300",
  WARNING: "bg-amber-900/60 text-amber-400",
  ERROR:   "bg-red-900/60 text-red-400",
};

function shortLogger(name: string): string {
  // "src.transcription.mlx_engine" → "mlx_engine"
  const parts = name.split(".");
  return parts[parts.length - 1];
}

function fmtTs(ts: string | number): string {
  const d = typeof ts === "number" ? new Date(ts * 1000) : new Date(ts);
  return d.toLocaleTimeString("en-US", { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function LogRow({ log }: { log: DiagLog }) {
  return (
    <div className={`flex gap-2 py-0.5 text-xs font-mono leading-5 ${LEVEL_STYLES[log.level]}`}>
      <span className="shrink-0 text-zinc-600">{fmtTs(log.ts)}</span>
      <span className={`shrink-0 rounded px-1 text-[10px] font-semibold uppercase tracking-wide ${LEVEL_BADGE[log.level]}`}>
        {log.level}
      </span>
      <span className="shrink-0 text-zinc-600">[{shortLogger(log.logger)}]</span>
      <span className="break-all whitespace-pre-wrap">{log.message}</span>
    </div>
  );
}

export function DiagPanel() {
  const { diagLogs, diagOpen, toggleDiag, clearDiagLogs } = useStore((s) => ({
    diagLogs:     s.diagLogs,
    diagOpen:     s.diagOpen,
    toggleDiag:   s.toggleDiag,
    clearDiagLogs: s.clearDiagLogs,
  }));

  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (diagOpen) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [diagLogs, diagOpen]);

  const copyAll = () => {
    const text = diagLogs
      .map((l) => `${fmtTs(l.ts)} [${l.level}] [${shortLogger(l.logger)}] ${l.message}`)
      .join("\n");
    window.transcriber.copyToClipboard(text);
  };

  if (!diagOpen) return null;

  return (
    <div className="flex flex-col w-96 min-w-[24rem] border-l border-zinc-800 bg-zinc-950 h-full overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-zinc-800 shrink-0">
        <span className="text-xs font-semibold text-zinc-300 uppercase tracking-wider">
          Diagnostic Console
          {diagLogs.length > 0 && (
            <span className="ml-2 text-zinc-500 font-normal normal-case tracking-normal">
              {diagLogs.length} entries
            </span>
          )}
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={copyAll}
            disabled={diagLogs.length === 0}
            title="Copy all logs"
            className="px-2 py-1 text-xs rounded text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
          >
            Copy All
          </button>
          <button
            type="button"
            onClick={clearDiagLogs}
            disabled={diagLogs.length === 0}
            title="Clear logs"
            className="px-2 py-1 text-xs rounded text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
          >
            Clear
          </button>
          <button
            type="button"
            onClick={toggleDiag}
            title="Close"
            className="ml-1 px-1.5 py-1 rounded text-zinc-500 hover:text-zinc-100 hover:bg-zinc-800 transition-colors"
          >
            ✕
          </button>
        </div>
      </div>

      {/* Log entries */}
      <div className="flex-1 overflow-y-auto px-3 py-2 space-y-0.5">
        {diagLogs.length === 0 ? (
          <p className="text-xs text-zinc-600 mt-4 text-center">
            No logs yet — start a transcription session
          </p>
        ) : (
          diagLogs.map((log, i) => <LogRow key={i} log={log} />)
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
