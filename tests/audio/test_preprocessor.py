"""
Tests for AudioPreprocessor.
All tests run on CPU with noise reduction disabled — no GPU or network required.
"""
import numpy as np
import pytest
from src.audio.preprocessor import AudioPreprocessor
from src.config import AudioConfig, NoiseReductionMode


def _config(nr=NoiseReductionMode.OFF, normalise=False) -> AudioConfig:
    return AudioConfig(noise_reduction=nr, normalize_loudness=normalise)


def _sine(freq=440.0, sr=44100, duration=1.0, amplitude=0.5) -> np.ndarray:
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    return (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)


# ── Resampling ────────────────────────────────────────────────────────────────

class TestResampling:
    def test_44100_to_16000(self):
        proc = AudioPreprocessor(_config())
        audio = _sine(sr=44100)
        out, out_sr = proc.process(audio, 44100)
        assert out_sr == 16000
        # Expected length ≈ 16000 samples for 1s
        assert abs(len(out) - 16000) <= 16   # allow < 1 ms rounding

    def test_48000_to_16000(self):
        proc = AudioPreprocessor(_config())
        audio = _sine(sr=48000)
        out, out_sr = proc.process(audio, 48000)
        assert out_sr == 16000

    def test_already_16000(self):
        proc = AudioPreprocessor(_config())
        audio = _sine(sr=16000)
        out, out_sr = proc.process(audio, 16000)
        assert out_sr == 16000
        assert abs(len(out) - len(audio)) <= 4


# ── Output shape & dtype ──────────────────────────────────────────────────────

class TestOutputShape:
    def test_output_is_1d(self):
        proc = AudioPreprocessor(_config())
        audio = _sine(sr=16000)
        out, _ = proc.process(audio, 16000)
        assert out.ndim == 1

    def test_output_is_float32(self):
        proc = AudioPreprocessor(_config())
        audio = _sine(sr=16000)
        out, _ = proc.process(audio, 16000)
        assert out.dtype == np.float32

    def test_2d_input_flattened(self):
        proc = AudioPreprocessor(_config())
        # 2-D input shouldn't crash — should be averaged to 1-D
        audio = np.stack([_sine(sr=16000), _sine(freq=880.0, sr=16000)], axis=1)
        assert audio.ndim == 2
        out, _ = proc.process(audio, 16000)
        assert out.ndim == 1


# ── Clipping guard ────────────────────────────────────────────────────────────

class TestClipping:
    def test_values_clamped_to_minus1_plus1(self):
        proc = AudioPreprocessor(_config())
        audio = np.array([5.0, -3.0, 2.0, 0.5], dtype=np.float32)
        out, _ = proc.process(audio, 16000)
        assert out.max() <= 1.0
        assert out.min() >= -1.0

    def test_normal_signal_not_clipped(self):
        proc = AudioPreprocessor(_config())
        audio = _sine(amplitude=0.3, sr=16000)
        out, _ = proc.process(audio, 16000)
        assert out.max() < 1.0
        assert out.min() > -1.0


# ── DC offset ────────────────────────────────────────────────────────────────

class TestDCOffset:
    def test_dc_removed(self):
        proc = AudioPreprocessor(_config())
        # Signal with large DC offset
        audio = _sine(sr=16000) + 0.3
        out, _ = proc.process(audio, 16000)
        # After DC removal mean should be near zero
        assert abs(out.mean()) < 0.05


# ── Silence / empty audio ─────────────────────────────────────────────────────

class TestEdgeCases:
    def test_silence_array(self):
        proc = AudioPreprocessor(_config())
        audio = np.zeros(16000, dtype=np.float32)
        out, sr = proc.process(audio, 16000)
        assert len(out) == 16000
        assert sr == 16000

    def test_very_short_audio(self):
        proc = AudioPreprocessor(_config())
        audio = np.zeros(100, dtype=np.float32)
        out, sr = proc.process(audio, 16000)
        assert sr == 16000


# ── Diagnostics ───────────────────────────────────────────────────────────────

class TestDiagnostics:
    def test_snr_positive_for_sine(self):
        audio = _sine(amplitude=0.5, sr=16000)
        snr = AudioPreprocessor.estimate_snr(audio)
        assert snr > 0

    def test_snr_zero_for_silence(self):
        audio = np.zeros(16000, dtype=np.float32)
        snr = AudioPreprocessor.estimate_snr(audio)
        assert snr == 0.0

    def test_clipping_ratio_fully_clipped(self):
        audio = np.ones(1000, dtype=np.float32)   # all at 1.0
        ratio = AudioPreprocessor.clipping_ratio(audio, threshold=0.99)
        assert ratio == 1.0

    def test_clipping_ratio_no_clip(self):
        audio = np.full(1000, 0.5, dtype=np.float32)
        ratio = AudioPreprocessor.clipping_ratio(audio, threshold=0.99)
        assert ratio == 0.0
