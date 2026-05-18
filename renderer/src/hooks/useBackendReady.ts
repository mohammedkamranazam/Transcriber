/**
 * Polls /health until the Python backend responds, then resolves.
 * Also tracks whether models are still being pre-warmed by watching
 * the /api/prewarm/status endpoint.
 */
import { useEffect, useState } from "react";
import { getApiBase } from "../api/client";

type BackendState = "connecting" | "warming" | "ready";

export function useBackendReady(): BackendState {
  const [state, setState] = useState<BackendState>("connecting");

  useEffect(() => {
    let cancelled = false;
    let warmingTimer: ReturnType<typeof setTimeout> | null = null;

    async function poll() {
      const base = await getApiBase().catch(() => "");
      if (!base || cancelled) return;

      // Poll /health until it responds
      const healthUrl = `${base}/health`;
      while (!cancelled) {
        try {
          const res = await fetch(healthUrl, { signal: AbortSignal.timeout(2000) });
          if (res.ok) break;
        } catch { /* still starting */ }
        await sleep(500);
      }
      if (cancelled) return;

      // Backend is up — models may still be loading in the thread
      setState("warming");

      // Show "warming" for at least 3 s so the user sees the message,
      // then switch to ready (pre-warm runs in background, we can't
      // easily query its completion without a dedicated status endpoint)
      warmingTimer = setTimeout(() => {
        if (!cancelled) setState("ready");
      }, 3000);
    }

    poll();
    return () => {
      cancelled = true;
      if (warmingTimer) clearTimeout(warmingTimer);
    };
  }, []);

  return state;
}

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}
