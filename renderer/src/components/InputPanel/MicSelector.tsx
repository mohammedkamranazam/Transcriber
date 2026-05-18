import { useState } from "react";
import { MicIcon, MicOffIcon, RefreshCwIcon } from "lucide-react";
import { clsx } from "clsx";
import { Button } from "../ui/Button";
import { useStore } from "../../store/transcriptStore";
import { useBrowserMics } from "../../hooks/useBrowserDevices";

interface MicSelectorProps {
  liveStart: (deviceId?: string) => Promise<void>;
  liveStop: () => void;
}

export function MicSelector({ liveStart, liveStop }: MicSelectorProps) {
  const { mics, isLoading, refetch } = useBrowserMics();
  const [selectedId, setSelectedId] = useState<string>("");

  const { isRecording, clearSegments } = useStore((s) => ({
    isRecording:   s.isRecording,
    clearSegments: s.clearSegments,
  }));

  const canRecord = mics.length > 0;
  const activeDeviceId = selectedId || mics[0]?.deviceId || "";

  const toggleRecord = async () => {
    if (isRecording) {
      liveStop();
    } else {
      clearSegments();
      await liveStart(activeDeviceId || undefined);
    }
  };

  return (
    <div className="space-y-3">
      {/* Device picker */}
      <div className="space-y-1">
        <div className="flex items-center justify-between">
          <label className="text-xs text-slate-500 uppercase tracking-wider">Microphone</label>
          <button
            onClick={() => refetch()}
            className="text-slate-600 hover:text-slate-400 transition-colors"
            title="Refresh device list"
          >
            <RefreshCwIcon className="w-3.5 h-3.5" />
          </button>
        </div>

        {isLoading ? (
          <div className="text-xs text-slate-600 py-2">Detecting devices…</div>
        ) : mics.length === 0 ? (
          <div className="text-xs text-slate-600 py-2">No microphones detected</div>
        ) : (
          <select
            aria-label="Select microphone"
            className="w-full bg-surface border border-border/60 rounded-lg px-3 py-2 text-sm text-slate-300 focus:outline-none focus:ring-1 focus:ring-accent"
            value={selectedId || mics[0]?.deviceId || ""}
            onChange={(e) => setSelectedId(e.target.value)}
          >
            {mics.map((m) => (
              <option key={m.deviceId} value={m.deviceId}>{m.label}</option>
            ))}
          </select>
        )}
      </div>

      {/* Record button */}
      <Button
        onClick={toggleRecord}
        disabled={!canRecord}
        variant={isRecording ? "danger" : "primary"}
        className={clsx("w-full", isRecording && "animate-pulse-slow")}
        size="lg"
        icon={isRecording ? <MicOffIcon className="w-4 h-4" /> : <MicIcon className="w-4 h-4" />}
      >
        {isRecording ? "Stop Recording" : "Start Recording"}
      </Button>

      {/* Live indicator */}
      {isRecording && (
        <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-red-900/20 border border-red-700/30">
          <span className="w-2 h-2 rounded-full bg-red-500 animate-pulse" />
          <span className="text-xs text-red-400">Listening — speak now</span>
        </div>
      )}
    </div>
  );
}
