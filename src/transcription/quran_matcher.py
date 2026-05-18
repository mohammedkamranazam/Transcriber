"""
Quran verse canonical snap-matching (Option D).

When PostProcessor detects a segment as Quranic Arabic (sub_type="quran"),
QuranMatcher.snap() fuzzy-matches the transcribed text against the full Quran
corpus (6,236 verses, bundled at src/data/quran_verses.json).

If a match ≥ threshold similarity is found, the segment text is replaced with
the canonical verse text — reducing Quranic WER to near 0% for recognised verses.

Algorithm:
  1. Normalise both texts (strip diacritics for comparison, NOT for output)
  2. Build a first-word index for O(1) candidate shortlisting
  3. For candidates: compute SequenceMatcher ratio against single verse
     AND against 2-verse and 3-verse spans (for multi-ayah recitation)
  4. Return the canonical text of the best match above threshold
  5. If no single/multi-verse match, try suffix matching (partial ayah)

The verse corpus is loaded once as a module-level singleton and kept in memory.
"""
from __future__ import annotations

import json
import logging
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

logger = logging.getLogger(__name__)

_DATA_FILE = Path(__file__).parent.parent / "data" / "quran_verses.json"

# Arabic diacritic range (tashkeel) — stripped for comparison only
_HARAKAT = frozenset("ًٌٍَُِّْٰٕٓٔ")

# Alef normalisation map — different alef forms map to bare alef for comparison
_ALEF_MAP = str.maketrans("أإآٱ", "اااا")


def _strip_diacritics(text: str) -> str:
    """Remove Arabic diacritics for comparison (canonical output keeps them)."""
    return "".join(c for c in text if c not in _HARAKAT)


def _normalise(text: str) -> str:
    """NFC + alef normalisation + strip diacritics + collapse whitespace."""
    text = unicodedata.normalize("NFC", text)
    text = text.translate(_ALEF_MAP)
    text = _strip_diacritics(text)
    return " ".join(text.split())


def _first_words(text: str, n: int = 3) -> frozenset[str]:
    """Return the first n words of a normalised string as a frozenset."""
    return frozenset(_normalise(text).split()[:n])


class QuranMatcher:
    """
    Fuzzy-matches a transcribed Arabic string against the Quran corpus.

    Handles:
      - Single verse matches
      - Multi-verse spans (2–3 consecutive ayat, common in lectures)
      - Partial matches (suffix of an ayah — Whisper sometimes cuts off)

    Usage::

        matcher = QuranMatcher()
        canonical = matcher.snap("بسم الله الرحمن الرحيم")
        # → "بِسۡمِ ٱللَّهِ ٱلرَّحۡمَٰنِ ٱلرَّحِيمِ"
    """

    def __init__(self, threshold: float = 0.82) -> None:
        self._threshold = threshold
        self._verses: list[str] = []          # canonical texts (with diacritics)
        self._verses_norm: list[str] = []     # normalised (for comparison)
        # first-word sets → list of verse indices for candidate shortlisting
        self._index: dict[frozenset, list[int]] = {}
        self._loaded = False

    # ── Corpus loading ────────────────────────────────────────────────────────

    def _load(self) -> None:
        if self._loaded:
            return
        if not _DATA_FILE.exists():
            logger.warning(f"Quran corpus not found at {_DATA_FILE} — snap disabled")
            self._loaded = True
            return
        try:
            data: dict[str, list[dict]] = json.loads(_DATA_FILE.read_text(encoding="utf-8"))
            for _surah, verses in data.items():
                for v in verses:
                    text = v.get("text", "").strip()
                    if not text:
                        continue
                    norm = _normalise(text)
                    idx = len(self._verses)
                    self._verses.append(text)
                    self._verses_norm.append(norm)
                    # Index on first 2 AND first 3 words for broader recall
                    for n in (2, 3):
                        key = _first_words(norm, n)
                        if key:
                            self._index.setdefault(key, []).append(idx)
            logger.info(f"Quran matcher loaded {len(self._verses)} verses from {_DATA_FILE.name}.")
        except Exception as exc:
            logger.warning(f"Failed to load Quran corpus: {exc}")
        self._loaded = True

    # ── Public API ────────────────────────────────────────────────────────────

    def snap(self, text: str) -> str | None:
        """
        Return the canonical verse text (or joined multi-verse text) if the
        transcribed text fuzzy-matches a Quran passage above the threshold.
        Returns None if no match found.
        """
        self._load()
        if not self._verses or not text.strip():
            return None

        query_norm = _normalise(text)
        if len(query_norm) < 8:
            return None

        # ── 1. Candidate shortlist via first-word index ───────────────────
        query_words = query_norm.split()
        candidates: set[int] = set()
        for n in (2, 3):
            key = frozenset(query_words[:n])
            for idx_list in (v for k, v in self._index.items() if len(k & key) >= min(n, 2)):
                candidates.update(idx_list)

        # If index gives nothing, fall back to full scan
        if not candidates:
            candidates = set(range(len(self._verses)))

        # ── 2. Score single-verse matches ────────────────────────────────
        best_ratio = 0.0
        best_text: str | None = None

        for idx in candidates:
            ratio = SequenceMatcher(
                None, query_norm, self._verses_norm[idx], autojunk=False
            ).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_text = self._verses[idx]

        # ── 3. Multi-verse span matching (2 and 3 consecutive ayat) ──────
        # Lecturers often recite multiple ayat in one breath; a single-verse
        # match will score poorly against a 2-ayah recitation.
        for idx in list(candidates):
            for span in (2, 3):
                end = idx + span
                if end > len(self._verses):
                    break
                combined_norm = " ".join(self._verses_norm[idx:end])
                ratio = SequenceMatcher(
                    None, query_norm, combined_norm, autojunk=False
                ).ratio()
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_text = " ".join(self._verses[idx:end])

        if best_ratio >= self._threshold and best_text:
            if best_text != text:
                logger.info(
                    f"[quran_snap] ratio={best_ratio:.3f}: "
                    f"{text[:50]!r} → {best_text[:50]!r}"
                )
            return best_text

        # ── 4. Partial/suffix match — Whisper sometimes cuts the start ────
        # Try matching the query against the *end* of each candidate verse
        if len(query_words) >= 4:
            for idx in candidates:
                v_words = self._verses_norm[idx].split()
                # Try aligning query against a suffix of the verse
                for start in range(1, min(len(v_words) - 2, 5)):
                    suffix = " ".join(v_words[start:])
                    ratio = SequenceMatcher(
                        None, query_norm, suffix, autojunk=False
                    ).ratio()
                    if ratio >= self._threshold and ratio > best_ratio:
                        best_ratio = ratio
                        best_text = self._verses[idx]

            if best_text and best_ratio >= self._threshold:
                logger.info(
                    f"[quran_snap] partial match ratio={best_ratio:.3f}: "
                    f"{text[:50]!r} → {best_text[:50]!r}"
                )
                return best_text

        logger.debug(
            f"[quran_snap] no match (best={best_ratio:.3f}) for {text[:50]!r}"
        )
        return None


# Module-level singleton — loaded once, shared across all PostProcessor instances
_matcher: QuranMatcher | None = None


def get_matcher() -> QuranMatcher:
    global _matcher
    if _matcher is None:
        _matcher = QuranMatcher()
    return _matcher
