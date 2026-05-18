"""
Transcription engine — wraps faster-whisper with:
  - Automatic device / compute-type selection (MLX → CUDA → CPU)
  - VAD-boundary-aware chunking (segments come in from vad.py)
  - Domain prompt injection + rolling context between chunks
  - Per-segment hallucination filtering
  - Word-level timestamp extraction
  - Hindi → Urdu language remapping

Use build_engine() to get the right engine for the current hardware.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterator

import numpy as np

from ..audio.vad import SpeechSegment
from ..config import ComputeType, DevicePreference, LanguageDetectionMode, TranscriptionConfig
from .hallucination import is_hallucination, is_repetition
from .prompt import PromptBuilder
from .retrier import ConfidenceRetrier
from .segment import Segment, Word
from .vocabulary import DomainVocabulary

logger = logging.getLogger(__name__)

_MIN_CHUNK_SAMPLES = 1600   # 0.1 s at 16 kHz — skip shorter chunks

# ── Global model cache ────────────────────────────────────────────────────────
# Keyed by (model_id, device, compute_type). Shared across all TranscriptionEngine
# instances in the same process — prewarm and live transcription reuse the same
# loaded WhisperModel object, avoiding two models competing for CPU threads.
_MODEL_CACHE: dict[tuple, object] = {}


# ── Device selection ──────────────────────────────────────────────────────────

def _is_mlx_available() -> bool:
    """True when mlx_whisper is installed and we're on Apple Silicon."""
    try:
        import mlx_whisper  # noqa: F401
        import torch
        return torch.backends.mps.is_available()
    except ImportError:
        return False


def _resolve_device(cfg: TranscriptionConfig) -> tuple[str, str]:
    """Return (device_str, compute_type_str) for WhisperModel."""
    device = cfg.device
    ct     = cfg.compute_type

    if device == DevicePreference.AUTO:
        try:
            import torch
            if torch.cuda.is_available():
                device = DevicePreference.CUDA
            else:
                device = DevicePreference.CPU
        except ImportError:
            device = DevicePreference.CPU

    device_str = device.value if hasattr(device, "value") else str(device)

    if ct == ComputeType.AUTO:
        ct_str = "float16" if device_str == "cuda" else "int8"
    else:
        ct_str = ct.value if hasattr(ct, "value") else str(ct)

    return device_str, ct_str


def _is_model_cached(model_id: str, cache_dir: Path) -> bool:
    """
    Return True if a faster-whisper / HuggingFace snapshot for this model
    already exists on disk.  faster-whisper stores models under names like
    'models--Systran--faster-whisper-large-v3' or
    'models--mobiuslabsgmbh--faster-whisper-large-v3-turbo'.
    We check both the app cache dir and the default HF cache dir.
    """
    # Map short model names to known HuggingFace repo IDs
    _HF_REPOS = {
        "large-v3":       "Systran/faster-whisper-large-v3",
        "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "large-v2":       "Systran/faster-whisper-large-v2",
        "medium":         "Systran/faster-whisper-medium",
        "small":          "Systran/faster-whisper-small",
        "base":           "Systran/faster-whisper-base",
        "tiny":           "Systran/faster-whisper-tiny",
    }
    repo = _HF_REPOS.get(model_id, f"Systran/faster-whisper-{model_id}")
    folder = "models--" + repo.replace("/", "--")

    dirs_to_check = [
        cache_dir / folder,
        Path.home() / ".cache" / "huggingface" / "hub" / folder,
    ]
    for d in dirs_to_check:
        if (d / "snapshots").exists():
            return True
    return False


# ── Engine ────────────────────────────────────────────────────────────────────

class TranscriptionEngine:
    """
    Transcribes a list of speech segments from a pre-processed audio array.

    Usage::

        engine = TranscriptionEngine(config)
        segments = engine.transcribe(audio_float32, speech_segments, sr=16000)
    """

    def __init__(
        self,
        config: TranscriptionConfig,
        model_cache_dir: Path | None = None,
        domain: str = "islamic_lecture",
    ) -> None:
        self.config = config
        self._model_cache_dir = model_cache_dir
        self._model = None
        self._prompt = PromptBuilder(domain)
        self._device, self._compute_type = _resolve_device(config)
        self._retrier = ConfidenceRetrier()
        self._hotwords = DomainVocabulary().build_hotwords_string(domain)

        logger.info(
            f"Engine ready: model={config.model_size.value}, "
            f"device={self._device}, compute_type={self._compute_type}"
        )

    # ── Public ───────────────────────────────────────────────────────────────

    def transcribe(
        self,
        audio: np.ndarray,
        speech_segments: list[SpeechSegment],
        sr: int = 16_000,
        progress_callback=None,
        prior_language: str | None = None,
    ) -> list[Segment]:
        """
        Transcribe all speech segments from a pre-processed audio array.

        Args:
            audio:             float32 1-D array at `sr` Hz
            speech_segments:   VAD output (from VADSegmenter.segment())
            sr:                sample rate (must match audio)
            progress_callback: optional callable(done: int, total: int)
            prior_language:    language of the last emitted segment from a
                               previous call (enables context-boosted lock)

        Returns:
            List of Segment objects in chronological order.
        """
        self._ensure_model()
        self._prompt.reset()

        results: list[Segment] = []
        previous_text: str = ""
        last_language: str | None = prior_language
        total = len(speech_segments)

        logger.info(f"Transcribing {total} VAD segment(s) from {len(audio)/sr:.1f}s of audio")

        for i, vad_seg in enumerate(speech_segments):
            audio_chunk = audio[vad_seg.start_sample : vad_seg.end_sample]

            if len(audio_chunk) < _MIN_CHUNK_SAMPLES:
                logger.debug(f"  Chunk {i+1}/{total}: too short ({len(audio_chunk)} samples), skipping.")
                continue

            logger.info(
                f"  [{i+1}/{total}] VAD chunk {vad_seg.start_ms/1000:.2f}s – {vad_seg.end_ms/1000:.2f}s "
                f"({vad_seg.duration_s:.2f}s)"
            )

            try:
                chunk_segs = list(
                    self._transcribe_chunk(
                        audio_chunk, vad_seg.start_ms, previous_text,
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

        logger.info(f"Transcription complete: {len(results)} segment(s) produced")

        return results

    # ── Private ───────────────────────────────────────────────────────────────

    def _ensure_model(self) -> None:
        if self._model is not None:
            return

        from faster_whisper import WhisperModel
        import os

        model_id   = self.config.model_size.value
        cache_key  = (model_id, self._device, self._compute_type)

        # Return cached instance if already loaded in this process
        if cache_key in _MODEL_CACHE:
            self._model = _MODEL_CACHE[cache_key]
            logger.info(f"Whisper '{model_id}' reused from process cache")
            return

        kwargs: dict = {}
        if self._model_cache_dir:
            kwargs["download_root"] = str(self._model_cache_dir)

        cache_dir = self._model_cache_dir or (Path.home() / ".cache" / "huggingface" / "hub")
        if _is_model_cached(model_id, cache_dir):
            kwargs["local_files_only"] = True
            logger.info(f"Loading Whisper '{model_id}' from local cache (offline)…")
        else:
            logger.info(f"Loading Whisper '{model_id}' — will download if needed…")

        cpu_count  = os.cpu_count() or 4
        cpu_threads = max(4, cpu_count - 1)   # leave 1 core for OS/audio/asyncio
        if self._device == "cpu":
            kwargs["cpu_threads"] = cpu_threads
            kwargs["num_workers"] = 1
            logger.info(f"CTranslate2: cpu_threads={cpu_threads}, num_workers=1")

        model = WhisperModel(
            model_id,
            device=self._device,
            compute_type=self._compute_type,
            **kwargs,
        )
        _MODEL_CACHE[cache_key] = model
        self._model = model
        logger.info(f"Whisper '{model_id}' loaded and cached in process")

    def _detect_language(self, chunk: np.ndarray) -> dict[str, float]:
        """Run faster-whisper's detect_language() to get per-language probabilities."""
        try:
            _, probs = self._model.detect_language(chunk)
            return dict(probs) if probs else {}
        except Exception as exc:
            logger.debug(f"    detect_language failed: {exc}")
            return {}

    def _transcribe_chunk(
        self,
        chunk: np.ndarray,
        offset_ms: float,
        previous_text: str,
        prior_language: str | None = None,
    ) -> Iterator[Segment]:
        """
        Run Whisper on a single audio chunk and yield Segment objects.
        Timestamps are adjusted by offset_ms to get absolute positions.

        Option A: detect language probabilities first; if Arabic dominates
        (≥ 0.45 and clearly beats English), lock to language='ar' so the
        decoder operates in full Arabic mode rather than transliterating heard
        Arabic words as phonetic English approximations.
        """
        cfg = self.config
        forced_language = None if cfg.language.value == "auto" else cfg.language.value
        use_multilingual = (
            cfg.language_detection_mode == LanguageDetectionMode.SEGMENT
            and forced_language is None
        )
        current_prompt = self._prompt.get_prompt()

        # ── Option A: Arabic/Urdu language-lock ──────────────────────────
        lang_probs = {} if forced_language else self._detect_language(chunk)
        ar_prob    = lang_probs.get("ar", 0.0)
        ur_prob    = lang_probs.get("ur", 0.0)
        en_prob    = lang_probs.get("en", 0.0)

        # Context-boosted threshold: if previous window was Arabic/Urdu, lower
        # the lock bar so code-switched Arabic phrases in English explanation get
        # locked correctly (mirrors MLXEngine behaviour).
        if prior_language in ("ar", "ur"):
            ar_thresh, ur_thresh, ratio_thresh = 0.12, 0.12, 0.5
        else:
            ar_thresh, ur_thresh, ratio_thresh = 0.25, 0.25, 0.8

        # Malay/Indonesian/Javanese share Arabic-script token distributions.
        # Sum their probs with ar_prob as an effective "Arabic script" signal.
        _ARABIC_SCRIPT_LANGS = {"ms", "id", "jv", "su"}
        ar_script_bonus = sum(lang_probs.get(l, 0.0) for l in _ARABIC_SCRIPT_LANGS)
        ar_prob_eff = ar_prob + ar_script_bonus

        lock_lang: str | None = forced_language
        if forced_language:
            logger.info(f"    Language locked by setting: lang='{forced_language}'")
        elif ar_prob_eff >= ar_thresh and ar_prob_eff > en_prob * ratio_thresh:
            lock_lang = "ar"
            logger.info(
                f"    [A] Arabic detected (ar={ar_prob:.2f}+script={ar_script_bonus:.2f} "
                f"en={en_prob:.2f} prior={prior_language!r}) — locking to lang='ar'"
            )
        elif ur_prob >= ur_thresh and ur_prob > en_prob * ratio_thresh:
            lock_lang = "ur"
            logger.info(
                f"    [A] Urdu detected (ur={ur_prob:.2f} en={en_prob:.2f} "
                f"prior={prior_language!r}) — locking to lang='ur'"
            )

        # For Arabic-locked chunks, prepend Arabic seed to the prompt so the
        # decoder starts in Arabic token space (mirrors MLXEngine behaviour)
        if lock_lang == "ar":
            arabic_seed = "الحمد لله. صلى الله عليه وسلم. الله أكبر. "
            budget = max(0, 400 - len(arabic_seed))
            current_prompt = arabic_seed + current_prompt[:budget]

        logger.debug(
            f"    Whisper call: multilingual={use_multilingual}, lock={lock_lang!r}, "
            f"beam={cfg.beam_size}, hotwords={'yes' if self._hotwords else 'no'}, "
            f"prompt={current_prompt[:60]!r}{'…' if len(current_prompt) > 60 else ''}"
        )

        whisper_segments_iter, info = self._model.transcribe(
            chunk,
            language=lock_lang,                         # None = auto-detect, or locked lang
            task="transcribe",
            beam_size=cfg.beam_size,
            best_of=cfg.best_of,
            patience=cfg.patience,
            temperature=cfg.temperature,
            compression_ratio_threshold=cfg.compression_ratio_threshold,
            log_prob_threshold=cfg.log_prob_threshold,
            no_speech_threshold=cfg.no_speech_threshold,
            hallucination_silence_threshold=cfg.hallucination_silence_threshold,
            condition_on_previous_text=cfg.condition_on_previous_text,
            initial_prompt=current_prompt,
            word_timestamps=cfg.word_timestamps,
            hotwords=self._hotwords if self._hotwords else None,
            multilingual=use_multilingual if not lock_lang else False,
            vad_filter=False,   # we do our own VAD
        )
        whisper_segments = list(whisper_segments_iter)

        logger.info(
            f"    Whisper detected lang={info.language!r} "
            f"(no_speech_prob={getattr(info, 'no_speech_prob', 'n/a')!r}), "
            f"{len(whisper_segments)} raw segment(s)"
        )

        # Confidence-triggered retry: re-run low-confidence chunks with language locked
        whisper_segments = self._retrier.maybe_retry(
            chunk, whisper_segments, info,
            offset_ms=offset_ms,
            whisper_model=self._model,
            config=cfg,
            prompt=current_prompt,
        )

        last_text: str = previous_text

        for ws in whisper_segments:
            text = ws.text.strip()

            # ── Hallucination guards ──────────────────────────────────────
            hallucinated, reason = is_hallucination(
                text,
                compression_ratio=ws.compression_ratio,
                avg_log_prob=ws.avg_logprob,
                no_speech_prob=ws.no_speech_prob,
                no_speech_threshold=cfg.no_speech_threshold,
                log_prob_threshold=cfg.log_prob_threshold,
                compression_ratio_threshold=cfg.compression_ratio_threshold,
            )
            if hallucinated:
                logger.info(
                    f"    Hallucination filtered ({reason}) "
                    f"[logprob={ws.avg_logprob:.3f} no_speech={ws.no_speech_prob:.3f} "
                    f"compression={ws.compression_ratio:.2f}]: {text[:80]!r}"
                )
                continue

            if is_repetition(text, last_text):
                logger.info(f"    Repetition filtered: {text[:80]!r}")
                continue

            if not text:
                continue

            # ── Language ──────────────────────────────────────────────────
            if lock_lang:
                lang = lock_lang
            elif use_multilingual and hasattr(ws, "language") and ws.language:
                lang = ws.language.lower()
            else:
                lang = (info.language or "unk").lower()

            # Urdu/Hindi disambiguation via all_language_probs
            if lang in ("hi", "ur"):
                all_probs = getattr(info, "all_language_probs", None) or []
                prob_map  = dict(all_probs) if all_probs else lang_probs
                ur_p = prob_map.get("ur", 0.0)
                hi_p = prob_map.get("hi", 0.0)
                if ur_p > 0.10 or hi_p > 0.10:
                    lang = "ur" if ur_p >= hi_p else "hi"
                else:
                    lang = "ur"
            # Malay/Indonesian/Javanese carry Arabic text — reclassify
            elif lang in ("ms", "id", "jv", "su"):
                lang = "ar"

            # Fallback: if Whisper returned "en" but output is majority Arabic characters,
            # trust the text content over the language token.
            if lang == "en" and text:
                arabic_chars = sum(1 for c in text if "؀" <= c <= "ۿ" or "ݐ" <= c <= "ݿ")
                total_alpha   = sum(1 for c in text if c.isalpha())
                if total_alpha > 0 and arabic_chars / total_alpha > 0.5:
                    lang = "ar"
                    logger.debug(f"    Text is majority Arabic — overriding lang en→ar")

            # ── Confidence ────────────────────────────────────────────────
            confidence = float(np.exp(max(ws.avg_logprob, -10.0)))

            # ── Words ─────────────────────────────────────────────────────
            words: list[Word] = []
            if ws.words:
                for w in ws.words:
                    words.append(Word(
                        text=w.word,
                        start_ms=(w.start * 1000.0) + offset_ms,
                        end_ms=(w.end   * 1000.0) + offset_ms,
                        probability=w.probability,
                    ))

            seg = Segment(
                start_ms=(ws.start * 1000.0) + offset_ms,
                end_ms=(ws.end   * 1000.0) + offset_ms,
                text=text,
                language=lang,
                confidence=confidence,
                words=words,
            )

            last_text = text
            yield seg


# ── Engine factory ────────────────────────────────────────────────────────────

def build_engine(
    config: TranscriptionConfig,
    model_cache_dir: Path | None = None,
    domain: str = "islamic_lecture",
):
    """
    Return the best available transcription engine for this hardware:
      - MLXEngine   on Apple Silicon (mlx_whisper installed + MPS available)
      - TranscriptionEngine  everywhere else (faster-whisper / CTranslate2)

    Both have the same .transcribe() and ._ensure_model() interface.
    """
    use_mlx = (
        config.device in (DevicePreference.AUTO, DevicePreference.MLX)
        and _is_mlx_available()
    )

    if use_mlx:
        from .mlx_engine import MLXEngine
        logger.info("build_engine → MLXEngine (Apple Silicon GPU/Neural Engine)")
        return MLXEngine(config, model_cache_dir=model_cache_dir, domain=domain)

    logger.info("build_engine → TranscriptionEngine (faster-whisper / CTranslate2)")
    return TranscriptionEngine(config, model_cache_dir=model_cache_dir, domain=domain)
