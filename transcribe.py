#!/usr/bin/env python3
"""
Transcriber CLI — Phase 1
Multilingual lecture transcription: English · Arabic · Urdu

Usage:
  python transcribe.py --file lecture.mp3
  python transcribe.py --file lecture.mp4 --output transcript.txt
  python transcribe.py --file lecture.mp3 --model large-v3-turbo --beam-size 10
  python transcribe.py --file lecture.mp3 --aggressive-noise --no-timestamps
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

# ── Logging setup (before any imports that log at module level) ───────────────

def _setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )
    # Silence noisy third-party loggers unless verbose
    if not verbose:
        for noisy in ("faster_whisper", "urllib3", "httpx", "filelock"):
            logging.getLogger(noisy).setLevel(logging.WARNING)


logger = logging.getLogger("transcriber.cli")


# ── Formatting helpers ────────────────────────────────────────────────────────

def _fmt_time(ms: float) -> str:
    total_s = int(ms / 1000)
    h = total_s // 3600
    m = (total_s % 3600) // 60
    s = total_s % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def _conf_bar(confidence: float, width: int = 8) -> str:
    filled = round(confidence * width)
    return "█" * filled + "░" * (width - filled)


def _render_segment(seg, *, show_ts: bool, show_lang: bool, show_conf: bool) -> str:
    parts: list[str] = []
    if show_ts:
        parts.append(f"[{_fmt_time(seg.start_ms)}]")
    if show_lang:
        label = seg.sub_type.upper() if seg.sub_type else seg.language.upper()
        parts.append(f"[{label:<6}]")
    if show_conf:
        parts.append(f"[{_conf_bar(seg.confidence)}]")
    parts.append(seg.text)
    return " ".join(parts)


def _print_banner() -> None:
    print(
        "\n"
        "╔══════════════════════════════════════════════════════════╗\n"
        "║        Transcriber  —  Multilingual Lecture ASR         ║\n"
        "║            English · Arabic · Urdu · auto-detect        ║\n"
        "╚══════════════════════════════════════════════════════════╝\n",
        file=sys.stderr,
    )


# ── Core pipeline ─────────────────────────────────────────────────────────────

def run(args: argparse.Namespace) -> None:
    from src.config import (
        AppConfig, AudioConfig, ModelSize,
        NoiseReductionMode, TranscriptionConfig,
    )
    from src.audio.file_loader import FileLoader, AudioLoadError
    from src.audio.preprocessor import AudioPreprocessor
    from src.audio.vad import VADSegmenter
    from src.transcription.engine import TranscriptionEngine
    from src.transcription.postprocessor import PostProcessor
    from src.transcription.segment import SegmentStore

    # ── Build config from CLI args ────────────────────────────────────────
    cfg = AppConfig()

    cfg.transcription.model_size = ModelSize(args.model)
    cfg.transcription.beam_size  = args.beam_size
    cfg.transcription.best_of    = args.beam_size

    if args.no_noise_reduction:
        cfg.audio.noise_reduction = NoiseReductionMode.OFF
    elif args.aggressive_noise:
        cfg.audio.noise_reduction = NoiseReductionMode.AGGRESSIVE

    # ── Load ──────────────────────────────────────────────────────────────
    logger.info(f"Loading: {args.file}")
    try:
        audio, sr = FileLoader().load(args.file)
    except (FileNotFoundError, AudioLoadError) as exc:
        logger.error(str(exc))
        sys.exit(1)

    duration_s = len(audio) / sr
    logger.info(f"Duration: {duration_s:.1f} s at {sr} Hz")

    # ── Preprocess ────────────────────────────────────────────────────────
    logger.info("Preprocessing…")
    t0 = time.perf_counter()
    preprocessor = AudioPreprocessor(cfg.audio)

    if args.verbose:
        snr = AudioPreprocessor.estimate_snr(audio)
        clip = AudioPreprocessor.clipping_ratio(audio)
        logger.debug(f"  Pre-processing SNR estimate: {snr:.1f} dB, clipping: {clip*100:.1f}%")

    audio, sr = preprocessor.process(audio, sr)
    logger.info(f"Preprocessing done in {time.perf_counter()-t0:.2f}s")

    # ── VAD ───────────────────────────────────────────────────────────────
    logger.info("Voice activity detection…")
    t0 = time.perf_counter()
    speech_segs = VADSegmenter(cfg.vad).segment(audio, sr)
    logger.info(f"VAD found {len(speech_segs)} speech chunk(s) in {time.perf_counter()-t0:.2f}s")

    if not speech_segs:
        print("[WARNING] No speech detected. Check audio source or noise level.", file=sys.stderr)
        sys.exit(0)

    # ── Transcribe ────────────────────────────────────────────────────────
    logger.info(f"Transcribing with '{cfg.transcription.model_size.value}'…")
    t0 = time.perf_counter()

    engine = TranscriptionEngine(
        cfg.transcription,
        model_cache_dir=cfg.model_cache_dir,
        domain=cfg.domain_context,
    )

    done_count = 0
    def _on_progress(done: int, total: int) -> None:
        nonlocal done_count
        done_count = done
        pct = int(done / total * 100)
        logger.info(f"  Progress: {done}/{total} chunks ({pct}%)")

    raw_segments = engine.transcribe(audio, speech_segs, sr=sr,
                                     progress_callback=_on_progress)

    elapsed = time.perf_counter() - t0
    rtf = elapsed / duration_s if duration_s > 0 else 0
    logger.info(f"Transcription: {elapsed:.1f}s wall-clock (RTF {rtf:.2f}×)")

    # ── Post-process ──────────────────────────────────────────────────────
    segments = PostProcessor().process(raw_segments)

    # ── Build output ──────────────────────────────────────────────────────
    store = SegmentStore()
    store.add_all(segments)

    lines: list[str] = []
    lang_counts: dict[str, int] = {}

    for seg in store:
        if not seg.text:
            continue
        lang_counts[seg.language] = lang_counts.get(seg.language, 0) + 1
        lines.append(_render_segment(
            seg,
            show_ts=not args.no_timestamps,
            show_lang=not args.no_lang,
            show_conf=args.show_confidence,
        ))

    output_text = "\n".join(lines)

    # ── Write / print ─────────────────────────────────────────────────────
    if args.output:
        out_path = Path(args.output)
        out_path.write_text(output_text, encoding="utf-8")
        logger.info(f"Saved → {out_path.resolve()}")
    else:
        print("\n" + "─" * 64)
        print(output_text)
        print("─" * 64 + "\n")

    # ── JSON session save ─────────────────────────────────────────────────
    if args.save_json:
        json_path = Path(args.save_json)
        store.save(json_path)
        logger.info(f"JSON saved → {json_path.resolve()}")

    # ── Summary ───────────────────────────────────────────────────────────
    logger.info(
        f"Done — {len(segments)} segment(s) | "
        f"Languages: { {k: v for k, v in sorted(lang_counts.items())} }"
    )


# ── Argument parser ───────────────────────────────────────────────────────────

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="transcribe",
        description="Multilingual lecture transcription (English · Arabic · Urdu)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    p.add_argument("--file", "-f", required=True, metavar="PATH",
                   help="Input audio/video file (mp3, wav, mp4, m4a, flac, …)")
    p.add_argument("--output", "-o", metavar="PATH",
                   help="Write transcript to this file (default: stdout)")
    p.add_argument("--save-json", metavar="PATH",
                   help="Also save full segment data as JSON")

    # Model
    p.add_argument(
        "--model", "-m",
        default="large-v3",
        choices=["tiny", "base", "small", "medium", "large-v2", "large-v3", "large-v3-turbo"],
        help="Whisper model (default: large-v3 — best accuracy)",
    )
    p.add_argument("--beam-size", type=int, default=5, metavar="N",
                   help="Beam search width — higher = more accurate (default: 5)")

    # Audio
    noise_grp = p.add_mutually_exclusive_group()
    noise_grp.add_argument("--no-noise-reduction", action="store_true",
                            help="Disable noise reduction")
    noise_grp.add_argument("--aggressive-noise", action="store_true",
                            help="Use DeepFilterNet (requires: pip install deepfilternet)")

    # Output formatting
    p.add_argument("--no-timestamps", action="store_true",
                   help="Omit timestamps from output")
    p.add_argument("--no-lang", action="store_true",
                   help="Omit language labels from output")
    p.add_argument("--show-confidence", action="store_true",
                   help="Show confidence bar per segment")

    # Debug
    p.add_argument("--verbose", "-v", action="store_true",
                   help="Debug-level logging")

    return p


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    args = _build_parser().parse_args()
    _setup_logging(args.verbose)
    _print_banner()

    if not Path(args.file).exists():
        logger.error(f"File not found: {args.file}")
        sys.exit(1)

    try:
        run(args)
    except KeyboardInterrupt:
        print("\n[Interrupted]", file=sys.stderr)
        sys.exit(0)
    except Exception as exc:
        logger.error(f"Fatal error: {exc}", exc_info=args.verbose)
        sys.exit(1)


if __name__ == "__main__":
    main()
