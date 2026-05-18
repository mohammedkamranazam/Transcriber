"""Tests for Segment dataclass and SegmentStore."""
import json
import pytest
from src.transcription.segment import Segment, SegmentStore, Word


# ── Segment ───────────────────────────────────────────────────────────────────

class TestSegment:
    def test_defaults(self):
        s = Segment()
        assert s.language == "unk"
        assert s.confidence == 1.0
        assert s.sub_type is None
        assert s.is_edited is False

    def test_original_text_copies_on_init(self):
        s = Segment(text="hello")
        assert s.original_text == "hello"

    def test_original_text_not_overwritten(self):
        s = Segment(text="hello", original_text="original")
        assert s.original_text == "original"

    def test_duration_ms(self):
        s = Segment(start_ms=1000.0, end_ms=3500.0)
        assert s.duration_ms == 2500.0

    def test_start_end_s(self):
        s = Segment(start_ms=1500.0, end_ms=4000.0)
        assert s.start_s == 1.5
        assert s.end_s == 4.0

    def test_display_label_language(self):
        s = Segment(language="ar")
        assert s.display_label == "AR"

    def test_display_label_sub_type(self):
        s = Segment(language="ar", sub_type="quran")
        assert s.display_label == "QURAN"

    def test_is_rtl_arabic(self):
        assert Segment(language="ar").is_rtl()

    def test_is_rtl_urdu(self):
        assert Segment(language="ur").is_rtl()

    def test_is_rtl_english(self):
        assert not Segment(language="en").is_rtl()

    def test_unique_ids(self):
        ids = {Segment().id for _ in range(100)}
        assert len(ids) == 100

    def test_repr_contains_lang(self):
        s = Segment(language="ar", start_ms=0, end_ms=1000, text="test")
        assert "ar" in repr(s)


# ── SegmentStore ──────────────────────────────────────────────────────────────

class TestSegmentStore:
    def test_empty_on_init(self):
        store = SegmentStore()
        assert len(store) == 0

    def test_add_and_retrieve(self):
        store = SegmentStore()
        store.add(Segment(text="hello", language="en"))
        assert len(store) == 1
        assert store.all()[0].text == "hello"

    def test_add_all(self):
        store = SegmentStore()
        segs = [Segment(text=f"s{i}", language="en") for i in range(3)]
        store.add_all(segs)
        assert len(store) == 3

    def test_clear(self):
        store = SegmentStore()
        store.add(Segment(text="x", language="en"))
        store.clear()
        assert len(store) == 0

    def test_by_language(self):
        store = SegmentStore()
        store.add(Segment(text="en1", language="en"))
        store.add(Segment(text="ar1", language="ar"))
        store.add(Segment(text="en2", language="en"))
        en_segs = store.by_language("en")
        assert len(en_segs) == 2
        assert all(s.language == "en" for s in en_segs)

    def test_full_text(self):
        store = SegmentStore()
        store.add(Segment(text="hello", language="en"))
        store.add(Segment(text="world", language="en"))
        assert store.full_text(" ") == "hello world"

    def test_full_text_skips_empty(self):
        store = SegmentStore()
        store.add(Segment(text="hello", language="en"))
        store.add(Segment(text="", language="en"))
        store.add(Segment(text="world", language="en"))
        assert store.full_text(" ") == "hello world"

    def test_to_json_valid(self):
        store = SegmentStore()
        store.add(Segment(text="hello", language="en"))
        data = json.loads(store.to_json())
        assert isinstance(data, list)
        assert data[0]["text"] == "hello"

    def test_iteration(self):
        store = SegmentStore()
        texts = ["a", "b", "c"]
        store.add_all([Segment(text=t, language="en") for t in texts])
        assert [s.text for s in store] == texts
