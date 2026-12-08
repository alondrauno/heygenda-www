import { defineConfig, devices } from "@playwright/test";

// UI quality gate for the public website (AL1-SPEC-0014 §10–§12). Runs against the built dev variant
// (python -I build.py --out dist) served like nginx serves it, with the production CSP.
// Visual baselines are created only in the pinned CI container (fonts and browser fixed) and committed after review.
// A1_UI_PORT: another free port when several checkouts run the gate on one machine (8091 by default).
const PORT = Number(process.env.A1_UI_PORT || 8091);

export default defineConfig({
  testDir: "tests/ui",
  outputDir: "test-results",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0, // no retries: a flaky check is a defect to fix, not to hide
  workers: process.env.CI ? 4 : undefined,
  reporter: [["list"], ["json", { outputFile: "test-results/report.json" }], ["html", { open: "never", outputFolder: "playwright-report" }]],
  snapshotPathTemplate: "tests/ui/baselines/{arg}{ext}",
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.002, animations: "disabled", caret: "hide", scale: "css" } },
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: "en-US",
    timezoneId: "Europe/Berlin",
    deviceScaleFactor: 1,
    trace: "retain-on-failure",
  },
  webServer: {
    command: `node tools/serve.cjs dist/dev ${PORT}`,
    url: `http://127.0.0.1:${PORT}/`,
    reuseExistingServer: !process.env.CI,
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 } },
    { name: "firefox", use: { ...devices["Desktop Firefox"], viewport: { width: 1440, height: 900 } } },
    { name: "webkit", use: { ...devices["Desktop Safari"], viewport: { width: 1440, height: 900 } } },
  ],
});
