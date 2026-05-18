"""Model management — list available models and trigger downloads."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from ..models import ModelInfo

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

_MODEL_CATALOGUE: list[dict] = [
    {"id": "tiny",           "name": "Tiny (39M)",          "size_gb": 0.15},
    {"id": "base",           "name": "Base (74M)",          "size_gb": 0.29},
    {"id": "small",          "name": "Small (244M)",        "size_gb": 0.97},
    {"id": "medium",         "name": "Medium (769M)",       "size_gb": 3.1},
    {"id": "large-v2",       "name": "Large v2 (1.5B)",     "size_gb": 6.2},
    {"id": "large-v3",       "name": "Large v3 (1.5B) ★",  "size_gb": 6.2, "recommended": True},
    {"id": "large-v3-turbo", "name": "Large v3 Turbo",      "size_gb": 3.1},
]

_CACHE_DIR = Path.home() / ".cache" / "transcriber" / "models"

# Map model id → HuggingFace repo for faster-whisper
_HF_REPOS = {
    "tiny":           "Systran/faster-whisper-tiny",
    "base":           "Systran/faster-whisper-base",
    "small":          "Systran/faster-whisper-small",
    "medium":         "Systran/faster-whisper-medium",
    "large-v2":       "Systran/faster-whisper-large-v2",
    "large-v3":       "Systran/faster-whisper-large-v3",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}


def _is_downloaded(model_id: str) -> bool:
    """Heuristic: check if the faster-whisper HF cache directory exists."""
    repo = _HF_REPOS.get(model_id, f"Systran/faster-whisper-{model_id}")
    folder = "models--" + repo.replace("/", "--")
    candidates = [
        _CACHE_DIR / folder,
        Path.home() / ".cache" / "huggingface" / "hub" / folder,
    ]
    return any((c / "snapshots").exists() for c in candidates)


@router.get("/models", response_model=list[ModelInfo])
def list_models():
    return [
        ModelInfo(
            id=m["id"],
            name=m["name"],
            size_gb=m["size_gb"],
            downloaded=_is_downloaded(m["id"]),
            recommended=m.get("recommended", False),
        )
        for m in _MODEL_CATALOGUE
    ]


@router.websocket("/ws/models/{model_id}/download")
async def download_model(ws: WebSocket, model_id: str):
    """
    Stream model download progress over WebSocket.
    Messages:
      {"type": "progress", "payload": {"downloaded_mb": float, "total_mb": float, "pct": float}}
      {"type": "done"}
      {"type": "error", "payload": {"message": str}}
    """
    await ws.accept()

    if model_id not in _HF_REPOS:
        await ws.send_json({"type": "error", "payload": {"message": f"Unknown model: {model_id}"}})
        await ws.close()
        return

    if _is_downloaded(model_id):
        await ws.send_json({"type": "done"})
        await ws.close()
        return

    repo_id = _HF_REPOS[model_id]
    loop    = asyncio.get_event_loop()

    def _do_download():
        from huggingface_hub import snapshot_download
        from huggingface_hub.utils import are_progress_bars_disabled
        import huggingface_hub

        last_pct = [-1.0]

        # huggingface_hub ≥ 0.21 supports tqdm callbacks via environment but the
        # cleanest cross-version approach is to patch the file download callback.
        # We use snapshot_download with a custom tqdm class injected via the
        # library's internal progress bar hook.

        class _ProgressCallback:
            """Adapts tqdm-style updates to WebSocket messages."""
            def __init__(self, total):
                self.total = total or 0
                self.n     = 0

            def update(self, n: int):
                self.n += n
                pct = (self.n / self.total * 100) if self.total else 0
                if pct - last_pct[0] >= 1.0 or pct >= 100:
                    last_pct[0] = pct
                    msg = {
                        "type": "progress",
                        "payload": {
                            "downloaded_mb": round(self.n / 1_048_576, 1),
                            "total_mb":      round(self.total / 1_048_576, 1),
                            "pct":           round(pct, 1),
                        },
                    }
                    loop.call_soon_threadsafe(
                        asyncio.ensure_future,
                        _safe_send(msg),
                    )

        # Monkeypatch huggingface_hub's tqdm to intercept download progress.
        # This works with hf_hub 0.20–0.27.
        import huggingface_hub.file_download as _fd
        _orig_tqdm = getattr(_fd, "tqdm", None)

        class _PatchedTqdm:
            def __init__(self, *a, total=None, **kw):
                self._cb = _ProgressCallback(total)
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def update(self, n=1): self._cb.update(n)
            def set_postfix(self, *a, **kw): pass

        _fd.tqdm = _PatchedTqdm  # type: ignore[attr-defined]
        try:
            snapshot_download(
                repo_id=repo_id,
                local_dir=str(_CACHE_DIR / ("models--" + repo_id.replace("/", "--"))),
                local_dir_use_symlinks=False,
            )
        finally:
            if _orig_tqdm is not None:
                _fd.tqdm = _orig_tqdm

    async def _safe_send(msg: dict):
        try:
            await ws.send_json(msg)
        except Exception:
            pass

    try:
        logger.info(f"[models] Starting download: {model_id} ({repo_id})")
        await loop.run_in_executor(None, _do_download)
        logger.info(f"[models] Download complete: {model_id}")
        await ws.send_json({"type": "done"})
    except WebSocketDisconnect:
        logger.info(f"[models] Client disconnected during download of {model_id}")
    except Exception as exc:
        logger.error(f"[models] Download failed: {exc}")
        try:
            await ws.send_json({"type": "error", "payload": {"message": str(exc)}})
        except Exception:
            pass
    finally:
        try:
            await ws.close()
        except Exception:
            pass
