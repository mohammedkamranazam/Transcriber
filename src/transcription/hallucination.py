"""
Hallucination detection for Whisper output.

Whisper is known to hallucinate on silent or near-silent audio,
producing repetitive text, nonsense, or well-known phrase patterns
("Thank you for watching", subtitle boilerplate, etc.).

Guards applied (in engine, after each segment):
  1. no_speech_prob  → segment-level silence detection
  2. avg_logprob     → low model confidence
  3. compression_ratio → repetitive text (high gzip ratio)
  4. Known bad patterns (case-insensitive substring match)
  5. Semantic repetition with the immediately preceding segment
  6. Intra-segment phrase loop detection (e.g. "the first thing is that" × 40)
"""
from __future__ import annotations

import re

# ── Known Whisper hallucination patterns ──────────────────────────────────────
#
# These appear in the wild when Whisper receives silence or applause.
# All comparisons are lower-cased.

_BAD_PATTERNS: tuple[str, ...] = (
    # Generic subtitle/meta boilerplate
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "like and subscribe",
    "subtitles by",
    "subtitles made by",
    "transcribed by",
    "translation by",
    "amara.org",
    "dotsub.com",
    "www.",
    ".com",
    ".net",
    ".org",
    "[music]",
    "[applause]",
    "[laughter]",
    "[inaudible]",
    "[silence]",
    "(music)",
    "(applause)",
    # Common Whisper hallucinations on silence / background noise — generic
    "arabic quranic verses",
    "hadith narrations appear",
    "common phrases and hadith",
    "quranic verses and hadith",
    "narrations appear frequently",
    # Prompt leakage seen in live Islamic lecture mode.  "أهل الرحيم" is not a
    # meaningful target phrase here; it appears when the Arabic seed leaks and
    # Whisper loops on الرحمن الرحيم-like tokens.
    "أهل الرحيم",
    "اهل الرحيم",
    "بسم الله الرحمن الرحيم. أهل",
    "بسم الله الرحمن الرحيم. اهل",
    "صلى الله عليه وسلم. أهل",
    "صلى الله عليه وسلم. اهل",
    # Unsafe phonetic hallucination observed when Arabic speech is decoded as
    # English.  Keep this narrow so legitimate discussion is not broadly censored.
    "they became niggas",
)

# ── Dhikr patterns — conditional: only filter when no_speech_prob is high ────
#
# "subhanallah subhanallah" and "allahu akbar allahu akbar" are legitimate
# repeated dhikr that a speaker may actually say.  They should only be
# filtered when no_speech_prob > 0.3 (i.e. Whisper itself doubts there is
# speech), not unconditionally.
_DHIKR_REPETITION_PATTERNS: tuple[str, ...] = (
    "subhanallah subhanallah",
    "allahu akbar allahu akbar",
    "subhanallah wa bihamdihi subhanallah",
    "la ilaha illallah la ilaha",
)

# Compiled regexes for fast matching
_BAD_PATTERNS_RE = re.compile(
    "|".join(re.escape(p) for p in _BAD_PATTERNS),
    re.IGNORECASE,
)
_DHIKR_RE = re.compile(
    "|".join(re.escape(p) for p in _DHIKR_REPETITION_PATTERNS),
    re.IGNORECASE,
)

# no_speech_prob above this level → dhikr repetition is treated as hallucination
_DHIKR_NO_SPEECH_THRESHOLD = 0.3

# Minimum phrase repetitions within a single segment to classify as a loop
_LOOP_MIN_REPETITIONS = 4

# ── Intra-segment loop detection ─────────────────────────────────────────────

def _has_phrase_loop(text: str, min_reps: int = _LOOP_MIN_REPETITIONS) -> bool:
    """
    Detect when Whisper has looped on a short phrase within a single segment.
    E.g. "the first thing is that the first thing is that ..." repeated 40 times.

    Strategy: build n-grams (n=3..6 words) and check if any n-gram appears
    >= min_reps times. This catches loops that gzip compression ratio misses
    when no_speech_prob is low (real speech, model just got stuck).
    """
    words = text.lower().split()
    total = len(words)
    if total < min_reps * 3:
        return False

    for n in range(3, 7):
        if total < n * min_reps:
            continue
        counts: dict[tuple, int] = {}
        for i in range(total - n + 1):
            gram = tuple(words[i:i + n])
            counts[gram] = counts.get(gram, 0) + 1
            if counts[gram] >= min_reps:
                return True
    return False


def _has_arabic_prompt_leak(text: str) -> bool:
    """Detect repeated Arabic seed fragments that should never be emitted."""
    # Handle Arabic punctuation/spacing variants before token loop checks.
    compact = re.sub(r"[\s.،]+", " ", text.strip())
    if compact.count("أهل الرحيم") >= 1 or compact.count("اهل الرحيم") >= 1:
        return True
    if compact.count("بسم الله الرحمن الرحيم") >= 2:
        return True
    if compact.count("صلى الله عليه وسلم") >= 3 and len(compact.split()) <= 20:
        return True
    return False


# ── Public API ────────────────────────────────────────────────────────────────

def is_hallucination(
    text: str,
    compression_ratio: float,
    avg_log_prob: float,
    no_speech_prob: float,
    no_speech_threshold: float = 0.6,
    log_prob_threshold: float  = -1.0,
    compression_ratio_threshold: float = 2.4,
) -> tuple[bool, str]:
    """
    Determine whether a Whisper segment is likely hallucinated.

    Returns:
        (is_hallucinated, reason_code)
    """
    stripped = text.strip()

    if len(stripped) < 2:
        return True, "too_short"

    if no_speech_prob >= no_speech_threshold:
        return True, "no_speech"

    # NOTE: avg_log_prob check removed — faster-whisper already applies log_prob_threshold
    # internally and discards segments below it. Re-checking here double-filters and drops
    # real speech with low confidence (mic audio routinely scores between -1.0 and -2.0).

    # Compression ratio: high = repetitive text.
    # Always flag when very high (>= 3.0) — that level only occurs in loops, never real speech.
    # For moderate ratios (threshold..3.0), require no_speech_prob to also be elevated,
    # to avoid suppressing genuine dhikr (Subhanallah × N) with low no_speech_prob.
    if compression_ratio >= 3.0:
        return True, "high_compression_loop"
    if compression_ratio > compression_ratio_threshold and no_speech_prob >= 0.3:
        return True, "high_compression"

    if _BAD_PATTERNS_RE.search(stripped):
        return True, "known_pattern"

    if _has_arabic_prompt_leak(stripped):
        return True, "prompt_leak"

    # Dhikr repetition: only filter when Whisper itself doubts speech presence
    if no_speech_prob >= _DHIKR_NO_SPEECH_THRESHOLD and _DHIKR_RE.search(stripped):
        return True, "dhikr_repetition_on_silence"

    # Intra-segment phrase loop — Whisper gets stuck regardless of no_speech_prob
    if _has_phrase_loop(stripped):
        return True, "phrase_loop"

    return False, ""


def is_repetition(text: str, previous_text: str, threshold: float = 0.6) -> bool:
    """
    Return True if `text` is semantically too close to `previous_text`
    (word-set Jaccard similarity above `threshold`).

    Used to catch the common Whisper bug where a segment is emitted twice
    verbatim (especially at chunk boundaries).
    """
    if not text or not previous_text:
        return False

    words      = set(text.lower().split())
    prev_words = set(previous_text.lower().split())

    if not words or not prev_words:
        return False

    intersection = words & prev_words
    union        = words | prev_words
    jaccard      = len(intersection) / len(union) if union else 0.0

    return jaccard >= threshold
