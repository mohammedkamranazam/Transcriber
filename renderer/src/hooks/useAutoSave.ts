/**
 * Auto-saves the current transcript session to disk every 30 seconds.
 * On mount, loads any saved session and offers restoration via a callback.
 *
 * Only active when running inside Electron (window.transcriber.saveSession exists).
 */
import { useEffect, useRef } from "react";
import { useStore } from "../store/transcriptStore";
import type { Segment } from "../types";

const INTERVAL_MS = 30_000;

interface SavedSession {
  savedAt:  string;
  segments: Segment[];
}

export function useAutoSave(onRestoreAvailable: (session: SavedSession) => void) {
  const segments     = useStore((s) => s.segments);
  const liveSegments = useStore((s) => s.liveSegments);

  const api = typeof window.transcriber !== "undefined" ? window.transcriber : null;

  // Keep a stable ref to the latest segments so the interval doesn't need to re-register
  const segsRef = useRef<Segment[]>([]);
  segsRef.current = segments.length > 0 ? segments : liveSegments;

  // On mount: check for a saved session and offer restoration once
  const hasOffered = useRef(false);
  useEffect(() => {
    if (!api?.loadSession || hasOffered.current) return;
    hasOffered.current = true;
    api.loadSession().then((raw) => {
      if (!raw) return;
      try {
        const session = JSON.parse(raw) as SavedSession;
        if (session.segments?.length > 0) onRestoreAvailable(session);
      } catch { /* ignore corrupt saves */ }
    });
  // onRestoreAvailable is stable (useCallback) — only run once on mount
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api]);

  // Periodic save — single interval, reads latest segs via ref
  useEffect(() => {
    if (!api?.saveSession) return;

    const id = setInterval(() => {
      const segs = segsRef.current;
      if (segs.length === 0) return;
      const data: SavedSession = { savedAt: new Date().toISOString(), segments: segs };
      api.saveSession(JSON.stringify(data)).catch(() => {});
    }, INTERVAL_MS);

    return () => clearInterval(id);
  // Only depends on api — interval is set once for the lifetime of the component
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api]);

  // Clear saved session when all content is wiped
  const totalCount = segments.length + liveSegments.length;
  const prevCountRef = useRef(0);
  useEffect(() => {
    if (prevCountRef.current > 0 && totalCount === 0 && api?.clearSession) {
      api.clearSession().catch(() => {});
    }
    prevCountRef.current = totalCount;
  }, [api, totalCount]);
}
