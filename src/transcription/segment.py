"""
Core data model for a single transcribed speech unit.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class Word:
    """Word-level timestamp (populated when word_timestamps=True in Whisper)."""
    text:        str
    start_ms:    float
    end_ms:      float
    probability: float   # Whisper token probability [0, 1]


@dataclass
class Segment:
    """
    A single transcribed speech segment.

    language codes follow ISO 639-1: "en", "ar", "ur", "unk"
    sub_type is domain-specific: "quran", "hadith", or None
    """
    id:            str            = field(default_factory=lambda: str(uuid.uuid4()))
    start_ms:      float          = 0.0
    end_ms:        float          = 0.0
    text:          str            = ""
    language:      str            = "unk"
    sub_type:      Optional[str]  = None          # "quran" | "hadith" | None
    confidence:    float          = 1.0           # derived from avg_logprob
    words:         list[Word]     = field(default_factory=list)
    speaker:       Optional[str]  = None          # "SPEAKER_00" from diarization
    is_edited:     bool           = False
    original_text: str            = ""            # pre-edit backup

    def __post_init__(self) -> None:
        if not self.original_text:
            self.original_text = self.text

    # ── Derived properties ────────────────────────────────────────────────────

    @property
    def duration_ms(self) -> float:
        return self.end_ms - self.start_ms

    @property
    def start_s(self) -> float:
        return self.start_ms / 1000.0

    @property
    def end_s(self) -> float:
        return self.end_ms / 1000.0

    @property
    def display_label(self) -> str:
        if self.sub_type:
            return self.sub_type.upper()
        return self.language.upper()

    def is_rtl(self) -> bool:
        return self.language in ("ar", "ur")

    def __repr__(self) -> str:
        ts = f"{self.start_s:.2f}s–{self.end_s:.2f}s"
        return f"Segment({ts}, lang={self.language}, conf={self.confidence:.2f}, {self.text[:40]!r})"


# ── Store ─────────────────────────────────────────────────────────────────────

class SegmentStore:
    """
    In-memory store for Segment objects.
    Thread-safety is NOT guaranteed — use a lock if accessed from multiple threads.
    """

    def __init__(self) -> None:
        self._segments: list[Segment] = []

    def add(self, segment: Segment) -> None:
        self._segments.append(segment)

    def add_all(self, segments: list[Segment]) -> None:
        self._segments.extend(segments)

    def all(self) -> list[Segment]:
        return list(self._segments)

    def clear(self) -> None:
        self._segments.clear()

    def by_language(self, lang: str) -> list[Segment]:
        return [s for s in self._segments if s.language == lang]

    def full_text(self, separator: str = "\n") -> str:
        return separator.join(s.text for s in self._segments if s.text)

    def to_json(self) -> str:
        def _seg_to_dict(s: Segment) -> dict:
            d = asdict(s)
            return d
        return json.dumps([_seg_to_dict(s) for s in self._segments],
                          ensure_ascii=False, indent=2)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.to_json(), encoding="utf-8")

    def __len__(self) -> int:
        return len(self._segments)

    def __iter__(self):
        return iter(self._segments)
