import { useState, useEffect, useCallback } from "react";

export interface BrowserAudioDevice {
  deviceId: string;
  label:    string;
}

export function useBrowserMics() {
  const [mics, setMics]       = useState<BrowserAudioDevice[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  const enumerate = useCallback(async () => {
    setIsLoading(true);
    try {
      // Requesting permission triggers label population
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true }).catch(() => null);
      const devices = await navigator.mediaDevices.enumerateDevices();
      stream?.getTracks().forEach((t) => t.stop());
      setMics(
        devices
          .filter((d) => d.kind === "audioinput")
          .map((d) => ({ deviceId: d.deviceId, label: d.label || `Microphone ${d.deviceId.slice(0, 8)}` }))
      );
    } catch {
      setMics([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => { void enumerate(); }, [enumerate]);

  return { mics, isLoading, refetch: enumerate };
}
