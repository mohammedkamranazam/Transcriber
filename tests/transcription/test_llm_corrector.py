from src.config import LLMConfig
from src.transcription.llm_corrector import LLMCorrector
from src.transcription.segment import Segment


def _cfg() -> LLMConfig:
    cfg = LLMConfig(enabled=True)
    cfg.skip_high_confidence_above = 0.9
    return cfg


class TestLLMCorrector:
    def test_correct_segments_preserves_segment_id(self, monkeypatch):
        corrector = LLMCorrector()
        seg = Segment(id="s1", text="They did not take form.", language="en", confidence=0.4)

        monkeypatch.setattr(corrector, "_ollama_available", lambda _base: True)
        monkeypatch.setattr(corrector, "_correct_batch", lambda _batch, _cfg: {"s1": "They did not take from."})

        result = corrector.correct_segments([seg], _cfg())

        assert result[0].id == "s1"
        assert result[0].text == "They did not take from."
        assert result[0].original_text == "They did not take form."

    def test_batch_correction_skips_arabic(self, monkeypatch):
        corrector = LLMCorrector()
        target = Segment(id="ar", text="إن هذا علم الدين", language="ar", confidence=0.2)

        called = False

        def _called(*_args):
            nonlocal called
            called = True
            return {"ar": "changed"}

        monkeypatch.setattr(corrector, "_ollama_available", lambda _base: True)
        monkeypatch.setattr(corrector, "_correct_batch", _called)

        result = corrector.correct_segments([target], _cfg())

        assert result[0] is target
        assert not called

    def test_unsafe_correction_rejected_when_arabic_added(self, monkeypatch):
        corrector = LLMCorrector()
        target = Segment(id="target", text="They did not take from.", language="en", confidence=0.4)

        monkeypatch.setattr(corrector, "_ollama_available", lambda _base: True)
        monkeypatch.setattr(
            corrector,
            "_correct_batch",
            lambda _batch, _cfg: {"target": "They did not take from العلم."},
        )

        result = corrector.correct_segments([target], _cfg())

        assert result[0] is target
