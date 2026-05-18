/**
 * Real-time waveform visualizer.
 * Draws a bar-graph of mic amplitude using Web Audio API + requestAnimationFrame.
 * Shown only while isRecording=true; fades out otherwise.
 */
import { useEffect, useRef } from "react";

interface WaveformVizProps {
  stream: MediaStream | null;
  isActive: boolean;
}

const BAR_COUNT  = 48;
const BAR_GAP    = 2;
const MIN_HEIGHT = 2;   // px — always draw a thin base line

export function WaveformViz({ stream, isActive }: WaveformVizProps) {
  const canvasRef  = useRef<HTMLCanvasElement>(null);
  const rafRef     = useRef<number>(0);
  const ctxRef     = useRef<AudioContext | null>(null);
  const analyserRef= useRef<AnalyserNode | null>(null);
  const sourceRef  = useRef<MediaStreamAudioSourceNode | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !stream || !isActive) return;

    const audioCtx = new AudioContext();
    ctxRef.current = audioCtx;

    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 128;
    analyser.smoothingTimeConstant = 0.8;
    analyserRef.current = analyser;

    const source = audioCtx.createMediaStreamSource(stream);
    source.connect(analyser);
    sourceRef.current = source;

    const dataArr = new Uint8Array(analyser.frequencyBinCount);

    function draw() {
      rafRef.current = requestAnimationFrame(draw);
      if (!canvas) return;

      const ctx2d = canvas.getContext("2d");
      if (!ctx2d) return;

      const { width, height } = canvas;
      analyser.getByteFrequencyData(dataArr);

      ctx2d.clearRect(0, 0, width, height);

      const barW = (width - BAR_GAP * (BAR_COUNT - 1)) / BAR_COUNT;
      const usableBins = Math.min(dataArr.length, BAR_COUNT);

      for (let i = 0; i < BAR_COUNT; i++) {
        // Map bar index → frequency bin, mirrored around centre for symmetry
        const half = Math.floor(BAR_COUNT / 2);
        const binIdx = i < half
          ? Math.floor((i / half) * usableBins * 0.5)
          : Math.floor(((BAR_COUNT - 1 - i) / half) * usableBins * 0.5);

        const amplitude = dataArr[binIdx] / 255;
        const barH = Math.max(MIN_HEIGHT, amplitude * height * 0.9);
        const x = i * (barW + BAR_GAP);
        const y = (height - barH) / 2;

        // Gradient: accent color at full amplitude, dimmer at low
        const alpha = 0.3 + amplitude * 0.7;
        ctx2d.fillStyle = `rgba(91, 124, 245, ${alpha})`;
        ctx2d.beginPath();
        ctx2d.roundRect(x, y, barW, barH, 2);
        ctx2d.fill();
      }
    }

    draw();

    return () => {
      cancelAnimationFrame(rafRef.current);
      source.disconnect();
      audioCtx.close();
      ctxRef.current = null;
      analyserRef.current = null;
      sourceRef.current = null;
    };
  }, [stream, isActive]);

  // When not active, draw a flat idle line
  useEffect(() => {
    if (isActive) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx2d = canvas.getContext("2d");
    if (!ctx2d) return;
    const { width, height } = canvas;
    ctx2d.clearRect(0, 0, width, height);

    const barW = (width - BAR_GAP * (BAR_COUNT - 1)) / BAR_COUNT;
    for (let i = 0; i < BAR_COUNT; i++) {
      const x = i * (barW + BAR_GAP);
      ctx2d.fillStyle = "rgba(91, 124, 245, 0.15)";
      ctx2d.beginPath();
      ctx2d.roundRect(x, height / 2 - 1, barW, MIN_HEIGHT, 1);
      ctx2d.fill();
    }
  }, [isActive]);

  return (
    <canvas
      ref={canvasRef}
      width={320}
      height={48}
      className="w-full h-12 rounded-lg waveform-canvas"
    />
  );
}
