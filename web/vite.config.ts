/// <reference types="vitest/config" />
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Node 20.17 → Vite 6 (Vite 7 needs Node 20.19+).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      // The FastAPI cockpit backend runs on 8788.
      "/api": {
        target: "http://127.0.0.1:8788",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    // Component tests must never reach the backend; the api client is mocked.
    restoreMocks: true,
  },
});
