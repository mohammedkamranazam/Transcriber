# build-win.ps1 — Full setup + build for Windows
# Run from the project root (PowerShell):  .\build-win.ps1
# Right-click PowerShell → "Run as Administrator" is NOT required,
# but winget and Chocolatey installs may prompt for elevation.
#Requires -Version 5.1
$ErrorActionPreference = "Stop"

function info  { Write-Host "[build] $args" -ForegroundColor Cyan }
function ok    { Write-Host "[ok]    $args" -ForegroundColor Green }
function warn  { Write-Host "[warn]  $args" -ForegroundColor Yellow }
function die   { Write-Host "[error] $args" -ForegroundColor Red; exit 1 }

# ── 0. Must be on Windows ─────────────────────────────────────────────────────
if ($env:OS -notmatch "Windows") { die "This script is for Windows only. Use build-mac.sh on macOS." }

# ── Helper: refresh PATH from registry without restarting shell ───────────────
function Refresh-Path {
    $machinePath = [System.Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath    = [System.Environment]::GetEnvironmentVariable("Path", "User")
    $env:PATH    = "$machinePath;$userPath"
}

# ── Helper: check if a command exists ────────────────────────────────────────
function Has-Command { param($name) return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

# ── 1. winget (built-in on Windows 11 / updated Windows 10) ──────────────────
info "Checking winget…"
if (-not (Has-Command winget)) {
    warn "winget not found. Install 'App Installer' from the Microsoft Store, then re-run."
    warn "https://aka.ms/getwinget"
    die "winget required"
}
ok "winget available"

# ── 2. Python 3.11+ ──────────────────────────────────────────────────────────
info "Checking Python…"
$PYTHON = $null
foreach ($cmd in @("python", "python3", "py")) {
    if (Has-Command $cmd) {
        $ver = & $cmd -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        if ($ver -match "^3\.(\d+)$" -and [int]$Matches[1] -ge 11) {
            $PYTHON = $cmd; break
        }
    }
}
if (-not $PYTHON) {
    info "Installing Python 3.13 via winget…"
    winget install --id Python.Python.3.13 --silent --accept-source-agreements --accept-package-agreements
    Refresh-Path
    $PYTHON = "python"
}
ok "Python $(&$PYTHON --version)"

# ── 3. Node.js 18+ ───────────────────────────────────────────────────────────
info "Checking Node.js…"
if (-not (Has-Command node) -or ([int](node -e "process.stdout.write(process.version.slice(1).split('.')[0])") -lt 18)) {
    info "Installing Node.js LTS via winget…"
    winget install --id OpenJS.NodeJS.LTS --silent --accept-source-agreements --accept-package-agreements
    Refresh-Path
}
ok "Node $(node --version) / npm $(npm --version)"

# ── 4. ffmpeg ─────────────────────────────────────────────────────────────────
info "Checking ffmpeg…"
if (-not (Has-Command ffmpeg)) {
    info "Installing ffmpeg via winget…"
    winget install --id Gyan.FFmpeg --silent --accept-source-agreements --accept-package-agreements
    Refresh-Path
}
if (-not (Has-Command ffmpeg)) {
    warn "ffmpeg not found in PATH after install. You may need to restart your shell."
    warn "Download manually: https://ffmpeg.org/download.html and add to PATH."
} else {
    ok "ffmpeg available"
}

# ── 5. Visual C++ Build Tools (required by some Python packages) ──────────────
info "Checking Visual C++ Build Tools…"
$vsWhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
if (-not (Test-Path $vsWhere)) {
    info "Installing Visual C++ Build Tools via winget…"
    winget install --id Microsoft.VisualStudio.2022.BuildTools --silent --accept-source-agreements --accept-package-agreements `
        --override "--quiet --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
    ok "Build Tools installed"
} else {
    ok "Visual C++ Build Tools already present"
}

# ── 6. Python venv + dependencies ────────────────────────────────────────────
info "Setting up Python virtual environment…"
if (-not (Test-Path ".venv")) {
    & $PYTHON -m venv .venv
}
$VENV_PY  = ".\.venv\Scripts\python.exe"
$VENV_PIP = ".\.venv\Scripts\pip.exe"

info "Installing Python dependencies…"
& $VENV_PIP install --upgrade pip -q
& $VENV_PIP install -r requirements.txt -q
ok "Python deps installed"

info "Installing PyInstaller…"
& $VENV_PIP install pyinstaller pillow -q
ok "PyInstaller ready"

# ── 7. Node dependencies ──────────────────────────────────────────────────────
info "Installing Node dependencies…"
try { npm ci --prefer-offline 2>$null } catch { npm install }
ok "Node deps installed"

# ── 8. App icon (Windows .ico) ────────────────────────────────────────────────
info "Generating app icon…"
New-Item -ItemType Directory -Force assets | Out-Null
if (-not (Test-Path "assets\icon.ico")) {
    & $VENV_PY - << 'PYEOF'
from PIL import Image, ImageDraw, ImageFont
import os

size = 256
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)
draw.ellipse([4, 4, size-4, size-4], fill="#0d1117")
draw.ellipse([4, 4, size-4, size-4], outline="#5b7cf5", width=10)
try:
    font = ImageFont.truetype("C:/Windows/Fonts/Arial.ttf", 140)
except:
    font = ImageFont.load_default()
draw.text((size//2, size//2), "T", fill="#5b7cf5", anchor="mm", font=font)

# Save as multi-size .ico
sizes = [(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)]
frames = []
for s in sizes:
    frames.append(img.resize(s, Image.LANCZOS))
frames[0].save("assets/icon.ico", format="ICO", sizes=[(f.width, f.height) for f in frames],
               append_images=frames[1:])
print("icon.ico created")
PYEOF
}
ok "Icon ready"

# Update forge.config to use .ico on Windows (forge auto-selects by extension)
# The forge.config already has icon: "assets/icon" which picks .ico on Windows automatically.

# ── 9. Freeze Python backend ──────────────────────────────────────────────────
info "Freezing Python backend with PyInstaller…"
& $VENV_PY -m PyInstaller transcriber-server-windows.spec --noconfirm
ok "Python backend frozen → dist\transcriber-server\"

# ── 10. Stage python-backend ──────────────────────────────────────────────────
info "Staging python-backend…"
if (Test-Path "python-backend\transcriber-server") {
    Remove-Item -Recurse -Force "python-backend\transcriber-server"
}
New-Item -ItemType Directory -Force python-backend | Out-Null
Copy-Item -Recurse "dist\transcriber-server" "python-backend\transcriber-server"
ok "Staged → python-backend\transcriber-server\"

# ── 11. Electron Forge build ──────────────────────────────────────────────────
info "Building Windows installer…"
npm run build -- --platform win32

# ── Done ─────────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "✓ Build complete!" -ForegroundColor Green
$exe = Get-ChildItem "out\make\squirrel.windows" -Recurse -Filter "*.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($exe) {
    Write-Host "  Output: $($exe.FullName)" -ForegroundColor Cyan
} else {
    Write-Host "  Output: out\make\" -ForegroundColor Cyan
}
