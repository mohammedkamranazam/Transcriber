import { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { CheckIcon, ClipboardIcon, DownloadIcon, X } from "lucide-react";
import { useStore } from "../../store/transcriptStore";
import { exportTranscript } from "../../api/client";
import { Button } from "../ui/Button";
import type { ExportFormat } from "../../types";

const FORMATS: { id: ExportFormat; label: string; ext: string; desc: string }[] = [
  { id: "txt",  label: "Plain Text", ext: "txt",  desc: "Simple readable text" },
  { id: "srt",  label: "SRT",        ext: "srt",  desc: "SubRip subtitles" },
  { id: "vtt",  label: "VTT",        ext: "vtt",  desc: "WebVTT subtitles" },
  { id: "json", label: "JSON",       ext: "json", desc: "Full segment data" },
];

export function ExportModal() {
  const { exportOpen, toggleExport, segments, liveSegments, liveText } = useStore((s) => ({
    exportOpen: s.exportOpen, toggleExport: s.toggleExport,
    segments: s.segments, liveSegments: s.liveSegments, liveText: s.liveText,
  }));

  // Use liveSegments (timestamped) if available, otherwise fall back to liveText blob
  const activeSegs = segments.length > 0 ? segments : liveSegments;
  const isLiveOnly = activeSegs.length === 0 && liveText.trim().length > 0;

  const [format,   setFormat]   = useState<ExportFormat>("txt");
  const [showTs,   setShowTs]   = useState(true);
  const [showLang, setShowLang] = useState(true);
  const [loading,  setLoading]  = useState(false);
  const [copied,   setCopied]   = useState(false);

  async function buildContent(): Promise<string> {
    if (isLiveOnly) {
      if (format === "json") return JSON.stringify([{ id: 1, text: liveText.trim(), language: "auto" }], null, 2);
      if (format === "srt")  return `1\n00:00:00,000 --> 00:00:00,000\n${liveText.trim()}\n`;
      if (format === "vtt")  return `WEBVTT\n\n00:00:00.000 --> 00:00:00.000\n${liveText.trim()}\n`;
      return liveText.trim();
    }
    const result = await exportTranscript({ segments: activeSegs, format, show_timestamps: showTs, show_lang: showLang });
    return typeof result.content === "string"
      ? result.content
      : JSON.stringify(result.content, null, 2);
  }

  const hasContent = activeSegs.length > 0 || liveText.trim().length > 0;

  async function doExport() {
    if (!hasContent) return;
    setLoading(true);
    try {
      const content = await buildContent();
      const fmtInfo = FORMATS.find((f) => f.id === format)!;
      const defaultName = `transcript.${fmtInfo.ext}`;

      if (typeof window.transcriber !== "undefined") {
        const savePath = await window.transcriber.saveFile(defaultName, [
          { name: fmtInfo.label, extensions: [fmtInfo.ext] },
        ]);
        if (savePath) await window.transcriber.writeFile(savePath, content);
      } else {
        const blob = new Blob([content], { type: "text/plain" });
        const a    = document.createElement("a");
        a.href     = URL.createObjectURL(blob);
        a.download = defaultName;
        a.click();
      }
      toggleExport();
    } catch (e) {
      console.error("Export failed:", e);
    } finally {
      setLoading(false);
    }
  }

  async function doCopy() {
    if (!hasContent) return;
    try {
      const content = await buildContent();
      window.transcriber.copyToClipboard(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (e) {
      console.error("Copy failed:", e);
    }
  }

  return (
    <AnimatePresence>
      {exportOpen && (
        <>
          <motion.div
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/50 z-30"
            onClick={toggleExport}
          />
          <motion.div
            initial={{ opacity: 0, scale: 0.95, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.95, y: 10 }}
            transition={{ type: "spring", stiffness: 400, damping: 30 }}
            className="fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-96 bg-[#111827] rounded-2xl border border-border shadow-2xl z-40 p-6"
          >
            <div className="flex items-center justify-between mb-5">
              <h2 className="font-semibold text-slate-200">Export Transcript</h2>
              <button type="button" title="Close" onClick={toggleExport} className="text-slate-500 hover:text-slate-300">
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Format selection */}
            <div className="grid grid-cols-2 gap-2 mb-5">
              {FORMATS.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setFormat(f.id)}
                  className={`rounded-xl p-3 text-left border transition-all ${
                    format === f.id
                      ? "border-accent bg-accent/10 text-accent"
                      : "border-border/60 text-slate-400 hover:border-border hover:text-slate-200"
                  }`}
                >
                  <div className="font-medium text-sm">{f.label}</div>
                  <div className="text-[11px] opacity-70 mt-0.5">{f.desc}</div>
                </button>
              ))}
            </div>

            {/* Options — show when we have proper segments (file or live) */}
            {format !== "json" && activeSegs.length > 0 && (
              <div className="space-y-2.5 mb-5 pb-5 border-b border-border/50">
                {[
                  { label: "Include timestamps",     value: showTs,   set: setShowTs },
                  { label: "Include language labels", value: showLang, set: setShowLang },
                ].map(({ label, value, set }) => (
                  <label key={label} className="flex items-center justify-between cursor-pointer">
                    <span className="text-sm text-slate-300">{label}</span>
                    <button
                      type="button"
                      onClick={() => set(!value)}
                      className={`w-9 h-5 rounded-full transition-colors duration-200 relative ${value ? "bg-accent" : "bg-slate-700"}`}
                    >
                      <span className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full bg-white shadow transition-transform duration-200 ${value ? "translate-x-4" : ""}`} />
                    </button>
                  </label>
                ))}
              </div>
            )}

            <div className="flex items-center justify-between gap-2">
              <span className="text-xs text-slate-600">
                {isLiveOnly
                  ? `${liveText.trim().split(/\s+/).filter(Boolean).length} words`
                  : `${activeSegs.length} segment${activeSegs.length !== 1 ? "s" : ""}`}
              </span>
              <div className="flex items-center gap-2">
                <Button
                  variant="ghost"
                  onClick={doCopy}
                  disabled={!hasContent}
                  icon={copied
                    ? <CheckIcon className="w-4 h-4 text-green-400" />
                    : <ClipboardIcon className="w-4 h-4" />}
                >
                  {copied ? "Copied!" : "Copy"}
                </Button>
                <Button
                  onClick={doExport}
                  disabled={!hasContent}
                  loading={loading}
                  icon={<DownloadIcon className="w-4 h-4" />}
                >
                  Save
                </Button>
              </div>
            </div>
          </motion.div>
        </>
      )}
    </AnimatePresence>
  );
}
