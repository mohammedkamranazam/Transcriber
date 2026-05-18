import { useState, useRef, useEffect } from "react";
import { motion } from "framer-motion";
import { clsx } from "clsx";
import { CheckIcon, ClipboardIcon } from "lucide-react";
import { Badge } from "../ui/Badge";
import { useStore } from "../../store/transcriptStore";
import type { Segment, Word } from "../../types";

interface SegmentItemProps {
  segment:   Segment;
  isLast?:   boolean;
  isLive?:   boolean;
  highlight?: string;
}

function formatTime(ms: number): string {
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`
    : `${m}:${String(sec).padStart(2, "0")}`;
}

function ConfidenceBar({ value }: { value: number }) {
  const pct   = Math.round(value * 100);
  const color = pct >= 80 ? "bg-green-500" : pct >= 60 ? "bg-yellow-500" : "bg-red-500";
  return (
    <div className="flex items-center gap-1.5">
      <div className="flex gap-0.5">
        {Array.from({ length: 8 }).map((_, i) => (
          <div
            key={i}
            className={clsx("w-1 h-2.5 rounded-sm", i < Math.round(value * 8) ? color : "bg-white/10")}
          />
        ))}
      </div>
      <span className="text-[10px] text-slate-500 tabular-nums">{pct}%</span>
    </div>
  );
}

function wordColor(probability: number): string {
  if (probability >= 0.90) return "text-slate-100";
  if (probability >= 0.75) return "text-yellow-300/80";
  if (probability >= 0.55) return "text-orange-400/90";
  return "text-red-400";
}

function WordHeatmap({ words, fontClass, isRtl }: { words: Word[]; fontClass: string; isRtl: boolean }) {
  return (
    <span dir={isRtl ? "rtl" : "ltr"} className={clsx(fontClass, "break-words")}>
      {words.map((w, i) => (
        <span
          key={i}
          className={clsx("transition-colors duration-150", wordColor(w.probability))}
          title={`${Math.round(w.probability * 100)}%`}
        >
          {w.text}
        </span>
      ))}
    </span>
  );
}

function HighlightedText({ text, query, className }: { text: string; query: string; className?: string }) {
  if (!query) return <span className={className}>{text}</span>;
  const parts = text.split(new RegExp(`(${query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "gi"));
  return (
    <span className={className}>
      {parts.map((part, i) =>
        part.toLowerCase() === query.toLowerCase()
          ? <mark key={i} className="bg-yellow-400/30 text-yellow-200 rounded-sm px-0.5">{part}</mark>
          : part
      )}
    </span>
  );
}

export function SegmentItem({ segment, isLast, isLive = false, highlight = "" }: SegmentItemProps) {
  const editSegment = useStore((s) => s.editSegment);
  const [editing,  setEditing]  = useState(false);
  const [draft,    setDraft]    = useState(segment.text);
  const [copied,   setCopied]   = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  function copySegment() {
    const text = segment.text;
    if (typeof window.transcriber !== "undefined") {
      window.transcriber.copyToClipboard(text);
    } else {
      navigator.clipboard.writeText(text).catch(() => {});
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  const isRtl = segment.language === "ar" || segment.language === "ur";
  const fontClass =
    segment.language === "ar" ? "font-arabic text-lg leading-loose" :
    segment.language === "ur" ? "font-urdu   text-lg leading-loose" :
    "font-sans text-sm leading-relaxed";

  // When editing opens, reset draft to current text and focus
  useEffect(() => {
    if (editing) {
      setDraft(segment.text);
      // Let the textarea render first, then focus and move cursor to end
      setTimeout(() => {
        const el = textareaRef.current;
        if (!el) return;
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
        // Auto-size height
        el.style.height = "auto";
        el.style.height = el.scrollHeight + "px";
      }, 0);
    }
  }, [editing, segment.text]);

  function commitEdit() {
    const trimmed = draft.trim();
    if (trimmed && trimmed !== segment.text) {
      editSegment(segment.id, trimmed);
    }
    setEditing(false);
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      commitEdit();
    }
    if (e.key === "Escape") {
      setDraft(segment.text);
      setEditing(false);
    }
  }

  const hasWords = segment.words.length > 0;

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className={clsx(
        "group px-4 py-3 rounded-xl border transition-colors duration-150",
        "bg-surface border-border/60 hover:border-border",
        isLast && "ring-1 ring-accent/30",
      )}
    >
      {/* Header row */}
      <div className="flex items-center gap-2 mb-2">
        <span className="font-mono text-[11px] text-slate-500 tabular-nums select-none">
          {formatTime(segment.start_ms)}
        </span>
        <Badge language={segment.language} subType={segment.sub_type} />
        {segment.speaker && (
          <span className="text-[10px] text-slate-500 bg-slate-700/40 px-1.5 py-0.5 rounded">
            {segment.speaker}
          </span>
        )}
        {segment.is_edited && (
          <span className="text-[10px] text-slate-600 italic">edited</span>
        )}
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            title="Copy segment"
            onClick={copySegment}
            className="opacity-0 group-hover:opacity-100 transition-opacity text-slate-500 hover:text-slate-300 focus:opacity-100"
          >
            {copied
              ? <CheckIcon className="w-3.5 h-3.5 text-green-400" />
              : <ClipboardIcon className="w-3.5 h-3.5" />}
          </button>
          <ConfidenceBar value={segment.confidence} />
        </div>
      </div>

      {/* Text — read view or edit view (editing disabled in live mode) */}
      {editing && !isLive ? (
        <textarea
          ref={textareaRef}
          value={draft}
          dir={isRtl ? "rtl" : "ltr"}
          title="Edit segment text"
          onChange={(e) => {
            setDraft(e.target.value);
            // Auto-grow
            e.target.style.height = "auto";
            e.target.style.height = e.target.scrollHeight + "px";
          }}
          onBlur={commitEdit}
          onKeyDown={handleKeyDown}
          rows={1}
          className={clsx(
            "w-full resize-none overflow-hidden rounded px-1 -mx-1 py-0",
            "bg-white/5 ring-1 ring-accent/50 outline-none",
            "text-slate-100 placeholder:text-slate-600",
            fontClass,
          )}
        />
      ) : (
        <div
          dir={isRtl ? "rtl" : "ltr"}
          onClick={() => !isLive && setEditing(true)}
          className={clsx(
            "rounded px-1 -mx-1 select-text",
            !isLive && "cursor-text hover:bg-white/[0.03]",
            "transition-colors",
            fontClass,
            "text-slate-100",
          )}
        >
          {hasWords && !highlight
            ? <WordHeatmap words={segment.words} fontClass={fontClass} isRtl={isRtl} />
            : <HighlightedText text={segment.text} query={highlight} />}
        </div>
      )}
    </motion.div>
  );
}
