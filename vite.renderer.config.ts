import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

export default defineConfig({
  plugins: [react()],
  root: "renderer",
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  resolve: {
    alias: { "@": path.resolve(__dirname, "renderer/src") },
  },
  css: {
    postcss: path.resolve(__dirname, "postcss.config.js"),
  },
});
