/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./renderer/src/**/*.{ts,tsx}", "./renderer/index.html"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        // ── Design system tokens ─────────────────────────────────
        base:     { DEFAULT: "#0d1117", 50: "#1a2030" },
        surface:  { DEFAULT: "#161b27", raised: "#1f2640" },
        border:   { DEFAULT: "#2d3454", subtle: "#1f2640" },
        accent:   { DEFAULT: "#5b7cf5", hover: "#4a6be4", muted: "#2d3b7a" },

        // ── Language badges ───────────────────────────────────────
        badge: {
          en:     "#3b82f6",
          ar:     "#22c55e",
          ur:     "#f97316",
          quran:  "#eab308",
          hadith: "#14b8a6",
          unk:    "#64748b",
        },
      },
      fontFamily: {
        sans:    ["Inter", "system-ui", "-apple-system", "sans-serif"],
        arabic:  ["Amiri", "serif"],
        urdu:    ['"Noto Nastaliq Urdu"', "serif"],
        mono:    ['"JetBrains Mono"', "monospace"],
      },
      animation: {
        "pulse-slow":  "pulse 3s cubic-bezier(0.4,0,0.6,1) infinite",
        "fade-in":     "fadeIn 0.2s ease-out",
        "slide-up":    "slideUp 0.25s ease-out",
      },
      keyframes: {
        fadeIn:  { from: { opacity: "0" },                   to: { opacity: "1" } },
        slideUp: { from: { opacity: "0", transform: "translateY(8px)" }, to: { opacity: "1", transform: "translateY(0)" } },
      },
    },
  },
  plugins: [],
};
