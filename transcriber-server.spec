# PyInstaller spec for the Transcriber FastAPI backend.
# Build with:  .venv/bin/pyinstaller transcriber-server.spec

import os
from pathlib import Path

ROOT     = Path(SPECPATH)
VENV     = ROOT / ".venv" / "lib" / "python3.14" / "site-packages"
MLX_PKG  = VENV / "mlx"
MLX_WDIR = VENV / "mlx_whisper"
SILERO   = VENV / "silero_vad"

# ── Native libs / data files that PyInstaller can't auto-discover ─────────────
datas = [
    # MLX Metal shader library (required for GPU acceleration)
    (str(MLX_PKG / "lib" / "mlx.metallib"),   "mlx/lib"),
    (str(MLX_PKG / "lib" / "libmlx.dylib"),   "mlx/lib"),
    (str(MLX_PKG / "lib" / "libjaccl.dylib"), "mlx/lib"),
    # mlx_whisper assets (tokenizer, etc.)
    (str(MLX_WDIR / "assets"),  "mlx_whisper/assets"),
    # Silero VAD model
    (str(SILERO / "data"),      "silero_vad/data"),
    # Our own source packages
    (str(ROOT / "src"),   "src"),
    (str(ROOT / "api"),   "api"),
]

# Only include quran data if it exists
quran_xml = ROOT / "src" / "data" / "tanzil_quran.xml"
if quran_xml.exists():
    datas.append((str(quran_xml), "src/data"))

hidden_imports = [
    # FastAPI / Starlette / uvicorn internals
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "starlette.routing",
    "starlette.middleware",
    "starlette.middleware.cors",
    "fastapi.routing",
    # API routes
    "api.routes.transcription",
    "api.routes.audio_devices",
    "api.routes.models_route",
    "api.routes.settings_route",
    "api.models",
    # Transcription pipeline
    "src.transcription.engine",
    "src.transcription.mlx_engine",
    "src.transcription.prompt",
    "src.transcription.hallucination",
    "src.transcription.postprocessor",
    "src.transcription.segment",
    "src.transcription.vocabulary",
    "src.transcription.retrier",
    "src.transcription.diarizer",
    "src.transcription.llm_corrector",
    "src.transcription.quran_matcher",
    "src.audio.vad",
    "src.audio.preprocessor",
    "src.audio.file_loader",
    "src.config",
    # MLX
    "mlx",
    "mlx.core",
    "mlx.nn",
    "mlx_whisper",
    "mlx_whisper.transcribe",
    "mlx_whisper.audio",
    "mlx_whisper.tokenizer",
    "mlx_whisper.load_models",
    # Torch / torchaudio (silero-vad)
    "torch",
    "torchaudio",
    # Audio / signal processing
    "librosa",
    "librosa.core",
    "soundfile",
    "noisereduce",
    "scipy.signal",
    "scipy.ndimage",
    # faster-whisper (fallback on non-Apple hardware)
    "faster_whisper",
    "ctranslate2",
    # Other
    "huggingface_hub",
    "websockets",
    "anyio",
    "anyio.backends",
    "anyio.backends.asyncio",
]

a = Analysis(
    [str(ROOT / "transcriber_server_main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "matplotlib", "IPython", "jupyter", "notebook",
        "PIL", "cv2", "tkinter", "wx", "PyQt5", "PyQt6",
        "test", "tests", "unittest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,     # onedir mode — more reliable with MLX Metal shaders
    name="transcriber-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                 # don't compress — breaks some dylibs on macOS
    console=True,              # keep console for log output (Electron reads stdout/stderr)
    target_arch=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="transcriber-server",
)
