"""
Optional LLM post-correction pass for transcribed segments.

Uses a locally-running Ollama model (default: qwen2.5:7b) to fix contextual
ASR errors in English and Urdu segments. Arabic is never touched.

Setup:
  1. Install Ollama: https://ollama.com
  2. Pull the model: ollama pull qwen2.5:7b
  3. Ollama runs automatically as a background service on macOS/Windows.

The corrector calls Ollama's OpenAI-compatible REST API at
http://localhost:11434/v1/chat/completions — no extra Python dependencies.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from ..config import LLMConfig
from .segment import Segment

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are a specialist editor for Islamic lecture transcripts.
The transcript contains English, Urdu, and Classical Arabic (Quranic verses and Hadith).

Rules:
- Fix only clear ASR (speech recognition) transcription errors
- Do NOT rephrase, summarize, or change meaning
- Do NOT alter Arabic text under any circumstances
- Preserve Islamic terminology spelling: InshaAllah, Subhanallah, Alhamdulillah, \
Jazakallah, Alhamdulillah, Bismillah, MashaAllah, Astaghfirullah, etc.
- If a segment looks correct, return it unchanged
- Return ONLY a valid JSON array — no markdown, no explanation, no extra text
"""

_USER_TEMPLATE = """\
Correct these transcript segments. Return a JSON array:
[{{"id": "<id>", "text": "<corrected text>"}}]

Segments:
{segments_json}
"""


class LLMCorrector:
    """
    Post-processes a list of Segments using a local Ollama model.

    Usage::

        corrector = LLMCorrector()
        segments = corrector.correct_segments(segments, config)
    """

    def correct_segments(
        self,
        segments: list[Segment],
        config: LLMConfig,
    ) -> list[Segment]:
        if not config.enabled:
            return segments

        logger.info(f"[LLM] Checking Ollama at {config.ollama_base_url} …")
        if not self._ollama_available(config.ollama_base_url):
            logger.warning(
                f"[LLM] Ollama not reachable at {config.ollama_base_url} — "
                "LLM correction skipped. Run: ollama serve"
            )
            return segments

        logger.info(f"[LLM] Ollama reachable. Filtering segments for correction…")

        eligible_ids = {
            seg.id for seg in segments if self._should_correct(seg, config)
        }

        skipped = len(segments) - len(eligible_ids)
        if not eligible_ids:
            logger.info(
                f"[LLM] All {len(segments)} segment(s) skipped "
                "(Arabic/Quran/Hadith, high-confidence, or too short)"
            )
            return segments

        logger.info(
            f"[LLM] {config.model}: correcting {len(eligible_ids)}/{len(segments)} segment(s) "
            f"({skipped} skipped — Arabic/high-conf/short)"
        )

        corrections: dict[str, str] = {}
        eligible_segs = [s for s in segments if s.id in eligible_ids]
        total_batches = (len(eligible_segs) + config.max_segments_per_batch - 1) // config.max_segments_per_batch

        for i in range(0, len(eligible_segs), config.max_segments_per_batch):
            batch = eligible_segs[i : i + config.max_segments_per_batch]
            batch_num = i // config.max_segments_per_batch + 1
            logger.info(
                f"[LLM] Batch {batch_num}/{total_batches}: sending {len(batch)} segment(s) to {config.model} …"
            )
            batch_corrections = self._correct_batch(batch, config)
            corrections.update(batch_corrections)
            logger.info(
                f"[LLM] Batch {batch_num}/{total_batches}: received {len(batch_corrections)} correction(s)"
            )

        changed = 0
        result = []
        for seg in segments:
            if seg.id in corrections and corrections[seg.id].strip():
                corrected_text = corrections[seg.id].strip()
                if not self._is_safe_correction(seg.text, corrected_text):
                    logger.info(
                        f"[LLM] Rejected unsafe correction for {seg.id}: "
                        f"{seg.text!r} → {corrected_text!r}"
                    )
                    result.append(seg)
                    continue
                if corrected_text != seg.text:
                    logger.info(
                        f"[LLM] [{seg.language.upper()} conf={seg.confidence:.2f}] "
                        f"{seg.text!r}\n"
                        f"      → {corrected_text!r}"
                    )
                    changed += 1
                seg = self._with_corrected_text(seg, corrected_text)
            result.append(seg)

        logger.info(
            f"[LLM] Done: {changed}/{len(eligible_ids)} segment(s) actually changed"
        )
        return result

    # ── Private ───────────────────────────────────────────────────────────────

    def _should_correct(self, seg: Segment, config: LLMConfig) -> bool:
        if config.skip_arabic_sub_types and seg.sub_type in ("quran", "hadith"):
            return False
        if seg.confidence >= config.skip_high_confidence_above:
            return False
        if seg.language == "ar":
            return False
        if len(seg.text.strip().split()) < 3:
            return False
        return True

    def _with_corrected_text(self, seg: Segment, text: str) -> Segment:
        return Segment(
            id=seg.id,
            start_ms=seg.start_ms,
            end_ms=seg.end_ms,
            text=text,
            language=seg.language,
            sub_type=seg.sub_type,
            confidence=seg.confidence,
            words=seg.words,
            speaker=seg.speaker,
            is_edited=seg.is_edited,
            original_text=seg.original_text or seg.text,
        )

    @staticmethod
    def _has_arabic(text: str) -> bool:
        return any("؀" <= c <= "ۿ" or "ݐ" <= c <= "ݿ" for c in text)

    @staticmethod
    def _numbers(text: str) -> list[str]:
        import re
        return re.findall(r"\d+(?:[.,:/-]\d+)*", text)

    def _is_safe_correction(self, original: str, corrected: str) -> bool:
        """Guard against LLM rewrites masquerading as ASR corrections."""
        corrected = corrected.strip()
        if not corrected:
            return False

        # English/Urdu correction must not introduce or remove Arabic script.
        if self._has_arabic(original) != self._has_arabic(corrected):
            return False

        if self._numbers(original) != self._numbers(corrected):
            return False

        orig_words = original.split()
        corr_words = corrected.split()
        if orig_words and corr_words:
            ratio = len(corr_words) / len(orig_words)
            if ratio < 0.5 or ratio > 1.7:
                return False

        return True

    def _correct_batch(
        self,
        batch: list[Segment],
        config: LLMConfig,
    ) -> dict[str, str]:
        segments_json = json.dumps(
            [{"id": seg.id, "text": seg.text, "language": seg.language}
             for seg in batch],
            ensure_ascii=False,
            indent=2,
        )
        payload = json.dumps({
            "model": config.model,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",   "content": _USER_TEMPLATE.format(segments_json=segments_json)},
            ],
            "stream": False,
            "temperature": 0.1,   # near-deterministic — we want corrections, not creativity
        }).encode()

        url = f"{config.ollama_base_url.rstrip('/')}/v1/chat/completions"
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=config.timeout_s) as resp:
                data = json.loads(resp.read())
            raw = data["choices"][0]["message"]["content"].strip()
            logger.debug(f"[LLM] Raw model response: {raw[:300]!r}{'…' if len(raw) > 300 else ''}")
            # Strip markdown code fences if model wraps output
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            parsed: list[dict] = json.loads(raw)
            return {
                item["id"]: item["text"]
                for item in parsed
                if "id" in item and "text" in item
            }
        except Exception as exc:
            logger.warning(f"[LLM] Batch failed: {exc}")
            return {}

    def _ollama_available(self, base_url: str) -> bool:
        try:
            urllib.request.urlopen(
                f"{base_url.rstrip('/')}/api/tags", timeout=2.0
            )
            return True
        except Exception:
            return False
