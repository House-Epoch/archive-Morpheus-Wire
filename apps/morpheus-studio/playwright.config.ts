import { defineConfig } from '@playwright/test';

const previewHost = process.env.PLAYWRIGHT_HOST || '127.0.0.1';
const previewPort = process.env.PLAYWRIGHT_PORT || '4173';
const previewBaseUrl =
  process.env.PLAYWRIGHT_BASE_URL || `http://${previewHost}:${previewPort}`;
const previewCommand =
  process.env.PLAYWRIGHT_WEB_SERVER_COMMAND
  || `npm run preview -- --host ${previewHost} --port ${previewPort} --strictPort`;

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  retries: 0,
  timeout: 30_000,
  expect: {
    timeout: 5_000,
  },
  reporter: 'list',
  outputDir: 'output/playwright',
  use: {
    baseURL: previewBaseUrl,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  webServer: {
    command: previewCommand,
    url: previewBaseUrl,
    reuseExistingServer: true,
    timeout: 30_000,
  },
});
