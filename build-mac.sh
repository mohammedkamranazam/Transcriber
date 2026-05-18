#!/usr/bin/env bash
# build-mac.sh — Full setup + build for macOS (Apple Silicon)
# Run from the project root:  bash build-mac.sh
set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info()  { echo -e "${BLUE}[build]${NC} $*"; }
ok()    { echo -e "${GREEN}[ok]${NC}    $*"; }
warn()  { echo -e "${YELLOW}[warn]${NC}  $*"; }
die()   { echo -e "${RED}[error]${NC} $*"; exit 1; }

# ── 0. Must be on macOS ────────────────────────────────────────────────────────
[[ "$(uname)" == "Darwin" ]] || die "This script is for macOS only. Use build-win.ps1 on Windows."

# ── 1. Homebrew ────────────────────────────────────────────────────────────────
info "Checking Homebrew…"
if ! command -v brew &>/dev/null; then
  info "Installing Homebrew…"
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  # Add brew to PATH for Apple Silicon
  eval "$(/opt/homebrew/bin/brew shellenv)" 2>/dev/null || eval "$(/usr/local/bin/brew shellenv)" 2>/dev/null
fi
ok "Homebrew $(brew --version | head -1)"

# ── 2. Python 3.11+ ───────────────────────────────────────────────────────────
info "Checking Python…"
PYTHON=""
for cmd in python3.14 python3.13 python3.12 python3.11 python3; do
  if command -v "$cmd" &>/dev/null; then
    VER=$("$cmd" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
    MAJOR=${VER%%.*}; MINOR=${VER##*.}
    if [[ "$MAJOR" -ge 3 && "$MINOR" -ge 11 ]]; then
      PYTHON="$cmd"; break
    fi
  fi
done
if [[ -z "$PYTHON" ]]; then
  info "Installing Python 3.14 via Homebrew…"
  brew install python@3.14
  PYTHON="python3.14"
fi
ok "Python $($PYTHON --version)"

# ── 3. Node.js 18+ ────────────────────────────────────────────────────────────
info "Checking Node.js…"
if ! command -v node &>/dev/null || [[ $(node -e "process.exit(process.version.slice(1).split('.')[0] < 18 ? 1 : 0)" 2>/dev/null; echo $?) -ne 0 ]]; then
  info "Installing Node.js via Homebrew…"
  brew install node
fi
ok "Node $(node --version) / npm $(npm --version)"

# ── 4. ffmpeg ─────────────────────────────────────────────────────────────────
info "Checking ffmpeg…"
if ! command -v ffmpeg &>/dev/null; then
  info "Installing ffmpeg via Homebrew…"
  brew install ffmpeg
fi
ok "ffmpeg $(ffmpeg -version 2>&1 | head -1 | awk '{print $3}')"

# ── 5. Python venv + dependencies ─────────────────────────────────────────────
info "Setting up Python virtual environment…"
if [[ ! -d ".venv" ]]; then
  "$PYTHON" -m venv .venv
fi
VENV_PY=".venv/bin/python3"
VENV_PIP=".venv/bin/pip"

info "Installing Python dependencies…"
"$VENV_PIP" install --upgrade pip -q
"$VENV_PIP" install -r requirements.txt -q
ok "Python deps installed"

info "Installing MLX (Apple Silicon GPU acceleration)…"
"$VENV_PIP" install mlx mlx-whisper -q
ok "MLX installed"

info "Installing PyInstaller…"
"$VENV_PIP" install pyinstaller -q
ok "PyInstaller $("$VENV_PY" -m PyInstaller --version)"

# ── 6. Node dependencies ───────────────────────────────────────────────────────
info "Installing Node dependencies…"
npm ci --prefer-offline 2>/dev/null || npm install
ok "Node deps installed"

# ── 7. App icon ───────────────────────────────────────────────────────────────
info "Generating app icon…"
mkdir -p assets
if [[ ! -f "assets/icon.icns" ]]; then
  "$VENV_PY" - << 'PYEOF'
from PIL import Image, ImageDraw, ImageFont
size = 1024
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)
draw.ellipse([20, 20, size-20, size-20], fill="#0d1117")
draw.ellipse([20, 20, size-20, size-20], outline="#5b7cf5", width=40)
try:
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 580)
except:
    font = ImageFont.load_default()
draw.text((size//2, size//2), "T", fill="#5b7cf5", anchor="mm", font=font)
img.save("assets/icon-1024.png")
PYEOF
  mkdir -p MyIcon.iconset
  sips -z 16 16     assets/icon-1024.png --out MyIcon.iconset/icon_16x16.png     -q
  sips -z 32 32     assets/icon-1024.png --out MyIcon.iconset/icon_32x32.png     -q
  sips -z 64 64     assets/icon-1024.png --out MyIcon.iconset/icon_64x64.png     -q
  sips -z 128 128   assets/icon-1024.png --out MyIcon.iconset/icon_128x128.png   -q
  sips -z 256 256   assets/icon-1024.png --out MyIcon.iconset/icon_256x256.png   -q
  sips -z 512 512   assets/icon-1024.png --out MyIcon.iconset/icon_512x512.png   -q
  sips -z 1024 1024 assets/icon-1024.png --out MyIcon.iconset/icon_512x512@2x.png -q
  iconutil -c icns MyIcon.iconset -o assets/icon.icns
  rm -rf MyIcon.iconset assets/icon-1024.png
fi
ok "Icon ready"

# ── 8. Freeze Python backend ───────────────────────────────────────────────────
info "Freezing Python backend with PyInstaller…"
"$VENV_PY" -m PyInstaller transcriber-server.spec --noconfirm
ok "Python backend frozen → dist/transcriber-server/"

# ── 9. Stage python-backend ───────────────────────────────────────────────────
info "Staging python-backend…"
rm -rf python-backend/transcriber-server
mkdir -p python-backend
cp -r dist/transcriber-server python-backend/transcriber-server
ok "Staged → python-backend/transcriber-server/"

# ── 10. Electron Forge build ───────────────────────────────────────────────────
info "Building macOS DMG…"
npm run build -- --platform darwin

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo -e "${GREEN}✓ Build complete!${NC}"
echo -e "  Output: ${BLUE}$(ls out/make/*.dmg 2>/dev/null || echo 'out/make/')${NC}"
