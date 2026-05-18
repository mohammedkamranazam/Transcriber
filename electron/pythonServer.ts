/**
 * Manages the lifecycle of the Python FastAPI backend and Ollama service.
 *
 * On startup:
 *   1. Start Ollama (ollama serve) if not already running
 *   2. Start the Python FastAPI server
 *   3. Trigger background pre-warm of VAD + Whisper models
 *
 * On quit:
 *   - Kill the Python server (Ollama is a system service; leave it running)
 */
import { ChildProcess, exec, spawn } from "child_process";
import * as net from "net";
import * as path from "path";
import * as http from "http";
import { app } from "electron";

let serverProcess: ChildProcess | null = null;
let ollamaProcess: ChildProcess | null = null;
let serverPort: number | null = null;

// ── Utilities ─────────────────────────────────────────────────────────────────

/** Find a free TCP port on localhost. */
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

/** Wait until a TCP port is accepting connections (max `timeoutMs`). */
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

/** Check whether a URL responds with HTTP 2xx (fire-and-forget friendly). */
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

/** Find the ollama binary: PATH first, then common install locations. */
function ollamaExe(): string {
  // On packaged app, check bundled copy first
  if (app.isPackaged) {
    const bundled = path.join(
      process.resourcesPath,
      "bin",
      process.platform === "win32" ? "ollama.exe" : "ollama",
    );
    try {
      require("fs").accessSync(bundled);
      return bundled;
    } catch { /* fall through */ }
  }

  // Common install locations (macOS + Windows)
  const candidates =
    process.platform === "win32"
      ? [
          "C:\\Program Files\\Ollama\\ollama.exe",
          path.join(process.env.LOCALAPPDATA ?? "", "Programs", "Ollama", "ollama.exe"),
        ]
      : [
          "/opt/homebrew/bin/ollama",   // Apple Silicon Homebrew
          "/usr/local/bin/ollama",      // Intel Homebrew / Linux
          "/usr/bin/ollama",
        ];

  for (const p of candidates) {
    try { require("fs").accessSync(p); return p; } catch { /* continue */ }
  }

  // Fall back to PATH
  return "ollama";
}

/** Resolve the Python executable: bundled frozen binary or venv python3. */
function pythonExe(): string {
  if (app.isPackaged) {
    // PyInstaller onedir: python-backend/transcriber-server/transcriber-server
    const exeName = process.platform === "win32" ? "transcriber-server.exe" : "transcriber-server";
    return path.join(
      process.resourcesPath,
      "python-backend",
      "transcriber-server",   // onedir folder name
      exeName,                 // executable inside it
    );
  }
  return path.join(__dirname, "..", "..", ".venv", "bin", "python3");
}

// ── Ollama ────────────────────────────────────────────────────────────────────

/**
 * Ensure Ollama is running.
 * - If already listening on :11434, do nothing.
 * - Otherwise spawn `ollama serve` and wait up to 15 s for it to bind.
 */
export async function startOllama(): Promise<void> {
  const already = await httpGet("http://127.0.0.1:11434/api/tags");
  if (already) {
    console.log("[ollama] Already running.");
    return;
  }

  const exe = ollamaExe();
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
  ollamaProcess.on("exit", (code) =>
    console.log(`[ollama] exited (code ${code})`),
  );

  try {
    await waitForPort(11434, "127.0.0.1", 15_000);
    console.log("[ollama] Ready on :11434");
  } catch {
    console.warn("[ollama] Did not start in time — LLM correction will be unavailable");
  }
}

/**
 * Pull the qwen2.5:7b model if it isn't already downloaded.
 * Runs as a fire-and-forget background task so it never blocks startup.
 */
export function ensureOllamaModel(model = "qwen2.5:7b"): void {
  const exe = ollamaExe();
  // `ollama show` exits 0 if the model is present, non-zero if missing
  exec(`"${exe}" show ${model}`, (err) => {
    if (!err) {
      console.log(`[ollama] Model ${model} already present.`);
      return;
    }
    console.log(`[ollama] Pulling ${model} in background…`);
    const pull = spawn(exe, ["pull", model], {
      stdio: ["ignore", "pipe", "pipe"],
      env: { ...process.env },
    });
    pull.stdout?.on("data", (d: Buffer) =>
      console.log("[ollama pull]", d.toString().trim()),
    );
    pull.stderr?.on("data", (d: Buffer) =>
      console.log("[ollama pull]", d.toString().trim()),
    );
    pull.on("exit", (code) =>
      console.log(`[ollama pull] ${model} done (code ${code})`),
    );
  });
}

// ── Python FastAPI server ─────────────────────────────────────────────────────

/** Start the FastAPI server and return the port it's listening on. */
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

  // Trigger background pre-warm of VAD + Whisper models (non-blocking)
  triggerPreWarm(port);

  return port;
}

/**
 * Tell the Python server to pre-load VAD and the default Whisper model
 * so the first transcription doesn't stall. Fire-and-forget.
 */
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

/** Kill the Python server. Called on app quit. */
export function stopPythonServer(): void {
  if (serverProcess && !serverProcess.killed) {
    console.log("[python] Stopping server…");
    serverProcess.kill("SIGTERM");
    serverProcess = null;
    serverPort    = null;
  }
  // Stop ollama only if we launched it (not if it was already running)
  if (ollamaProcess && !ollamaProcess.killed) {
    console.log("[ollama] Stopping…");
    ollamaProcess.kill("SIGTERM");
    ollamaProcess = null;
  }
}

export function getServerPort(): number | null {
  return serverPort;
}
