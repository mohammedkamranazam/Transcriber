"""Pydantic schemas shared between all API routes."""
from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


# ── Enums ─────────────────────────────────────────────────────────────────────

class InputSource(str, Enum):
    FILE      = "file"
    MIC       = "mic"
    LOOPBACK  = "loopback"


class JobStatus(str, Enum):
    QUEUED      = "queued"
    PROCESSING  = "processing"
    DONE        = "done"
    ERROR       = "error"


class ExportFormat(str, Enum):
    TXT  = "txt"
    SRT  = "srt"
    VTT  = "vtt"
    JSON = "json"


# ── Segment ───────────────────────────────────────────────────────────────────

class WordOut(BaseModel):
    text:        str
    start_ms:    float
    end_ms:      float
    probability: float


class SegmentOut(BaseModel):
    id:           str
    start_ms:     float
    end_ms:       float
    text:         str
    language:     str
    sub_type:     Optional[str] = None
    confidence:   float
    speaker:      Optional[str] = None
    words:        list[WordOut] = []


# ── Job ───────────────────────────────────────────────────────────────────────

class JobOut(BaseModel):
    job_id:   str
    status:   JobStatus
    progress: float = 0.0    # 0–1
    error:    Optional[str] = None


# ── Transcription request ─────────────────────────────────────────────────────

class TranscribeFileRequest(BaseModel):
    file_path: str = Field(..., description="Absolute path to audio/video file")
    model:     str = Field("large-v3", description="Whisper model size")
    beam_size: int = Field(5, ge=1, le=20)
    noise_reduction: str = Field("standard", description="off | standard | aggressive")
    language_mode: str = Field("auto", description="auto | en | ar | ur")
    domain:    str = Field("islamic_lecture")
    llm_correction: bool = Field(False, description="Run optional LLM post-correction pass")
    diarize:   bool = Field(False, description="Run speaker diarization (requires pyannote.audio)")


# ── Settings ──────────────────────────────────────────────────────────────────

class SettingsIn(BaseModel):
    model:           str   = "large-v3"
    beam_size:       int   = 5
    noise_reduction: str   = "standard"
    language_mode:   str   = "auto"
    urdu_script:     str   = "nastaliq"
    domain:          str   = "islamic_lecture"
    normalize_audio: bool  = True


class SettingsOut(SettingsIn):
    device:       str = "auto"
    compute_type: str = "auto"


# ── Devices ───────────────────────────────────────────────────────────────────

class AudioDeviceOut(BaseModel):
    id:       str
    name:     str
    channels: int
    type:     str   # "mic" | "loopback" | "output"


# ── Models ────────────────────────────────────────────────────────────────────

class ModelInfo(BaseModel):
    id:          str
    name:        str
    size_gb:     float
    downloaded:  bool
    recommended: bool = False


# ── Export ────────────────────────────────────────────────────────────────────

class ExportRequest(BaseModel):
    segments:    list[SegmentOut]
    format:      ExportFormat
    show_timestamps: bool = True
    show_lang:       bool = True


# ── WebSocket events ──────────────────────────────────────────────────────────

class WsEventType(str, Enum):
    SEGMENT   = "segment"
    PROGRESS  = "progress"
    DONE      = "done"
    ERROR     = "error"
    STATUS    = "status"


class WsEvent(BaseModel):
    type:    WsEventType
    payload: dict = {}
