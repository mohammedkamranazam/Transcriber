"""
Confidence-triggered retry for uncertain Whisper segments.

When a chunk produces segments with low avg_logprob (confidence < threshold)
but with detectable speech (no_speech_prob is low), the chunk is worth
re-transcribing with:
  - A locked language (top-scoring language from all_language_probs)
  - A higher beam size for more thorough search
  - Greedy temperature to avoid sampling noise

The retry result replaces the original if it has higher average confidence.
This handles the common failure mode where Whisper hedges between Arabic/Urdu/
English and produces a garbled mixture of all three.
"""
from __future__ import annotations

import logging
import math

import numpy as np

from ..config import TranscriptionConfig

logger = logging.getLogger(__name__)

# Languages we care about for this domain — others are not worth locking to
_CANDIDATE_LANGUAGES = {"ar", "ur", "en"}


def _mean_logprob(segments: list) -> float:
    """Average avg_logprob across a list of Whisper segment objects."""
    if not segments:
        return -10.0
    return sum(s.avg_logprob for s in segments) / len(segments)


def _pick_lock_language(all_language_probs: list[tuple[str, float]]) -> str | None:
    """
    Pick the highest-probability language from our candidate set.
    Returns None if no candidate language exceeds 0.10 probability.
    """
    if not all_language_probs:
        return None
    best_lang = None
    best_prob = 0.0
    for lang, prob in all_language_probs:
        if lang in _CANDIDATE_LANGUAGES and prob > best_prob:
            best_lang = lang
            best_prob = prob
    return best_lang if best_prob >= 0.10 else None


class ConfidenceRetrier:
    """
    Retries transcription of a VAD chunk when confidence is low.

    Usage::

        retrier = ConfidenceRetrier()
        segments = retrier.maybe_retry(
            chunk_audio, original_segments, info,
            offset_ms, whisper_model, config, prompt
        )
    """

    def maybe_retry(
        self,
        chunk_audio: np.ndarray,
        original_segments: list,
        info,
        offset_ms: float,
        whisper_model,
        config: TranscriptionConfig,
        prompt: str,
    ) -> list:
        """
        Returns either the original segments (if confident enough or retry not helpful)
        or the retry segments (if retry produced higher average confidence).

        Args:
            chunk_audio:       float32 audio at 16 kHz
            original_segments: list of faster-whisper Segment namedtuples
            info:              TranscriptionInfo from the original call
            offset_ms:         chunk start time in ms (for logging only)
            whisper_model:     the loaded WhisperModel instance
            config:            TranscriptionConfig (reads retry thresholds)
            prompt:            initial_prompt string used in the original call
        """
        if not config.confidence_retry_enabled:
            return original_segments

        if not original_segments:
            return original_segments

        # Check if any segment is in the uncertain band:
        # low confidence but speech is actually present
        uncertain = any(
            math.exp(max(s.avg_logprob, -10.0)) < config.confidence_retry_threshold
            and s.no_speech_prob < 0.4
            for s in original_segments
        )
        if not uncertain:
            return original_segments

        # Pick the language to lock to
        lock_lang = _pick_lock_language(getattr(info, "all_language_probs", []))
        if lock_lang is None:
            return original_segments

        orig_mean = _mean_logprob(original_segments)
        logger.info(
            f"    [retry] Low-confidence chunk at {offset_ms/1000:.1f}s "
            f"(mean_logprob={orig_mean:.3f}) — re-running locked to lang='{lock_lang}', "
            f"beam={config.confidence_retry_beam}"
        )

        try:
            retry_segs_iter, _retry_info = whisper_model.transcribe(
                chunk_audio,
                language=lock_lang,
                task="transcribe",
                beam_size=config.confidence_retry_beam,
                best_of=config.confidence_retry_beam,
                patience=1.0,
                temperature=[0.0],
                compression_ratio_threshold=config.compression_ratio_threshold,
                log_prob_threshold=config.log_prob_threshold,
                no_speech_threshold=config.no_speech_threshold,
                condition_on_previous_text=False,
                initial_prompt=prompt,
                word_timestamps=config.word_timestamps,
                vad_filter=False,
            )
            retry_segs = list(retry_segs_iter)
        except Exception as exc:
            logger.warning(f"Retry transcription failed: {exc}")
            return original_segments

        if not retry_segs:
            return original_segments

        retry_mean = _mean_logprob(retry_segs)
        if retry_mean > orig_mean:
            logger.info(
                f"    [retry] Improved: {orig_mean:.3f} → {retry_mean:.3f} ✓ using retry result"
            )
            return retry_segs

        logger.info(
            f"    [retry] No improvement: orig={orig_mean:.3f} vs retry={retry_mean:.3f}, keeping original"
        )
        return original_segments
