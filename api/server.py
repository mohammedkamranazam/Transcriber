"""
FastAPI server entry point.

Run directly:   python -m api.server --port 7432
Spawned by Electron main process with a random free port.
"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
import urllib.request
import json as _json
from pathlib import Path

# Ensure src/ is importable when run from the project root
sys.path.insert(0, str(Path(__file__).parent.parent))

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routes.transcription  import router as transcription_router
from .routes.audio_devices  import router as devices_router
from .routes.models_route   import router as models_router
from .routes.settings_route import router as settings_router

logger = logging.getLogger(__name__)

# ── Background model pre-warm ─────────────────────────────────────────────────

# Prewarm state — read by /health so the status bar can show readiness
_prewarm_state: dict = {
    "vad":     "loading",   # "loading" | "ready" | "error"
    "whisper": "loading",
}


def _prewarm_models() -> None:
    """
    Load VAD and Whisper models into memory on startup.
    Runs in a daemon thread so it never delays server readiness.
    Errors are logged and swallowed — pre-warm is best-effort.
    """
    try:
        logger.info("[prewarm] Loading Silero VAD…")
        from src.audio.vad import VADSegmenter
        from src.config import AppConfig
        import numpy as np
        cfg = AppConfig()
        vad = VADSegmenter(cfg.vad)
        vad.segment(np.zeros(16_000, dtype=np.float32), sr=16_000)
        _prewarm_state["vad"] = "ready"
        logger.info("[prewarm] Silero VAD ready.")
    except Exception as exc:
        _prewarm_state["vad"] = "error"
        logger.warning(f"[prewarm] VAD pre-warm failed: {exc}")

    try:
        logger.info("[prewarm] Loading Whisper large-v3-turbo (MLX on Apple Silicon, CTranslate2 elsewhere)…")
        from src.config import AppConfig, ModelSize
        from src.transcription.engine import build_engine
        cfg = AppConfig()
        cfg.transcription.model_size = ModelSize.LARGE_V3_TURBO
        engine = build_engine(cfg.transcription,
                                     model_cache_dir=cfg.model_cache_dir,
                                     domain="islamic_lecture")
        engine._ensure_model()
        _prewarm_state["whisper"] = "ready"
        logger.info("[prewarm] Whisper large-v3-turbo ready.")
    except Exception as exc:
        _prewarm_state["whisper"] = "error"
        logger.warning(f"[prewarm] Whisper pre-warm failed: {exc}")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Transcriber API",
        version="0.1.0",
        description="Multilingual lecture transcription backend",
    )

    # Allow Electron renderer (file:// or localhost) to call the API
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(transcription_router)
    app.include_router(devices_router)
    app.include_router(models_router)
    app.include_router(settings_router)

    @app.get("/health")
    def health():
        ollama_status = "error"
        qwen_status   = "error"
        try:
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2) as resp:
                data = _json.loads(resp.read())
                ollama_status = "ready"
                models = [m.get("name", "") for m in data.get("models", [])]
                qwen_status = "ready" if any(m.startswith("qwen2.5:7b") for m in models) else "missing"
        except Exception:
            pass

        return {
            "status":  "ok",
            "version": "0.1.0",
            "vad":     _prewarm_state["vad"],
            "whisper": _prewarm_state["whisper"],
            "ollama":  ollama_status,
            "qwen":    qwen_status,
        }

    @app.get("/api/prewarm")
    def prewarm():
        """
        Trigger background loading of VAD + Whisper models.
        Called by Electron immediately after server starts.
        Returns instantly; loading happens in a daemon thread.
        """
        t = threading.Thread(target=_prewarm_models, daemon=True, name="prewarm")
        t.start()
        return {"status": "started"}

    return app


app = create_app()


def main():
    parser = argparse.ArgumentParser(description="Transcriber API server")
    parser.add_argument("--port", type=int, default=7432)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--log-level", default="info")
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    )
    logger.info(f"Starting Transcriber API on {args.host}:{args.port}")

    uvicorn.run(
        "api.server:app",
        host=args.host,
        port=args.port,
        log_level=args.log_level,
        reload=False,
        ws_ping_interval=None,   # disable keepalive pings — transcription blocks the loop
        ws_ping_timeout=None,
    )


if __name__ == "__main__":
    main()
