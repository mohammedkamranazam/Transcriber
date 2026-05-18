# PyInstaller spec for Windows.
# MLX is Apple-only — Windows uses faster-whisper (CTranslate2) instead.
# Build on a Windows machine or in GitHub Actions windows-latest runner.

import os
from pathlib import Path

ROOT   = Path(SPECPATH)
VENV   = ROOT / ".venv" / "Lib" / "site-packages"     # Windows venv path
SILERO = VENV / "silero_vad"

datas = [
    (str(SILERO / "data"),  "silero_vad/data"),
    (str(ROOT / "src"),     "src"),
    (str(ROOT / "api"),     "api"),
]

quran_xml = ROOT / "src" / "data" / "tanzil_quran.xml"
if quran_xml.exists():
    datas.append((str(quran_xml), "src/data"))

hidden_imports = [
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
    "api.routes.transcription",
    "api.routes.audio_devices",
    "api.routes.models_route",
    "api.routes.settings_route",
    "api.models",
    "src.transcription.engine",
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
    "faster_whisper",
    "ctranslate2",
    "torch",
    "torchaudio",
    "librosa",
    "librosa.core",
    "soundfile",
    "noisereduce",
    "scipy.signal",
    "scipy.ndimage",
    "huggingface_hub",
    "websockets",
    "anyio",
]

a = Analysis(
    [str(ROOT / "transcriber_server_main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "mlx", "mlx_whisper",           # Apple Silicon only
        "matplotlib", "IPython", "jupyter",
        "PIL", "cv2", "tkinter", "wx",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="transcriber-server",
    debug=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="transcriber-server",
)
