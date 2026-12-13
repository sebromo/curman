import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Django origin the dev server and `vite preview` proxy to. The browser end-to-end tests point it
// at their own backend (playwright.config.ts).
const apiOrigin = process.env.CURMAN_API_ORIGIN ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: 5173,
    // Same-origin API during development keeps session cookies and CSRF identical to production.
    proxy: {
      // Anchored with a trailing slash so SPA routes such as /administration are not proxied.
      "^/api/": apiOrigin,
      "^/admin/": apiOrigin,
      "^/static/": apiOrigin,
    },
  },
  build: { sourcemap: false },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    // Browser end-to-end specs (e2e/) run with Playwright, not Vitest.
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
