import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// The browser talks to the API through this proxy, so both share one origin
// (no CORS, and cookie sessions will work the same way in Step 8).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:8000", ws: true } }, // ws: also forward the live-event WebSocket
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
