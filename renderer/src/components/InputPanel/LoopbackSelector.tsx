import { useState } from "react";
import { RadioIcon, RefreshCwIcon, AlertCircleIcon, CheckCircle2Icon, ChevronDownIcon, ChevronUpIcon } from "lucide-react";
import { Button } from "../ui/Button";
import { useDevices } from "../../hooks/useDevices";
import { useStore } from "../../store/transcriptStore";

const isMac = typeof window !== "undefined" &&
  typeof window.transcriber !== "undefined" &&
  window.transcriber.platform === "darwin";

function Step({ n, label }: { n: number; label: React.ReactNode }) {
  return (
    <div className="flex gap-2">
      <span className="shrink-0 w-4 h-4 rounded-full bg-amber-700/50 text-amber-300 flex items-center justify-center text-[10px] font-bold mt-0.5">
        {n}
      </span>
      <span>{label}</span>
    </div>
  );
}

function BlackHoleGuide({ onRefresh }: { onRefresh: () => void }) {
  const [showTrouble, setShowTrouble] = useState(false);

  return (
    <div className="rounded-lg border border-amber-700/40 bg-amber-900/10 p-3 space-y-2.5">
      <div className="flex items-center gap-2">
        <AlertCircleIcon className="w-4 h-4 text-amber-400 shrink-0" />
        <span className="text-xs font-semibold text-amber-300">System audio capture requires BlackHole</span>
      </div>

      <p className="text-xs text-amber-500/90 leading-relaxed">
        BlackHole is a free virtual audio driver that lets the app listen to your Mac's system audio
        (meetings, videos, streams). It takes ~2 minutes to install.
      </p>

      <div className="text-xs text-amber-400/90 space-y-1.5">
        <Step n={1} label={
          <>
            Download BlackHole 2ch from{" "}
            <a
              href="https://existential.audio/blackhole/"
              target="_blank"
              rel="noopener noreferrer"
              className="underline hover:text-amber-200"
            >
              existential.audio/blackhole
            </a>
            {" "}(free, enter $0)
          </>
        } />
        <Step n={2} label="Run the installer — you'll be prompted for your Mac password." />
        <Step n={3} label={
          <>
            Open <strong>Audio MIDI Setup</strong> (Spotlight → "Audio MIDI Setup"). Click{" "}
            <strong>+</strong> → <em>Create Multi-Output Device</em>. Check both your speakers
            and <em>BlackHole 2ch</em>.
          </>
        } />
        <Step n={4} label={
          <>
            In <strong>System Settings → Sound → Output</strong>, select the{" "}
            <em>Multi-Output Device</em>. Your speakers still play; the app now captures audio too.
          </>
        } />
        <Step n={5} label={
          <span className="flex items-center gap-1.5">
            Click <strong>Refresh</strong> below — BlackHole 2ch appears as a loopback device.
            <button
              type="button"
              onClick={onRefresh}
              className="ml-1 text-amber-300 hover:text-amber-100 underline"
            >
              Refresh now
            </button>
          </span>
        } />
      </div>

      {/* Troubleshooting collapsible */}
      <button
        type="button"
        onClick={() => setShowTrouble((v) => !v)}
        className="flex items-center gap-1 text-[11px] text-amber-600 hover:text-amber-400 transition-colors mt-1"
      >
        {showTrouble ? <ChevronUpIcon className="w-3 h-3" /> : <ChevronDownIcon className="w-3 h-3" />}
        Already installed but not showing?
      </button>

      {showTrouble && (
        <div className="text-xs text-amber-600/80 space-y-1 border-t border-amber-700/30 pt-2">
          <p>• System Settings → Privacy &amp; Security → scroll down → allow BlackHole if blocked.</p>
          <p>• Open Terminal and run:</p>
          <code className="block bg-black/30 px-2 py-1 rounded text-amber-400 text-[11px]">
            sudo killall coreaudiod
          </code>
          <p>then refresh the device list.</p>
        </div>
      )}
    </div>
  );
}

interface LoopbackSelectorProps {
  liveStart: (deviceId?: string) => Promise<void>;
  liveStop:  () => void;
}

export function LoopbackSelector({ liveStart, liveStop }: LoopbackSelectorProps) {
  const { data: devices, isLoading, refetch } = useDevices();
  const loopbacks = devices?.filter((d) => d.type === "loopback") ?? [];

  const { selectedDevice, setDevice, isRecording, clearSegments } = useStore((s) => ({
    selectedDevice: s.selectedDevice,
    setDevice:      s.setDevice,
    isRecording:    s.isRecording,
    clearSegments:  s.clearSegments,
  }));

  const toggleRecord = async () => {
    if (isRecording) {
      liveStop();
    } else {
      clearSegments();
      await liveStart(selectedDevice?.id ?? undefined);
    }
  };

  return (
    <div className="space-y-3">

      {/* macOS install guide — shown when no loopback found */}
      {isMac && !isLoading && loopbacks.length === 0 && (
        <BlackHoleGuide onRefresh={refetch} />
      )}

      {/* Device picker */}
      <div className="space-y-1">
        <div className="flex items-center justify-between">
          <label className="text-xs text-slate-500 uppercase tracking-wider">System Audio</label>
          <button
            type="button"
            onClick={() => refetch()}
            className="text-slate-600 hover:text-slate-400 transition-colors"
            title="Refresh device list"
          >
            <RefreshCwIcon className="w-3.5 h-3.5" />
          </button>
        </div>

        {isLoading ? (
          <div className="text-xs text-slate-600 py-2">Detecting devices…</div>
        ) : loopbacks.length === 0 ? (
          <div className="text-xs text-slate-600 py-2">
            {isMac ? "No loopback device found — see setup above" : "No loopback devices found"}
          </div>
        ) : (
          <>
            <div className="flex items-center gap-1.5 mb-1">
              <CheckCircle2Icon className="w-3.5 h-3.5 text-emerald-500" />
              <span className="text-xs text-emerald-400">Loopback device ready</span>
            </div>
            <select
              aria-label="Select loopback device"
              className="w-full bg-surface border border-border/60 rounded-lg px-3 py-2 text-sm text-slate-300 focus:outline-none focus:ring-1 focus:ring-accent"
              value={selectedDevice?.id ?? ""}
              onChange={(e) => {
                const d = loopbacks.find((l) => l.id === e.target.value) ?? null;
                setDevice(d);
              }}
            >
              <option value="">Select loopback device…</option>
              {loopbacks.map((l) => (
                <option key={l.id} value={l.id}>{l.name}</option>
              ))}
            </select>
          </>
        )}
      </div>

      <Button
        onClick={toggleRecord}
        disabled={!selectedDevice}
        variant={isRecording ? "danger" : "primary"}
        className="w-full"
        size="lg"
        icon={<RadioIcon className="w-4 h-4" />}
      >
        {isRecording ? "Stop Capture" : "Start Capture"}
      </Button>

      {isRecording && (
        <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-red-900/20 border border-red-700/30">
          <span className="w-2 h-2 rounded-full bg-red-500 animate-pulse" />
          <span className="text-xs text-red-400">Capturing system audio…</span>
        </div>
      )}
    </div>
  );
}
