import { MicIcon, FileAudioIcon, RadioIcon } from "lucide-react";
import { useBackendReady } from "../../hooks/useBackendReady";

export function EmptyState() {
  const backendState = useBackendReady();

  if (backendState === "connecting") {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-4 text-center px-8 select-none">
        <div className="relative w-16 h-16">
          <div className="absolute inset-0 rounded-full border-2 border-accent/30 animate-spin border-t-accent" />
        </div>
        <div className="space-y-1">
          <p className="text-slate-300 font-medium text-base">Starting backend…</p>
          <p className="text-slate-500 text-sm">Launching Python server</p>
        </div>
      </div>
    );
  }

  if (backendState === "warming") {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-4 text-center px-8 select-none">
        <div className="relative w-16 h-16">
          <div className="absolute inset-0 rounded-full border-2 border-accent/20" />
          <div className="absolute inset-0 rounded-full border-2 border-accent/60 animate-spin border-t-transparent" />
        </div>
        <div className="space-y-1.5">
          <p className="text-slate-300 font-medium text-base">Loading models…</p>
          <p className="text-slate-500 text-sm max-w-xs">
            Whisper and VAD are warming up in the background.
            You can start transcribing in a moment.
          </p>
        </div>
        {/* Ollama status pill */}
        <div className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface border border-border/50 text-xs text-slate-500">
          <span className="inline-block w-1.5 h-1.5 rounded-full bg-accent animate-pulse" />
          Ollama · qwen2.5:7b
        </div>
      </div>
    );
  }

  // ready
  return (
    <div className="flex flex-col items-center justify-center h-full gap-6 text-center px-8 select-none">
      {/* Animated ring */}
      <div className="relative w-20 h-20">
        <div className="absolute inset-0 rounded-full border-2 border-accent/20 animate-ping" />
        <div className="absolute inset-2 rounded-full border-2 border-accent/30" />
        <div className="absolute inset-4 rounded-full bg-accent/10 flex items-center justify-center">
          <MicIcon className="w-5 h-5 text-accent" />
        </div>
      </div>

      <div className="space-y-1.5">
        <p className="text-slate-300 font-medium text-base">Ready to transcribe</p>
        <p className="text-slate-500 text-sm max-w-xs">
          Select an audio file, connect a microphone, or capture system audio
        </p>
      </div>

      <div className="flex gap-6 text-slate-600">
        <div className="flex flex-col items-center gap-1.5">
          <FileAudioIcon className="w-5 h-5" />
          <span className="text-xs">File</span>
        </div>
        <div className="flex flex-col items-center gap-1.5">
          <MicIcon className="w-5 h-5" />
          <span className="text-xs">Microphone</span>
        </div>
        <div className="flex flex-col items-center gap-1.5">
          <RadioIcon className="w-5 h-5" />
          <span className="text-xs">Loopback</span>
        </div>
      </div>
    </div>
  );
}
