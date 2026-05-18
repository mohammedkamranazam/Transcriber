"""Persistent settings — get and update application settings."""
from __future__ import annotations

import json
from pathlib import Path
from fastapi import APIRouter
from ..models import SettingsIn, SettingsOut

router = APIRouter(prefix="/api")

_SETTINGS_FILE = Path.home() / ".config" / "transcriber" / "settings.json"

_DEFAULTS: dict = {
    "model":           "large-v3",
    "beam_size":       5,
    "noise_reduction": "standard",
    "language_mode":   "auto",
    "urdu_script":     "nastaliq",
    "domain":          "islamic_lecture",
    "normalize_audio": True,
    "device":          "auto",
    "compute_type":    "auto",
}


def _load() -> dict:
    if _SETTINGS_FILE.exists():
        try:
            return {**_DEFAULTS, **json.loads(_SETTINGS_FILE.read_text())}
        except Exception:
            pass
    return dict(_DEFAULTS)


def _save(data: dict) -> None:
    _SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    _SETTINGS_FILE.write_text(json.dumps(data, indent=2))


@router.get("/settings", response_model=SettingsOut)
def get_settings():
    return SettingsOut(**_load())


@router.post("/settings", response_model=SettingsOut)
def update_settings(body: SettingsIn):
    current = _load()
    updated = {**current, **body.model_dump()}
    _save(updated)
    return SettingsOut(**updated)
