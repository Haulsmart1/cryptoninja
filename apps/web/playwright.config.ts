import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  testMatch: "*.spec.ts",
  fullyParallel: false,
  workers: 1,
  timeout: 45_000,
  use: {
    baseURL: "http://127.0.0.1:3000",
    headless: true,
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command:
        "../../services/trading-engine/.venv/bin/python tests/serve_test_stack.py",
      url: "http://127.0.0.1:4100/__test/ready",
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command:
        process.env.PLAYWRIGHT_USE_PRODUCTION === "1"
          ? "npm run start -- --hostname 127.0.0.1"
          : "npm run dev -- --hostname 127.0.0.1",
      url: "http://127.0.0.1:3000",
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        NEXT_PUBLIC_SUPABASE_URL: "http://127.0.0.1:4100",
        NEXT_PUBLIC_SUPABASE_ANON_KEY: "integration-public-key",
        TRADING_ENGINE_URL: "http://127.0.0.1:8001",
        NEXT_TELEMETRY_DISABLED: "1",
      },
    },
  ],
});
