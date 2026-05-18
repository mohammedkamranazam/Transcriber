"""
Speaker diarization — optional pyannote.audio wrapper.

Assigns "SPEAKER_00", "SPEAKER_01", … labels to Segment objects
by matching each segment's time window against pyannote's diarization output.

pyannote.audio is an optional dependency.  If not installed, `diarize()` is a
no-op that returns the segments unchanged.  Import errors are caught and logged
so the rest of the pipeline continues unaffected.

Usage::

    diarizer = SpeakerDiarizer()
    segments = diarizer.diarize(audio_float32, segments, sr=16000)
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from .segment import Segment

logger = logging.getLogger(__name__)


def _try_import_pyannote():
    try:
        from pyannote.audio import Pipeline
        return Pipeline
    except ImportError:
        return None


class SpeakerDiarizer:
    """
    Lightweight wrapper around pyannote.audio's speaker diarization pipeline.

    The pipeline is loaded lazily on the first call to `diarize()`.
    On CPU, a 60-minute lecture typically takes 5-10 minutes — suitable
    for opt-in file-mode use only, never live mode.
    """

    def __init__(self, hf_token: str | None = None) -> None:
        self._hf_token = hf_token
        self._pipeline = None
        self._available: bool | None = None  # None = not yet checked

    def is_available(self) -> bool:
        if self._available is None:
            self._available = _try_import_pyannote() is not None
        return self._available

    def _load_pipeline(self):
        if self._pipeline is not None:
            return self._pipeline

        Pipeline = _try_import_pyannote()
        if Pipeline is None:
            raise RuntimeError(
                "pyannote.audio is not installed. "
                "Install it with: pip install pyannote.audio"
            )

        logger.info("[diarizer] Loading pyannote.audio speaker diarization pipeline…")
        kwargs = {}
        if self._hf_token:
            kwargs["use_auth_token"] = self._hf_token

        try:
            pipeline = Pipeline.from_pretrained(
                "pyannote/speaker-diarization-3.1",
                **kwargs,
            )
            logger.info("[diarizer] Pipeline loaded.")
        except Exception as exc:
            raise RuntimeError(
                f"Failed to load pyannote pipeline: {exc}. "
                "Make sure pyannote.audio is installed and you have accepted the model "
                "license on huggingface.co/pyannote/speaker-diarization-3.1"
            ) from exc

        self._pipeline = pipeline
        return pipeline

    def diarize(
        self,
        audio: np.ndarray,
        segments: list[Segment],
        sr: int = 16_000,
    ) -> list[Segment]:
        """
        Run speaker diarization on `audio` and annotate each Segment with
        a speaker label ("SPEAKER_00", "SPEAKER_01", …).

        Segments that don't overlap with any diarization window keep their
        existing `speaker` value (usually None).

        Returns the same list with `.speaker` fields set in-place.
        """
        if not segments:
            return segments

        if not self.is_available():
            logger.warning("[diarizer] pyannote.audio not installed — skipping diarization")
            return segments

        try:
            pipeline = self._load_pipeline()
        except RuntimeError as exc:
            logger.error(f"[diarizer] {exc}")
            return segments

        logger.info(f"[diarizer] Running on {len(audio)/sr:.1f}s audio with {len(segments)} segments…")

        try:
            import torch
            # pyannote expects a dict with waveform (C, T) tensor and sample_rate
            waveform = torch.from_numpy(audio).unsqueeze(0)   # (1, T)
            annotation = pipeline({"waveform": waveform, "sample_rate": sr})
        except Exception as exc:
            logger.error(f"[diarizer] Diarization failed: {exc}")
            return segments

        # Build a list of (start_s, end_s, speaker) tuples from the annotation
        turns: list[tuple[float, float, str]] = [
            (turn.start, turn.end, speaker)
            for turn, _, speaker in annotation.itertracks(yield_label=True)
        ]

        logger.info(f"[diarizer] Found {len(set(t[2] for t in turns))} speaker(s), {len(turns)} turn(s)")

        # Assign speaker to each segment via max overlap
        for seg in segments:
            seg_start = seg.start_ms / 1000.0
            seg_end   = seg.end_ms   / 1000.0
            seg_dur   = max(seg_end - seg_start, 0.001)

            best_speaker: str | None = None
            best_overlap = 0.0

            for turn_start, turn_end, speaker in turns:
                overlap = max(0.0, min(seg_end, turn_end) - max(seg_start, turn_start))
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_speaker = speaker

            # Only assign if at least 20% of the segment is covered by this speaker
            if best_speaker and best_overlap / seg_dur >= 0.20:
                seg.speaker = best_speaker

        assigned = sum(1 for s in segments if s.speaker)
        logger.info(f"[diarizer] Assigned speaker labels to {assigned}/{len(segments)} segments")

        return segments
