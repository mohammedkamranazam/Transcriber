"""
Voice Activity Detection using Silero VAD.

Responsibilities:
  - Detect speech segments in a continuous audio array.
  - Merge segments whose gap is small (avoids over-fragmentation).
  - Force-split segments that exceed Whisper's 30-second limit, with overlap.
  - Expose SpeechSegment dataclass consumed by the transcription engine.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import torch

from ..config import VADConfig

logger = logging.getLogger(__name__)


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class SpeechSegment:
    """A contiguous speech chunk ready for Whisper inference."""
    start_sample: int
    end_sample:   int
    start_ms:     float
    end_ms:       float

    @property
    def duration_ms(self) -> float:
        return self.end_ms - self.start_ms

    @property
    def duration_s(self) -> float:
        return self.duration_ms / 1000.0

    def __repr__(self) -> str:
        return (
            f"SpeechSegment({self.start_ms/1000:.2f}s – {self.end_ms/1000:.2f}s, "
            f"{self.duration_s:.2f}s)"
        )


# ── VAD ───────────────────────────────────────────────────────────────────────

class VADSegmenter:
    """
    Wraps Silero VAD.  Heavy model is loaded lazily and cached for the
    lifetime of the instance so repeated calls are fast.
    """

    def __init__(self, config: VADConfig) -> None:
        self.config = config
        self._model: torch.nn.Module | None = None

    # ── Public ───────────────────────────────────────────────────────────────

    def segment(self, audio: np.ndarray, sr: int) -> list[SpeechSegment]:
        """
        Run VAD on a complete (preprocessed) audio array.

        Args:
            audio:  float32 1-D array at `sr` Hz (should be 16 kHz after preprocessing)
            sr:     sample rate

        Returns:
            List of SpeechSegment objects sorted by start time.
        """
        self._load_model()

        audio_tensor = torch.from_numpy(audio.astype(np.float32))
        raw = self._get_timestamps(audio_tensor, sr)

        if not raw:
            logger.warning("VAD found no speech in audio.")
            return []

        segments = [
            SpeechSegment(
                start_sample=ts["start"],
                end_sample=ts["end"],
                start_ms=(ts["start"] / sr) * 1000.0,
                end_ms=(ts["end"] / sr) * 1000.0,
            )
            for ts in raw
        ]

        segments = self._merge(segments)
        segments = self._split_long(segments, sr)

        logger.info(
            f"VAD: {len(raw)} raw → {len(segments)} chunks "
            f"({sum(s.duration_s for s in segments):.1f}s of speech)"
        )
        return segments

    # ── Model loading ─────────────────────────────────────────────────────────

    def _load_model(self) -> None:
        if self._model is not None:
            return

        # Try the pip-installable silero-vad package first (clean API).
        try:
            from silero_vad import load_silero_vad
            logger.info("Loading Silero VAD (pip package)…")
            self._model = load_silero_vad()
            self._use_pip_api = True
            return
        except ImportError:
            pass

        # Fall back to torch.hub (no extra package needed, downloads on first run).
        logger.info("Loading Silero VAD (torch.hub)…")
        model, _ = torch.hub.load(
            repo_or_dir="snakers4/silero-vad",
            model="silero_vad",
            force_reload=False,
            trust_repo=True,
        )
        self._model = model
        self._use_pip_api = False

    def _get_timestamps(self, audio: torch.Tensor, sr: int) -> list[dict]:
        cfg = self.config

        if self._use_pip_api:
            from silero_vad import get_speech_timestamps
            return get_speech_timestamps(
                audio,
                self._model,
                threshold=cfg.threshold,
                sampling_rate=sr,
                min_speech_duration_ms=cfg.min_speech_ms,
                min_silence_duration_ms=cfg.min_silence_ms,
                speech_pad_ms=cfg.speech_pad_ms,
            )

        # torch.hub API (older, slightly different signature)
        _, utils = torch.hub.load("snakers4/silero-vad", "silero_vad",
                                   force_reload=False, trust_repo=True)
        get_speech_timestamps = utils[0]
        return get_speech_timestamps(
            audio,
            self._model,
            threshold=cfg.threshold,
            sampling_rate=sr,
            min_speech_duration_ms=cfg.min_speech_ms,
            min_silence_duration_ms=cfg.min_silence_ms,
            speech_pad_ms=cfg.speech_pad_ms,
        )

    # ── Post-processing ───────────────────────────────────────────────────────

    def _merge(self, segments: list[SpeechSegment]) -> list[SpeechSegment]:
        """Merge consecutive segments whose gap is within merge_gap_ms."""
        if not segments:
            return []

        merged = [segments[0]]
        for seg in segments[1:]:
            gap_ms = seg.start_ms - merged[-1].end_ms
            if gap_ms <= self.config.merge_gap_ms:
                prev = merged[-1]
                merged[-1] = SpeechSegment(
                    start_sample=prev.start_sample,
                    end_sample=seg.end_sample,
                    start_ms=prev.start_ms,
                    end_ms=seg.end_ms,
                )
            else:
                merged.append(seg)

        return merged

    def _split_long(self, segments: list[SpeechSegment], sr: int) -> list[SpeechSegment]:
        """
        Force-split any segment longer than max_chunk_duration_s.
        Consecutive sub-chunks overlap by chunk_overlap_ms to avoid
        cutting words at boundaries.
        """
        max_samples = int(self.config.max_chunk_duration_s * sr)
        overlap_samples = int(self.config.chunk_overlap_ms / 1000.0 * sr)

        result: list[SpeechSegment] = []
        for seg in segments:
            duration_samples = seg.end_sample - seg.start_sample
            if duration_samples <= max_samples:
                result.append(seg)
                continue

            # Slice into overlapping sub-chunks
            pos = seg.start_sample
            while pos < seg.end_sample:
                end = min(pos + max_samples, seg.end_sample)
                result.append(SpeechSegment(
                    start_sample=pos,
                    end_sample=end,
                    start_ms=(pos / sr) * 1000.0,
                    end_ms=(end / sr) * 1000.0,
                ))
                if end == seg.end_sample:
                    break
                pos = end - overlap_samples   # back-step for overlap

        return result
