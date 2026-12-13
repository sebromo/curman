import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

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
      "^/api/": "http://localhost:8000",
      "^/admin/": "http://localhost:8000",
      "^/static/": "http://localhost:8000",
    },
  },
  build: { sourcemap: false },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
