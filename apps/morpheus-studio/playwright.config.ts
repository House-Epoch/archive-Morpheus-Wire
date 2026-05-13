import { defineConfig, devices } from '@playwright/test';

/**
 * Playwright configuration for Morpheus Studio smoke tests.
 *
 * Targets the Vite dev server (port 5173) which proxies API calls
 * to the gateway (port 3000). Requires the local-dev stack to be
 * running before test execution.
 *
 * Usage:
 *   npx playwright test          # run all tests
 *   npx playwright test --ui     # interactive mode
 *   npx playwright test --grep "@smoke"  # only smoke tests
 */

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false, // pipeline tests are stateful; serial execution
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: 1,
  reporter: [
    ['list'],
    ['html', { open: 'never' }],
    ['json', { outputFile: 'output/playwright/report.json' }],
  ],

  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:5173',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },

  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 720 } },
    },
  ],

  // Global setup can seed a test user / project if needed.
  // globalSetup: require.resolve('./e2e/global-setup'),
});
