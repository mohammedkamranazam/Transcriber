"""Tests for hallucination detection guards."""
import pytest
from src.transcription.hallucination import is_hallucination, is_repetition

# Defaults mirroring TranscriptionConfig defaults
_NO_SPEECH_THRESH = 0.6
_LOG_PROB_THRESH  = -1.0
_COMP_RATIO_THRESH = 2.4


def _check(text, *, comp=1.5, logp=-0.3, nsp=0.05):
    return is_hallucination(
        text, comp, logp, nsp,
        no_speech_threshold=_NO_SPEECH_THRESH,
        log_prob_threshold=_LOG_PROB_THRESH,
        compression_ratio_threshold=_COMP_RATIO_THRESH,
    )


# ── is_hallucination ──────────────────────────────────────────────────────────

class TestIsHallucination:
    def test_empty_string(self):
        hall, reason = _check("")
        assert hall
        assert reason == "too_short"

    def test_single_char(self):
        hall, reason = _check("a")
        assert hall
        assert reason == "too_short"

    def test_no_speech_prob_high(self):
        hall, reason = _check("some text", nsp=0.9)
        assert hall
        assert reason == "no_speech"

    def test_no_speech_prob_borderline(self):
        hall, _ = _check("some text", nsp=0.6)
        assert hall   # equal to threshold → hallucination

    def test_no_speech_prob_ok(self):
        hall, _ = _check("some text", nsp=0.59)
        assert not hall

    def test_low_log_prob(self):
        hall, reason = _check("some text", logp=-2.0)
        assert not hall

    def test_high_compression_ratio(self):
        hall, reason = _check("some text", comp=3.0)
        assert hall
        assert reason == "high_compression_loop"

    def test_known_pattern_thank_you(self):
        hall, reason = _check("Thank you for watching")
        assert hall
        assert reason == "known_pattern"

    def test_known_pattern_subscribe(self):
        hall, _ = _check("Please subscribe to our channel")
        assert hall

    def test_known_pattern_subtitles(self):
        hall, _ = _check("subtitles by community volunteers")
        assert hall

    def test_known_pattern_dotcom(self):
        hall, _ = _check("visit us at example.com for more")
        assert hall

    def test_valid_english(self):
        hall, _ = _check("In today's lecture we will discuss the concept of Tawheed.")
        assert not hall

    def test_valid_arabic(self):
        hall, _ = _check("بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ")
        assert not hall

    def test_valid_urdu(self):
        hall, _ = _check("یعنی اس کا مطلب یہ ہے کہ اللہ ایک ہے")
        assert not hall

    def test_case_insensitive_pattern(self):
        hall, _ = _check("THANK YOU FOR WATCHING")
        assert hall

    def test_arabic_prompt_leak_pattern(self):
        hall, reason = _check("أهل الرحيم. أهل الرحيم. أهل الرحيم.", comp=1.2)
        assert hall
        assert reason in {"known_pattern", "prompt_leak"}

    def test_unsafe_phonetic_hallucination(self):
        hall, reason = _check("They became niggas.", comp=1.2)
        assert hall
        assert reason == "known_pattern"


# ── is_repetition ─────────────────────────────────────────────────────────────

class TestIsRepetition:
    def test_identical_text(self):
        assert is_repetition("the quick brown fox", "the quick brown fox")

    def test_high_overlap(self):
        assert is_repetition("the quick brown fox", "the quick brown fox jumps")

    def test_low_overlap(self):
        assert not is_repetition("now let us consider this", "the quick brown fox")

    def test_empty_text(self):
        assert not is_repetition("", "")

    def test_empty_previous(self):
        assert not is_repetition("some text", "")

    def test_empty_current(self):
        assert not is_repetition("", "some text")

    def test_single_word_different(self):
        assert not is_repetition("hello", "world")

    def test_threshold_boundary(self):
        # "a b c d e" vs "a b c d f" → 4/6 = 0.667 ≥ 0.6 → repetition
        assert is_repetition("a b c d e", "a b c d f", threshold=0.6)
