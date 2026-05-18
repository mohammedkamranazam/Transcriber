/**
 * Electron main process.
 * Responsibilities:
 *   - Start the Python FastAPI server
 *   - Create the BrowserWindow
 *   - Handle IPC from the renderer (file dialogs, export)
 *   - Tear down cleanly on quit
 */
import { app, BrowserWindow, dialog, ipcMain, shell } from "electron";
import * as fs from "fs";
import * as path from "path";
import { startPythonServer, stopPythonServer, startOllama, ensureOllamaModel, replayOllamaStatus, getOllamaStatus } from "./pythonServer";

// Handle Squirrel startup events on Windows
if (require("electron-squirrel-startup")) app.quit();

declare const MAIN_WINDOW_VITE_DEV_SERVER_URL: string;
declare const MAIN_WINDOW_VITE_NAME: string;

let mainWindow: BrowserWindow | null = null;
let apiBase: string = "";
let apiBaseResolve: ((base: string) => void) | null = null;
const apiBaseReady = new Promise<string>((resolve) => { apiBaseResolve = resolve; });

async function createWindow(): Promise<void> {
  // Start Ollama + Python backend in parallel — don't block window creation
  startOllama()
    .then(() => ensureOllamaModel("qwen2.5:7b"))
    .catch((e) => console.warn("[ollama] startup error:", e));

  startPythonServer().then(port => {
    apiBase = `http://127.0.0.1:${port}`;
    apiBaseResolve?.(apiBase);
  }).catch(console.error);

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 900,
    minHeight: 600,
    title: "Transcriber",
    backgroundColor: "#0d1117",
    titleBarStyle: process.platform === "darwin" ? "hiddenInset" : "default",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
    // macOS traffic lights placement
    ...(process.platform === "darwin"
      ? { trafficLightPosition: { x: 16, y: 18 } }
      : {}),
  });

  // Grant microphone/media access without prompting
  mainWindow.webContents.session.setPermissionRequestHandler((_wc, permission, callback) => {
    callback(permission === "media");
  });
  mainWindow.webContents.session.setPermissionCheckHandler((_wc, permission) => {
    return permission === "media";
  });

  // Load the renderer
  if (MAIN_WINDOW_VITE_DEV_SERVER_URL) {
    // Electron's Chromium may fail to reach localhost via IPv6; force IPv4.
    // Small delay to let Vite's httpServer finish binding before first attempt.
    const rendererUrl = MAIN_WINDOW_VITE_DEV_SERVER_URL.replace("localhost", "127.0.0.1");
    setTimeout(() => {
      mainWindow?.loadURL(rendererUrl);
      mainWindow?.webContents.openDevTools({ mode: "detach" });
    }, 1200);
  } else {
    mainWindow.loadFile(
      path.join(__dirname, `../renderer/${MAIN_WINDOW_VITE_NAME}/index.html`),
    );
  }

  // Open external links in OS browser, not in Electron
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });

  // Once the renderer finishes loading, replay the last Ollama status so the
  // status bar gets the correct state even if Ollama finished before this window
  // existed (all broadcast() calls during startup would have gone to zero windows).
  mainWindow.webContents.on("did-finish-load", () => {
    if (mainWindow) replayOllamaStatus(mainWindow);
  });

  mainWindow.on("closed", () => { mainWindow = null; });
}

// ── App lifecycle ─────────────────────────────────────────────────────────────

app.whenReady().then(createWindow);

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow();
});

app.on("will-quit", () => stopPythonServer());

// ── IPC handlers ──────────────────────────────────────────────────────────────

ipcMain.handle("get-api-base", () => apiBaseReady);

// Renderer calls this once on mount to get current Ollama status immediately,
// without waiting for the next broadcast event.
ipcMain.handle("get-ollama-status", () => {
  const s = getOllamaStatus();
  console.log("[ipc] get-ollama-status →", s.phase, s.message);
  return s;
});

ipcMain.on("get-version", (event) => {
  // eslint-disable-next-line @typescript-eslint/no-var-requires
  event.returnValue = require("../../package.json").version as string;
});

ipcMain.handle("open-file", async () => {
  if (!mainWindow) return null;
  const result = await dialog.showOpenDialog(mainWindow, {
    title: "Open Audio / Video File",
    filters: [
      { name: "Audio / Video", extensions: ["mp3","wav","m4a","mp4","aac","ogg","flac","opus","webm","mkv"] },
      { name: "All Files",     extensions: ["*"] },
    ],
    properties: ["openFile"],
  });
  return result.canceled ? null : result.filePaths[0];
});

ipcMain.handle("save-file", async (_event, defaultName: string, filters: Electron.FileFilter[]) => {
  if (!mainWindow) return null;
  const result = await dialog.showSaveDialog(mainWindow, { defaultPath: defaultName, filters });
  return result.canceled ? null : result.filePath;
});

ipcMain.handle("write-file", async (_event, filePath: string, content: string) => {
  fs.writeFileSync(filePath, content, "utf-8");
});

const SESSION_PATH = path.join(app.getPath("userData"), "session.json");

ipcMain.handle("save-session", (_event, data: string) => {
  try { fs.writeFileSync(SESSION_PATH, data, "utf-8"); } catch { /* ignore */ }
});

ipcMain.handle("load-session", () => {
  try {
    if (fs.existsSync(SESSION_PATH)) return fs.readFileSync(SESSION_PATH, "utf-8");
  } catch { /* ignore */ }
  return null;
});

ipcMain.handle("clear-session", () => {
  try { if (fs.existsSync(SESSION_PATH)) fs.unlinkSync(SESSION_PATH); } catch { /* ignore */ }
});
