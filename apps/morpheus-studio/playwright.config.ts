import { defineConfig, devices } from '@playwright/test';

const baseURL = process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:5173';
const shouldStartWebServer = !process.env.PLAYWRIGHT_BASE_URL;

/**
 * Playwright configuration for Morpheus Studio smoke tests.
 *
 * Targets the Vite dev server (port 5173). Playwright starts Vite
 * automatically unless PLAYWRIGHT_BASE_URL points to an existing app.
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
    baseURL,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },

  ...(shouldStartWebServer
    ? {
        webServer: {
          command: 'npm run dev:web',
          url: baseURL,
          reuseExistingServer: !process.env.CI,
          timeout: 120_000,
        },
      }
    : {}),

  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 720 } },
    },
  ],

  // Global setup can seed a test user / project if needed.
  // globalSetup: require.resolve('./e2e/global-setup'),
});
