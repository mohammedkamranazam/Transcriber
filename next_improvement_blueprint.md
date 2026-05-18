# Next Improvement Blueprint: Transcription Accuracy

## Purpose

This blueprint turns the accuracy improvement ideas into an implementation plan for the Transcriber app. The goal is not only to make the app "sound better" in subjective testing, but to create an enterprise-style accuracy program: measure errors, route difficult audio intelligently, adapt to domain vocabulary, and make human corrections feed future runs.

The app already has a strong foundation:

- Whisper `large-v3` and `large-v3-turbo` via faster-whisper and MLX.
- Silero VAD with chunk merging and overlap.
- Domain prompts and rolling context.
- Islamic hotwords and Arabic Unicode priming.
- Arabic/Urdu language locking.
- Confidence-triggered retry.
- Hallucination filtering.
- Quran canonical snap matching.
- Optional diarization.
- Optional local LLM correction.

The next wave should focus on measurement, adaptive behavior, correction memory, and review workflows.

## Enterprise Patterns To Borrow

Enterprise ASR products improve accuracy through a few repeatable patterns:

| Pattern | Enterprise Examples | Local App Translation |
|---|---|---|
| Baseline and WER tracking | AWS Transcribe custom language model guidance, Rev AI best practices | Add an offline evaluation harness with golden transcripts and regression reports. |
| Phrase and vocabulary boosting | AWS custom vocabulary, Google PhraseSet and CustomClass, Azure phrase lists, Deepgram keywords, AssemblyAI keyterms, Rev AI custom vocabulary | Turn `DomainVocabulary` into a user-editable adaptive glossary with boost levels and aliases. |
| Domain/context prompting | OpenAI transcription prompt, AssemblyAI prompting | Generate prompts from domain, active glossary, recent transcript, and known issue patterns. |
| Audio quality controls | Teams intelligent speakers, enterprise meeting room capture guidance | Add audio quality analysis, preprocessing selection, and user-facing warnings for clipping/noise. |
| Speaker attribution | Microsoft Teams voice profiles and intelligent speaker workflows | Improve diarization review and allow known speaker names/profiles where possible. |
| Human-in-the-loop correction | Rev/Descript/Otter-style editing workflows | Add low-confidence review, correction memory, and reusable spelling rules. |
| Two-pass transcription | Common enterprise live transcript pattern | Use fast interim live transcription, then revise with a higher-accuracy final pass. |

## Success Metrics

Accuracy improvements should be accepted only when measured against fixed evaluation clips.

Primary metrics:

- **WER**, word error rate, for English and Roman Urdu.
- **CER**, character error rate, for Arabic and Nastaliq Urdu.
- **Quran exact-match rate**, after canonical snap.
- **Language-label accuracy**, especially EN/AR/UR code switching.
- **Hallucination rate**, false text emitted during silence/noise.
- **False suppression rate**, real speech filtered as hallucination/silence.
- **Low-confidence review burden**, number of segments needing user attention per hour.

Operational metrics:

- **RTF**, real-time factor for file transcription.
- **Live interim latency**, time from speech to visible text.
- **Live final latency**, time from pause/stop to corrected final segment.
- **Memory use**, especially MLX and CPU modes.

Target improvements for the first complete pass:

- Reduce WER/CER by 15-25% relative on the internal benchmark set.
- Reduce Quranic recitation errors to near-zero for verses recognized by the matcher.
- Reduce duplicate/repeated live text by 50%.
- Keep live interim latency under 4 seconds on target hardware.
- Keep file-mode accuracy mode acceptable even if slower.

## Roadmap Overview

| Phase | Name | Outcome |
|---|---|---|
| 0 | Accuracy Benchmark Harness | Every change can be measured and compared. |
| 1 | Audio Quality Intelligence | The app chooses preprocessing based on the recording. |
| 2 | Adaptive Glossary and Correction Memory | User/domain vocabulary improves future transcripts. |
| 3 | Language Routing and Code-Switch Splitting | Mixed EN/AR/UR chunks are decoded with better language locks. |
| 4 | Two-Pass Live Transcription | Live mode is fast first, accurate final. |
| 5 | Confidence Review Workflow | Users can quickly fix the riskiest transcript regions. |
| 6 | Domain Corpus Alignment | Quran and common Hadith references get corpus-level correction. |
| 7 | Guarded LLM Correction | Local LLM cleanup becomes safer and easier to trust. |
| 8 | Packaging and Settings Polish | Accuracy features are exposed cleanly in the app. |

## Phase 0: Accuracy Benchmark Harness

### Goal

Create a repeatable benchmark so improvements are measured instead of guessed.

### Why This Comes First

Enterprise ASR teams use WER/CER baselines before tuning vocabularies or custom language models. Without this, prompt changes, thresholds, and denoising settings can appear better on one clip and regress badly on another.

### Proposed Files

- `src/evaluation/__init__.py`
- `src/evaluation/dataset.py`
- `src/evaluation/metrics.py`
- `src/evaluation/runner.py`
- `scripts/evaluate_accuracy.py`
- `tests/evaluation/test_metrics.py`
- `evaluation/golden/manifest.json`
- `evaluation/reports/.gitkeep`

### Golden Dataset Structure

Use local audio clips that are not committed if copyrighted. Commit only the manifest and sample schema.

```json
{
  "clips": [
    {
      "id": "clean_english_001",
      "audio_path": "evaluation/golden/audio/clean_english_001.wav",
      "reference_path": "evaluation/golden/references/clean_english_001.txt",
      "domain": "meeting",
      "languages": ["en"],
      "tags": ["clean", "file"]
    },
    {
      "id": "islamic_codeswitch_001",
      "audio_path": "evaluation/golden/audio/islamic_codeswitch_001.wav",
      "reference_path": "evaluation/golden/references/islamic_codeswitch_001.json",
      "domain": "islamic_lecture",
      "languages": ["en", "ar", "ur"],
      "tags": ["code_switch", "quran", "lecture"]
    }
  ]
}
```

Reference JSON should support segment-level language labels:

```json
[
  {
    "start_ms": 0,
    "end_ms": 5400,
    "text": "Today we will discuss Tawheed.",
    "language": "en"
  },
  {
    "start_ms": 5400,
    "end_ms": 9100,
    "text": "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ",
    "language": "ar",
    "sub_type": "quran"
  }
]
```

### Metrics To Implement

- `word_error_rate(reference: str, hypothesis: str) -> float`
- `character_error_rate(reference: str, hypothesis: str) -> float`
- `normalized_arabic_cer(reference: str, hypothesis: str) -> float`
- `language_label_accuracy(reference_segments, hypothesis_segments) -> float`
- `quran_exact_match_rate(reference_segments, hypothesis_segments) -> float`
- `hallucination_events(hypothesis_segments, silence_regions) -> int`
- `real_time_factor(duration_s, processing_s) -> float`

Use existing libraries where practical:

- `jiwer` for WER where suitable.
- Custom CER for Arabic/Urdu normalization.
- Existing Quran matcher normalization logic where possible.

### Runner Behavior

The runner should execute the same production pipeline used by the app:

1. Load audio through `FileLoader`.
2. Preprocess through `AudioPreprocessor`.
3. Segment through `VADSegmenter`.
4. Transcribe through `build_engine`.
5. Post-process through `PostProcessor`.
6. Optionally run LLM correction.
7. Save transcript and metrics JSON.

Command shape:

```bash
python scripts/evaluate_accuracy.py \
  --manifest evaluation/golden/manifest.json \
  --model large-v3 \
  --beam-size 5 \
  --noise-reduction standard \
  --domain islamic_lecture \
  --out evaluation/reports/baseline-large-v3.json
```

### Acceptance Criteria

- Running the script produces a JSON report with per-clip and aggregate metrics.
- Metrics tests pass for insertions, deletions, substitutions, Arabic diacritics, and empty outputs.
- A baseline report exists for current defaults.
- Future PRs can compare a new report against baseline.

## Phase 1: Audio Quality Intelligence

### Goal

Make preprocessing adaptive. The app should avoid damaging clean audio, but become more aggressive when audio quality demands it.

### Current State

`AudioPreprocessor` already supports:

- DC removal.
- `noisereduce`.
- DeepFilterNet fallback path.
- Resampling to 16 kHz.
- Loudness normalization.
- SNR and clipping helper methods.

The helpers are not yet used to decide processing strategy.

### Proposed Files

- `src/audio/quality.py`
- `tests/audio/test_quality.py`
- Update `src/audio/preprocessor.py`
- Update `api/routes/transcription.py`
- Update `renderer/src/components/DiagPanel/DiagPanel.tsx` or add a compact audio quality surface.

### New Domain Types

```python
@dataclass
class AudioQualityReport:
    duration_s: float
    rms: float
    peak: float
    snr_db: float
    clipping_ratio: float
    silence_ratio: float
    recommended_noise_reduction: NoiseReductionMode
    warnings: list[str]
```

```python
class PreprocessingProfile(str, Enum):
    CLEAN = "clean"
    QUIET = "quiet"
    NOISY = "noisy"
    SEVERE_NOISE = "severe_noise"
    CLIPPED = "clipped"
```

### Decision Rules

Initial conservative thresholds:

- If clipping ratio >= 0.005: warn user and avoid adding gain before clipping guard.
- If SNR >= 28 dB and clipping is low: skip noise reduction.
- If SNR 15-28 dB: use standard noise reduction.
- If SNR < 15 dB: use aggressive noise reduction if available.
- If RMS is extremely low but not silent: normalize earlier before VAD.
- If silence ratio is very high: tighten VAD only if hallucinations are observed.

### Pipeline Changes

1. Analyze source audio before preprocessing.
2. Pick an effective noise reduction mode when the user setting is `auto`.
3. Keep current explicit modes: `off`, `standard`, `aggressive`.
4. Add `auto` to `NoiseReductionMode`.
5. Include quality report in diagnostic logs and evaluation reports.

### UI Changes

Add a compact audio quality readout:

- Clean
- Quiet
- Noisy
- Clipping detected
- Aggressive denoise applied

Do not block transcription unless audio is unusable.

### Acceptance Criteria

- Clean benchmark clips do not get unnecessary denoising.
- Noisy benchmark clips automatically use stronger preprocessing.
- Clipped clips show a warning in diagnostics.
- Evaluation report includes audio quality metrics.

## Phase 2: Adaptive Glossary and Correction Memory

### Goal

Move from a static `DomainVocabulary` to a user-editable, correction-fed glossary system.

### Enterprise Rationale

AWS, Azure, Google, Deepgram, AssemblyAI, and Rev all expose some form of custom vocabulary, phrase set, keyword/keyterm prompting, or glossary. This is one of the most proven ways to improve specialized terminology without training a new ASR model.

### Current State

`src/transcription/vocabulary.py` has a strong static Islamic vocabulary. It is useful, but it cannot learn:

- User-specific speaker names.
- Local scholar names.
- Book names.
- Repeated corrections.
- Preferred spelling style.
- Per-domain terms.

### Proposed Files

- `src/transcription/glossary.py`
- `src/transcription/correction_memory.py`
- `src/transcription/glossary_store.py`
- `api/routes/glossary_route.py`
- `tests/transcription/test_glossary.py`
- `tests/transcription/test_correction_memory.py`
- `renderer/src/components/SettingsPanel/GlossaryEditor.tsx`

### Glossary Entry Schema

```json
{
  "id": "uuid",
  "canonical": "Ahl al-Ra'y",
  "language": "en",
  "domain": "islamic_lecture",
  "aliases": ["Ahl al-Ray", "Ahlur Ray", "people of ra'y"],
  "script_forms": ["أهل الرأي"],
  "boost": 1.0,
  "source": "user",
  "enabled": true,
  "created_at": "2026-05-18T00:00:00Z",
  "updated_at": "2026-05-18T00:00:00Z"
}
```

### Storage

Use local JSON first:

- `~/.config/transcriber/glossaries/default.json`
- `~/.config/transcriber/correction_memory.json`

Move to SQLite later if edit history or sync becomes necessary.

### Correction Memory Flow

When the user edits a segment:

1. Store original text, corrected text, language, domain, model, and confidence.
2. Diff the correction.
3. Detect likely spelling/entity corrections.
4. Suggest glossary entries rather than blindly adding everything.
5. Let the user approve or dismiss suggestions.

Example:

```json
{
  "original": "beware of Russia",
  "corrected": "beware of Ahl al-Ra'y",
  "language": "en",
  "domain": "islamic_lecture",
  "suggested_glossary": ["Ahl al-Ra'y", "أهل الرأي"]
}
```

### Integration Points

- `DomainVocabulary.build_hotwords_string(domain)` should merge static terms with enabled user glossary terms.
- `PromptBuilder.get_prompt()` should include a short, high-priority glossary slice.
- `LLMCorrector` should receive only relevant glossary entries for eligible segments.
- Postprocessor can apply exact safe replacements when confidence is high.

### Important Guardrails

- Do not add every correction automatically.
- Limit active prompt terms to the most relevant terms for the current domain/session.
- Avoid huge phrase lists, because irrelevant vocabulary can degrade accuracy.
- Keep Quran canonical text separate from user glossary.

### Acceptance Criteria

- User can add, edit, disable, and delete glossary entries.
- Glossary entries appear in faster-whisper hotwords and MLX prompts.
- User edits can create pending glossary suggestions.
- Evaluation shows improved recognition on clips containing glossary terms.
- No significant regression on general multilingual clips.

## Phase 3: Language Routing and Code-Switch Splitting

### Goal

Improve EN/AR/UR code-switch handling by detecting language shifts inside a VAD chunk and routing subspans to better decoding settings.

### Current State

Both `TranscriptionEngine` and `MLXEngine` detect language probabilities per chunk and lock to Arabic or Urdu based on thresholds. This helps, but mixed chunks can still be decoded as the wrong language if English dominates the window.

### Proposed Files

- `src/transcription/language_router.py`
- `tests/transcription/test_language_router.py`
- Update `src/transcription/engine.py`
- Update `src/transcription/mlx_engine.py`

### Design

Create a `LanguageRouter` that:

1. Samples 1-3 second subwindows inside a VAD chunk.
2. Runs lightweight language detection for each subwindow.
3. Smooths labels to avoid noisy flips.
4. Emits one or more `RoutedSpeechSpan` objects.

```python
@dataclass
class RoutedSpeechSpan:
    start_sample: int
    end_sample: int
    language_lock: str | None
    confidence: float
    reason: str
```

### Routing Rules

- If one language is dominant across the full chunk, keep current behavior.
- If Arabic or Urdu appears strongly in a middle subwindow, split around that span.
- If probabilities are weak but prior language was AR/UR, preserve the existing context-boosted lock behavior.
- Avoid splitting below 1 second unless the span is clearly Quranic/Arabic.
- Preserve overlap around split boundaries to avoid cutting words.

### Acceptance Criteria

- Code-switched benchmark clips improve language-label accuracy.
- Arabic phrases embedded in English are less often transliterated.
- Segment timestamps remain monotonic.
- No excessive fragmentation in clean English clips.

## Phase 4: Two-Pass Live Transcription

### Goal

Make live mode feel immediate while still producing a high-quality final transcript.

### Current State

Live mode:

- Forces `large-v3-turbo`.
- Uses 4-second windows with 1-second context.
- Disables confidence retry and word timestamps.
- Uses greedy settings for speed.
- Emits deduplicated live segments.

This is good for latency, but final accuracy is limited.

### Proposed Files

- `src/transcription/live_session.py`
- `src/transcription/live_finalizer.py`
- Update `api/routes/transcription.py`
- Update `renderer/src/hooks/useLiveTranscription.ts`
- Update `renderer/src/store/transcriptStore.ts`

### Protocol Changes

Add segment states:

```json
{
  "type": "segment",
  "payload": {
    "id": "live-123",
    "text": "interim text",
    "status": "interim"
  }
}
```

```json
{
  "type": "segment_revision",
  "payload": {
    "id": "live-123",
    "text": "final corrected text",
    "status": "final"
  }
}
```

### Backend Flow

1. Interim pass:
   - `large-v3-turbo`
   - short window
   - low latency
   - no word timestamps
   - no LLM correction

2. Final pass:
   - Trigger after stop, long pause, or completed utterance.
   - Use `large-v3` if available.
   - Use word timestamps if useful.
   - Enable confidence retry.
   - Use stronger domain prompt and glossary.
   - Reconcile with interim segment IDs.

### Reconciliation

Use time overlap and text similarity:

- If final segment overlaps interim segment by >= 60%, revise it.
- If final text contains extra words from context, replace the interim segment.
- If final output introduces new segment boundaries, split/reassign IDs.

### UI Behavior

- Interim text appears normally but slightly lower confidence.
- Finalized segments stop changing.
- Export uses final segments when available.
- User edits lock a segment so later revisions do not overwrite it.

### Acceptance Criteria

- Live text appears within 4 seconds of speech.
- Final pass improves WER/CER over interim pass on live benchmark recordings.
- No user-edited segment is overwritten by a late final revision.
- Duplicate live text decreases against the current implementation.

## Phase 5: Confidence Review Workflow

### Goal

Make correction fast by guiding the user to the riskiest parts of the transcript.

### Current State

Segments have confidence values and word probabilities, but the UI does not yet provide a focused review workflow.

### Proposed Files

- `src/transcription/segment_quality.py`
- `tests/transcription/test_segment_quality.py`
- `renderer/src/components/TranscriptPanel/ReviewQueue.tsx`
- Update `renderer/src/components/TranscriptPanel/SegmentItem.tsx`
- Update `renderer/src/types/index.ts`

### Segment Quality Flags

```json
{
  "quality_flags": [
    "low_confidence",
    "possible_language_mismatch",
    "possible_glossary_miss",
    "near_hallucination_threshold",
    "quran_snap_failed",
    "high_noise_region"
  ]
}
```

### Scoring

Create a single review priority score:

- Low confidence: +3
- Low word probability cluster: +2
- Language mismatch: +3
- Glossary miss: +2
- Arabic text not snapped but Quran-like: +4
- Segment near hallucination threshold: +2
- User has previously corrected similar phrase: +2

### UI

Add a review mode:

- Jump to next flagged segment.
- Show reason badges.
- Show low-confidence words.
- Accept as correct.
- Edit and save correction.
- Add correction to glossary suggestion queue.

### Acceptance Criteria

- Review queue shows only flagged segments by default.
- User can clear a flag without editing.
- Edits feed correction memory.
- Export does not include review metadata unless JSON export is selected.

## Phase 6: Domain Corpus Alignment

### Goal

Extend corpus-aware correction beyond simple Quran snapping.

### Part A: Quran Closed-Corpus Mode

For `quran_recitation`, the app should treat the Quran as the reference corpus and use ASR primarily for locating verse spans and timing.

Proposed files:

- `src/transcription/quran_aligner.py`
- `tests/transcription/test_quran_aligner.py`

Features:

- Match single ayah, multi-ayah spans, and partial ayah starts/ends.
- Return canonical Quran text.
- Preserve timestamps from ASR.
- Add metadata: surah, ayah start, ayah end, match score.
- Support "strict Quran mode" where non-corpus Arabic is flagged for review.

Acceptance criteria:

- Known recitation clips output canonical text.
- Multi-ayah recitation is handled better than current 2-3 verse matching.
- Low-confidence matches are flagged, not silently replaced.

### Part B: Hadith and Islamic Entity Matcher

Hadith is more varied than Quran, so matching must be conservative.

Proposed files:

- `src/transcription/islamic_entity_matcher.py`
- `src/data/islamic_terms.json`
- `tests/transcription/test_islamic_entity_matcher.py`

Scope:

- Book names: Sahih Bukhari, Sahih Muslim, Tirmidhi, Abu Dawud.
- Narrator names: Abu Hurairah, Ibn Abbas, Aisha, Umar ibn al-Khattab.
- Common isnad phrases.
- Common theological terms.

Rules:

- Prefer suggestions/flags over automatic replacement.
- Only auto-replace when confidence is very high and edit distance is small.
- Never rewrite Quran canonical output.

Acceptance criteria:

- Common Islamic names and terms are detected.
- Risky corrections are presented as review suggestions.
- No broad paraphrasing or semantic rewriting.

## Phase 7: Guarded LLM Correction

### Goal

Make local LLM correction useful without letting it rewrite the transcript.

### Current State

`LLMCorrector`:

- Uses local Ollama.
- Skips Arabic.
- Skips Quran/Hadith subtypes.
- Skips high-confidence segments.
- Requests JSON output.

This is a good start, but it needs stronger validation.

### Proposed Files

- `src/transcription/llm_guardrails.py`
- `tests/transcription/test_llm_guardrails.py`
- Update `src/transcription/llm_corrector.py`

### Guardrails

Before accepting a correction:

- Reject if token count changes by more than 30%, unless user enables aggressive mode.
- Reject if named entities are added and not in glossary/context.
- Reject if Arabic script was changed.
- Reject if numbers/dates change.
- Reject if Quran/Hadith segment is touched.
- Reject if CER/WER delta between original and correction is too large.
- Mark accepted changes with correction metadata.

### Better Prompt Inputs

Send:

- Segment text.
- Language.
- Nearby previous and next text.
- Relevant glossary entries only.
- User style preferences.
- "Do not fix grammar unless it is clearly ASR error."

### Acceptance Criteria

- LLM cannot modify Arabic/Quran/Hadith segments.
- Dangerous rewrites are rejected and logged.
- Accepted corrections improve benchmark WER on eligible English/Urdu clips.
- JSON parse failures do not affect the transcript.

## Phase 8: Settings and Packaging Polish

### Goal

Expose accuracy controls without overwhelming users.

### Current Settings To Revisit

Current frontend defaults include:

- `model: "large-v3"`
- `noise_reduction: "standard"`
- `domain: "general_multilingual"`

Backend defaults often assume `islamic_lecture`. Align these.

### Recommended Presets

Add an "Accuracy Mode" selector:

| Mode | File Behavior | Live Behavior |
|---|---|---|
| Fast | turbo, beam 3, minimal retry | turbo interim only |
| Balanced | large-v3/turbo depending hardware, beam 5 | turbo interim, optional final |
| Highest Accuracy | large-v3, beam 10, adaptive retry, LLM optional | turbo interim, large-v3 final |

### User-Facing Controls

Keep advanced options tucked away:

- Domain
- Model
- Beam size
- Noise reduction: Auto, Off, Standard, Aggressive
- Glossary
- Two-pass live
- LLM correction
- Speaker diarization
- Quran strict mode

### Acceptance Criteria

- First-run defaults match the app's expected main use case.
- Users can pick high accuracy without tuning five separate fields.
- Advanced users still have access to detailed controls.
- Settings persist correctly across backend and frontend.

## Implementation Order

Recommended order:

1. Phase 0: benchmark harness.
2. Fix domain default mismatch.
3. Phase 1: audio quality intelligence.
4. Phase 2: glossary and correction memory.
5. Phase 4: two-pass live transcription.
6. Phase 5: confidence review workflow.
7. Phase 3: deeper language routing.
8. Phase 6: Quran/Hadith corpus alignment.
9. Phase 7: LLM guardrails.
10. Phase 8: presets and polish.

Reasoning:

- Measurement comes first.
- Default mismatch is a cheap accuracy win.
- Audio and glossary improvements are high leverage.
- Two-pass live improves user-visible quality.
- Review workflow makes all remaining errors easier to handle.
- Language routing and corpus alignment are deeper engine work.

## Testing Strategy

### Unit Tests

- Audio quality thresholds.
- WER/CER metrics.
- Arabic normalization.
- Glossary merge and prompt budget trimming.
- Correction memory diff extraction.
- Language router smoothing.
- LLM guardrail rejection cases.
- Quran/Hadith matcher edge cases.

### Integration Tests

- File transcription pipeline with fixed short clips.
- Glossary term improves output on known examples.
- Noisy clip selects stronger preprocessing.
- Live finalizer revises interim output without duplicating.

### Regression Reports

Every major accuracy change should produce:

- Baseline report before change.
- Candidate report after change.
- Diff summary:
  - Improved clips.
  - Regressed clips.
  - Runtime delta.
  - Memory delta.

Example report snippet:

```json
{
  "summary": {
    "wer": {"baseline": 0.142, "candidate": 0.118, "relative_change": -0.169},
    "arabic_cer": {"baseline": 0.096, "candidate": 0.073, "relative_change": -0.239},
    "quran_exact_match": {"baseline": 0.81, "candidate": 0.93},
    "language_accuracy": {"baseline": 0.88, "candidate": 0.92},
    "rtf": {"baseline": 0.72, "candidate": 0.84}
  }
}
```

## Data and Privacy Notes

- Keep all user correction memory local by default.
- Do not upload audio, transcripts, or glossary entries unless a future cloud feature explicitly asks.
- Redact or avoid storing full audio paths in shareable reports.
- Treat religious/domain-specific corpora carefully and keep canonical sources versioned.
- Add a way to delete correction memory and glossary data.

## Risks

| Risk | Mitigation |
|---|---|
| Over-denoising damages speech | Use auto mode only after measuring SNR and keep explicit Off/Standard/Aggressive controls. |
| Glossary causes false insertions | Limit active terms by domain/session, cap prompt size, and test regressions. |
| LLM rewrites meaning | Add diff guardrails and keep Arabic/Quran/Hadith excluded. |
| Live final pass overwrites user edits | Lock edited segment IDs against automatic revision. |
| Language router fragments too much | Enforce minimum span durations and evaluate clean English regressions. |
| Quran snap replaces non-Quran Arabic | Use conservative thresholds, subtype checks, and review flags for uncertain matches. |

## Concrete First Sprint

Sprint 1 should be small and measurable:

1. Add `src/evaluation/metrics.py`.
2. Add tests for WER, CER, and Arabic normalization.
3. Add `scripts/evaluate_accuracy.py`.
4. Add `evaluation/golden/manifest.example.json`.
5. Fix frontend default domain from `general_multilingual` to `islamic_lecture`, if that remains the intended primary use case.
6. Add audio quality report logging with existing `estimate_snr` and `clipping_ratio`.
7. Run one baseline report manually.

Definition of done:

- `pytest` passes.
- Accuracy report can be generated from at least one local clip.
- The app still transcribes files and live audio with existing behavior.
- The blueprint can be updated with real baseline numbers.

## Source References

- AWS Transcribe: improving accuracy with custom vocabularies and custom language models  
  https://docs.aws.amazon.com/transcribe/latest/dg/improving-accuracy.html
- AWS Transcribe: custom language models  
  https://docs.aws.amazon.com/transcribe/latest/dg/custom-language-models.html
- Google Cloud Speech-to-Text: model adaptation, PhraseSet, CustomClass  
  https://docs.cloud.google.com/speech-to-text/docs/v1/adaptation
- Azure AI Speech: phrase lists and Custom Speech  
  https://learn.microsoft.com/azure/ai-services/speech-service/custom-speech-overview
- Deepgram: keyword boosting  
  https://developers.deepgram.com/docs/keywords
- AssemblyAI: keyterms prompting  
  https://www.assemblyai.com/docs/pre-recorded-audio/improving-transcript-accuracy
- Rev AI: custom vocabulary and WER best practices  
  https://help.rev.ai/hc/en-us/articles/20681524733965-Best-practices-and-technical-information-for-Rev-AI-Usage
- OpenAI Speech-to-Text: prompt parameter for transcription context  
  https://platform.openai.com/docs/guides/speech-to-text
- Microsoft Teams Rooms: voice recognition and intelligent speakers  
  https://learn.microsoft.com/microsoftteams/rooms/voice-recognition
