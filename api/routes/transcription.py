"""
Transcription routes.

  POST /api/transcribe/file   — kick off a file-transcription job
  GET  /api/jobs/{job_id}     — poll job status
  WS   /api/ws/transcribe     — live mic/loopback OR file streaming (chosen by first message)
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import tempfile
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, BackgroundTasks, HTTPException, WebSocket, WebSocketDisconnect

from ..models import (
    ExportFormat, ExportRequest, JobOut, JobStatus,
    SegmentOut, TranscribeFileRequest, WsEvent, WsEventType, WordOut,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

# ── In-memory job store ────────────────────────────────────────────────────────
# For production, replace with Redis or SQLite.
_jobs: dict[str, dict[str, Any]] = {}


# ── WebSocket log forwarder ────────────────────────────────────────────────────

class _WsLogHandler(logging.Handler):
    """
    Attaches to the root logger for the duration of a WS session.
    Forwards every log record as {"type": "log", "payload": {...}} over the socket.
    Thread-safe: uses loop.call_soon_threadsafe to cross from worker threads.
    """

    def __init__(self, ws: WebSocket, loop: asyncio.AbstractEventLoop) -> None:
        super().__init__()
        self._ws   = ws
        self._loop = loop
        self.setFormatter(logging.Formatter("%(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = {
                "type": "log",
                "payload": {
                    "ts":      record.created,
                    "level":   record.levelname,
                    "logger":  record.name,
                    "message": self.format(record),
                },
            }
            self._loop.call_soon_threadsafe(
                asyncio.ensure_future,
                self._safe_send(msg),
            )
        except Exception:
            pass

    async def _safe_send(self, msg: dict) -> None:
        try:
            await self._ws.send_json(msg)
        except Exception:
            pass


def _attach_ws_logger(ws: WebSocket, loop: asyncio.AbstractEventLoop) -> _WsLogHandler:
    handler = _WsLogHandler(ws, loop)
    handler.setLevel(logging.DEBUG)
    # Attach to the root logger so all src.* and api.* loggers flow through
    logging.getLogger().addHandler(handler)
    return handler


def _detach_ws_logger(handler: _WsLogHandler) -> None:
    logging.getLogger().removeHandler(handler)


# ── Helper: build SegmentOut from our internal Segment ───────────────────────

def _seg_to_out(seg) -> SegmentOut:
    return SegmentOut(
        id=seg.id,
        start_ms=seg.start_ms,
        end_ms=seg.end_ms,
        text=seg.text,
        language=seg.language,
        sub_type=seg.sub_type,
        confidence=seg.confidence,
        speaker=seg.speaker,
        words=[WordOut(text=w.text, start_ms=w.start_ms,
                       end_ms=w.end_ms, probability=w.probability)
               for w in seg.words],
    )


def _apply_language_lock(segs: list, language_mode: str) -> list:
    """Force final segment labels to the requested language when not in auto mode."""
    if language_mode == "auto":
        return segs
    for seg in segs:
        seg.language = language_mode
        if language_mode != "ar":
            seg.sub_type = None
    return segs


# ── File transcription ────────────────────────────────────────────────────────

@router.post("/transcribe/file", response_model=JobOut)
async def transcribe_file(req: TranscribeFileRequest, bg: BackgroundTasks):
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {"status": JobStatus.QUEUED, "progress": 0.0,
                     "segments": [], "error": None}
    bg.add_task(_run_file_job, job_id, req)
    return JobOut(job_id=job_id, status=JobStatus.QUEUED)


@router.get("/jobs/{job_id}", response_model=JobOut)
async def get_job(job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, f"Job {job_id!r} not found")
    return JobOut(job_id=job_id, status=job["status"],
                  progress=job["progress"], error=job["error"])


@router.get("/jobs/{job_id}/segments", response_model=list[SegmentOut])
async def get_job_segments(job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, f"Job {job_id!r} not found")
    return job["segments"]


def _run_file_job(job_id: str, req: TranscribeFileRequest):
    """Synchronous pipeline — runs in a thread pool via FastAPI BackgroundTasks."""
    try:
        from src.config import AppConfig, ModelSize, NoiseReductionMode, TranscriptionLanguage
        from src.audio.file_loader import FileLoader, AudioLoadError
        from src.audio.preprocessor import AudioPreprocessor
        from src.audio.vad import VADSegmenter
        from src.transcription.engine import build_engine
        from src.transcription.postprocessor import PostProcessor
        from src.transcription.llm_corrector import LLMCorrector
        from src.transcription.diarizer import SpeakerDiarizer

        job = _jobs[job_id]
        job["status"] = JobStatus.PROCESSING

        cfg = AppConfig()
        cfg.transcription.model_size = ModelSize(req.model)
        cfg.transcription.beam_size  = req.beam_size
        cfg.transcription.best_of    = req.beam_size
        cfg.transcription.language   = TranscriptionLanguage(req.language_mode)
        cfg.audio.noise_reduction    = NoiseReductionMode(req.noise_reduction)
        cfg.domain_context           = req.domain

        logger.info(f"[job {job_id[:8]}] Starting pipeline: model={req.model}, beam={req.beam_size}, language={req.language_mode}, domain={req.domain}, llm={req.llm_correction}")

        # 1. Load
        logger.info(f"[job {job_id[:8]}] Step 1/6: Loading audio from {req.file_path!r}")
        audio, sr = FileLoader().load(req.file_path)
        duration_s = len(audio) / sr
        logger.info(f"[job {job_id[:8]}] Loaded: {duration_s:.1f}s, sr={sr}Hz")

        # 2. Preprocess
        logger.info(f"[job {job_id[:8]}] Step 2/6: Preprocessing (noise_reduction={req.noise_reduction})")
        audio, sr = AudioPreprocessor(cfg.audio).process(audio, sr)

        # 3. VAD
        logger.info(f"[job {job_id[:8]}] Step 3/6: Running VAD…")
        speech_segs = VADSegmenter(cfg.vad).segment(audio, sr)
        total = len(speech_segs)
        logger.info(f"[job {job_id[:8]}] VAD found {total} speech segment(s)")
        if not speech_segs:
            logger.info(f"[job {job_id[:8]}] No speech detected — done.")
            job["status"] = JobStatus.DONE
            return

        # 4. Transcribe — progress callback updates job store
        logger.info(f"[job {job_id[:8]}] Step 4/6: Transcribing {total} segment(s) with Whisper…")
        def _on_progress(done: int, total: int):
            job["progress"] = done / total
            logger.info(f"[job {job_id[:8]}] Progress: {done}/{total} chunks ({done/total*100:.0f}%)")

        engine = build_engine(cfg.transcription,
                                     model_cache_dir=cfg.model_cache_dir,
                                     domain=req.domain)
        raw = engine.transcribe(audio, speech_segs, sr=sr,
                                progress_callback=_on_progress)
        logger.info(f"[job {job_id[:8]}] Whisper produced {len(raw)} raw segment(s)")

        # 5. Post-process
        logger.info(f"[job {job_id[:8]}] Step 5/6: Post-processing (language normalisation, Quran snap)…")
        segs = PostProcessor().process(raw)
        segs = _apply_language_lock(segs, req.language_mode)
        logger.info(f"[job {job_id[:8]}] Post-process done: {len(segs)} segment(s)")

        # 5.5. Optional speaker diarization (file mode only)
        if req.diarize:
            logger.info(f"[job {job_id[:8]}] Step 5.5/6: Speaker diarization…")
            diarizer = SpeakerDiarizer()
            if diarizer.is_available():
                segs = diarizer.diarize(audio, segs, sr=sr)
            else:
                logger.warning(f"[job {job_id[:8]}] pyannote.audio not installed — diarization skipped")

        # 6. Optional LLM correction pass (file mode only)
        if req.llm_correction:
            logger.info(f"[job {job_id[:8]}] Step 6/6: LLM correction pass (model={cfg.llm.model})…")
            cfg.llm.enabled = True
            segs = LLMCorrector().correct_segments(segs, cfg.llm)
        else:
            logger.info(f"[job {job_id[:8]}] Step 6/6: LLM correction skipped (not requested)")

        job["segments"] = [_seg_to_out(s) for s in segs if s.text]
        job["status"]   = JobStatus.DONE
        job["progress"] = 1.0
        logger.info(f"[job {job_id[:8]}] Done: {len(job['segments'])} final segment(s) ready")

    except Exception as exc:
        logger.exception(f"Job {job_id} failed")
        _jobs[job_id]["status"] = JobStatus.ERROR
        _jobs[job_id]["error"]  = str(exc)


# ── WebSocket — streaming (file or live) ──────────────────────────────────────

@router.websocket("/ws/transcribe")
async def ws_transcribe(ws: WebSocket):
    """
    Protocol:
      Client sends JSON:  {"type": "file", "path": "..."}
                     or:  {"type": "audio_chunk", "data": "<base64 PCM>", "sr": 16000}
                          {"type": "stop"}
      Server sends JSON:  {"type": "segment",  "payload": SegmentOut}
                          {"type": "progress", "payload": {"done": N, "total": N}}
                          {"type": "done"}
                          {"type": "error",    "payload": {"message": "..."}}
    """
    await ws.accept()
    try:
        init_msg = await ws.receive_json()
        mode = init_msg.get("type")

        if mode == "file":
            await _ws_file(ws, init_msg)
        elif mode == "live":
            await _ws_live(ws, init_msg)
        else:
            await ws.send_json({"type": "error", "payload": {"message": f"Unknown mode: {mode}"}})

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected")
    except Exception as exc:
        logger.exception("WebSocket error")
        try:
            await ws.send_json({"type": "error", "payload": {"message": str(exc)}})
        except Exception:
            pass


async def _ws_file(ws: WebSocket, init_msg: dict):
    """Stream transcription of a file segment-by-segment over WebSocket."""
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    file_path = init_msg.get("path", "")
    model     = init_msg.get("model", "large-v3")
    beam_size = init_msg.get("beam_size", 5)
    noise_nr  = init_msg.get("noise_reduction", "standard")
    language_mode = init_msg.get("language_mode", "auto")
    domain    = init_msg.get("domain", "islamic_lecture")
    diarize        = bool(init_msg.get("diarize", False))
    llm_correction = bool(init_msg.get("llm_correction", False))

    loop = asyncio.get_event_loop()
    _log_handler = _attach_ws_logger(ws, loop)
    segment_queue: asyncio.Queue = asyncio.Queue()
    done_event = asyncio.Event()

    def _pipeline():
        try:
            from src.config import AppConfig, ModelSize, NoiseReductionMode, TranscriptionLanguage
            from src.audio.file_loader import FileLoader
            from src.audio.preprocessor import AudioPreprocessor
            from src.audio.vad import VADSegmenter
            from src.transcription.engine import build_engine
            from src.transcription.postprocessor import PostProcessor
            from src.transcription.diarizer import SpeakerDiarizer
            from src.transcription.llm_corrector import LLMCorrector

            cfg = AppConfig()
            cfg.transcription.model_size = ModelSize(model)
            cfg.transcription.beam_size  = beam_size
            cfg.transcription.best_of    = beam_size
            cfg.transcription.language   = TranscriptionLanguage(language_mode)
            cfg.audio.noise_reduction    = NoiseReductionMode(noise_nr)

            audio, sr = FileLoader().load(file_path)
            audio, sr = AudioPreprocessor(cfg.audio).process(audio, sr)
            speech_segs = VADSegmenter(cfg.vad).segment(audio, sr)
            total = len(speech_segs)

            if not speech_segs:
                loop.call_soon_threadsafe(done_event.set)
                return

            engine = build_engine(cfg.transcription,
                                         model_cache_dir=cfg.model_cache_dir,
                                         domain=domain)
            processor = PostProcessor()

            def _progress_cb(done, total):
                loop.call_soon_threadsafe(
                    segment_queue.put_nowait,
                    {"type": "progress", "payload": {"done": done, "total": total}}
                )

            segments = engine.transcribe(audio, speech_segs, sr=sr,
                                         progress_callback=_progress_cb)
            processed = processor.process(segments)
            processed = _apply_language_lock(processed, language_mode)

            if diarize:
                diarizer = SpeakerDiarizer()
                if diarizer.is_available():
                    processed = diarizer.diarize(audio, processed, sr=sr)
                else:
                    logger.warning("[ws_file] pyannote.audio not installed — diarization skipped")

            if llm_correction:
                cfg.llm.enabled = True
                processed = LLMCorrector().correct_segments(processed, cfg.llm)

            for seg in processed:
                if seg.text:
                    loop.call_soon_threadsafe(
                        segment_queue.put_nowait,
                        {"type": "segment", "payload": _seg_to_out(seg).model_dump()}
                    )

        except Exception as exc:
            loop.call_soon_threadsafe(
                segment_queue.put_nowait,
                {"type": "error", "payload": {"message": str(exc)}}
            )
        finally:
            loop.call_soon_threadsafe(done_event.set)

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(_pipeline)
            while not done_event.is_set() or not segment_queue.empty():
                try:
                    msg = segment_queue.get_nowait()
                    await ws.send_json(msg)
                except asyncio.QueueEmpty:
                    await asyncio.sleep(0.05)

        await ws.send_json({"type": "done"})
    finally:
        _detach_ws_logger(_log_handler)


async def _ws_live(ws: WebSocket, init_msg: dict):
    """
    Live transcription via rolling buffer, producer/consumer architecture.

    Protocol:
      Client → {"type": "live",        "sr": 44100, "model": "large-v3", ...}
      Client → {"type": "audio_chunk", "data": "<base64 float32 PCM>"}
      Client → {"type": "stop"}
      Server → {"type": "segment",  "payload": SegmentOut}
               {"type": "status",   "payload": {"message": "ready"}}
               {"type": "error",    "payload": {"message": "..."}}
               {"type": "done"}

    Architecture:
      - Producer coroutine: reads WS, decodes PCM chunks → asyncio.Queue
      - Consumer coroutine: drains queue, accumulates rolling buffer,
        runs VAD+Whisper in a ThreadPoolExecutor (non-blocking)
      Both run concurrently so incoming audio is never dropped while
      transcription is in progress.
    """
    from src.config import AppConfig, NoiseReductionMode
    from src.audio.preprocessor import AudioPreprocessor
    from src.audio.vad import VADSegmenter
    from src.transcription.engine import build_engine
    from src.transcription.llm_corrector import LLMCorrector
    from src.transcription.postprocessor import PostProcessor
    from concurrent.futures import ThreadPoolExecutor
    import librosa

    WINDOW_S      = 4.0    # transcribe every 4 s of new audio
    CONTEXT_S     = 2.0    # rolling context carried into each window (was 1s)
    MAX_BUF_S     = 60.0   # flush buffer: 60s max (up from 30s)
    FLUSH_REPASS_S = 15.0  # on stop: re-transcribe last N seconds with full context
    TARGET_SR     = 16_000

    client_sr   = int(init_msg.get("sr",    44100))
    model_name  = init_msg.get("model",     "large-v3")
    noise_nr    = init_msg.get("noise_reduction", "off")
    domain      = init_msg.get("domain",    "islamic_lecture")
    language_mode = init_msg.get("language_mode", "auto")
    beam_size   = int(init_msg.get("beam_size", 5))
    llm_correction = bool(init_msg.get("llm_correction", False))

    loop = asyncio.get_event_loop()
    _log_handler = _attach_ws_logger(ws, loop)

    # ── Load pipeline in thread so we don't block the event loop ──────────────
    def _load_pipeline():
        import platform as _platform
        from src.transcription.engine import _is_mlx_available
        from src.config import LanguageDetectionMode, ModelSize, TranscriptionLanguage

        cfg = AppConfig()
        cfg.audio.noise_reduction = NoiseReductionMode(noise_nr)
        cfg.llm.enabled = llm_correction
        cfg.transcription.language = TranscriptionLanguage(language_mode)

        # Live-mode Whisper thresholds — permissive to avoid dropping real mic speech.
        cfg.transcription.no_speech_threshold         = 0.7
        cfg.transcription.log_prob_threshold          = -1.5
        cfg.transcription.compression_ratio_threshold = 2.8
        cfg.transcription.hallucination_silence_threshold = 0.0
        cfg.transcription.condition_on_previous_text  = False
        cfg.transcription.temperature                 = [0.0]

        # VAD: merge window into one segment — avoids multiplying Whisper calls.
        cfg.vad.threshold       = 0.3
        cfg.vad.min_silence_ms  = 2000
        cfg.vad.speech_pad_ms   = 200
        cfg.vad.min_speech_ms   = 500

        # Disable retry and word timestamps — not needed in live mode.
        cfg.transcription.confidence_retry_enabled = False
        cfg.transcription.word_timestamps         = False
        cfg.transcription.language_detection_mode = LanguageDetectionMode.CHUNK

        # Model selection strategy:
        #   Apple Silicon (MLX): honor the user's model and beam choice for
        #     accuracy mode. MLX uses best_of rather than true beam search, but
        #     preserving the requested value prevents silent downgrades like
        #     "large-v3 beam=10" becoming "turbo beam=3".
        #   CPU (CTranslate2): large-v3 takes 30-60s per 4s window — force turbo.
        on_mlx = _is_mlx_available()
        if on_mlx:
            live_model = model_name
            live_beam  = max(1, min(10, beam_size))
        else:
            # CPU: large-v3-turbo + beam=3 is the only usable configuration
            live_model = "large-v3-turbo"
            live_beam  = 3

        cfg.transcription.model_size = ModelSize(live_model)
        cfg.transcription.beam_size  = live_beam
        cfg.transcription.best_of    = live_beam
        if on_mlx and (live_model == "large-v3" or live_beam >= 8):
            cfg.transcription.confidence_retry_enabled = True
            cfg.transcription.confidence_retry_beam = max(10, live_beam)

        pre  = AudioPreprocessor(cfg.audio)
        v    = VADSegmenter(cfg.vad)
        v.segment(np.zeros(16_000, dtype=np.float32), 16_000)
        eng  = build_engine(cfg.transcription,
                            model_cache_dir=cfg.model_cache_dir,
                            domain=domain)
        eng._ensure_model()
        post = PostProcessor()
        hw = "MLX/Apple Silicon" if on_mlx else "CPU/CTranslate2"
        logger.info(
            f"[live] Pipeline loaded: {hw}, Whisper={live_model} beam={live_beam}, "
            f"user requested model={model_name} beam={beam_size}"
        )
        return pre, v, eng, post, cfg.llm

    logger.info(
        f"[live] Loading pipeline: model={model_name}, beam={beam_size}, "
        f"language={language_mode}, domain={domain}, noise={noise_nr}, llm={llm_correction}"
    )
    with ThreadPoolExecutor(max_workers=1) as _load_pool:
        preprocessor, vad, engine, postprocessor, llm_config = await loop.run_in_executor(_load_pool, _load_pipeline)
    logger.info("[live] Pipeline ready — waiting for audio chunks")

    llm_corrector = LLMCorrector()
    if llm_config.enabled:
        logger.info(
            f"[live LLM] Final correction pass enabled: model={llm_config.model}. "
            "Qwen/Ollama will run only after stop."
        )

    await ws.send_json({"type": "status", "payload": {"message": "ready"}})

    # ── Shared state ──────────────────────────────────────────────────────────
    # Queue items: np.ndarray (16kHz PCM) | None (sentinel = stop)
    audio_q: asyncio.Queue = asyncio.Queue(maxsize=200)
    window_samples    = int(WINDOW_S * TARGET_SR)
    max_buf_samples   = int(MAX_BUF_S * TARGET_SR)
    context_samples   = int(CONTEXT_S * TARGET_SR)       # 2s context tail into each window
    flush_repass_samp = int(FLUSH_REPASS_S * TARGET_SR)  # 15s re-pass window on stop

    # ── Deduplication helpers ─────────────────────────────────────────────────
    def _normalize(t: str) -> str:
        """Lowercase, collapse whitespace — for overlap comparison only."""
        return " ".join(t.lower().split())

    def _strip_prefix_overlap(committed: str, new_text: str) -> str:
        """
        Remove from new_text any words that duplicate the tail of committed.
        Only looks at the last 20 words of committed to avoid false matches
        against distant earlier text. Tries suffix lengths longest→shortest.
        Returns the truly-new portion, or new_text unchanged if no overlap.
        """
        if not committed or not new_text:
            return new_text
        # Only compare against the recent tail of committed (last 20 words)
        c_words = _normalize(committed).split()[-20:]
        n_words = new_text.split()
        n_norm  = [w.lower().strip(".,!?;:") for w in n_words]
        c_stripped = [w.strip(".,!?;:") for w in c_words]
        max_check = min(15, len(c_words), len(n_words))
        for length in range(max_check, 3, -1):
            if c_stripped[-length:] == n_norm[:length]:
                tail = n_words[length:]
                if tail:
                    return " ".join(tail)
                return ""   # entirely duplicate
        return new_text

    # ── Thread-pool functions (run in executor) ────────────────────────────────
    def _resample(chunk: np.ndarray) -> np.ndarray:
        if client_sr == TARGET_SR:
            return chunk
        return librosa.resample(chunk, orig_sr=client_sr, target_sr=TARGET_SR, res_type="soxr_hq")

    # Mutable single-element list so the thread-pool closure can read/write
    # the last emitted language without a threading.Lock (only one worker thread).
    _last_lang: list[str | None] = [None]

    def _transcribe(audio16k: np.ndarray) -> list:
        try:
            from src.audio.vad import SpeechSegment
            duration_s = len(audio16k) / TARGET_SR

            # Normalize amplitude so quiet mic input reaches VAD threshold.
            rms = float(np.sqrt(np.mean(audio16k ** 2)))
            if rms < 1e-4:
                logger.info(f"[live] Window {duration_s:.1f}s → silent (rms={rms:.6f}), skipping")
                return []
            target_rms = 0.3
            audio16k = np.clip(audio16k * (target_rms / rms), -1.0, 1.0)

            # Use VAD only to check if there's speech — don't let it fragment the window.
            # Pass the entire window as a single segment to Whisper.
            vad_segs = vad.segment(audio16k, TARGET_SR)
            if not vad_segs:
                logger.info(f"[live] Window {duration_s:.1f}s → VAD: no speech detected")
                return []

            # Merge all VAD segments into one span covering the full window speech range
            merged_start = min(s.start_sample for s in vad_segs)
            merged_end   = max(s.end_sample   for s in vad_segs)
            speech_span  = [SpeechSegment(
                start_sample=merged_start,
                end_sample=merged_end,
                start_ms=merged_start / TARGET_SR * 1000,
                end_ms=merged_end   / TARGET_SR * 1000,
            )]
            logger.info(
                f"[live] Window {duration_s:.1f}s → VAD: {len(vad_segs)} raw → merged to 1 segment "
                f"({speech_span[0].duration_s:.2f}s of speech)"
            )

            raw = engine.transcribe(audio16k, speech_span, sr=TARGET_SR,
                                    prior_language=_last_lang[0])
            processed = postprocessor.process(raw)
            processed = _apply_language_lock(processed, language_mode)
            if processed:
                logger.info(
                    f"[live] Window result: "
                    + " | ".join(
                        f"[{s.language.upper()}] {s.text[:60]!r}" for s in processed if s.text
                    )
                )
                # Update last language for context-boosted lock on next window
                _last_lang[0] = processed[-1].language
            else:
                logger.info(f"[live] Window {duration_s:.1f}s → Whisper: no output (filtered)")
            return processed
        except Exception as exc:
            logger.warning(f"[live] Transcribe error: {exc}", exc_info=True)
            return []

    # ── Producer: read WS → decode → enqueue ─────────────────────────────────
    async def _producer():
        with ThreadPoolExecutor(max_workers=1) as resample_pool:
            while True:
                try:
                    msg = await asyncio.wait_for(ws.receive_json(), timeout=60.0)
                except asyncio.TimeoutError:
                    continue
                except (WebSocketDisconnect, Exception):
                    break

                msg_type = msg.get("type")
                if msg_type == "stop":
                    await audio_q.put(None)  # sentinel
                    break
                if msg_type != "audio_chunk":
                    continue

                raw_b64 = msg.get("data", "")
                if not raw_b64:
                    continue

                pcm = np.frombuffer(base64.b64decode(raw_b64), dtype=np.float32)
                chunk16 = await loop.run_in_executor(resample_pool, _resample, pcm)
                await audio_q.put(chunk16)

    # ── Consumer: drain queue → accumulate → transcribe → send text ──────────
    async def _consumer():
        # window_audio: exactly what gets sent to Whisper each cycle.
        #   = context_tail (1s from previous window) + new_audio (4s fresh)
        # flush_buf: rolling accumulation of ALL audio for flush-on-stop.
        context_tail: np.ndarray = np.zeros(0, dtype=np.float32)
        new_audio:    np.ndarray = np.zeros(0, dtype=np.float32)
        flush_buf:    np.ndarray = np.zeros(0, dtype=np.float32)
        committed_text = ""

        # Track wall-clock position in the session for timestamps
        # session_offset_samples: total new (non-context) samples consumed so far
        session_new_samples: int = 0

        last_emitted: list[str] = []   # [text] of last emitted segment, for revision detection
        live_segments: list = []       # emitted segments, revised after stop if LLM is enabled

        async def _send_segment(seg) -> None:
            live_segments.append(seg)
            try:
                await ws.send_json({"type": "segment",
                                    "payload": _seg_to_out(seg).model_dump()})
            except Exception:
                pass

        async def _run_final_llm_pass() -> None:
            if not llm_config.enabled or not live_segments:
                return

            logger.info(
                f"[live LLM] Stop-time correction pass: {len(live_segments)} segment(s) via {llm_config.model}"
            )
            try:
                await ws.send_json({"type": "status", "payload": {"message": "llm_correction"}})
            except Exception:
                pass

            original_by_id = {seg.id: seg for seg in live_segments}
            corrected_segments = await loop.run_in_executor(
                llm_pool,
                llm_corrector.correct_segments,
                list(live_segments),
                llm_config,
            )

            revisions = 0
            for corrected in corrected_segments:
                original = original_by_id.get(corrected.id)
                if original is None:
                    continue
                if corrected.text.strip() == original.text.strip():
                    continue

                for idx, existing in enumerate(live_segments):
                    if existing.id == corrected.id:
                        live_segments[idx] = corrected
                        break

                payload = _seg_to_out(corrected).model_dump()
                payload["is_revision"] = True
                try:
                    await ws.send_json({"type": "segment", "payload": payload})
                    revisions += 1
                except Exception:
                    pass

            logger.info(
                f"[live LLM] Stop-time correction complete: {revisions} revision(s) sent"
            )

        async def _emit_window(audio: np.ndarray, window_offset_ms: float = 0.0) -> None:
            nonlocal committed_text
            dur = len(audio) / TARGET_SR
            logger.info(f"[live] Sending {dur:.1f}s window to Whisper")
            results = await loop.run_in_executor(transcribe_pool, _transcribe, audio)
            # Shift segment timestamps from window-relative to session-relative
            for seg in results:
                seg.start_ms += window_offset_ms
                seg.end_ms   += window_offset_ms
                for w in seg.words:
                    w.start_ms += window_offset_ms
                    w.end_ms   += window_offset_ms
            window_text = " ".join(
                seg.text.strip() for seg in results if seg.text and seg.text.strip()
            ).strip()
            if not window_text:
                return

            # If the new window starts with the same first 4 words as the last emitted
            # segment AND is longer, the new version is a revision (rolling overlap caught
            # more of the sentence). Replace the last emitted token instead of appending.
            REVISION_MATCH = 4
            w_words = _normalize(window_text).split()
            if last_emitted:
                last_words = _normalize(last_emitted[0]).split()
                if (len(w_words) > len(last_words)
                        and len(last_words) >= REVISION_MATCH
                        and w_words[:REVISION_MATCH] == last_words[:REVISION_MATCH]):
                    # Strip the old segment from committed_text and replace with new
                    old_norm = _normalize(last_emitted[0])
                    tail_norm = _normalize(committed_text)
                    if tail_norm.endswith(old_norm):
                        committed_text = committed_text[: len(committed_text) - len(last_emitted[0])].rstrip()
                    last_emitted.clear()
                    logger.info(f"[live] Revising last segment with longer version: {window_text[:80]!r}")

            new_part = _strip_prefix_overlap(committed_text, window_text)
            if new_part:
                ref_seg = results[0]
                ref_seg.text = new_part
                committed_text = (committed_text + " " + new_part).strip()
                last_emitted[:] = [new_part]
                logger.info(f"[live] Emitting: {new_part[:80]!r}")
                await _send_segment(ref_seg)
            else:
                logger.info(f"[live] All output was duplicate of committed text, skipping")

        with ThreadPoolExecutor(max_workers=1) as transcribe_pool, ThreadPoolExecutor(max_workers=1) as llm_pool:
            while True:
                chunk = await audio_q.get()
                is_final = chunk is None

                if not is_final:
                    new_audio = np.concatenate([new_audio, chunk])
                    # Keep flush_buf capped at max_buf_s
                    flush_buf = np.concatenate([flush_buf, chunk])
                    if len(flush_buf) > max_buf_samples:
                        flush_buf = flush_buf[-max_buf_samples:]

                    if len(new_audio) >= window_samples:
                        # Build window: 1s context tail + 4s of new audio
                        window = np.concatenate([context_tail, new_audio])
                        context_samples_count = len(context_tail)
                        new_samples_count = len(new_audio)
                        # Compute session-level offset for this window:
                        # start of the NEW audio (excluding context tail) in the session
                        window_offset_ms = (session_new_samples / TARGET_SR) * 1000.0
                        session_new_samples += new_samples_count
                        # Save the last 1s of new_audio as context for next window
                        context_tail = new_audio[-context_samples:]
                        new_audio = np.zeros(0, dtype=np.float32)
                        logger.info(
                            f"[live] Window ready: {context_samples_count/TARGET_SR:.1f}s context "
                            f"+ {new_samples_count/TARGET_SR:.1f}s new = {len(window)/TARGET_SR:.1f}s total"
                        )
                        await _emit_window(window, window_offset_ms)
                else:
                    # Stop — drain any remaining queued chunks into flush_buf
                    logger.info("[live] Stop received — draining queue and flushing remaining audio")
                    while not audio_q.empty():
                        remaining = audio_q.get_nowait()
                        if remaining is not None:
                            new_audio = np.concatenate([new_audio, remaining])
                            flush_buf = np.concatenate([flush_buf, remaining])
                            if len(flush_buf) > max_buf_samples:
                                flush_buf = flush_buf[-max_buf_samples:]

                    # ── Pass 1: flush any truly untranscribed tail ──────────
                    remaining_samples   = len(flush_buf)
                    already_transcribed = max(0, remaining_samples - len(new_audio))
                    untranscribed = (
                        flush_buf[already_transcribed:]
                        if already_transcribed < remaining_samples
                        else flush_buf
                    )

                    flush_offset_ms = (session_new_samples / TARGET_SR) * 1000.0
                    logger.info(f"[live] Flush pass 1: {len(untranscribed)/TARGET_SR:.1f}s untranscribed audio")
                    if len(untranscribed) >= TARGET_SR * 2:
                        chunk_size   = max_buf_samples
                        total_chunks = max(1, (len(untranscribed) + chunk_size - 1) // chunk_size)
                        for idx in range(total_chunks):
                            start = idx * chunk_size
                            end   = min(start + chunk_size, len(untranscribed))
                            try:
                                await ws.send_json({"type": "progress",
                                                    "payload": {"done": idx, "total": total_chunks + 1}})
                            except Exception:
                                pass
                            seg_offset = flush_offset_ms + (start / TARGET_SR) * 1000.0
                            await _emit_window(untranscribed[start:end], seg_offset)

                    # ── Pass 2: re-transcribe last FLUSH_REPASS_S of all audio ─
                    # Gives Whisper a wider context window to fix the final
                    # sentences — especially useful for code-switched phrases
                    # that were fragmented across 4s rolling windows.
                    repass_audio = flush_buf[-flush_repass_samp:]
                    repass_offset_ms = max(0.0, (len(flush_buf) - len(repass_audio)) / TARGET_SR * 1000.0)
                    if len(repass_audio) >= TARGET_SR * 3:
                        logger.info(f"[live] Flush pass 2 (repass): {len(repass_audio)/TARGET_SR:.1f}s with full context")
                        try:
                            await ws.send_json({"type": "progress",
                                                "payload": {"done": total_chunks if len(untranscribed) >= TARGET_SR * 2 else 0,
                                                            "total": (total_chunks if len(untranscribed) >= TARGET_SR * 2 else 0) + 1}})
                        except Exception:
                            pass
                        await _emit_window(repass_audio, repass_offset_ms)

                    await _run_final_llm_pass()

                    try:
                        await ws.send_json({"type": "progress",
                                            "payload": {"done": 1, "total": 1}})
                    except Exception:
                        pass
                    break

    # ── Run producer and consumer concurrently ────────────────────────────────
    try:
        await asyncio.gather(_producer(), _consumer())
        try:
            await ws.send_json({"type": "done"})
        except Exception:
            pass
    finally:
        _detach_ws_logger(_log_handler)


# ── Export ────────────────────────────────────────────────────────────────────

@router.post("/export")
async def export_transcript(req: ExportRequest):
    """Return transcript as plain text, SRT, VTT, or JSON."""
    segs = req.segments

    if req.format == ExportFormat.JSON:
        return {"content": [s.model_dump() for s in segs], "mime": "application/json"}

    if req.format == ExportFormat.TXT:
        lines = []
        for s in segs:
            parts = []
            if req.show_timestamps:
                parts.append(f"[{_fmt_ts(s.start_ms)}]")
            if req.show_lang:
                label = (s.sub_type or s.language).upper()
                parts.append(f"[{label}]")
            parts.append(s.text)
            lines.append(" ".join(parts))
        return {"content": "\n".join(lines), "mime": "text/plain"}

    if req.format in (ExportFormat.SRT, ExportFormat.VTT):
        return {"content": _to_subtitle(segs, req.format), "mime": "text/plain"}

    raise HTTPException(400, f"Unsupported format: {req.format}")


def _fmt_ts(ms: float) -> str:
    total_s = int(ms / 1000)
    h, r = divmod(total_s, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _fmt_srt_ts(ms: float) -> str:
    total_s = int(ms / 1000)
    millis   = int(ms % 1000)
    h, r = divmod(total_s, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{millis:03d}"


_RTL_LANGS = {"ar", "ur"}
_RLM = "‏"  # Unicode RIGHT-TO-LEFT MARK — forces bidi direction in plain-text players


def _is_rtl(seg: SegmentOut) -> bool:
    return (seg.language or "").lower() in _RTL_LANGS


def _to_subtitle(segs: list[SegmentOut], fmt: ExportFormat) -> str:
    lines = []
    if fmt == ExportFormat.VTT:
        lines.append("WEBVTT\n")

    for i, seg in enumerate(segs, 1):
        rtl  = _is_rtl(seg)
        text = seg.text

        if fmt == ExportFormat.SRT:
            lines.append(str(i))
            lines.append(f"{_fmt_srt_ts(seg.start_ms)} --> {_fmt_srt_ts(seg.end_ms)}")
            # Prepend RLM so SRT players honour bidi direction for Arabic/Urdu
            lines.append((_RLM if rtl else "") + text)
        else:
            # VTT supports cue settings — align right + position 100% for RTL
            cue_settings = " align:right position:100%" if rtl else ""
            lines.append(
                f"{_fmt_srt_ts(seg.start_ms)} --> {_fmt_srt_ts(seg.end_ms)}{cue_settings}"
            )
            lines.append(text)

        lines.append("")

    return "\n".join(lines)
