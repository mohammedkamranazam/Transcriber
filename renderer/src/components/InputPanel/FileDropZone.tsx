import { useCallback, useState } from "react";
import { FileAudioIcon, UploadIcon } from "lucide-react";
import { clsx } from "clsx";
import { Button } from "../ui/Button";
import { useStore } from "../../store/transcriptStore";
import { useTranscription } from "../../hooks/useTranscription";

export function FileDropZone() {
  const { filePath, setFilePath, job, clearSegments } = useStore((s) => ({
    filePath: s.filePath, setFilePath: s.setFilePath,
    job: s.job, clearSegments: s.clearSegments,
  }));
  const { transcribeFile } = useTranscription();
  const [dragging, setDragging] = useState(false);

  const isRunning = job?.status === "processing" || job?.status === "queued";

  const openFile = useCallback(async () => {
    const path = await window.transcriber.openFile();
    if (path) {
      setFilePath(path);
      clearSegments();
    }
  }, [setFilePath, clearSegments]);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) {
      setFilePath((file as File & { path?: string }).path ?? file.name);
      clearSegments();
    }
  }, [setFilePath, clearSegments]);

  const start = () => {
    if (filePath) transcribeFile(filePath);
  };

  const fileName = filePath ? filePath.split(/[/\\]/).pop() : null;

  return (
    <div className="space-y-3">
      {/* Drop zone */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        onClick={openFile}
        className={clsx(
          "relative cursor-pointer rounded-xl border-2 border-dashed transition-colors duration-150",
          "flex flex-col items-center justify-center gap-2 py-8 px-4 text-center",
          dragging
            ? "border-accent bg-accent/10 scale-[1.01]"
            : "border-border/60 hover:border-border bg-surface/50 hover:bg-surface",
        )}
      >
        <UploadIcon className="w-7 h-7 text-slate-500" />
        <p className="text-sm text-slate-400">Drop audio file here</p>
        <p className="text-xs text-slate-600">or click to browse</p>
        <p className="text-[10px] text-slate-700 mt-1">
          mp3 · wav · m4a · mp4 · flac · ogg · webm
        </p>
      </div>

      {/* Selected file */}
      {fileName && (
        <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-surface border border-border/60">
          <FileAudioIcon className="w-4 h-4 text-accent flex-shrink-0" />
          <span className="text-xs text-slate-300 truncate flex-1">{fileName}</span>
        </div>
      )}

      {/* Transcribe button */}
      <Button
        onClick={start}
        disabled={!filePath || isRunning}
        loading={isRunning}
        className="w-full"
        size="lg"
      >
        {isRunning ? "Transcribing…" : "Transcribe"}
      </Button>
    </div>
  );
}
