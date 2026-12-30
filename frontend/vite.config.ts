import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// The browser only ever talks to its own origin. In development Vite forwards /api to the API, as the reverse proxy does in production.
const api = process.env.LATELIER_API ?? "http://127.0.0.1:8000";
const proxy = { "/api": { target: api, changeOrigin: false, rewrite: (path: string) => path.replace(/^\/api/, "") } };

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true, proxy },
  build: { sourcemap: false, chunkSizeWarningLimit: 400 },
  test: { environment: "jsdom", globals: true, setupFiles: "./src/test/setup.ts", testTimeout: 15_000 },
});
