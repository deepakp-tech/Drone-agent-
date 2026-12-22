import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const api = "http://127.0.0.1:8000";
const paths = ["/stream", "/events", "/telemetry", "/alerts", "/frames", "/entities", "/summary", "/diff", "/eval", "/suggested", "/health", "/ask", "/inject"];

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: Object.fromEntries(paths.map((p) => [p, api])) },
  build: { outDir: "../backend/static", emptyOutDir: true },
});
