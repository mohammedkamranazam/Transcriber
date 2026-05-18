# Transcriber v1 — Professional Multilingual Lecture Transcription App
**Target Languages:** English · Arabic (Quranic/Classical/Modern) · Urdu (Roman or Nastaliq script)  
**Priority:** Accuracy above all else  
**Platform:** macOS · Windows (Desktop PC, no memory constraints)  
**Input:** Microphone · Audio File Upload · System Audio Loopback

---

## 1. Executive Summary

This document defines the architecture, technology choices, implementation phases, and edge-case handling for a professional-grade desktop transcription application purpose-built for multilingual Islamic lectures. The speaker may switch freely between English, Arabic, and Urdu — sometimes mid-sentence — and may recite Quranic ayaat or Hadith (which carry distinct prosody and vocabulary). The system must handle all of this in a single coherent output with high fidelity.

The design philosophy borrows from the best commercial transcription systems (Descript, Otter.ai, Rev.ai, MacWhisper) while being optimized for the specific linguistic domain and running entirely offline on the user's machine.

---

## 2. Core Requirements

### 2.1 Functional Requirements

| # | Requirement | Priority |
|---|-------------|----------|
| F1 | Transcribe English speech to English text | Critical |
| F2 | Transcribe Arabic speech (Quranic, Classical, colloquial) to Arabic script | Critical |
| F3 | Transcribe Urdu speech — user selects Roman Urdu or Nastaliq output | Critical |
| F4 | Handle intra-sentence language switching without gaps or misattribution | Critical |
| F5 | Input from microphone (live, real-time streaming) | Critical |
| F6 | Input from uploaded audio/video file (offline batch) | Critical |
| F7 | Input from system audio loopback (capture any playing audio) | Critical |
| F8 | Export: plain text, SRT subtitles, VTT, DOCX, PDF | High |
| F9 | Display per-segment language tag (EN / AR / UR) | High |
| F10 | Timestamp per segment | High |
| F11 | Confidence score per segment (displayed visually) | High |
| F12 | Speaker diarization (optional, off by default) | Medium |
| F13 | Edit transcription inline before export | Medium |
| F14 | Undo/redo in the editor | Medium |
| F15 | Session save/resume | Medium |
| F16 | Model management (download, cache, update) | Medium |

### 2.2 Non-Functional Requirements

- **Accuracy target:** Word Error Rate (WER) ≤ 8% for clean English, ≤ 12% for code-switched segments
- **Latency (live mode):** Visible transcript within 2–4 seconds of a speech pause
- **Platforms:** macOS 13+ (arm64/x86), Windows 10/11 (x64)
- **No internet required:** All inference runs locally after initial model download
- **Memory:** Up to 12 GB VRAM/RAM for the largest model
- **Font rendering:** Proper RTL (Arabic, Urdu Nastaliq), LTR (English), mixed paragraphs

---

## 3. Technology Stack

### 3.1 Decisions and Rationale

| Layer | Choice | Why |
|-------|--------|-----|
| ASR Engine | **faster-whisper** (CTranslate2 backend) | State-of-the-art multilingual, 4× faster than original Whisper with identical accuracy, supports INT8/FP16 quantization |
| Model | **Whisper large-v3** | Best WER across languages including Arabic and Urdu; large-v3-turbo as fallback if VRAM constrained |
| VAD | **Silero VAD** (torch.hub) | Eliminates silence-fed hallucinations, speech-boundary-aware chunking |
| Noise Reduction | **DeepFilterNet** (primary) + **noisereduce** (fallback) | Neural noise suppression preserves speech harmonics better than spectral subtraction |
| Diarization | **pyannote.audio 3.3** | Speaker segmentation; HuggingFace token required |
| Audio I/O | **soundcard** (mic + loopback), **sounddevice** | Cross-platform; soundcard supports WASAPI loopback on Windows and CoreAudio on Mac |
| File Decoding | **pydub** + **ffmpeg** | Handles MP3, MP4, M4A, OGG, FLAC, AAC, WAV, WebM, MKV |
| Signal Processing | **librosa**, **scipy**, **numpy** | Resampling, normalization, spectral analysis |
| UI Framework | **Electron + React** | Proper .exe (Windows) and .app (macOS) executables via electron-builder; web-technology UI is easier to maintain; Python backend runs as a bundled subprocess; rich component ecosystem |
| Export | **python-docx**, **fpdf2**, **srt** | Word documents with RTL sections, PDF, SRT/VTT |
| Config | Python dataclasses (Phase 1) → pydantic-settings + TOML (Phase 3+) | Typed config, validation |
| IPC | **FastAPI** + WebSocket | Python backend exposes REST/WS API; Electron frontend consumes it |
| Packaging | **electron-builder** (Electron app) + **PyInstaller** (Python backend) | macOS → DMG/.app; Windows → NSIS .exe installer |
| Testing | **pytest**, **hypothesis** | Unit + property-based tests |

### 3.2 Model Comparison

| Model | VRAM | WER (En) | Arabic | Urdu | Speed |
|-------|------|----------|--------|------|-------|
| large-v3 | ~10 GB | ★★★★★ | ★★★★★ | ★★★★★ | Moderate |
| large-v3-turbo | ~6 GB | ★★★★½ | ★★★★ | ★★★★ | Fast |
| medium | ~5 GB | ★★★★ | ★★★ | ★★★ | Fast |
| small | ~2 GB | ★★★ | ★★ | ★★ | Very fast |

**Default:** large-v3. The app will detect available VRAM and suggest the appropriate model.

---

## 4. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                          PySide6 UI Layer                        │
│  ┌──────────┐  ┌────────────────┐  ┌───────────┐  ┌─────────┐  │
│  │  Input   │  │  Live Transcript│  │  Settings │  │ Export  │  │
│  │  Panel   │  │  Editor        │  │  Panel    │  │  Panel  │  │
│  └────┬─────┘  └───────▲────────┘  └─────┬─────┘  └────┬────┘  │
│       │                │                 │              │       │
└───────┼────────────────┼─────────────────┼──────────────┼───────┘
        │                │                 │              │
        ▼                │                 ▼              ▼
┌───────────────┐   ┌────┴──────────┐  ┌───────┐  ┌───────────┐
│  Audio        │   │  Segment      │  │Config │  │  Export   │
│  Capture      │   │  Store        │  │Manager│  │  Engine   │
│  Manager      │   │  (Qt Signals) │  └───────┘  └───────────┘
└──────┬────────┘   └────▲──────────┘
       │                 │
       ▼                 │
┌──────────────────────────────────────────────────────┐
│                  Processing Pipeline                  │
│                                                       │
│  ┌──────────┐  ┌──────────┐  ┌────────────────────┐ │
│  │  Audio   │→ │  VAD +   │→ │  faster-whisper    │ │
│  │  Pre-    │  │  Chunker │  │  Engine            │ │
│  │  processor│  │          │  │  (large-v3)        │ │
│  └──────────┘  └──────────┘  └────────────────────┘ │
│                                        │              │
│                               ┌────────▼──────────┐  │
│                               │  Post-processor   │  │
│                               │  (lang-specific)  │  │
│                               └───────────────────┘  │
└──────────────────────────────────────────────────────┘
       ▲           ▲              ▲
       │           │              │
┌──────┴──┐  ┌────┴──────┐  ┌───┴──────┐
│   Mic   │  │   File    │  │ Loopback │
│Capture  │  │  Loader   │  │ Capture  │
└─────────┘  └───────────┘  └──────────┘
```

### 4.1 Data Flow (File Mode)

```
Audio File
  → ffmpeg decode → raw PCM (16-bit, mono, 16kHz)
  → DeepFilterNet noise reduction
  → loudness normalization (EBU R128 −14 LUFS)
  → Silero VAD → speech segments (with timestamps)
  → segment batching (max 30s, with 1s overlap)
  → faster-whisper inference
     - initial_prompt (domain context)
     - language=None (auto-detect per chunk)
     - beam_size=5, best_of=5
     - temperature fallback [0, 0.2, 0.4, 0.6, 0.8, 1.0]
     - condition_on_previous_text=True
  → hallucination filter (compression_ratio + log_prob threshold)
  → post-processor (per detected language)
  → segment store → UI update → export
```

### 4.2 Data Flow (Live Mic / Loopback Mode)

```
Audio Device (ring buffer, 16kHz, mono)
  → noise reduction (real-time, low-latency DeepFilterNet)
  → Silero VAD (frame-level, 30ms frames)
  → speech segment detected → queue for inference
  → faster-whisper inference (same pipeline as file mode)
  → preliminary transcript shown immediately
  → re-inference on completed utterance (final pass)
  → UI update (preliminary → final)
```

---

## 5. Component Design

### 5.1 Audio Capture Manager

**File:** `src/audio/capture.py`

```
AudioCaptureManager
├── MicrophoneCapture
│     Enumerates system mics via soundcard
│     Streams at 16kHz mono to ring buffer
│     Handles device disconnection gracefully
│
├── FileLoader
│     Accepts: MP3, WAV, M4A, MP4, AAC, OGG, FLAC, WebM, MKV
│     Uses pydub+ffmpeg for decode
│     Extracts audio track from video files
│     Handles corrupt/truncated files (try partial decode)
│
└── LoopbackCapture
      macOS: soundcard via CoreAudio loopback device
             → Requires BlackHole (2ch) or Loopback (Rogue Amoeba)
             → App detects and guides installation if absent
      Windows: soundcard WASAPI loopback
             → Works natively, no third-party driver needed
             → Enumerate "output" devices and capture them
```

**Loopback Setup Detection (macOS):**
```python
def detect_loopback_mac() -> str | None:
    # Look for BlackHole, Loopback, or other virtual devices
    devices = soundcard.all_speakers()
    keywords = ["blackhole", "loopback", "soundflower", "virtual"]
    for d in devices:
        if any(k in d.name.lower() for k in keywords):
            return d.name
    return None  # Trigger install guide in UI
```

### 5.2 Audio Preprocessor

**File:** `src/audio/preprocessor.py`

```
AudioPreprocessor
  1. resample(audio, target_sr=16000)
       librosa.resample, kaiser_best quality

  2. to_mono(audio)
       Average channels if stereo

  3. normalize_loudness(audio)
       pyloudnorm → EBU R128 integrated loudness
       Target: −14 LUFS (broadcast standard)

  4. noise_reduce(audio, mode="deepfilter" | "spectral")
       Primary: df.enhance() via deepfilternet
       Fallback: noisereduce.reduce_noise()
       Skip if audio already clean (SNR estimate > 30dB)

  5. trim_silence(audio)
       librosa.effects.trim, top_db=20
       Only at file start/end, not internal

  6. dc_offset_remove(audio)
       scipy.signal.detrend
```

**Quality Assessment (pre-transcription):**
```
Metrics computed before transcription:
  - Estimated SNR (signal-to-noise ratio)
  - Clipping percentage (samples at ±1.0)
  - Dynamic range
  - Silence ratio

These feed into:
  - Noise reduction aggressiveness
  - Whisper temperature strategy
  - UI quality warning banner
```

### 5.3 Voice Activity Detection (VAD)

**File:** `src/audio/vad.py`

Silero VAD operates at 30ms frames. The VAD module does:

```
VADSegmenter
  Input: continuous audio stream (16kHz)
  Output: list of (start_ms, end_ms) speech segments

Parameters (tunable):
  - speech_pad_ms = 300      # Padding around detected speech
  - min_speech_duration = 250ms
  - max_speech_duration = 30s # Hard chunk limit for Whisper
  - min_silence = 500ms       # Silence to split segments
  - merge_threshold = 200ms   # Merge segments closer than this

Edge cases:
  - Short utterances (< 250ms): buffer and merge with next
  - Very long speech (> 30s): force-split at silence, overlap 1s
  - Applause/crowd noise: detected as non-speech by Silero
  - Music/nasheed background: handle via frequency analysis
```

**Why Silero VAD over WebRTC VAD:**  
Silero uses a neural model trained on diverse audio — it handles accented speech, background noise, and non-Latin phonemes far better than WebRTC's algorithmic approach.

### 5.4 Transcription Engine

**File:** `src/transcription/engine.py`

#### 5.4.1 Whisper Configuration

```python
WhisperConfig:
  model_size        = "large-v3"
  device            = "cuda" | "mps" | "cpu"   # auto-detected
  compute_type      = "float16" | "int8"        # VRAM-aware
  beam_size         = 5
  best_of           = 5
  patience          = 1.0
  language          = None                      # Always auto-detect
  task              = "transcribe"              # Never translate
  temperature       = [0, 0.2, 0.4, 0.6, 0.8, 1.0]  # Fallback ladder
  compression_ratio_threshold = 2.4            # Hallucination guard
  log_prob_threshold          = -1.0           # Low-confidence guard
  no_speech_threshold         = 0.6            # Skip non-speech chunks
  condition_on_previous_text  = True
  word_timestamps             = True
  vad_filter                  = False          # We do our own VAD
```

#### 5.4.2 Domain Prompting

The `initial_prompt` parameter biases Whisper's decoder. Updated per session:

```
"This is a multilingual Islamic lecture. The speaker teaches in English,
recites Quranic ayaat and Hadith in Arabic (Classical Arabic with full
diacritical marks), and explains further in Urdu. Arabic verses begin
with Bismillah or specific Surah names. Urdu and English may alternate
mid-sentence."
```

The prompt is prepended to the first chunk and rolled forward contextually.  
On subsequent chunks: last 200 characters of previous transcript are prepended to maintain continuity.

#### 5.4.3 Language Detection Strategy

```
Per-chunk pipeline:
  1. faster-whisper detects language (top candidate + probability)
  2. If probability < 0.7 → mark as LOW_CONFIDENCE
  3. Language label attached to every segment: EN / AR / UR / UNK
  4. If chunk is AR, check:
       - Is it Quranic? (match against known Ayah fingerprints → QURAN tag)
       - Is it Hadith? (starts with "Qala Rasulullah" patterns → HADITH tag)

Special Urdu handling:
  - Whisper may label spoken Urdu as "hi" (Hindi) — treat "hi" as "ur"
    when phoneme patterns match Urdu vocabulary
  - Output script: configurable (Roman via transliteration OR native Nastaliq)
```

#### 5.4.4 Hallucination Detection & Recovery

Whisper is known to hallucinate on silent or near-silent audio. Guards:

```
Guard 1: VAD pre-filter (never send silence to Whisper)
Guard 2: no_speech_threshold = 0.6 (Whisper internal)
Guard 3: compression_ratio_threshold = 2.4
         → Repetitive hallucinations have high compression ratios
Guard 4: Semantic repetition detector
         → If output segment is >60% identical to previous, flag and discard
Guard 5: Empty segment filter
         → Segments shorter than 2 characters after strip → discard
Guard 6: Music detector
         → If spectral flatness > 0.3, tag segment as [MUSIC] not transcribed
```

### 5.5 Post-Processor

**File:** `src/transcription/postprocessor.py`

```
PostProcessor (runs after each segment)
  ├── EnglishPostProcessor
  │     - Capitalize sentence starts
  │     - Number normalization ("twenty two" → "22" if numerical context)
  │     - Punctuation restoration (using deepmultilingualpunctuation model)
  │
  ├── ArabicPostProcessor
  │     - Unicode normalization (NFC)
  │     - Harakat (diacritics) passthrough — Whisper large-v3 includes them
  │     - Alef normalization (أ إ آ → ا) optional, configurable
  │     - Tatweel removal (ـ stretching characters)
  │     - Verse boundary detection (insert newline after verse markers)
  │
  └── UrduPostProcessor
        - If output = Roman:
            Apply phoneme-to-Roman mapping, capitalize proper nouns
        - If output = Nastaliq:
            Validate Unicode Arabic script range (0600–06FF)
            Apply ZWJ/ZWNJ for correct ligature rendering
        - Number handling: preserve as written (Urdu uses 1,2,3 or ١٢٣)
```

### 5.6 Segment Store

**File:** `src/transcription/segment_store.py`

Each transcribed unit is stored as a `Segment`:

```python
@dataclass
class Segment:
    id: str                    # UUID
    start_ms: int
    end_ms: int
    text: str
    language: str              # "en", "ar", "ur", "unk"
    sub_type: str | None       # "quran", "hadith", None
    confidence: float          # 0.0–1.0 (from log_prob)
    words: list[Word]          # Word-level timestamps
    speaker: str | None        # "SPEAKER_00" etc if diarization on
    is_edited: bool            # Manual edit flag
    original_text: str         # Pre-edit backup
```

Segments are stored in-memory and serialized to JSON for session save/resume.

---

## 6. UI/UX Design

### 6.1 Main Window Layout

```
┌─────────────────────────────────────────────────────────────────┐
│  Transcriber                              [−] [□] [×]           │
├──────────────┬──────────────────────────────────────────────────┤
│              │  ┌────────────────────────────────────────────┐  │
│  INPUT       │  │ TRANSCRIPT                                 │  │
│  ─────────   │  │                                            │  │
│  [Mic] ●     │  │ [00:00] EN  In today's lesson we will...   │  │
│  [File] 📁   │  │                                            │  │
│  [Loop] 🔊   │  │ [00:45] AR  بِسْمِ اللَّهِ الرَّحْمَٰنِ              │  │
│              │  │           الرَّحِيمِ                         │  │
│  ─────────   │  │                    [QURAN] ████████░░ 94%  │  │
│  WAVEFORM    │  │                                            │  │
│  ┌─────────┐ │  │ [01:02] EN  Allah says in the Quran...     │  │
│  │~~~~~~~~~│ │  │                                            │  │
│  └─────────┘ │  │ [01:15] UR  یعنی اس کا مطلب یہ ہے کہ...    │  │
│              │  │                                            │  │
│  ─────────   │  │ [01:28] EN  So what this means is...       │  │
│  STATUS      │  │                                            │  │
│  ● Recording │  └────────────────────────────────────────────┘  │
│  Model: L-v3 │                                                   │
│  Lang: auto  │  ┌──────────────────────────────────────────────┐│
│              │  │ ▶ 00:01:28 ────────────────────── 01:45:30  ││
│  [Settings]  │  └──────────────────────────────────────────────┘│
│  [Export]    │                                                   │
└──────────────┴──────────────────────────────────────────────────┘
```

### 6.2 Language Tags

Color-coded inline chips, left-justified before each segment:

```
[EN]  → blue        English
[AR]  → green       Arabic (general)
[UR]  → orange      Urdu
[QURAN] → gold      Quranic recitation
[HADITH] → teal     Hadith narration
[?]   → grey        Low confidence / unknown
```

### 6.3 Inline Editor

- Click any segment → edit in place
- Arabic/Urdu segments: editor switches to RTL mode automatically
- Strikethrough on original text → replaced by edit
- Ctrl+Z / Cmd+Z: undo chain per segment
- Hover: show word-level timestamps as tooltip

### 6.4 Settings Panel

```
Model
  ○ large-v3 (best accuracy, ~10GB)
  ○ large-v3-turbo (~6GB)
  ○ medium (faster, less accurate)
  [Download Models] [Manage Cache]

Language Options
  [✓] Auto-detect language per segment
  Urdu output: ○ Roman  ○ Nastaliq (Arabic script)
  Arabic diacritics: ○ Keep  ○ Strip

Audio
  Noise Reduction: ○ Off  ○ Standard  ○ Aggressive
  Normalize loudness: [✓]

Transcription Accuracy
  Beam size: [5 ▾]   (higher = more accurate, slower)
  Domain context: [Islamic lecture ▾]  (custom / blank)

Speaker Diarization
  [✓] Enable speaker labels
  Max speakers: [4 ▾]

Display
  Font size: [14px ▾]
  Arabic font: [Amiri ▾] / [Noto Naskh Arabic ▾]
  Urdu font: [Noto Nastaliq Urdu ▾]
  Theme: ○ Light  ○ Dark  ○ System
```

### 6.5 Export Panel

```
Export Options
  Format: [✓] Plain Text  [✓] SRT  [ ] VTT  [✓] DOCX  [ ] PDF

  Text Options:
    [✓] Include timestamps
    [✓] Include language tags
    [✓] Separate Arabic/Urdu on own lines (RTL-safe paragraphs)
    [ ] Include confidence scores

  DOCX Options:
    [✓] Arabic/Urdu sections in RTL paragraph direction
    [✓] Use Amiri font for Arabic, Noto Nastaliq for Urdu
    [✓] Embed speaker labels if available

  SRT Options:
    [✓] One segment per subtitle block
    Max chars per line: [42 ▾]

  [Export Selected] [Export All]
```

---

## 7. Audio Loopback Setup

### 7.1 Windows

- **Works natively** via WASAPI loopback
- `soundcard.all_microphones(include_loopback=True)` returns system output as a capturable device
- User selects their speaker/headphone output device in the app
- No additional software needed

### 7.2 macOS

macOS does not allow direct system audio capture without a virtual audio device.

**Recommended: BlackHole (free, open-source)**
```
App detects absence of loopback device on startup (macOS only):
  → Shows one-time setup dialog:
     "To capture system audio, install BlackHole (free):"
     [Install via Homebrew: brew install blackhole-2ch]
     [Download from GitHub]
     [Tutorial: Multi-Output Device setup in Audio MIDI Setup]
```

**Multi-Output Device setup (guided in-app):**
1. Open Audio MIDI Setup
2. Create Multi-Output Device = Speakers + BlackHole
3. Set Multi-Output as system sound output
4. In app: select BlackHole as loopback input

The app will provide step-by-step screenshots/guide the first time and remember the selected loopback device.

---

## 8. Edge Cases & Mitigations

### 8.1 Language Switching

| Edge Case | Mitigation |
|-----------|------------|
| Single Arabic word in English sentence | Segment-level language detection with character-set heuristic as secondary check |
| Urdu labeled as Hindi by Whisper | Remap `hi` → `ur` when phoneme pattern + context suggests Urdu; UI shows "(detected as Urdu)" |
| Arabic dialect vs Quranic Arabic | Whisper handles both; no disambiguation needed for transcription |
| Mid-word code switch | Whisper handles at token level; accept output as-is |
| "Bismillah" spelled many ways | Domain prompt trains Whisper to spell consistently |
| Numbers said in Urdu digits | Preserve as-is or normalize to Arabic numerals (configurable) |

### 8.2 Audio Quality

| Edge Case | Mitigation |
|-----------|------------|
| Heavy background noise (fan, AC) | DeepFilterNet before VAD; user can set aggression level |
| Multiple simultaneous speakers | VAD merges overlapping speech; pyannote diarization separates if enabled |
| Clipping/distortion | Clip detection → warning banner; soft-limiting before processing |
| Very low volume (distant mic) | Loudness normalization to −14 LUFS; amplify before processing |
| Music/nasheed background | Spectral analysis + flatness threshold → tag as [MUSIC], skip transcription |
| Echo-heavy room | Suggest acoustic treatment; RNNoise pre-filter option |
| Bluetooth mic dropouts | Gap detection → mark segment [DROPOUT], skip inference on dropout chunks |

### 8.3 Quranic / Islamic Content

| Edge Case | Mitigation |
|-----------|------------|
| Tajweed (elongation, rules) | Whisper large-v3 trained on Quranic audio; handles tajweed accurately |
| Speaker recites from memory (different pace) | VAD handles pauses; domain prompt cues Whisper to Arabic recitation |
| Quranic ayah followed immediately by translation | Segment boundary on language switch; each gets its own language tag |
| Hadith with Arabic sanad (chain) then matn | Arabic throughout; no split needed |
| Dua (supplication) in Arabic | Treated as Arabic segment; [AR] tag |
| Transliterated Arabic in English sentence | Output as written (Whisper follows the speaker's code) |

### 8.4 Long Lectures

| Edge Case | Mitigation |
|-----------|------------|
| 2+ hour lecture | Process in batches; stream results to UI; resume from checkpoint |
| Memory buildup over time | Segment store capped at 50MB in-memory; older segments paged to disk |
| Whisper context drift | Rolling 200-character context window; re-prime prompt every 60 segments |
| Very long pause (speaker thinking) | VAD correctly identifies silence; no hallucination if silence is clean |

### 8.5 System-Level Edge Cases

| Edge Case | Mitigation |
|-----------|------------|
| No CUDA/GPU | Fall back to MPS (Apple Silicon) then CPU; show estimated time |
| VRAM OOM | Detect, offer to switch to smaller model or INT8 quantization |
| ffmpeg not found | Bundle ffmpeg with app (PyInstaller data files) |
| Corrupt audio file | pydub catches exception; show error with partial decode option |
| BlackHole not installed (macOS) | Detect and show setup guide; mic and file modes still work |
| Disk full during session | Monitor disk before export; warn when < 500 MB available |
| App crash mid-session | Autosave session to JSON every 60 seconds; offer resume on restart |

---

## 9. Implementation Phases

### Phase 1 — Core Engine (Weeks 1–3)

**Goal:** Audio-in → accurate transcript text out, CLI only.

- [ ] Project scaffold: `pyproject.toml`, virtual env, `src/` layout
- [ ] `AudioPreprocessor`: resample, normalize, denoise (noisereduce first)
- [ ] `VADSegmenter`: Silero VAD, speech segment extraction
- [ ] `TranscriptionEngine`: faster-whisper wrapper, large-v3, domain prompt
- [ ] Hallucination guards (compression ratio, repetition filter)
- [ ] `PostProcessor`: English, Arabic, Urdu pipeline stubs
- [ ] `FileLoader`: ffmpeg decode for all formats
- [ ] CLI: `python transcribe.py --file lecture.mp3 --output output.txt`
- [ ] Unit tests: preprocessor, VAD, postprocessor
- [ ] WER benchmark: test against 3 sample lectures (clean, noisy, code-switched)

**Deliverable:** CLI that transcribes a file with high accuracy, no UI.

---

### Phase 2 — Audio Sources (Weeks 4–5)

**Goal:** Add microphone and loopback capture.

- [ ] `MicrophoneCapture`: soundcard mic enumeration, ring buffer, streaming
- [ ] `LoopbackCapture`: Windows WASAPI, macOS BlackHole detection + guide
- [ ] Real-time VAD on stream → queue for inference
- [ ] Preliminary transcript (shown quickly) + final transcript (re-inference)
- [ ] DeepFilterNet real-time noise filter
- [ ] Device selection persistence (remember last device)
- [ ] Live CLI demo: `python transcribe.py --live-mic`

**Deliverable:** Live transcription from mic and loopback, CLI output.

---

### Phase 3 — Desktop UI (Weeks 6–9)

**Goal:** Full desktop application — Electron + React frontend, FastAPI Python backend.

**Architecture:**

```text
Electron (main process)
  └── spawns Python backend (PyInstaller frozen executable)
       └── FastAPI server on localhost:random_port
            ├── REST  /transcribe/file
            ├── WS    /transcribe/live  (streaming transcript events)
            └── REST  /models, /settings
  └── Electron renderer (React app)
       └── communicates with FastAPI over HTTP/WebSocket
```

- [ ] FastAPI server wrapping the Phase 1/2 pipeline (stream segments via WebSocket)
- [ ] Electron scaffold: electron-forge, TypeScript, React, Tailwind CSS
- [ ] Main window layout: sidebar (input controls) + main area (transcript)
- [ ] Segment component: timestamp chip, language badge, confidence bar, text
- [ ] RTL/LTR auto-direction per segment (`dir="rtl"` / `dir="ltr"` in HTML)
- [ ] Arabic font (Amiri), Urdu font (Noto Nastaliq Urdu) bundled as assets
- [ ] Waveform visualizer (Web Audio API → Canvas)
- [ ] Inline segment editor (contenteditable, RTL-aware)
- [ ] Undo/redo history
- [ ] Settings panel: model, language, audio, export options
- [ ] Model manager: download from HuggingFace with progress bar
- [ ] Session autosave / resume on startup
- [ ] Dark and light themes (Tailwind dark mode)

**Deliverable:** Functional desktop app — all three input modes, live transcript.

---

### Phase 4 — Export & Advanced Features (Weeks 10–11)

**Goal:** Professional output formats and speaker diarization.

- [ ] Export engine: TXT, SRT, VTT, DOCX (RTL-aware), PDF
- [ ] DOCX: Arabic/Urdu paragraphs with `bidi` direction, correct fonts
- [ ] SRT: respect line-length, correct timestamps, Unicode-safe
- [ ] Speaker diarization integration (pyannote.audio) — optional
- [ ] Quran fingerprint matcher (optional: match detected Arabic to Quran verse DB)
- [ ] Confidence heat-map overlay on transcript text
- [ ] Batch file processing (drag multiple files → transcribe queue)
- [ ] Keyboard shortcuts (Space = pause/resume, Cmd+E = export, etc.)

**Deliverable:** Export-ready output in all formats, speaker labels optional.

---

### Phase 5 — Packaging & Polish (Weeks 12–13)

**Goal:** Distributable application for Mac and Windows.

- [ ] PyInstaller spec for macOS: .app bundle with codesign
- [ ] PyInstaller spec for Windows: .exe installer with NSIS
- [ ] Bundle: ffmpeg binary, Silero VAD, DeepFilterNet weights, fonts
- [ ] Model download at first launch (not bundled — too large)
- [ ] Crash reporter: local logs with redaction of transcript content
- [ ] Auto-update check (GitHub releases API)
- [ ] macOS: Notarization
- [ ] Windows: Code signing
- [ ] End-to-end QA on M1 Mac, Intel Mac, Windows 11

**Deliverable:** Signed, distributable installers for both platforms.

---

## 10. Directory Structure

```text
transcriber/
├── src/                          # Python core engine (Phase 1 — complete)
│   ├── audio/
│   │   ├── capture.py            # MicrophoneCapture, LoopbackCapture
│   │   ├── file_loader.py
│   │   ├── preprocessor.py
│   │   └── vad.py
│   ├── transcription/
│   │   ├── engine.py
│   │   ├── hallucination.py
│   │   ├── postprocessor.py
│   │   ├── prompt.py
│   │   └── segment.py
│   └── config.py
│
├── api/                          # FastAPI backend (Phase 2.5)
│   ├── server.py                 # FastAPI app + uvicorn runner + port manager
│   ├── models.py                 # Pydantic request/response schemas
│   └── routes/
│       ├── transcription.py      # POST /transcribe/file, WS /transcribe/live
│       ├── audio_devices.py      # GET /devices (mic list, loopback list)
│       ├── models_route.py       # GET /models, POST /models/download
│       └── settings_route.py     # GET/POST /settings
│
├── electron/                     # Electron main process (TypeScript)
│   ├── main.ts                   # BrowserWindow, app lifecycle, IPC handlers
│   ├── preload.ts                # Context bridge — exposes safe IPC to renderer
│   └── pythonServer.ts           # Spawn / monitor / kill Python FastAPI process
│
├── renderer/                     # React frontend (Vite + TypeScript + Tailwind)
│   ├── index.html
│   └── src/
│       ├── main.tsx              # ReactDOM.createRoot
│       ├── App.tsx               # Root component, router
│       ├── index.css             # Tailwind + custom CSS variables
│       ├── types/
│       │   └── index.ts          # Segment, Device, Settings, Job types
│       ├── api/
│       │   └── client.ts         # Typed fetch wrappers + WebSocket helpers
│       ├── store/
│       │   └── transcriptStore.ts # Zustand — segments, settings, job state
│       ├── hooks/
│       │   ├── useTranscription.ts
│       │   ├── useLiveTranscription.ts
│       │   └── useDevices.ts
│       └── components/
│           ├── Layout/
│           │   └── MainLayout.tsx          # Sidebar + main + header
│           ├── InputPanel/
│           │   ├── InputPanel.tsx          # Source switcher tabs
│           │   ├── FileDropZone.tsx        # Drag-and-drop file picker
│           │   ├── MicSelector.tsx         # Device list + record button
│           │   └── LoopbackSelector.tsx    # System audio device picker
│           ├── TranscriptPanel/
│           │   ├── TranscriptPanel.tsx     # Scrolling segment list
│           │   ├── SegmentItem.tsx         # Single segment with badges
│           │   ├── WaveformViz.tsx         # Canvas waveform visualizer
│           │   └── EmptyState.tsx
│           ├── SettingsPanel/
│           │   └── SettingsPanel.tsx       # Model, noise, language options
│           ├── ExportPanel/
│           │   └── ExportModal.tsx         # Format picker + download
│           └── ui/                         # Design system primitives
│               ├── Badge.tsx               # Language / sub-type chips
│               ├── Button.tsx
│               ├── ProgressBar.tsx
│               ├── Tooltip.tsx
│               └── Switch.tsx
│
├── tests/                        # Python unit tests (74 passing)
├── .agents/skills/               # Installed Claude Code skills
├── package.json                  # Electron + Node project
├── tsconfig.json
├── forge.config.ts               # electron-forge + Vite plugin
├── vite.renderer.config.ts       # Renderer Vite config
├── vite.main.config.ts           # Main process Vite config
├── tailwind.config.js
├── postcss.config.js
├── pyproject.toml
└── requirements.txt
```

---

## 10b. Frontend Design System

### Color Palette (Dark Theme — default)

| Token | Value | Use |
|-------|-------|-----|
| `--bg-base` | `#0d1117` | App background |
| `--bg-surface` | `#161b27` | Cards, panels |
| `--bg-elevated` | `#1f2640` | Dropdowns, modals |
| `--border` | `#2d3454` | All borders |
| `--text-primary` | `#e6eaf5` | Main text |
| `--text-muted` | `#6b7a9f` | Labels, timestamps |
| `--accent` | `#5b7cf5` | Buttons, focus rings |
| `--badge-en` | `#3b82f6` | English segments |
| `--badge-ar` | `#22c55e` | Arabic segments |
| `--badge-ur` | `#f97316` | Urdu segments |
| `--badge-quran` | `#eab308` | Quranic text |
| `--badge-hadith` | `#14b8a6` | Hadith narrations |
| `--badge-unk` | `#64748b` | Unknown language |

### Typography

| Context | Font | Notes |
|---------|------|-------|
| English, UI | `Inter` (variable) | System fallback: -apple-system |
| Arabic | `Amiri` | Serif, classical Arabic, bundled |
| Urdu (Nastaliq) | `Noto Nastaliq Urdu` | Bundled; `direction: rtl` |
| Timestamps | `JetBrains Mono` | Monospace for alignment |

### Segment Item Layout

```text
┌──────────────────────────────────────────────────────────────┐
│ 00:01:23   [QURAN]   ████████░░  88%                         │
│                                                              │
│  بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ                              │  ← dir=rtl, Amiri font
└──────────────────────────────────────────────────────────────┘
┌──────────────────────────────────────────────────────────────┐
│ 00:01:28   [EN]      ██████████  96%                         │
│  In the name of Allah, the Most Gracious, the Most Merciful. │
└──────────────────────────────────────────────────────────────┘
```

### Application Layout (1200px+ screen)

```text
┌─────────┬─────────────────────────────────────┬──────────┐
│         │  TRANSCRIBER        [●] REC  [Export]│  [⚙]    │
│ INPUT   ├─────────────────────────────────────┤          │
│ PANEL   │                                     │ SETTINGS │
│         │   TRANSCRIPT PANEL                  │ PANEL    │
│ [Mic]   │   (scrollable, real-time)           │ (slide)  │
│ [File]  │                                     │          │
│ [Loop]  │                                     │          │
│         ├─────────────────────────────────────┤          │
│ STATUS  │   ▶ WAVEFORM / TIMELINE             │          │
│         │   ─────────────────────────────     │          │
└─────────┴─────────────────────────────────────┴──────────┘
```

---

## 11. Key Dependencies

```toml
[project]
requires-python = ">=3.11"

dependencies = [
  # ASR
  "faster-whisper>=1.0.3",
  "ctranslate2>=4.0",

  # Audio
  "soundcard>=0.4.3",
  "sounddevice>=0.4.7",
  "pydub>=0.25.1",
  "librosa>=0.10.2",
  "noisereduce>=3.0.0",
  "deepfilternet>=0.5.6",
  "silero-vad>=5.1",
  "pyloudnorm>=0.1.1",
  "scipy>=1.13",
  "numpy>=1.26",

  # ML infrastructure
  "torch>=2.3",                  # CPU/CUDA/MPS

  # Diarization (optional)
  "pyannote.audio>=3.3",

  # Punctuation restoration
  "deepmultilingualpunctuation>=1.0.1",

  # UI
  "PySide6>=6.7",

  # Export
  "python-docx>=1.1",
  "fpdf2>=2.8",
  "srt>=3.5",

  # Config
  "pydantic-settings>=2.3",
  "tomli>=2.0",
]
```

---

## 12. Quality Benchmarks

Benchmark against these representative audio types before each release:

| Test Case | Target WER |
|-----------|-----------|
| Clean English lecture | ≤ 5% |
| English with background noise | ≤ 10% |
| Arabic Quran recitation (tarteel) | ≤ 6% |
| Mixed Arabic/English (code-switch) | ≤ 12% |
| Urdu lecture (clear audio) | ≤ 10% |
| Mixed Urdu/English | ≤ 14% |
| Full 60-min mixed lecture | ≤ 12% avg |

WER is measured against a manually corrected gold-standard transcript.

---

## 13. Accuracy Techniques Borrowed from Best Apps

| App | Technique Borrowed |
|-----|-------------------|
| **Descript** | Speaker diarization, inline edit-in-place, session undo history |
| **MacWhisper** | Domain prompt injection, temperature fallback, no_speech guard |
| **Otter.ai** | Preliminary + final two-pass transcript for live mode |
| **Rev.ai** | Confidence scores per word, visual confidence heat-map |
| **WhisperX** | Word-level timestamps via forced alignment |
| **Whisper.cpp** | INT8 quantization on CPU for low-memory fallback |
| **Adobe Podcast** | Loudness normalization + neural speech enhancement before ASR |

---

## 14. Future Enhancements (v2+)

- **Translation mode:** Arabic → English, Urdu → English (side-by-side)
- **Quran verse matcher:** Detect recited verse, show Surah:Ayah reference
- **Glossary:** User-defined Islamic terms dictionary (improves Whisper prompt)
- **Cloud sync:** Optional encrypted upload of sessions
- **Mobile companion:** Send audio from phone → desktop transcribes it
- **Speaker profiles:** Train on speaker voice for better diarization
- **Live streaming:** Transcribe YouTube/Zoom live audio via loopback
- **Multi-GPU:** Parallel inference for batch jobs

---

## 15. Open Questions / Decisions Needed

1. **UI framework final call:** PySide6 (Qt) vs Electron+React. Qt is simpler for a Python team; Electron gives richer web-based UI and easier future web port.

2. **Urdu default output:** Roman Urdu or Nastaliq? Roman is more accessible; Nastaliq is linguistically correct. Recommend: Nastaliq as default with Roman toggle.

3. **Diarization HuggingFace token:** pyannote.audio requires accepting terms on HuggingFace and a user token. Decision: make diarization opt-in with clear setup instructions.

4. **Quran verse DB integration:** A curated database of Quranic text (Tanzil.net XML) can be bundled (small, ~5 MB) to snap-match detected Arabic to canonical text. High value for accuracy of Quranic segments.

5. **DOCX RTL mixing:** `python-docx` supports paragraph-level RTL but mixed RTL/LTR in one paragraph is complex. Decision: each Arabic/Urdu segment = its own paragraph with RTL direction set.

---

*Document version: 1.0 — Initial planning*  
*Next step: Confirm tech stack choices, then begin Phase 1.*
