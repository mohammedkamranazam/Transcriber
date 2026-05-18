/**
 * Live microphone transcription via WebSocket.
 *
 * Captures mic audio using the Web Audio API, accumulates raw float32 PCM
 * into chunks (~1 s each), base64-encodes them, and sends them to the
 * Python backend over a WebSocket.  Incoming segments are added to the store.
 */
import { useCallback, useRef, useState } from "react";
import { openTranscribeSocket } from "../api/client";
import { useStore } from "../store/transcriptStore";
import type { Segment, WsEvent } from "../types";

const CHUNK_MS   = 1000;   // send a PCM chunk every 1 s
const NATIVE_SR  = 44100;  // AudioContext default; backend resamples to 16 kHz

/** Convert a Float32Array to base64. */
function float32ToBase64(buf: Float32Array): string {
  const bytes = new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

export function useLiveTranscription() {
  const wsRef       = useRef<WebSocket | null>(null);
  const streamRef   = useRef<MediaStream | null>(null);
  const ctxRef      = useRef<AudioContext | null>(null);
  const [liveStream, setLiveStream] = useState<MediaStream | null>(null);
  const processorRef= useRef<ScriptProcessorNode | null>(null);
  const accumRef    = useRef<Float32Array>(new Float32Array(0));

  const { appendLive, addLiveSegment, reviseLiveSegment, setJob, setRecording, setProgress, settings, addDiagLog } = useStore((s) => ({
    appendLive:        s.appendLive,
    addLiveSegment:    s.addLiveSegment,
    reviseLiveSegment: s.reviseLiveSegment,
    setJob:            s.setJob,
    setRecording:      s.setRecording,
    setProgress:       s.setProgress,
    settings:          s.settings,
    addDiagLog:        s.addDiagLog,
  }));

  const stop = useCallback(() => {
    // Stop mic capture immediately so no more audio is sent
    processorRef.current?.disconnect();
    processorRef.current = null;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setLiveStream(null);
    ctxRef.current?.close();
    ctxRef.current = null;

    // Flush any partial accumulated chunk before stopping
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      const remaining = accumRef.current;
      if (remaining.length > 0) {
        wsRef.current.send(JSON.stringify({
          type: "audio_chunk",
          data: float32ToBase64(remaining),
        }));
      }
      accumRef.current = new Float32Array(0);

      // Tell backend to process all queued audio and send "done" when finished
      wsRef.current.send(JSON.stringify({ type: "stop" }));

      // Switch to "flushing" state — show spinner, keep WS open until backend says done
      setRecording(false);
      setProgress(0);
      setJob({ job_id: "live", status: "processing", progress: 0, error: null });
      // Do NOT close the WS — backend will close it after sending "done"
    } else {
      accumRef.current = new Float32Array(0);
      wsRef.current = null;
      setRecording(false);
      setJob(null);
    }
  }, [setRecording, setJob, setProgress]);

  const start = useCallback(async (deviceId?: string) => {
    // Clean up any prior session
    stop();

    setJob({ job_id: "live", status: "processing", progress: 0, error: null });
    setRecording(true);

    // 1. Open WebSocket
    let ws: WebSocket;
    try {
      ws = await openTranscribeSocket();
    } catch {
      setJob({ job_id: "live", status: "error", progress: 0, error: "Cannot connect to backend" });
      setRecording(false);
      return;
    }
    wsRef.current = ws;

    // 2. Handle incoming messages
    ws.onmessage = (ev) => {
      const event = JSON.parse(ev.data as string) as WsEvent;
      if (event.type === "segment") {
        const raw = event.payload as Partial<Segment> & { text?: string; is_revision?: boolean };
        if (raw.text?.trim()) {
          const seg: Segment = {
            id:         raw.id         ?? `live-${Date.now()}-${Math.random()}`,
            start_ms:   raw.start_ms   ?? 0,
            end_ms:     raw.end_ms     ?? 0,
            text:       raw.text.trim(),
            language:   raw.language   ?? "unk",
            sub_type:   raw.sub_type   ?? null,
            confidence: raw.confidence ?? 0,
            speaker:    raw.speaker    ?? null,
            words:      raw.words      ?? [],
          };
          if (raw.is_revision) {
            reviseLiveSegment(seg.id, seg);
          } else {
            appendLive(raw.text.trim()); // legacy fallback for ExportModal liveOnly
            addLiveSegment(seg);
          }
        }
      } else if (event.type === "error") {
        const msg = (event.payload as { message: string }).message;
        setJob({ job_id: "live", status: "error", progress: 0, error: msg });
        stop();
      } else if (event.type === "done") {
        setJob({ job_id: "live", status: "done", progress: 1, error: null });
        setRecording(false);
        // Backend is finished — safe to close the WS now
        ws.close();
        wsRef.current = null;
      } else if (event.type === "log") {
        addDiagLog(event.payload as unknown as import("../types").DiagLog);
      } else if (event.type === "progress") {
        const p = (event.payload as { done?: number; total?: number });
        if (p.total && p.total > 0) {
          const pct = p.done! / p.total;
          setProgress(pct);
          setJob({ job_id: "live", status: "processing", progress: pct, error: null });
        }
      }
    };

    ws.onerror = () => {
      setJob({ job_id: "live", status: "error", progress: 0, error: "WebSocket error" });
      stop();
    };

    ws.onclose = () => {
      setRecording(false);
      wsRef.current = null;
    };

    // 3. Send init (type:"live" triggers the live handler on the backend)
    const sendInit = () => {
      ws.send(JSON.stringify({
        type:            "live",
        sr:              NATIVE_SR,
        model:           settings.model,
        beam_size:       settings.beam_size,
        noise_reduction: "off",
        language_mode:   settings.language_mode,
        domain:          settings.domain,
        llm_correction:  settings.llm_correction,
      }));
    };

    if (ws.readyState === WebSocket.OPEN) {
      sendInit();
    } else {
      await new Promise<void>((resolve) => { ws.onopen = () => { sendInit(); resolve(); }; });
    }

    // 3a. Wait for "ready" status — backend sends this once model is loaded
    await new Promise<void>((resolve, reject) => {
      const orig = ws.onmessage as ((ev: MessageEvent) => void) | null;
      const timer = setTimeout(() => { ws.onmessage = orig; resolve(); }, 120_000); // 2-min timeout for model load
      ws.onmessage = (ev) => {
        const event = JSON.parse(ev.data as string) as WsEvent;
        if (event.type === "status") {
          clearTimeout(timer);
          ws.onmessage = orig;
          resolve();
        } else {
          orig?.(ev);
        }
      };
      void reject; // suppress unused warning
    });

    // 4. Open mic
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: deviceId
          ? { deviceId: { ideal: deviceId }, channelCount: 1, echoCancellation: true, noiseSuppression: false }
          : { channelCount: 1, echoCancellation: true, noiseSuppression: false },
      });
    } catch (err) {
      const raw = err instanceof Error ? err.message : String(err);
      const msg = raw || "Microphone access denied — check System Settings → Privacy → Microphone";
      setJob({ job_id: "live", status: "error", progress: 0, error: msg });
      ws.close();
      setRecording(false);
      return;
    }
    streamRef.current = stream;
    setLiveStream(stream);

    // 5. Wire up audio graph: source → scriptProcessor → accumulate → send chunks
    const ctx = new AudioContext({ sampleRate: NATIVE_SR });
    ctxRef.current = ctx;

    const source = ctx.createMediaStreamSource(stream);

    // ScriptProcessorNode: buffer size 4096 samples (~93 ms per callback at 44.1 kHz)
    const BUFFER_SIZE = 4096;
    const processor   = ctx.createScriptProcessor(BUFFER_SIZE, 1, 1);
    processorRef.current = processor;

    const chunkSamples = Math.floor((CHUNK_MS / 1000) * NATIVE_SR);

    processor.onaudioprocess = (e) => {
      if (ws.readyState !== WebSocket.OPEN) return;

      const input = e.inputBuffer.getChannelData(0);

      // Append to accumulator
      const prev = accumRef.current;
      const next = new Float32Array(prev.length + input.length);
      next.set(prev);
      next.set(input, prev.length);
      accumRef.current = next;

      // Send full chunks
      while (accumRef.current.length >= chunkSamples) {
        const chunk = accumRef.current.slice(0, chunkSamples);
        accumRef.current = accumRef.current.slice(chunkSamples);
        ws.send(JSON.stringify({
          type: "audio_chunk",
          data: float32ToBase64(chunk),
        }));
      }
    };

    // Mute the output — ScriptProcessorNode requires a destination but we don't want playback
    const silence = ctx.createGain();
    silence.gain.value = 0;
    source.connect(processor);
    processor.connect(silence);
    silence.connect(ctx.destination);
  }, [settings, appendLive, addLiveSegment, reviseLiveSegment, setJob, setRecording, setProgress, stop]);

  return { start, stop, streamRef, liveStream };
}
