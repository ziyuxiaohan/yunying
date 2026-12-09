import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 45000,
  use: {
    baseURL: "http://127.0.0.1:5176",
    trace: "off",
    screenshot: "off",
    headless: true,
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
      : undefined,
  },
  webServer: [
    {
      command:
        "../.venv/bin/uvicorn app.main:app --app-dir ../backend --host 127.0.0.1 --port 8011",
      url: "http://127.0.0.1:8011/api/health",
      timeout: 60000,
      reuseExistingServer: false,
      env: { APP_COOKIE_SECURE: "false", APP_ORIGINS: "http://127.0.0.1:5176" },
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5176 --strictPort",
      url: "http://127.0.0.1:5176",
      reuseExistingServer: false,
      env: { VITE_API_TARGET: "http://127.0.0.1:8011" },
    },
  ],
});
