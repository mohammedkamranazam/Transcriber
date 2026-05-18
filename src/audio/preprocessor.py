"""
Audio preprocessing pipeline.

Order of operations (matches the plan):
  1. Ensure float32, 1-D (mono)
  2. Remove DC offset
  3. Noise reduction (noisereduce or DeepFilterNet)
  4. Resample to 16 kHz
  5. Loudness normalisation (EBU R128, −14 LUFS)
  6. Hard-clip guard → [-1, 1]
"""
from __future__ import annotations

import logging
from functools import cached_property
from typing import TYPE_CHECKING

import librosa
import numpy as np

from ..config import AudioConfig, NoiseReductionMode

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

_TARGET_SR = 16_000
_TARGET_LUFS = -14.0
_MIN_AUDIO_FOR_LUFS = 0.5   # seconds; skip normalisation on very short clips


class AudioPreprocessor:
    """Stateful preprocessor — caches heavy model objects across calls."""

    def __init__(self, config: AudioConfig) -> None:
        self.config = config
        self._df_model = None
        self._df_state = None

    # ── Public API ────────────────────────────────────────────────────────────

    def process(self, audio: np.ndarray, sr: int) -> tuple[np.ndarray, int]:
        """
        Run the full preprocessing pipeline.

        Args:
            audio:  float32 1-D array, values nominally in [-1, 1]
            sr:     source sample rate

        Returns:
            (processed_audio, 16000)
        """
        audio = audio.astype(np.float32)

        # Flatten to 1-D if file loader returned 2-D by mistake
        if audio.ndim == 2:
            audio = audio.mean(axis=1)

        audio = self._remove_dc(audio)
        audio = self._noise_reduce(audio, sr)

        if sr != _TARGET_SR:
            audio = librosa.resample(audio, orig_sr=sr, target_sr=_TARGET_SR,
                                     res_type="soxr_hq")

        audio = self._normalise_loudness(audio, _TARGET_SR)
        audio = np.clip(audio, -1.0, 1.0)

        return audio, _TARGET_SR

    # ── Steps ────────────────────────────────────────────────────────────────

    @staticmethod
    def _remove_dc(audio: np.ndarray) -> np.ndarray:
        return audio - audio.mean()

    def _noise_reduce(self, audio: np.ndarray, sr: int) -> np.ndarray:
        mode = self.config.noise_reduction
        if mode == NoiseReductionMode.OFF:
            return audio

        if mode == NoiseReductionMode.AGGRESSIVE:
            try:
                return self._deepfilter(audio, sr)
            except Exception as exc:
                logger.warning(f"DeepFilterNet failed ({exc}); falling back to noisereduce.")

        return self._noisereduce(audio, sr)

    @staticmethod
    def _noisereduce(audio: np.ndarray, sr: int) -> np.ndarray:
        try:
            import noisereduce as nr
            reduced = nr.reduce_noise(y=audio, sr=sr, stationary=False, prop_decrease=0.75)
            return reduced.astype(np.float32)
        except Exception as exc:
            logger.warning(f"noisereduce failed ({exc}); skipping noise reduction.")
            return audio

    def _deepfilter(self, audio: np.ndarray, sr: int) -> np.ndarray:
        """Neural noise suppression via DeepFilterNet."""
        from df.enhance import enhance, init_df

        import torch

        if self._df_model is None:
            logger.info("Loading DeepFilterNet model…")
            self._df_model, self._df_state, _ = init_df()

        df_sr: int = self._df_state.sr()

        # DeepFilterNet works at its own sample rate
        if sr != df_sr:
            audio_df = librosa.resample(audio, orig_sr=sr, target_sr=df_sr,
                                        res_type="kaiser_best")
        else:
            audio_df = audio

        # Expects (1, n_samples) float32 tensor
        tensor = torch.from_numpy(audio_df.astype(np.float32)).unsqueeze(0)
        enhanced = enhance(self._df_model, self._df_state, tensor)
        result = enhanced.squeeze(0).numpy()

        if sr != df_sr:
            result = librosa.resample(result, orig_sr=df_sr, target_sr=sr,
                                      res_type="soxr_hq")

        return result.astype(np.float32)

    @staticmethod
    def _normalise_loudness(audio: np.ndarray, sr: int) -> np.ndarray:
        """EBU R128 integrated loudness normalisation to −14 LUFS."""
        duration = len(audio) / sr
        if duration < _MIN_AUDIO_FOR_LUFS:
            return audio

        try:
            import pyloudnorm as pyln
            meter = pyln.Meter(sr)
            loudness = meter.integrated_loudness(audio)
            if loudness == float("-inf") or np.isnan(loudness):
                return audio
            normalised = pyln.normalize.loudness(audio, loudness, _TARGET_LUFS)
            return normalised.astype(np.float32)
        except Exception as exc:
            logger.debug(f"Loudness normalisation skipped: {exc}")
            return audio

    # ── Diagnostics ──────────────────────────────────────────────────────────

    @staticmethod
    def estimate_snr(audio: np.ndarray) -> float:
        """Rough signal-to-noise estimate (dB) based on percentile energy."""
        if len(audio) == 0:
            return 0.0
        rms = np.sqrt(np.mean(audio ** 2))
        noise_floor = np.percentile(np.abs(audio), 10) + 1e-10
        return float(20 * np.log10(rms / noise_floor)) if rms > 0 else 0.0

    @staticmethod
    def clipping_ratio(audio: np.ndarray, threshold: float = 0.99) -> float:
        """Fraction of samples at or above the clipping threshold."""
        return float(np.mean(np.abs(audio) >= threshold))
