import { clsx } from "clsx";
import type { Language, SubType } from "../../types";

const LANG_STYLES: Record<string, string> = {
  en:     "bg-blue-600/20 text-blue-300 border-blue-600/30",
  ar:     "bg-green-600/20 text-green-300 border-green-600/30",
  ur:     "bg-orange-600/20 text-orange-300 border-orange-600/30",
  quran:  "bg-yellow-600/20 text-yellow-300 border-yellow-600/30",
  hadith: "bg-teal-600/20 text-teal-300 border-teal-600/30",
  unk:    "bg-slate-600/20 text-slate-400 border-slate-600/30",
};

const LANG_LABELS: Record<string, string> = {
  en: "EN", ar: "AR", ur: "UR",
  quran: "QURAN", hadith: "HADITH", unk: "?",
};

interface BadgeProps {
  language: Language;
  subType:  SubType;
}

export function Badge({ language, subType }: BadgeProps) {
  const key   = subType ?? language;
  const style = LANG_STYLES[key] ?? LANG_STYLES.unk;
  const label = LANG_LABELS[key] ?? key.toUpperCase();

  return (
    <span
      className={clsx(
        "inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider border",
        style,
      )}
    >
      {label}
    </span>
  );
}
