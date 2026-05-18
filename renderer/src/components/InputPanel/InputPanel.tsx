import { clsx } from "clsx";
import { FileAudioIcon, MicIcon, RadioIcon } from "lucide-react";
import { useStore } from "../../store/transcriptStore";
import { FileDropZone } from "./FileDropZone";
import { MicSelector } from "./MicSelector";
import { LoopbackSelector } from "./LoopbackSelector";
import type { InputSource } from "../../types";

interface InputPanelProps {
  liveStart: (deviceId?: string) => Promise<void>;
  liveStop: () => void;
}

const TABS: { id: InputSource; label: string; icon: React.ReactNode }[] = [
  { id: "file",     label: "File",       icon: <FileAudioIcon className="w-4 h-4" /> },
  { id: "mic",      label: "Mic",        icon: <MicIcon className="w-4 h-4" /> },
  { id: "loopback", label: "System",     icon: <RadioIcon className="w-4 h-4" /> },
];

export function InputPanel({ liveStart, liveStop }: InputPanelProps) {
  const { source, setSource } = useStore((s) => ({ source: s.source, setSource: s.setSource }));

  return (
    <div className="flex flex-col gap-4">
      {/* Source tabs */}
      <div className="flex rounded-xl bg-surface/80 border border-border/50 p-1 gap-1">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setSource(tab.id)}
            className={clsx(
              "flex-1 flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-medium transition-all duration-150",
              source === tab.id
                ? "bg-accent text-white shadow-sm"
                : "text-slate-500 hover:text-slate-300",
            )}
          >
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      {/* Panel content */}
      {source === "file"     && <FileDropZone />}
      {source === "mic"      && <MicSelector liveStart={liveStart} liveStop={liveStop} />}
      {source === "loopback" && <LoopbackSelector liveStart={liveStart} liveStop={liveStop} />}
    </div>
  );
}
