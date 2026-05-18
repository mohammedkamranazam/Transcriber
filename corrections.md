# Corrections Implemented In This Session

## Purpose

This document records the technical corrections made to improve transcription accuracy, reduce hallucinations, prevent incorrect Quran labeling, control Qwen/Ollama refinement, and add an explicit language lock setting.

The work was driven by live transcription logs where the app showed these issues:

- Live mode silently downgraded `large-v3` / high beam settings to `large-v3-turbo` / low beam.
- Arabic prompt leakage produced repeated phrases such as `أهل الرحيم`.
- Hadith/athar Arabic quotes were incorrectly labeled as Quran.
- Whisper occasionally emitted wrong non-domain language labels such as `ms`.
- Mixed English/Arabic segments were sometimes labeled as Arabic even when mostly English.
- Live overlap trimming removed useful sentence starts.
- Rolling Qwen/Ollama correction made live output less reliable.
- The user needed a way to force one recognition language instead of always using automatic detection.

## Latest State

### Qwen/Ollama

Qwen/Ollama is removed from the active live transcription path.

Current behavior:

1. During recording, live mode uses audio preprocessing, VAD, Whisper, hallucination filtering, and deterministic postprocessing only.
2. Qwen/Ollama does not correct, delay, buffer, or rewrite live segments while recording is active.
3. If `LLM correction (Ollama)` is enabled, Qwen runs only after the user stops recording.
4. Stop-time Qwen changes are sent as segment revisions with the original segment IDs.
5. If Ollama is unavailable, the final LLM pass is skipped and the transcript remains as emitted by Whisper/postprocessing.

### Language Lock

A new setting, `language_mode`, was added.

Supported values:

- `auto`: current behavior; Whisper detects the language dynamically.
- `en`: lock recognition/output labels to English.
- `ar`: lock recognition/output labels to Arabic.
- `ur`: lock recognition/output labels to Urdu.

When `auto` is selected, the existing multilingual detection, Arabic/Urdu lock heuristics, and code-switching behavior remain unchanged.

## Files Changed

| File | Role |
|---|---|
| `api/models.py` | Adds `language_mode` to file transcription and settings schemas. |
| `api/routes/settings_route.py` | Persists `language_mode` with default `auto`. |
| `api/routes/transcription.py` | Passes `language_mode` into file/live pipelines, applies final language lock, and keeps Qwen stop-time only. |
| `src/config.py` | Adds `TranscriptionLanguage` and `TranscriptionConfig.language`. |
| `src/transcription/engine.py` | Honors forced language in faster-whisper/CTranslate2 path. |
| `src/transcription/mlx_engine.py` | Honors forced language in MLX path. |
| `renderer/src/types/index.ts` | Adds typed `language_mode` to settings. |
| `renderer/src/store/transcriptStore.ts` | Adds default `language_mode: "auto"`. |
| `renderer/src/api/client.ts` | Adds `language_mode` to file transcription options. |
| `renderer/src/hooks/useTranscription.ts` | Sends `language_mode` for file transcription WebSocket jobs. |
| `renderer/src/hooks/useLiveTranscription.ts` | Sends `language_mode` for live transcription jobs and handles Qwen revisions safely. |
| `renderer/src/components/SettingsPanel/SettingsPanel.tsx` | Adds recognition language selector and updates Qwen copy. |
| `src/transcription/hallucination.py` | Adds prompt-leak and unsafe hallucination filters. |
| `src/transcription/postprocessor.py` | Adds language normalization, hadith/athar detection, and stricter Quran detection. |
| `src/transcription/llm_corrector.py` | Preserves segment IDs and rejects unsafe Qwen corrections. |
| `tests/transcription/test_hallucination.py` | Adds hallucination regression coverage. |
| `tests/transcription/test_postprocessor.py` | Adds Quran/Hadith/language normalization regression coverage. |
| `tests/transcription/test_llm_corrector.py` | Adds Qwen ID preservation, Arabic skip, and guardrail tests. |

## 1. Live Mode Honors High-Accuracy Settings

### Problem

The UI requested:

```text
model=large-v3, beam=10
```

but live mode loaded:

```text
Whisper=large-v3-turbo beam=3
```

This weakened accuracy for Islamic lecture code-switching.

### Correction

On Apple Silicon/MLX, live mode now honors the selected model and beam, capped to `10`.

CPU mode still forces `large-v3-turbo` / beam `3` for real-time feasibility.

For high-accuracy MLX mode, confidence retry is enabled when `large-v3` or beam `>= 8` is selected.

## 2. Live Overlap Trimming Made Less Aggressive

### Problem

Short overlap matches could remove useful sentence starts and produce fragments.

### Correction

Live overlap trimming now requires at least a four-word overlap before removing a prefix. This reduces accidental deletion from repeated lecture vocabulary.

## 3. Arabic Prompt-Leak Hallucinations Filtered

### Problem

Whisper produced repeated Arabic prompt leakage such as:

```text
أهل الرحيم. أهل الرحيم. أهل الرحيم...
```

### Correction

Hallucination filtering now catches known Arabic prompt-leak loops and unsafe phonetic hallucinations.

## 4. Quran Detection Made Stricter

### Problem

Hadith/athar Arabic quotes were sometimes labeled as Quran because dense Arabic text and diacritics looked Quranic.

### Correction

Postprocessing now labels text as Quran only when there is a strong Quran signal, such as an explicit Quran marker or successful Quran corpus snap.

Hadith/athar marker phrases are detected separately, including examples such as:

- `إن هذا علم الدين`
- `يحقرون الصلاة عند صلاتهم`
- `فخرجوا على أمة محمد`
- `بأسيافهم`

## 5. Language Normalization Improved

### Problem

Whisper sometimes emitted labels like `ms`, `id`, or `jv` for Arabic-script Islamic text.

### Correction

Arabic-script output mislabeled as Malay/Indonesian/Javanese/Sundanese/Farsi/Pashto is normalized to Arabic.

Mostly Latin text mislabeled as Arabic is normalized to English.

## 6. Qwen Removed From Live Processing

### Problem

Rolling Qwen correction was briefly added to live mode but produced worse output in real lecture samples.

The rolling design also introduced latency because eligible segments waited for future context.

### Correction

The rolling Qwen path was removed.

Live mode now emits segments immediately during recording. Qwen runs only after stop, and only if the user enabled `LLM correction (Ollama)`.

Expected live startup log when enabled:

```text
[live LLM] Final correction pass enabled: model=qwen2.5:7b. Qwen/Ollama will run only after stop.
```

The old log should no longer appear:

```text
[live LLM] Rolling Qwen correction enabled: ...
```

## 7. Stop-Time Qwen Revision Pass

### Behavior

After stop:

1. The backend flushes remaining audio.
2. The backend re-passes the final context window.
3. If LLM correction is enabled, `LLMCorrector.correct_segments(...)` runs on emitted live segments.
4. Only changed segments are sent back to the UI with `is_revision = True`.

Revision payloads reuse the original segment ID:

```python
payload = _seg_to_out(corrected).model_dump()
payload["is_revision"] = True
await ws.send_json({"type": "segment", "payload": payload})
```

The frontend applies revisions without appending duplicate text:

```ts
if (raw.is_revision) {
  reviseLiveSegment(seg.id, seg);
} else {
  appendLive(raw.text.trim());
  addLiveSegment(seg);
}
```

## 8. Qwen Guardrails

Qwen corrections are rejected when:

- corrected text is empty
- Arabic script is introduced or removed
- numbers/dates change
- text length changes too aggressively

Arabic, Quran, Hadith, high-confidence, and very short segments are skipped before correction.

## 9. Segment ID Preservation

LLM correction now preserves:

- `id`
- timestamps
- language
- subtype
- confidence
- speaker
- word timings
- edit state
- original text

This allows stop-time Qwen revisions to replace existing UI segments instead of creating new unrelated segments.

## 10. Language Lock Setting Added

### Problem

Auto language detection is useful for mixed English/Arabic/Urdu lectures, but it can also misfire on samples that should be treated as one language only.

### Correction

Added a persisted `language_mode` setting.

Frontend selector:

```text
Recognition language:
- Auto detect
- English only
- Arabic only
- Urdu only
```

Backend request value:

```json
{
  "language_mode": "auto"
}
```

### Engine Behavior

When `language_mode = "auto"`:

- faster-whisper and MLX keep the existing detection behavior
- Arabic/Urdu auto-lock heuristics still run
- code-switching support remains active

When `language_mode` is `en`, `ar`, or `ur`:

- the engine passes that language into Whisper as the forced decode language
- auto language detection is bypassed for that chunk
- final segment language labels are forced to the selected language
- non-Arabic locks clear Arabic subtypes such as Quran/Hadith labels

### Expected Logs

faster-whisper path:

```text
Language locked by setting: lang='en'
```

MLX path:

```text
[MLX] Language locked by setting: lang='ar'
```

## Verification

Python tests:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/pytest
```

Result:

```text
83 passed
```

Frontend/Electron build:

```bash
npm run build -- --mode development
```

Result:

```text
passed
Artifacts available at: /Users/abuazka/VSCodeProjects/Transcriber/out/make
```

## Runtime Expectations

For normal multilingual lectures, keep:

```text
Recognition language = Auto detect
```

For one-language recordings, choose the desired lock:

```text
English only
Arabic only
Urdu only
```

When Qwen correction is enabled, it still runs only after stop. It does not participate in active live transcription.

## Known Tradeoffs

- Locking one language can improve stability for one-language recordings, but it can hurt code-switched lectures.
- `Auto detect` remains the recommended default for Islamic lectures with English explanation and Arabic quotations.
- Stop-time Qwen correction may revise text after recording stops.
- Qwen remains optional because real lecture samples showed it can be unreliable.
- The Hadith/athar marker list is conservative and should grow as more lecture examples are collected.
