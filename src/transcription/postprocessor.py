"""
Language-aware text post-processing for each transcribed segment.

English:
  - Capitalise the first letter of each segment.

Arabic:
  - NFC Unicode normalisation + alef normalisation.
  - Strip tatweel (ـ) elongation characters.
  - Detect Quranic sub-type (bismillah, dense tashkeel, high Arabic ratio).
  - Detect Hadith sub-type (narration chain keywords OR common hadith openings).
  - Quran snap: replace detected Quranic text with canonical verse (Option D).

Urdu:
  - NFC Unicode normalisation.
  - Remap language code from "hi" (Whisper often misidentifies Urdu as Hindi).

Language-agnostic:
  - Strip leading/trailing whitespace.
"""
from __future__ import annotations

import logging
import re
import unicodedata

from .quran_matcher import get_matcher
from .segment import Segment

logger = logging.getLogger(__name__)

# ── Arabic constants ──────────────────────────────────────────────────────────

TATWEEL = "ـ"   # Arabic tatweel / kashida (aesthetic elongation)

# Tashkeel range (fathatan → shadda)
_TASHKEEL_START = 0x064B
_TASHKEEL_END   = 0x065F

# Arabic Unicode block (main block only — sufficient for detection)
_ARABIC_BLOCK_START = 0x0600
_ARABIC_BLOCK_END   = 0x06FF

# Alef normalisation — different alef forms to bare alef for detection/matching
_ALEF_MAP = str.maketrans("أإآٱ", "اااا")

# ── Sub-type detection patterns ───────────────────────────────────────────────

# Formal hadith chain-of-narration openings
_HADITH_ISNAD_RE = re.compile(
    r"(قَالَ\s+رَسُولُ|حَدَّثَنَا|أَخْبَرَنَا|رَوَى\s+عَنْ|عَنِ\s+ابْنِ|عَنْ\s+أَبِي)",
    re.UNICODE,
)

# Informal hadith openings common in lectures (without full tashkeel)
_HADITH_INFORMAL_RE = re.compile(
    r"(قال\s+رسول|قال\s+النبي|عن\s+النبي|روى|حديث|عن\s+ابن|عن\s+ابي|عن\s+أبي"
    r"|قال\s+الله|أخرجه|رواه|ثبت\s+عن)",
    re.UNICODE,
)

# Hadith/athar-like phrases common in Islamic lectures.  These are not Quran
# even when MLX emits diacritics, so classify them before Quran heuristics.
_ATHAR_MARKERS_RE = re.compile(
    r"(إن\s+هذا\s+علم\s+الدين|ان\s+هذا\s+علم\s+الدين"
    r"|فانظر\s+(?:عمن|عن\s+من)\s+تأخذون\s+دينكم"
    r"|يحقرون\s+الصلاة\s+عند\s+صلاتهم|احقرون\s+صلاتكم\s+عند\s+صلاتهم"
    r"|أطاعوا\s+العلم|اضاعوا\s+العلم|أضاعوا\s+العلم"
    r"|فخرجوا\s+على\s+أم[ةت]?\s+محمد|فخرجوا\s+على\s+ام[ةت]?\s+محمد"
    r"|بأسيافهم|باسيافهم|الخوارج|خوارج)",
    re.UNICODE,
)

# Bismillah (both with and without full tashkeel, and with alef variants)
_BISMILLAH_RE = re.compile(
    r"(بِسْمِ\s*اللَّهِ|بسم\s*الله|بِسۡمِ\s*ٱللَّهِ)",
    re.UNICODE,
)

# Common Quranic opening markers beyond bismillah
_QURAN_MARKERS_RE = re.compile(
    # Muqattaat: ALL must be isolated tokens (preceded/followed by whitespace or start/end).
    # Arabic \b is unreliable — "الم" appears inside "عالم", "حم" inside "رحم" etc.
    r"((?<!\S)(?:الم|الر|المر|عسق|كهيعص|حم|طه|يس|ص|ق|ن)(?!\S)"
    r"|إِنَّا\s+أَعْطَيْنَاكَ"                                  # Al-Kawthar
    r"|قُلْ\s+هُوَ\s+اللَّهُ"                                   # Al-Ikhlas
    r"|قُلْ\s+أَعُوذُ"                                          # Al-Falaq/An-Nas
    r"|الْحَمْدُ\s+لِلَّهِ\s+رَبِّ)"                           # Al-Fatiha
    ,
    re.UNICODE,
)

# Minimum ratio of Arabic characters for Quran/Hadith detection
_ARABIC_RATIO_THRESHOLD = 0.55
_TASHKEEL_MIN_COUNT     = 6    # must have at least this many diacritics (raised from 3)

# Phrases that appear in any Arabic Islamic speech — NOT Quran-specific.
# Prevent tashkeel heuristic from tagging them as Quran.
_NON_QURAN_PHRASES_RE = re.compile(
    r"(صلى\s*الله\s*عليه|رحمه?\s*الله|رضي\s*الله|رحمهم\s*الله"
    r"|قال\s+[ا-ي]|ابن\s+[ا-ي]|بن\s+[ا-ي]|العلماء|الأمة|الدنيا)",
    re.UNICODE,
)
# Latin characters indicate code-switching — Quran is never mixed with Latin
_LATIN_RE = re.compile(r"[A-Za-z]{3,}", re.UNICODE)

# ── Post-processor ────────────────────────────────────────────────────────────

class PostProcessor:
    """
    Processes a list of Segment objects in-place, returning the same list.
    Designed to be re-used across sessions (stateless).
    """

    # Languages allowed in output — anything else is reclassified by text content.
    _ALLOWED = frozenset({"en", "ar", "ur"})
    # Arabic-script languages that Whisper confuses with Arabic
    _AR_SCRIPT = frozenset({"ms", "id", "jv", "su", "fa", "ps"})

    def process(self, segments: list[Segment]) -> list[Segment]:
        for seg in segments:
            seg.text = seg.text.strip()
            if not seg.text:
                continue

            # ── Language normalisation ────────────────────────────────────────
            # Remap Hindi → Urdu
            if seg.language == "hi":
                seg.language = "ur"
            # Reclassify Arabic-script lookalikes → ar
            elif seg.language in self._AR_SCRIPT:
                seg.language = "ar"
            # Any other unsupported language: classify by text content
            elif seg.language not in self._ALLOWED:
                arabic_chars = sum(1 for c in seg.text if "؀" <= c <= "ۿ")
                latin_chars  = sum(1 for c in seg.text if c.isascii() and c.isalpha())
                if arabic_chars > latin_chars:
                    seg.language = "ar"
                else:
                    seg.language = "en"
            elif seg.language == "ar":
                arabic_chars = sum(1 for c in seg.text if "؀" <= c <= "ۿ")
                latin_chars  = sum(1 for c in seg.text if c.isascii() and c.isalpha())
                latin_words = len(_LATIN_RE.findall(seg.text))
                alpha_total = arabic_chars + latin_chars
                arabic_ratio = arabic_chars / alpha_total if alpha_total else 0.0
                if latin_chars > arabic_chars or (latin_words >= 2 and arabic_ratio < 0.65):
                    seg.language = "en"

            if seg.language == "en":
                seg.text = _process_english(seg.text)
            elif seg.language == "ar":
                seg.text = _process_arabic(seg.text)
                _detect_arabic_sub_type(seg)
            elif seg.language == "ur":
                seg.text = _process_urdu(seg.text)

        return segments


# ── Language handlers ─────────────────────────────────────────────────────────

def _process_english(text: str) -> str:
    if text and not text[0].isupper():
        text = text[0].upper() + text[1:]
    return text


def _process_arabic(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace(TATWEEL, "")
    # Strip punctuation artifacts at edges (period, Arabic comma, question mark)
    text = text.strip(".,،؟?!​")
    return text


def _process_urdu(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _detect_arabic_sub_type(seg: Segment) -> None:
    """Set seg.sub_type to 'quran' or 'hadith' when pattern matches.
    When Quranic, also attempt to snap the text to the canonical verse."""
    if seg.sub_type is not None:
        if seg.sub_type == "quran":
            _try_quran_snap(seg)
        return

    text = seg.text
    text_norm = text.translate(_ALEF_MAP)  # normalise alef for matching

    # ── Hadith: formal isnad OR informal opening ──────────────────────────
    if (_HADITH_ISNAD_RE.search(text)
            or _HADITH_INFORMAL_RE.search(text_norm)
            or _ATHAR_MARKERS_RE.search(text_norm)):
        seg.sub_type = "hadith"
        logger.info(f"[post] sub_type=hadith: {text[:60]!r}")
        return

    # ── Quran: require an explicit marker or a successful corpus snap. Dense
    # tashkeel alone is not enough in lectures because Hadith/athar quotations
    # are also often emitted with diacritics by Whisper.
    if _BISMILLAH_RE.search(text_norm) or _QURAN_MARKERS_RE.search(text):
        seg.sub_type = "quran"
        logger.info(f"[post] sub_type=quran detected: {text[:60]!r}")
        _try_quran_snap(seg)
        return

    if _has_quranic_profile(text):
        canonical = _find_quran_snap(text)
        if canonical:
            seg.sub_type = "quran"
            logger.info(f"[post] sub_type=quran detected by corpus: {text[:60]!r}")
            if canonical != seg.text:
                logger.info(
                    f"[post] Quran snap:\n"
                    f"  from: {seg.text[:80]!r}\n"
                    f"    to: {canonical[:80]!r}"
                )
                seg.text = canonical


def _try_quran_snap(seg: Segment) -> None:
    """Replace segment text with canonical verse if a high-confidence match is found."""
    canonical = _find_quran_snap(seg.text)
    if canonical and canonical != seg.text:
        logger.info(
            f"[post] Quran snap:\n"
            f"  from: {seg.text[:80]!r}\n"
            f"    to: {canonical[:80]!r}"
        )
        seg.text = canonical
    elif not canonical:
        logger.debug(f"[post] Quran snap: no match for {seg.text[:60]!r}")


def _find_quran_snap(text: str) -> str | None:
    """Return canonical Quran text if the corpus matcher finds a high-confidence match."""
    try:
        return get_matcher().snap(text)
    except Exception:
        return None  # snap is best-effort, never break the pipeline


def _has_quranic_profile(text: str) -> bool:
    """Heuristic: many diacritics + mostly Arabic characters → likely Quranic.

    Deliberately conservative: requires 6+ diacritics AND excludes phrases that
    appear in ordinary Islamic speech (salawat, scholarly honorifics, common
    Hadith attribution words). The Arabic-first prompt biases mlx_whisper to
    produce tashkeel on all Arabic output, so a threshold of 3 was producing
    many false-positive Quran tags on Hadith and scholarly quotes.
    """
    if not text:
        return False

    # Quran is never mixed with Latin script — code-switched segments aren't Quran
    if _LATIN_RE.search(text):
        return False

    # Non-Quran phrases short-circuit — even if diacritics are present
    if _NON_QURAN_PHRASES_RE.search(text):
        return False

    total = len(text)
    arabic_chars = sum(
        1 for c in text
        if _ARABIC_BLOCK_START <= ord(c) <= _ARABIC_BLOCK_END
    )
    tashkeel_chars = sum(
        1 for c in text
        if _TASHKEEL_START <= ord(c) <= _TASHKEEL_END
    )

    arabic_ratio = arabic_chars / total if total else 0.0
    return tashkeel_chars >= _TASHKEEL_MIN_COUNT and arabic_ratio >= _ARABIC_RATIO_THRESHOLD
