import { defineConfig } from "@playwright/test";

// Daily Matchup Command Center: desktop-only acceptance with synthetic page.route fixtures (no backend needed).
// The proxy target points at a closed local port so an unrouted request can never reach a real API.
export default defineConfig({
  testDir: "./tests",
  testMatch: "matchup.spec.ts",
  timeout: 60_000,
  workers: 1,
  outputDir: "/tmp/fbgm-dmcc-playwright-results",
  use: { baseURL: "http://127.0.0.1:5181" },
  webServer: {
    command: "npx vite --configLoader runner --host 127.0.0.1 --port 5181 --strictPort",
    url: "http://127.0.0.1:5181",
    reuseExistingServer: false,
    // V2.2: the dev-preview identifier is set only here (and on the preview container), never in a production build.
    env: { VITE_API_PROXY_TARGET: "http://127.0.0.1:9", VITE_FBGM_ENV_LABEL: "SYNTHETIC DEV PREVIEW", VITE_FBGM_SOURCE_MARKER: "synthetic-source-marker" },
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 1000 } } },
  ],
});
