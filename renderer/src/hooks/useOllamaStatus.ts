import { useEffect, useRef, useState } from "react";

export interface OllamaStatus {
  phase:   string;   // "checking" | "installing" | "starting" | "pulling" | "ready" | "error"
  message: string;
  pct?:    number;
}

/** Direct HTTP probe to Ollama — works without IPC, used as the fallback. */
async function probeOllamaDirect(): Promise<OllamaStatus | null> {
  try {
    const r = await fetch("http://127.0.0.1:11434/api/tags", { signal: AbortSignal.timeout(3000) });
    if (!r.ok) return null;
    const json = await r.json() as { models?: { name: string }[] };
    const hasQwen = json.models?.some((m) => m.name.startsWith("qwen2.5:7b"));
    if (hasQwen) {
      return { phase: "ready", message: "Ollama ready · qwen2.5:7b" };
    }
    return { phase: "starting", message: "Ollama running — qwen2.5:7b not found" };
  } catch {
    return null;
  }
}

/**
 * Returns live Ollama status from the Electron main process.
 *
 * Primary:  IPC invoke (get-ollama-status) + push events (ollama-status)
 * Fallback: direct HTTP probe to Ollama's local API every 3s when still "checking"
 */
export function useOllamaStatus(): OllamaStatus {
  const [status, setStatus] = useState<OllamaStatus>({
    phase: "checking", message: "Checking Ollama…",
  });
  const phaseRef = useRef<string>("checking");

  useEffect(() => {
    let cancelled = false;

    function applyStatus(s: OllamaStatus) {
      if (cancelled) return;
      phaseRef.current = s.phase;
      setStatus(s);
    }

    // IPC path — invoke pull + push subscription
    const api = window.transcriber;
    if (api?.getOllamaStatus) {
      api.getOllamaStatus().then(applyStatus).catch(() => {});
    }
    let unsub: (() => void) | undefined;
    if (api?.onOllamaStatus) {
      unsub = api.onOllamaStatus(applyStatus);
    }

    // Fallback: direct HTTP probe every 3s while still "checking" or "starting"
    const interval = setInterval(async () => {
      if (cancelled) return;
      if (phaseRef.current === "ready" || phaseRef.current === "error" || phaseRef.current === "pulling") return;
      const s = await probeOllamaDirect();
      if (s) applyStatus(s);
    }, 3000);

    // Initial direct probe — don't wait 3s if IPC isn't working
    probeOllamaDirect().then((s) => { if (s) applyStatus(s); });

    return () => {
      cancelled = true;
      unsub?.();
      clearInterval(interval);
    };
  }, []);

  return status;
}
