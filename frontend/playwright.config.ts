import { defineConfig, devices } from "@playwright/test";

/**
 * Browser end-to-end tests: the production build of the SPA (vite preview) against a real Django
 * backend on a disposable PostgreSQL database with deterministic data (scripts/e2e-stack.sh).
 * Real session login and CSRF; nothing is mocked. See docs/E2E-SCENARIOS.md.
 *
 * Specs share one seeded database and build on each other's records only through what they
 * create themselves, so they run serially in one worker.
 */
const API_PORT = process.env.E2E_API_PORT ?? "8001";
const WEB_PORT = process.env.E2E_WEB_PORT ?? "5174";
const baseURL = `http://localhost:${WEB_PORT}`;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL,
    locale: "es-CO",
    timezoneId: "America/Bogota",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
      dependencies: ["setup"],
    },
  ],
  webServer: [
    {
      command: "bash ../scripts/e2e-stack.sh",
      url: `http://127.0.0.1:${API_PORT}/api/health/ready/`,
      env: { E2E_API_PORT: API_PORT },
      timeout: 180_000,
      reuseExistingServer: false,
      stdout: "ignore",
      stderr: process.env.CI ? "pipe" : "ignore",
    },
    {
      command: `npm run build && npx vite preview --port ${WEB_PORT} --strictPort`,
      url: baseURL,
      env: { CURMAN_API_ORIGIN: `http://127.0.0.1:${API_PORT}` },
      timeout: 180_000,
      reuseExistingServer: !process.env.CI,
    },
  ],
});
