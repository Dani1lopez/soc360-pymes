import { defineConfig, devices } from "@playwright/test";

const externalURL = process.env.E2E_BASE_URL;
const baseURL = externalURL ?? "http://localhost:5173";
const ci = Boolean(process.env.CI);

// Playwright solo gestiona Vite. El recorrido con E2E_LOGIN sigue usando una API real.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  retries: 0,
  reporter: ci ? [["list"], ["html", { open: "never" }]] : [["list"]],
  webServer:
    externalURL === undefined
      ? { command: "pnpm dev", url: baseURL, reuseExistingServer: !ci }
      : undefined,
  use: {
    baseURL,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
