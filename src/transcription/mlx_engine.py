"""
MLX-based transcription engine for Apple Silicon.

Wraps mlx_whisper.transcribe() with the same interface as TranscriptionEngine
so the rest of the pipeline (hallucination filtering, prompt builder,
vocabulary hotwords) works unchanged.

Key differences from the faster-whisper engine:
  - mlx_whisper has no persistent model object — ModelHolder caches weights
    in unified memory after the first call automatically.
  - Beam search is not implemented in mlx_whisper 0.4.x; uses best_of
    (sampling) instead.
  - Language probabilities are obtained by calling model.detect_language()
    once per chunk (via ModelHolder), enabling Urdu/Hindi disambiguation
    and confidence-triggered retry with a locked language.
  - hotwords are injected via initial_prompt alongside the domain prompt
    (mlx_whisper has no native hotwords= parameter).
"""
from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Iterator

import mlx.core as mx
import numpy as np

from ..audio.vad import SpeechSegment
from ..config import TranscriptionConfig
from .hallucination import is_hallucination, is_repetition
from .prompt import PromptBuilder
from .segment import Segment, Word
from .vocabulary import DomainVocabulary

logger = logging.getLogger(__name__)

_MIN_CHUNK_SAMPLES = 1600   # 0.1 s at 16 kHz

# Map our ModelSize enum → mlx-community HuggingFace repo IDs
_MLX_MODEL_REPOS: dict[str, str] = {
    "tiny":           "mlx-community/whisper-tiny-mlx",
    "base":           "mlx-community/whisper-base-mlx",
    "small":          "mlx-community/whisper-small-mlx",
    "medium":         "mlx-community/whisper-medium-mlx",
    "large-v2":       "mlx-community/whisper-large-v2-mlx",
    "large-v3":       "mlx-community/whisper-large-v3-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
}

# Languages worth locking to in this domain
_CANDIDATE_LANGUAGES = {"ar", "ur", "en"}


def _mlx_repo(model_size: str) -> str:
    return _MLX_MODEL_REPOS.get(model_size, f"mlx-community/whisper-{model_size}-mlx")


def _mean_logprob(segments: list[dict]) -> float:
    if not segments:
        return -10.0
    return sum(s.get("avg_logprob", -10.0) for s in segments) / len(segments)


class MLXEngine:
    """
    Transcribes speech segments using mlx_whisper on Apple Silicon GPU/Neural Engine.

    Same public interface as TranscriptionEngine — drop-in replacement.
    """

    def __init__(
        self,
        config: TranscriptionConfig,
        model_cache_dir: Path | None = None,
        domain: str = "islamic_lecture",
    ) -> None:
        self.config = config
        self._model_repo = _mlx_repo(config.model_size.value)
        self._prompt = PromptBuilder(domain)
        vocab = DomainVocabulary()
        hotwords = vocab.build_hotwords_string(domain)
        self._hotwords_excerpt = hotwords[:120].strip() if hotwords else ""

        logger.info(
            f"MLXEngine ready: model={config.model_size.value} "
            f"({self._model_repo})"
        )

    # ── Public ───────────────────────────────────────────────────────────────

    def _ensure_model(self) -> None:
        """
        Trigger mlx_whisper's lazy model load by running a silent 1-second clip.
        ModelHolder caches weights in unified memory after this call.
        """
        import mlx_whisper
        logger.info(f"[MLX] Pre-loading {self._model_repo} into memory…")
        silence = np.zeros(16_000, dtype=np.float32)
        mlx_whisper.transcribe(silence, path_or_hf_repo=self._model_repo, verbose=False)
        logger.info("[MLX] Model ready.")

    def transcribe(
        self,
        audio: np.ndarray,
        speech_segments: list[SpeechSegment],
        sr: int = 16_000,
        progress_callback=None,
        prior_language: str | None = None,
    ) -> list[Segment]:
        import mlx_whisper

        self._prompt.reset()
        results: list[Segment] = []
        previous_text: str = ""
        last_language: str | None = prior_language
        total = len(speech_segments)

        logger.info(
            f"[MLX] Transcribing {total} VAD segment(s) from "
            f"{len(audio)/sr:.1f}s of audio via {self._model_repo}"
        )

        for i, vad_seg in enumerate(speech_segments):
            chunk = audio[vad_seg.start_sample : vad_seg.end_sample]
            if len(chunk) < _MIN_CHUNK_SAMPLES:
                logger.debug(f"  Chunk {i+1}/{total}: too short, skipping.")
                continue

            logger.info(
                f"  [{i+1}/{total}] VAD chunk "
                f"{vad_seg.start_ms/1000:.2f}s–{vad_seg.end_ms/1000:.2f}s "
                f"({vad_seg.duration_s:.2f}s)"
            )

            try:
                chunk_segs = list(
                    self._transcribe_chunk(
                        mlx_whisper, chunk, vad_seg.start_ms, previous_text,
                        prior_language=last_language,
                    )
                )
            except Exception as exc:
                logger.warning(f"  Chunk {i+1}/{total} failed: {exc}")
                continue

            if chunk_segs:
                logger.info(
                    f"  [{i+1}/{total}] → {len(chunk_segs)} segment(s): "
                    + " | ".join(
                        f"[{s.language.upper()} conf={s.confidence:.2f}] {s.text[:60]!r}"
                        + ("…" if len(s.text) > 60 else "")
                        for s in chunk_segs
                    )
                )
            else:
                logger.info(f"  [{i+1}/{total}] → (no output — filtered or silent)")

            for seg in chunk_segs:
                results.append(seg)
                self._prompt.update(seg.text)
                previous_text = seg.text
                last_language = seg.language

            if progress_callback:
                progress_callback(i + 1, total)

        logger.info(f"[MLX] Transcription complete: {len(results)} segment(s)")
        return results

    # ── Private ───────────────────────────────────────────────────────────────

    def _get_language_probs(self, chunk: np.ndarray) -> dict[str, float]:
        """
        Run MLX's detect_language on the chunk mel-spectrogram.
        Returns a dict {lang_code: probability} for all languages.
        Uses ModelHolder (already loaded after _ensure_model or first transcribe call).
        """
        try:
            import mlx_whisper
            from mlx_whisper.transcribe import (
                ModelHolder, log_mel_spectrogram, N_FRAMES, N_SAMPLES, pad_or_trim,
            )
            # Ensure model is loaded
            model = ModelHolder.get_model(self._model_repo, mx.float16)
            mel = log_mel_spectrogram(chunk, n_mels=model.dims.n_mels, padding=N_SAMPLES)
            mel_seg = pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16)
            _, probs = model.detect_language(mel_seg)
            return probs
        except Exception as exc:
            logger.debug(f"[MLX] detect_language failed: {exc}")
            return {}

    def _pick_lock_language(self, probs: dict[str, float]) -> str | None:
        """Pick highest-probability candidate language if above 0.10."""
        best_lang, best_prob = None, 0.0
        for lang in _CANDIDATE_LANGUAGES:
            p = probs.get(lang, 0.0)
            if p > best_prob:
                best_lang, best_prob = lang, p
        return best_lang if best_prob >= 0.10 else None

    def _build_prompt(self, language: str | None = None) -> str:
        """
        Build the initial_prompt for this chunk.

        For Arabic windows (Option A): use a prompt that starts with Arabic
        Unicode rather than English, so the decoder is in Arabic mode from the
        first token. This prevents code-switched Arabic words from being
        transliterated phonetically.

        For other languages: prepend the Arabic hotwords excerpt after the
        English domain description to prime Arabic token distribution even in
        mixed windows.
        """
        base = self._prompt.get_prompt()

        if language == "ar":
            # Short, diverse Arabic seed — each phrase ends with a full-stop so
            # Whisper cannot "complete" it into hallucinated text.  The seed is
            # intentionally brief (< 80 chars) to leave maximum budget for the
            # rolling context, which carries actual lecture content.
            # Avoid long repetitive phrases (الرحمن الرحيم causes أهل الرحيم loops).
            arabic_seed = "الحمد لله. صلى الله عليه وسلم. الله أكبر. "
            base_budget = max(0, 400 - len(arabic_seed))
            return arabic_seed + base[:base_budget]

        if self._hotwords_excerpt and len(base) + len(self._hotwords_excerpt) < 400:
            return base + " " + self._hotwords_excerpt
        return base

    def _run_transcribe(
        self,
        mlx_whisper,
        chunk: np.ndarray,
        prompt: str,
        language: str | None = None,
        temperature: tuple | list | None = None,
        best_of: int | None = None,
    ) -> tuple[list[dict], str]:
        """Call mlx_whisper.transcribe and return (segments_list, detected_language)."""
        cfg = self.config
        kwargs: dict = dict(
            path_or_hf_repo=self._model_repo,
            verbose=False,
            temperature=tuple(temperature if temperature is not None else cfg.temperature),
            compression_ratio_threshold=cfg.compression_ratio_threshold,
            logprob_threshold=cfg.log_prob_threshold,
            no_speech_threshold=cfg.no_speech_threshold,
            condition_on_previous_text=cfg.condition_on_previous_text,
            initial_prompt=prompt or None,
            word_timestamps=cfg.word_timestamps,
            hallucination_silence_threshold=cfg.hallucination_silence_threshold
                if cfg.hallucination_silence_threshold > 0 else None,
            best_of=best_of if best_of is not None else cfg.best_of,
        )
        if language:
            kwargs["language"] = language

        result = mlx_whisper.transcribe(chunk, **kwargs)
        return result.get("segments") or [], (result.get("language") or "unk").lower()

    def _maybe_retry(
        self,
        mlx_whisper,
        chunk: np.ndarray,
        raw_segments: list[dict],
        lang_probs: dict[str, float],
        prompt: str,
        offset_ms: float,
    ) -> list[dict]:
        """
        If any segment is low-confidence but speech is present, re-run with
        the top candidate language locked and greedy temperature.
        Returns whichever result has higher mean avg_logprob.
        """
        cfg = self.config
        if not cfg.confidence_retry_enabled or not raw_segments:
            return raw_segments

        uncertain = any(
            math.exp(max(s.get("avg_logprob", -10.0), -10.0)) < cfg.confidence_retry_threshold
            and s.get("no_speech_prob", 1.0) < 0.4
            for s in raw_segments
        )
        if not uncertain:
            return raw_segments

        lock_lang = self._pick_lock_language(lang_probs)
        if lock_lang is None:
            return raw_segments

        orig_mean = _mean_logprob(raw_segments)
        logger.info(
            f"    [MLX retry] Low-confidence chunk at {offset_ms/1000:.1f}s "
            f"(mean_logprob={orig_mean:.3f}) — re-running locked to lang='{lock_lang}'"
        )

        try:
            retry_segs, _ = self._run_transcribe(
                mlx_whisper, chunk, prompt,
                language=lock_lang,
                temperature=(0.0,),       # greedy
                best_of=cfg.confidence_retry_beam,
            )
        except Exception as exc:
            logger.warning(f"    [MLX retry] Failed: {exc}")
            return raw_segments

        if not retry_segs:
            return raw_segments

        retry_mean = _mean_logprob(retry_segs)
        if retry_mean > orig_mean:
            logger.info(
                f"    [MLX retry] Improved: {orig_mean:.3f} → {retry_mean:.3f} ✓"
            )
            return retry_segs

        logger.info(
            f"    [MLX retry] No improvement: orig={orig_mean:.3f} vs retry={retry_mean:.3f}"
        )
        return raw_segments

    def _transcribe_chunk(
        self,
        mlx_whisper,
        chunk: np.ndarray,
        offset_ms: float,
        previous_text: str,
        prior_language: str | None = None,
    ) -> Iterator[Segment]:
        cfg = self.config

        forced_language = None if cfg.language.value == "auto" else cfg.language.value

        # ── Step 1: detect language before committing to a decoding mode ─────
        lang_probs = {} if forced_language else self._get_language_probs(chunk)
        top_langs = sorted(lang_probs.items(), key=lambda x: -x[1])[:3]
        logger.debug(f"    [MLX] lang_probs top-3: {top_langs}")

        ar_prob = lang_probs.get("ar", 0.0)
        ur_prob = lang_probs.get("ur", 0.0)
        en_prob = lang_probs.get("en", 0.0)

        # Context-boosted thresholds: if the previous window was Arabic/Urdu,
        # use a much lower lock threshold (0.12). In Islamic lectures, Arabic
        # phrases are often sandwiched between English/Urdu sentences; the short
        # code-switched chunks produce diluted lang_probs (ar≈0.05–0.15) that
        # never reach the cold threshold (0.25). Knowing the speaker was just
        # speaking Arabic makes even ar=0.12 enough to justify locking.
        if prior_language in ("ar", "ur"):
            ar_thresh, ur_thresh, ratio_thresh = 0.12, 0.12, 0.5
        else:
            ar_thresh, ur_thresh, ratio_thresh = 0.25, 0.25, 0.8

        # Malay/Indonesian/Javanese (ms/id/jv) share Arabic-script token distributions.
        # When Whisper detects one of these in an Islamic lecture, sum their probs
        # with ar_prob — they are effectively "Arabic script" signals.
        _ARABIC_SCRIPT_LANGS = {"ms", "id", "jv", "su"}
        ar_script_bonus = sum(lang_probs.get(l, 0.0) for l in _ARABIC_SCRIPT_LANGS)
        ar_prob_eff = ar_prob + ar_script_bonus

        lock_lang: str | None = forced_language
        if forced_language:
            logger.info(f"    [MLX] Language locked by setting: lang='{forced_language}'")
        elif ar_prob_eff >= ar_thresh and ar_prob_eff > en_prob * ratio_thresh:
            lock_lang = "ar"
            logger.info(
                f"    [MLX] Arabic detected (ar={ar_prob:.2f}+script={ar_script_bonus:.2f} "
                f"en={en_prob:.2f} prior={prior_language!r}) — locking to lang='ar'"
            )
        elif ur_prob >= ur_thresh and ur_prob > en_prob * ratio_thresh:
            lock_lang = "ur"
            logger.info(
                f"    [MLX] Urdu detected (ur={ur_prob:.2f} en={en_prob:.2f} "
                f"prior={prior_language!r}) — locking to lang='ur'"
            )

        # Build prompt tuned for the detected language
        prompt = self._build_prompt(language=lock_lang)

        logger.debug(
            f"    [MLX] call: best_of={cfg.best_of}, lock={lock_lang!r}, "
            f"prompt={prompt[:60]!r}{'…' if len(prompt) > 60 else ''}"
        )

        # ── Step 2: primary transcription pass ───────────────────────────────
        raw_segments, detected_lang = self._run_transcribe(
            mlx_whisper, chunk, prompt, language=lock_lang
        )

        logger.info(
            f"    [MLX] detected lang={detected_lang!r}, "
            f"{len(raw_segments)} raw segment(s)"
        )

        # ── Step 3: confidence-triggered retry (for uncertain non-locked chunks)
        raw_segments = self._maybe_retry(
            mlx_whisper, chunk, raw_segments, lang_probs, prompt, offset_ms
        )

        last_text: str = previous_text

        for ws in raw_segments:
            text = (ws.get("text") or "").strip()

            # ── Hallucination guards ──────────────────────────────────────
            hallucinated, reason = is_hallucination(
                text,
                compression_ratio=ws.get("compression_ratio", 0.0),
                avg_log_prob=ws.get("avg_logprob", 0.0),
                no_speech_prob=ws.get("no_speech_prob", 0.0),
                no_speech_threshold=cfg.no_speech_threshold,
                log_prob_threshold=cfg.log_prob_threshold,
                compression_ratio_threshold=cfg.compression_ratio_threshold,
            )
            if hallucinated:
                logger.info(
                    f"    Hallucination filtered ({reason}) "
                    f"[logprob={ws.get('avg_logprob', 0):.3f} "
                    f"no_speech={ws.get('no_speech_prob', 0):.3f} "
                    f"compression={ws.get('compression_ratio', 0):.2f}]: {text[:80]!r}"
                )
                continue

            if is_repetition(text, last_text):
                logger.info(f"    Repetition filtered: {text[:80]!r}")
                continue

            if not text:
                continue

            # ── Language — honour lock_lang, then use lang_probs for disambiguation
            if lock_lang:
                lang = lock_lang
            else:
                lang = detected_lang
            if lang in ("hi", "ur"):
                ur_p = lang_probs.get("ur", 0.0)
                hi_p = lang_probs.get("hi", 0.0)
                if ur_p > 0.10 or hi_p > 0.10:
                    lang = "ur" if ur_p >= hi_p else "hi"
                else:
                    lang = "ur"  # Islamic lecture default
            # Malay/Indonesian script languages carry Arabic text — reclassify as ar
            elif lang in ("ms", "id", "jv", "su"):
                lang = "ar"

            # Fallback: if Whisper returned "en" but the decoded text is majority
            # Arabic characters, trust the text over the language token.
            # This catches code-switched chunks where lock didn't fire but Arabic
            # was still transcribed correctly by the model.
            if lang == "en" and text:
                arabic_chars = sum(1 for c in text if "؀" <= c <= "ۿ" or "ݐ" <= c <= "ݿ")
                total_alpha   = sum(1 for c in text if c.isalpha())
                if total_alpha > 0 and arabic_chars / total_alpha > 0.5:
                    lang = "ar"
                    logger.debug(f"    [MLX] Text is majority Arabic — overriding lang en→ar")

            # ── Confidence ────────────────────────────────────────────────
            avg_logprob = ws.get("avg_logprob", -0.5)
            confidence  = float(np.exp(max(avg_logprob, -10.0)))

            # ── Words ─────────────────────────────────────────────────────
            words: list[Word] = []
            for w in (ws.get("words") or []):
                words.append(Word(
                    text=w["word"],
                    start_ms=(w["start"] * 1000.0) + offset_ms,
                    end_ms=(w["end"]   * 1000.0) + offset_ms,
                    probability=float(w.get("probability", 1.0)),
                ))

            seg = Segment(
                start_ms=(ws["start"] * 1000.0) + offset_ms,
                end_ms=(ws["end"]   * 1000.0) + offset_ms,
                text=text,
                language=lang,
                confidence=confidence,
                words=words,
            )

            last_text = text
            yield seg
