"""Tests for the per-language PostProcessor."""
import unicodedata
import pytest
from src.transcription.postprocessor import PostProcessor, TATWEEL
from src.transcription.segment import Segment

pp = PostProcessor()


def _seg(text: str, lang: str) -> Segment:
    return Segment(text=text, language=lang, original_text=text)


def _process_one(text: str, lang: str) -> Segment:
    segs = [_seg(text, lang)]
    return pp.process(segs)[0]


# ── English ───────────────────────────────────────────────────────────────────

class TestEnglish:
    def test_capitalise_first_letter(self):
        s = _process_one("hello world", "en")
        assert s.text == "Hello world"

    def test_already_capitalised(self):
        s = _process_one("Hello world", "en")
        assert s.text == "Hello world"

    def test_empty_text_survives(self):
        s = _process_one("", "en")
        assert s.text == ""

    def test_single_word(self):
        s = _process_one("tawheed", "en")
        assert s.text == "Tawheed"


# ── Arabic ────────────────────────────────────────────────────────────────────

class TestArabic:
    def test_tatweel_stripped(self):
        text = "السَّـلَامُ عَلَـيْكُمْ"
        s = _process_one(text, "ar")
        assert TATWEEL not in s.text

    def test_nfc_normalised(self):
        # NFD form of alef with fatha
        nfd_char = "اَ"
        s = _process_one(nfd_char, "ar")
        assert unicodedata.is_normalized("NFC", s.text)

    def test_edge_whitespace_stripped(self):
        s = _process_one("  بسم الله  ", "ar")
        assert s.text == s.text.strip()

    def test_quran_sub_type_detected_bismillah(self):
        text = "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ"
        s = _process_one(text, "ar")
        assert s.sub_type == "quran"

    def test_hadith_sub_type_detected(self):
        text = "حَدَّثَنَا عَبْدُ اللَّهِ بْنُ يُوسُفَ"
        s = _process_one(text, "ar")
        assert s.sub_type == "hadith"

    def test_plain_arabic_no_sub_type(self):
        text = "كيف حالك اليوم"
        s = _process_one(text, "ar")
        assert s.sub_type is None

    def test_athar_not_marked_as_quran(self):
        text = "إن هذا علم الدين فانظر عمن تأخذون دينكم"
        s = _process_one(text, "ar")
        assert s.sub_type == "hadith"

    def test_khawarij_quote_not_marked_as_quran(self):
        text = "يحقرون الصلاة عند صلاتهم"
        s = _process_one(text, "ar")
        assert s.sub_type == "hadith"

    def test_malay_language_reclassified_as_arabic(self):
        s = _process_one("عالم أمتي محمد صلى الله عليه وسلم", "ms")
        assert s.language == "ar"

    def test_arabic_label_with_mostly_latin_text_reclassified_as_english(self):
        s = _process_one("Hazard. Clumsy. فخرجوا على أمتي محبوب", "ar")
        assert s.language == "en"


# ── Urdu / Hindi remapping ────────────────────────────────────────────────────

class TestUrdu:
    def test_hindi_remapped_to_urdu(self):
        s = _process_one("یہ اردو ہے", "hi")
        assert s.language == "ur"

    def test_urdu_stays_urdu(self):
        s = _process_one("یہ اردو ہے", "ur")
        assert s.language == "ur"

    def test_urdu_nfc(self):
        text = "مُحَمَّد"
        s = _process_one(text, "ur")
        assert unicodedata.is_normalized("NFC", s.text)


# ── Batch processing ──────────────────────────────────────────────────────────

class TestBatch:
    def test_multiple_languages(self):
        segs = [
            _seg("hello world", "en"),
            _seg("بسم الله", "ar"),
            _seg("یہ اردو ہے", "hi"),
        ]
        result = pp.process(segs)
        assert result[0].text == "Hello world"
        assert result[2].language == "ur"

    def test_returns_same_count(self):
        segs = [_seg(f"segment {i}", "en") for i in range(5)]
        result = pp.process(segs)
        assert len(result) == 5
