"""
Audio file loader — decodes any common audio/video format to a
float32 numpy array normalised to [-1, 1] at the file's native sample rate.
pydub delegates to ffmpeg, so every format ffmpeg supports is supported here.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
from pydub import AudioSegment
from pydub.exceptions import CouldntDecodeError

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({
    ".mp3", ".wav", ".m4a", ".mp4", ".aac",
    ".ogg", ".opus", ".flac", ".webm", ".mkv",
    ".wma", ".aiff", ".caf",
})


class AudioLoadError(Exception):
    """Raised when a file cannot be decoded."""


class FileLoader:
    """Load an audio/video file into a float32 numpy array."""

    def load(self, path: str | Path) -> tuple[np.ndarray, int]:
        """
        Returns:
            audio   – float32 array of shape (n_samples,), values in [-1, 1]
            sr      – native sample rate in Hz
        """
        path = Path(path)
        self._validate(path)

        logger.debug(f"Decoding: {path.name}")
        try:
            segment = AudioSegment.from_file(str(path))
        except CouldntDecodeError as exc:
            raise AudioLoadError(
                f"ffmpeg could not decode '{path.name}'. "
                "Ensure ffmpeg is installed and the file is not corrupt."
            ) from exc
        except Exception as exc:
            raise AudioLoadError(f"Unexpected error decoding '{path.name}': {exc}") from exc

        audio = self._segment_to_array(segment)
        sr = segment.frame_rate
        duration_s = len(audio) / sr

        logger.info(
            f"Loaded '{path.name}' — {duration_s:.1f}s, {sr} Hz, "
            f"{segment.channels}ch, {segment.sample_width*8}-bit"
        )
        return audio, sr

    # ── Private ──────────────────────────────────────────────────────────────

    def _validate(self, path: Path) -> None:
        if not path.exists():
            raise FileNotFoundError(f"Audio file not found: {path}")
        if not path.is_file():
            raise AudioLoadError(f"Path is not a file: {path}")
        ext = path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise AudioLoadError(
                f"Unsupported extension '{ext}'. "
                f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            )

    @staticmethod
    def _segment_to_array(segment: AudioSegment) -> np.ndarray:
        """Convert a pydub AudioSegment to a float32 mono numpy array."""
        # Raw PCM samples as signed integers
        raw = np.array(segment.get_array_of_samples(), dtype=np.float32)

        # De-interleave stereo (or higher channel count)
        if segment.channels > 1:
            raw = raw.reshape(-1, segment.channels)
            raw = raw.mean(axis=1)          # mix-down to mono

        # Normalise to [-1.0, 1.0]
        max_val = float(1 << (segment.sample_width * 8 - 1))
        raw /= max_val

        return np.clip(raw, -1.0, 1.0)
