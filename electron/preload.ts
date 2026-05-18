/**
 * Preload script — runs in the renderer process's Node.js context.
 * Exposes a safe, typed API surface to the renderer via contextBridge.
 * The renderer CANNOT access Node/Electron APIs directly.
 */
import { contextBridge, ipcRenderer, clipboard } from "electron";

contextBridge.exposeInMainWorld("transcriber", {
  /** The base URL of the Python FastAPI server, e.g. "http://127.0.0.1:7432" */
  getApiBase: (): Promise<string> => ipcRenderer.invoke("get-api-base"),

  /** Open native file-open dialog; returns selected path or null. */
  openFile: (): Promise<string | null> => ipcRenderer.invoke("open-file"),

  /** Open native save dialog; returns chosen save path or null. */
  saveFile: (defaultName: string, filters: Electron.FileFilter[]): Promise<string | null> =>
    ipcRenderer.invoke("save-file", defaultName, filters),

  /** Write text content to a file (for export). */
  writeFile: (filePath: string, content: string): Promise<void> =>
    ipcRenderer.invoke("write-file", filePath, content),

  /** Platform string: "darwin" | "win32" | "linux" */
  platform: process.platform,

  /** App version from package.json */
  appVersion: ipcRenderer.sendSync("get-version"),

  /** Write text to the system clipboard via Electron's native API. */
  copyToClipboard: (text: string): void => clipboard.writeText(text),

  /** Persist session JSON to userData. */
  saveSession:  (data: string): Promise<void>   => ipcRenderer.invoke("save-session", data),
  /** Load last session JSON from userData; returns null if none. */
  loadSession:  (): Promise<string | null>       => ipcRenderer.invoke("load-session"),
  /** Delete the saved session file. */
  clearSession: (): Promise<void>               => ipcRenderer.invoke("clear-session"),

  /**
   * Subscribe to Ollama lifecycle status events.
   * cb receives { phase, message, pct? } each time the main process emits one.
   * Returns an unsubscribe function.
   */
  /** Pull current Ollama status once (for initial mount). */
  getOllamaStatus: (): Promise<{ phase: string; message: string; pct?: number }> =>
    ipcRenderer.invoke("get-ollama-status"),

  /** Subscribe to ongoing Ollama status push events. Returns unsubscribe fn. */
  onOllamaStatus: (cb: (status: { phase: string; message: string; pct?: number }) => void) => {
    const handler = (_event: Electron.IpcRendererEvent, status: { phase: string; message: string; pct?: number }) => cb(status);
    ipcRenderer.on("ollama-status", handler);
    return () => ipcRenderer.off("ollama-status", handler);
  },
});

// TypeScript declaration for window.transcriber (used in renderer)
declare global {
  interface Window {
    transcriber: {
      getApiBase: () => Promise<string>;
      openFile:   () => Promise<string | null>;
      saveFile:   (name: string, filters: Electron.FileFilter[]) => Promise<string | null>;
      writeFile:       (path: string, content: string) => Promise<void>;
      platform:        NodeJS.Platform;
      appVersion:      string;
      copyToClipboard: (text: string) => void;
      saveSession:     (data: string) => Promise<void>;
      loadSession:     () => Promise<string | null>;
      clearSession:    () => Promise<void>;
      getOllamaStatus: () => Promise<{ phase: string; message: string; pct?: number }>;
      onOllamaStatus:  (cb: (status: { phase: string; message: string; pct?: number }) => void) => () => void;
    };
  }
}
