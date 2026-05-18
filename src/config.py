"""
Typed configuration dataclasses for the Transcriber application.
All values have sensible defaults targeting maximum accuracy.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


# ── Enumerations ─────────────────────────────────────────────────────────────

class ModelSize(str, Enum):
    TINY             = "tiny"
    BASE             = "base"
    SMALL            = "small"
    MEDIUM           = "medium"
    LARGE_V2         = "large-v2"
    LARGE_V3         = "large-v3"
    LARGE_V3_TURBO   = "large-v3-turbo"


class UrduScript(str, Enum):
    ROMAN    = "roman"
    NASTALIQ = "nastaliq"   # Arabic script (default)


class NoiseReductionMode(str, Enum):
    OFF        = "off"
    STANDARD   = "standard"    # noisereduce (CPU, fast)
    AGGRESSIVE = "aggressive"  # DeepFilterNet (neural, requires deepfilternet package)


class DevicePreference(str, Enum):
    AUTO = "auto"   # MLX (Apple Silicon) → CUDA → CPU
    MLX  = "mlx"   # Apple Silicon GPU/Neural Engine via mlx_whisper
    CUDA = "cuda"
    CPU  = "cpu"


class ComputeType(str, Enum):
    AUTO          = "auto"
    FLOAT16       = "float16"        # CUDA only
    FLOAT32       = "float32"
    INT8          = "int8"           # CPU — fastest
    INT8_FLOAT16  = "int8_float16"   # CUDA — good balance


class LanguageDetectionMode(str, Enum):
    CHUNK   = "chunk"    # one language label per VAD chunk (fast, current default for live)
    SEGMENT = "segment"  # multilingual=True — re-detects per Whisper segment (file mode)


class TranscriptionLanguage(str, Enum):
    AUTO    = "auto"
    ENGLISH = "en"
    ARABIC  = "ar"
    URDU    = "ur"


# ── Sub-configs ───────────────────────────────────────────────────────────────

@dataclass
class AudioConfig:
    noise_reduction:   NoiseReductionMode = NoiseReductionMode.STANDARD
    normalize_loudness: bool              = True
    target_lufs:       float              = -14.0   # EBU R128 broadcast standard
    sample_rate:       int                = 16_000  # Whisper requires 16 kHz


@dataclass
class VADConfig:
    threshold:             float = 0.5    # Silero speech probability threshold
    min_speech_ms:         int   = 250    # Discard segments shorter than this
    min_silence_ms:        int   = 500    # Silence needed to split segments
    speech_pad_ms:         int   = 300    # Padding added around each segment
    max_chunk_duration_s:  float = 29.0   # Whisper hard limit is 30s
    merge_gap_ms:          int   = 500    # Merge consecutive segments within this gap
    chunk_overlap_ms:      float = 500.0  # Overlap when force-splitting long segments


@dataclass
class TranscriptionConfig:
    model_size:                    ModelSize    = ModelSize.LARGE_V3
    device:                        DevicePreference = DevicePreference.AUTO
    compute_type:                  ComputeType  = ComputeType.AUTO
    beam_size:                     int          = 5
    best_of:                       int          = 5
    patience:                      float        = 1.0
    temperature:                   list[float]  = field(
        default_factory=lambda: [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    )
    compression_ratio_threshold:   float        = 2.4
    log_prob_threshold:            float        = -1.0
    no_speech_threshold:           float        = 0.6
    hallucination_silence_threshold: float      = 0.3   # faster-whisper native VAD silence guard
    condition_on_previous_text:    bool         = True
    word_timestamps:               bool         = True
    language_detection_mode:       LanguageDetectionMode = LanguageDetectionMode.SEGMENT
    language:                      TranscriptionLanguage = TranscriptionLanguage.AUTO
    # Confidence-triggered retry (file mode only — disabled for live)
    confidence_retry_enabled:      bool         = True
    confidence_retry_threshold:    float        = 0.45
    confidence_retry_beam:         int          = 10


@dataclass
class LanguageConfig:
    urdu_script:              UrduScript = UrduScript.NASTALIQ
    arabic_normalize_alef:    bool       = False  # Normalize أ إ آ → ا
    arabic_strip_tatweel:     bool       = True   # Remove ـ elongation chars
    arabic_keep_diacritics:   bool       = True   # Keep harakat (tashkeel)


@dataclass
class LLMConfig:
    enabled:                    bool  = False
    model:                      str   = "qwen2.5:7b"      # ollama pull qwen2.5:7b
    ollama_base_url:            str   = "http://localhost:11434"
    max_segments_per_batch:     int   = 10
    skip_high_confidence_above: float = 0.85
    skip_arabic_sub_types:      bool  = True   # never LLM-correct Quran/Hadith Arabic
    timeout_s:                  float = 60.0   # local model can be slower than cloud


@dataclass
class AppConfig:
    audio:          AudioConfig         = field(default_factory=AudioConfig)
    vad:            VADConfig           = field(default_factory=VADConfig)
    transcription:  TranscriptionConfig = field(default_factory=TranscriptionConfig)
    language:       LanguageConfig      = field(default_factory=LanguageConfig)
    llm:            LLMConfig           = field(default_factory=LLMConfig)
    domain_context: str                 = "islamic_lecture"
    model_cache_dir: Path               = field(
        default_factory=lambda: Path.home() / ".cache" / "transcriber" / "models"
    )
