import { clsx } from "clsx";

interface ProgressBarProps {
  value:     number;   // 0–1
  className?: string;
  animated?:  boolean;
}

export function ProgressBar({ value, className, animated = true }: ProgressBarProps) {
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <div className={clsx("w-full h-1 bg-surface-raised rounded-full overflow-hidden", className)}>
      <div
        className={clsx(
          "h-full bg-accent rounded-full transition-all duration-300",
          animated && pct > 0 && pct < 100 && "animate-pulse-slow",
        )}
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}
