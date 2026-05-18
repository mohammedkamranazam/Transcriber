/**
 * Manages the lifecycle of the Python FastAPI backend and Ollama service.
 *
 * On startup:
 *   1. Ensure Ollama is installed (auto-install if missing)
 *   2. Start Ollama (ollama serve) if not already running
 *   3. Pull the qwen2.5:7b model if not already downloaded
 *   4. Start the Python FastAPI server
 *   5. Trigger background pre-warm of VAD + Whisper models
 *
 * On quit:
 *   - Kill the Python server (Ollama is a system service; leave it running)
 *
 * Status events are broadcast to all renderer windows via IPC so the UI can
 * display a live indicator without polling.
 */
import { ChildProcess, exec, execFile, spawn } from "child_process";
import * as net from "net";
import * as path from "path";
import * as http from "http";
import * as https from "https";
import * as fs from "fs";
import * as os from "os";
import { app, BrowserWindow } from "electron";

let serverProcess: ChildProcess | null = null;
let ollamaProcess: ChildProcess | null = null;
let serverPort: number | null = null;

// ── Status broadcast ──────────────────────────────────────────────────────────

export type OllamaPhase =
  | "checking"
  | "installing"
  | "starting"
  | "pulling"
  | "ready"
  | "error";

export interface OllamaStatus {
  phase:   OllamaPhase;
  message: string;
  /** 0–100 during pull, undefined otherwise */
  pct?:    number;
}

// Last known status — re-sent to any window that loads after the initial events
let _lastStatus: OllamaStatus = { phase: "checking", message: "Checking Ollama…" };

function broadcast(status: OllamaStatus) {
  _lastStatus = status;
  for (const win of BrowserWindow.getAllWindows()) {
    if (!win.isDestroyed()) {
      win.webContents.send("ollama-status", status);
    }
  }
}

/**
 * Send the cached last status to a specific window.
 * Called from main.ts both on did-finish-load and in response to the
 * "get-ollama-status" IPC pull so the renderer always gets the current state
 * regardless of whether it mounted before or after the broadcast.
 */
export function replayOllamaStatus(win: BrowserWindow) {
  if (!win.isDestroyed()) {
    win.webContents.send("ollama-status", _lastStatus);
  }
}

/** Return the current status synchronously (used by ipcMain.handle). */
export function getOllamaStatus(): OllamaStatus {
  return _lastStatus;
}

// ── Utilities ─────────────────────────────────────────────────────────────────

function findFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => {
      const port = (server.address() as net.AddressInfo).port;
      server.close(() => resolve(port));
    });
    server.on("error", reject);
  });
}

function waitForPort(port: number, host = "127.0.0.1", timeoutMs = 30_000): Promise<void> {
  return new Promise((resolve, reject) => {
    const deadline = Date.now() + timeoutMs;
    const attempt = () => {
      const s = net.createConnection(port, host);
      s.on("connect", () => { s.destroy(); resolve(); });
      s.on("error", () => {
        if (Date.now() >= deadline) return reject(new Error(`Timeout waiting for ${host}:${port}`));
        setTimeout(attempt, 300);
      });
    };
    attempt();
  });
}

function httpGet(url: string, timeoutMs = 3000): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => {
      res.resume();
      resolve((res.statusCode ?? 0) < 400);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => { req.destroy(); resolve(false); });
  });
}

/** Download a URL to a local file path. Returns when complete. */
function downloadFile(url: string, dest: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const file = fs.createWriteStream(dest);
    const get = url.startsWith("https") ? https.get : http.get;
    get(url, (res) => {
      if (res.statusCode && res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
        file.close();
        fs.unlink(dest, () => {});
        return downloadFile(res.headers.location!, dest).then(resolve).catch(reject);
      }
      if (!res.statusCode || res.statusCode >= 400) {
        file.close();
        return reject(new Error(`HTTP ${res.statusCode} downloading ${url}`));
      }
      res.pipe(file);
      file.on("finish", () => file.close(() => resolve()));
      file.on("error", (e) => { fs.unlink(dest, () => {}); reject(e); });
    }).on("error", reject);
  });
}

// ── Ollama binary location ────────────────────────────────────────────────────

function ollamaExe(): string {
  if (app.isPackaged) {
    const bundled = path.join(
      process.resourcesPath, "bin",
      process.platform === "win32" ? "ollama.exe" : "ollama",
    );
    try { fs.accessSync(bundled); return bundled; } catch { /* fall through */ }
  }

  const candidates =
    process.platform === "win32"
      ? [
          "C:\\Program Files\\Ollama\\ollama.exe",
          path.join(process.env.LOCALAPPDATA ?? "", "Programs", "Ollama", "ollama.exe"),
        ]
      : [
          "/opt/homebrew/bin/ollama",
          "/usr/local/bin/ollama",
          "/usr/bin/ollama",
        ];

  for (const p of candidates) {
    try { fs.accessSync(p); return p; } catch { /* continue */ }
  }

  return "ollama";   // hope it's on PATH
}

/** True if the ollama binary exists and is executable right now. */
function ollamaInstalled(): boolean {
  const exe = ollamaExe();
  if (exe === "ollama") {
    // Check PATH explicitly
    try {
      require("child_process").execFileSync(exe, ["--version"], { timeout: 3000, stdio: "ignore" });
      return true;
    } catch { return false; }
  }
  try { fs.accessSync(exe, fs.constants.X_OK); return true; } catch { return false; }
}

// ── Ollama auto-install ───────────────────────────────────────────────────────

/**
 * Install Ollama automatically:
 *   macOS  — downloads the official .pkg and runs `installer -pkg … -target /`
 *   Windows — downloads OllamaSetup.exe and runs it silently (/SILENT /NORESTART)
 *   Linux  — runs the official install script via curl | sh
 *
 * Broadcasts status events throughout.
 */
async function installOllama(): Promise<void> {
  broadcast({ phase: "installing", message: "Downloading Ollama…" });

  const tmpDir = os.tmpdir();

  if (process.platform === "darwin") {
    const pkgPath = path.join(tmpDir, "Ollama-mac.dmg");
    const dlUrl   = "https://ollama.com/download/Ollama-darwin.zip";
    const zipPath = path.join(tmpDir, "Ollama-darwin.zip");

    broadcast({ phase: "installing", message: "Downloading Ollama for macOS…" });
    try {
      await downloadFile(dlUrl, zipPath);
    } catch (e) {
      throw new Error(`Failed to download Ollama: ${e}`);
    }

    broadcast({ phase: "installing", message: "Installing Ollama…" });
    await new Promise<void>((resolve, reject) => {
      // Unzip into /Applications
      execFile("unzip", ["-o", zipPath, "-d", "/Applications"], (err) => {
        fs.unlink(zipPath, () => {});
        if (err) return reject(new Error(`unzip failed: ${err.message}`));
        resolve();
      });
    });

    // After unzip, the CLI lives inside the app bundle — symlink to /usr/local/bin
    const cliSrc = "/Applications/Ollama.app/Contents/Resources/ollama";
    const cliDst = "/usr/local/bin/ollama";
    try {
      if (!fs.existsSync(cliDst)) {
        fs.symlinkSync(cliSrc, cliDst);
      }
    } catch {
      // /usr/local/bin may need sudo — try without; ollamaExe() will find app bundle path
    }

  } else if (process.platform === "win32") {
    const setupPath = path.join(tmpDir, "OllamaSetup.exe");
    const dlUrl = "https://ollama.com/download/OllamaSetup.exe";

    broadcast({ phase: "installing", message: "Downloading Ollama installer for Windows…" });
    try {
      await downloadFile(dlUrl, setupPath);
    } catch (e) {
      throw new Error(`Failed to download Ollama: ${e}`);
    }

    broadcast({ phase: "installing", message: "Running Ollama installer…" });
    await new Promise<void>((resolve, reject) => {
      execFile(setupPath, ["/SILENT", "/NORESTART"], (err) => {
        fs.unlink(setupPath, () => {});
        if (err) return reject(new Error(`Ollama installer failed: ${err.message}`));
        resolve();
      });
    });

  } else {
    // Linux — curl | sh
    broadcast({ phase: "installing", message: "Installing Ollama via install script…" });
    await new Promise<void>((resolve, reject) => {
      exec("curl -fsSL https://ollama.com/install.sh | sh", (err, _stdout, stderr) => {
        if (err) return reject(new Error(`Ollama install script failed: ${stderr}`));
        resolve();
      });
    });
  }

  broadcast({ phase: "installing", message: "Ollama installed." });
}

// ── Ollama service ────────────────────────────────────────────────────────────

/**
 * Ensure Ollama is installed and running.
 * Auto-installs if missing; starts `ollama serve` if not already listening.
 */
export async function startOllama(): Promise<void> {
  broadcast({ phase: "checking", message: "Checking Ollama…" });

  // If already running, nothing to do — broadcast "starting" so the status bar
  // moves off "checking" while the model check runs in ensureOllamaModel.
  const already = await httpGet("http://127.0.0.1:11434/api/tags");
  if (already) {
    console.log("[ollama] Already running.");
    broadcast({ phase: "starting", message: "Ollama running — checking model…" });
    return;
  }

  // Check if installed; auto-install if not
  if (!ollamaInstalled()) {
    console.log("[ollama] Not installed — starting auto-install");
    try {
      await installOllama();
    } catch (e) {
      const msg = `Ollama install failed: ${e}`;
      console.error(`[ollama] ${msg}`);
      broadcast({ phase: "error", message: msg });
      return;
    }
  }

  const exe = ollamaExe();
  broadcast({ phase: "starting", message: "Starting Ollama service…" });
  console.log(`[ollama] Starting: ${exe} serve`);

  ollamaProcess = spawn(exe, ["serve"], {
    detached: false,
    stdio: ["ignore", "pipe", "pipe"],
    env: { ...process.env },
  });

  ollamaProcess.stdout?.on("data", (d: Buffer) =>
    console.log("[ollama]", d.toString().trim()),
  );
  ollamaProcess.stderr?.on("data", (d: Buffer) =>
    console.log("[ollama]", d.toString().trim()),
  );
  ollamaProcess.on("exit", (code) => {
    console.log(`[ollama] exited (code ${code})`);
    if (code !== 0 && code !== null) {
      broadcast({ phase: "error", message: `Ollama exited unexpectedly (code ${code})` });
    }
  });

  try {
    await waitForPort(11434, "127.0.0.1", 20_000);
    console.log("[ollama] Ready on :11434");
  } catch {
    broadcast({ phase: "error", message: "Ollama did not start in time" });
    console.warn("[ollama] Did not start in time");
  }
}

/**
 * Ensure the qwen2.5:7b model is downloaded.
 * Streams pull progress as status events. Resolves when model is ready.
 */
export async function ensureOllamaModel(model = "qwen2.5:7b"): Promise<void> {
  const exe = ollamaExe();
  console.log(`[ollama] ensureOllamaModel: exe=${exe} model=${model}`);

  // Check if model is already present — use execFile to avoid shell quoting issues
  const alreadyPresent = await new Promise<boolean>((resolve) => {
    execFile(exe, ["show", model], { timeout: 10_000 }, (err, stdout, stderr) => {
      console.log(`[ollama] show ${model}: err=${err?.message ?? "none"} stdout=${stdout.slice(0,80)}`);
      resolve(!err);
    });
  });

  if (alreadyPresent) {
    console.log(`[ollama] Model ${model} already present.`);
    broadcast({ phase: "ready", message: `Ollama ready · ${model}` });
    return;
  }

  console.log(`[ollama] Pulling ${model}…`);
  broadcast({ phase: "pulling", message: `Downloading ${model}…`, pct: 0 });

  await new Promise<void>((resolve) => {
    const pull = spawn(exe, ["pull", model], {
      stdio: ["ignore", "pipe", "pipe"],
      env: { ...process.env },
    });

    pull.stdout?.on("data", (d: Buffer) => {
      const line = d.toString().trim();
      console.log("[ollama pull]", line);

      // Parse "pulling … XX%" or "downloading … XX MB / YY MB"
      const pctMatch = line.match(/(\d+(?:\.\d+)?)\s*%/);
      if (pctMatch) {
        const pct = parseFloat(pctMatch[1]);
        broadcast({ phase: "pulling", message: `Downloading ${model} — ${pct.toFixed(0)}%`, pct });
      }
    });

    pull.stderr?.on("data", (d: Buffer) =>
      console.log("[ollama pull]", d.toString().trim()),
    );

    pull.on("exit", (code) => {
      console.log(`[ollama pull] ${model} done (code ${code})`);
      if (code === 0) {
        broadcast({ phase: "ready", message: `Ollama ready · ${model}` });
      } else {
        broadcast({ phase: "error", message: `Failed to download ${model} (code ${code})` });
      }
      resolve();
    });
  });
}

// ── Python FastAPI server ─────────────────────────────────────────────────────

function pythonExe(): string {
  if (app.isPackaged) {
    const exeName = process.platform === "win32" ? "transcriber-server.exe" : "transcriber-server";
    return path.join(
      process.resourcesPath,
      "python-backend",
      "transcriber-server",
      exeName,
    );
  }
  return path.join(__dirname, "..", "..", ".venv", "bin", "python3");
}

export async function startPythonServer(): Promise<number> {
  if (serverPort) return serverPort;

  const port = await findFreePort();
  const exe  = pythonExe();

  console.log(`[python] Starting server on port ${port} — exe: ${exe}`);

  const cwd = app.isPackaged
    ? path.dirname(exe)
    : path.join(__dirname, "..", "..");

  serverProcess = spawn(
    exe,
    app.isPackaged
      ? ["--port", String(port)]
      : ["-m", "api.server", "--port", String(port)],
    {
      cwd,
      env: { ...process.env, PYTHONUNBUFFERED: "1" },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );

  serverProcess.stdout?.on("data", (d: Buffer) =>
    console.log("[python]", d.toString().trim()),
  );
  serverProcess.stderr?.on("data", (d: Buffer) =>
    console.warn("[python]", d.toString().trim()),
  );
  serverProcess.on("exit", (code) =>
    console.log(`[python] exited with code ${code}`),
  );

  await waitForPort(port, "127.0.0.1", 30_000);
  serverPort = port;
  console.log(`[python] Server ready on port ${port}`);

  triggerPreWarm(port);

  return port;
}

function triggerPreWarm(port: number): void {
  console.log("[python] Triggering model pre-warm…");
  http
    .get(`http://127.0.0.1:${port}/api/prewarm`, (res) => {
      res.resume();
      console.log(`[python] Pre-warm response: ${res.statusCode}`);
    })
    .on("error", (e) => console.warn("[python] Pre-warm request failed:", e.message));
}

// ── Teardown ──────────────────────────────────────────────────────────────────

export function stopPythonServer(): void {
  if (serverProcess && !serverProcess.killed) {
    console.log("[python] Stopping server…");
    serverProcess.kill("SIGTERM");
    serverProcess = null;
    serverPort    = null;
  }
  if (ollamaProcess && !ollamaProcess.killed) {
    console.log("[ollama] Stopping…");
    ollamaProcess.kill("SIGTERM");
    ollamaProcess = null;
  }
}

export function getServerPort(): number | null {
  return serverPort;
}
