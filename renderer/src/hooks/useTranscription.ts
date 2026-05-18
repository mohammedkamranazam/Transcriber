/**
 * Hook for file transcription via WebSocket streaming.
 * Streams segments from the Python backend as they are transcribed.
 */
import { useCallback, useRef } from "react";
import { openTranscribeSocket } from "../api/client";
import { useStore } from "../store/transcriptStore";
import type { DiagLog, Segment, WsEvent } from "../types";

export function useTranscription() {
  const wsRef = useRef<WebSocket | null>(null);
  const { setSegments, addSegment, setJob, setProgress, settings, addDiagLog } = useStore();

  const transcribeFile = useCallback(async (filePath: string) => {
    // Close any existing connection
    wsRef.current?.close();
    setSegments([]);
    setProgress(0);
    setJob({ job_id: "", status: "queued", progress: 0, error: null });

    const ws = await openTranscribeSocket();
    wsRef.current = ws;

    ws.onopen = () => {
      ws.send(JSON.stringify({
        type:            "file",
        path:            filePath,
        model:           settings.model,
        beam_size:       settings.beam_size,
        noise_reduction: settings.noise_reduction,
        language_mode:   settings.language_mode,
        domain:          settings.domain,
        diarize:         settings.diarize,
        llm_correction:  settings.llm_correction,
      }));
      setJob({ job_id: "ws", status: "processing", progress: 0, error: null });
    };

    ws.onmessage = (ev) => {
      const event = JSON.parse(ev.data as string) as WsEvent;

      if (event.type === "segment") {
        addSegment(event.payload as unknown as Segment);
      } else if (event.type === "progress") {
        const p = event.payload as { done: number; total: number };
        const pct = p.total > 0 ? p.done / p.total : 0;
        setProgress(pct);
        setJob({ job_id: "ws", status: "processing", progress: pct, error: null });
      } else if (event.type === "done") {
        setJob({ job_id: "ws", status: "done", progress: 1, error: null });
        setProgress(1);
        ws.close();
      } else if (event.type === "error") {
        const msg = (event.payload as { message: string }).message;
        setJob({ job_id: "ws", status: "error", progress: 0, error: msg });
        ws.close();
      } else if (event.type === "log") {
        addDiagLog(event.payload as unknown as DiagLog);
      }
    };

    ws.onerror = () => {
      setJob({ job_id: "ws", status: "error", progress: 0, error: "WebSocket error" });
    };
  }, [settings, addSegment, setJob, setProgress, setSegments]);

  const cancel = useCallback(() => {
    wsRef.current?.close();
    setJob(null);
  }, [setJob]);

  return { transcribeFile, cancel };
}
