import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "e2e", fullyParallel: true, workers: 4, timeout: 30_000, reporter: "line",
  use: { baseURL: "http://localhost:3020", trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "phone", use: { ...devices["Pixel 7"], viewport: { width: 390, height: 844 } } },
  ],
  webServer: [
    { command: "cd ../api && uv run python scripts/e2e_server.py", url: "http://127.0.0.1:8020/health" },
    { command: "pnpm next start -p 3020", url: "http://localhost:3020" }, // built with API_ORIGIN on port 8020
  ],
});
