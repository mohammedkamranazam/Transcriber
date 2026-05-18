"""
Domain-specific prompt builder for Whisper.

Why prompting matters:
  Whisper's decoder is conditioned on a text prefix ("initial_prompt").
  For multilingual Islamic lectures this prefix:
    - biases spelling of Arabic Quranic phrases toward classical orthography
    - prevents Whisper from transliterating Arabic into Latin script by
      including actual Arabic Unicode — priming the subword token distribution
    - hints that language switching is expected (improves per-token language decisions)
    - provides rolling context from the previous chunk for coherence

Rolling context window:
  For each new chunk (after the first) we pass the last ~220 characters of
  the previous transcript as the prompt instead of the full domain description.
  This keeps consecutive chunks coherent (avoids repeated sentence fragments)
  while not exceeding Whisper's 224-token prompt budget.

Option B: Arabic Unicode in prompt:
  The domain prompt for islamic_lecture now includes a short Arabic sentence.
  Whisper tokenises Arabic script into its own subword tokens. Seeing Arabic
  tokens in the prompt primes the decoder to output Arabic script for heard
  Arabic words rather than phonetic English approximations.
"""
from __future__ import annotations

from .vocabulary import DomainVocabulary

_vocab = DomainVocabulary()

DOMAIN_PROMPTS: dict[str, str] = {
    "islamic_lecture": (
        # English description — sets context
        "This is a multilingual Islamic lecture. The speaker teaches in English, "
        "recites Quranic ayaat and Hadith in Classical Arabic with full diacritical marks (tashkeel), "
        "and explains further in Urdu. Arabic Quranic verses and Hadith narrations appear frequently. "
        "Common phrases: Bismillah, Alhamdulillah, Subhanallah, MashaAllah, InshaAllah, "
        "Allahu Akbar, Jazakallah Khair, Assalamu Alaikum, Ahl al-Ra'y, Nusus, Salaf. "
        # Arabic Unicode seed (Option B) — primes Arabic subword token distribution
        "بسم الله الرحمن الرحيم. أهل الرأي والنصوص. الحمد لله. صلى الله عليه وسلم."
    ),
    "quran_recitation": (
        "This is a recitation of the Holy Quran in Classical Arabic with full tashkeel. "
        "The reciter follows tajweed rules. Each verse ends with a pause. "
        "بسم الله الرحمن الرحيم. الحمد لله رب العالمين. الرحمن الرحيم."
    ),
    "meeting": (
        "This is a professional meeting or technical discussion in English. "
        "The speakers discuss software, engineering, product, or business topics. "
        "Technical terms, product names, and acronyms may appear."
    ),
    "general_multilingual": (
        "This is a spoken recording in English. "
        "The speaker may switch languages occasionally."
    ),
}

# Whisper uses roughly 1 token per 4 characters; budget is 224 tokens ≈ 896 chars.
_TOTAL_PROMPT_CHARS   = 220
_HISTORY_BUFFER_CHARS = 5_000   # how much transcript history to retain

# A short, always-present domain anchor prepended to rolling context.
# For Islamic domains this includes an Arabic seed so every chunk (not just
# the first) gets Arabic Unicode in the prompt, priming Arabic token output.
_DOMAIN_ANCHORS: dict[str, str] = {
    "islamic_lecture":      "Islamic lecture: Quran, Hadith, Arabic, Urdu. بسم الله. أهل الرأي. ",
    "quran_recitation":     "Quran recitation in Classical Arabic. بسم الله الرحمن الرحيم. ",
    "meeting":              "Professional meeting in English. ",
    "general_multilingual": "Spoken English recording. ",
}

# Every N chunks without a prompt reset, force full domain description for one chunk
# to prevent long-term drift away from Islamic terminology.
_DOMAIN_REFRESH_EVERY = 30


class PromptBuilder:
    def __init__(self, domain: str = "islamic_lecture") -> None:
        self._domain      = domain
        self._domain_prompt: str = DOMAIN_PROMPTS.get(domain, DOMAIN_PROMPTS["general_multilingual"])
        self._anchor: str = _DOMAIN_ANCHORS.get(domain, _DOMAIN_ANCHORS["general_multilingual"])
        self._history: str = ""
        self._chunk_count: int = 0

    # ── Public ───────────────────────────────────────────────────────────────

    def get_prompt(self) -> str:
        """
        Returns the prompt for the current chunk.

        Always starts with a short domain anchor (which includes Arabic Unicode
        for Islamic domains) so Whisper retains both domain context and Arabic
        token priming throughout the entire session.

        Every _DOMAIN_REFRESH_EVERY chunks the full domain description is
        emitted instead to prevent long-term semantic drift.
        """
        # Full domain refresh every N chunks, or on the very first chunk
        if self._chunk_count == 0 or not self._history:
            return self._domain_prompt

        # Periodic full-description refresh to re-ground Whisper in the domain
        if self._chunk_count % _DOMAIN_REFRESH_EVERY == 0:
            return self._domain_prompt

        # Hybrid: compact anchor (with Arabic seed) + rolling context tail
        context_budget = _TOTAL_PROMPT_CHARS - len(self._anchor)
        context = self._history[-context_budget:].strip()
        return self._anchor + context

    def update(self, transcript_text: str) -> None:
        """Call after each chunk is transcribed to update the rolling context."""
        self._history += " " + transcript_text
        if len(self._history) > _HISTORY_BUFFER_CHARS:
            self._history = self._history[-_HISTORY_BUFFER_CHARS:]
        self._chunk_count += 1

    def reset(self) -> None:
        self._history = ""
        self._chunk_count = 0

    @property
    def domain_prompt(self) -> str:
        return self._domain_prompt
