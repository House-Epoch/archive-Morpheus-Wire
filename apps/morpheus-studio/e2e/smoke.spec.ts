import { test, expect, Page } from '@playwright/test';

/**
 * Morpheus Studio — Minimum Viable Smoke Tests
 *
 * Prerequisites:
 *   1. Local dev stack running (bin/local-dev.sh)
 *   2. A test account that already exists in Supabase
 *   3. Environment variables set (or defaults used):
 *      - MORPHEUS_TEST_EMAIL    (default: test@morpheuswire.io)
 *      - MORPHEUS_TEST_PASSWORD (default: TestPass123!)
 */

const TEST_EMAIL = process.env.MORPHEUS_TEST_EMAIL || 'test@morpheuswire.io';
const TEST_PASSWORD = process.env.MORPHEUS_TEST_PASSWORD || 'TestPass123!';

async function mockUnauthenticatedRuntime(page: Page) {
  // The baseline CI job deliberately starts only Vite, but boot now obtains
  // public auth configuration from the gateway before it can render the
  // access portal. Keep this smoke test backend-independent by supplying the
  // same disabled-auth shape the UI already handles. Authenticated smoke tests
  // continue to exercise the real stack when explicitly configured.
  await page.route('**/auth/config', (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      authEnabled: false,
      localDevAuth: false,
      supabaseUrl: '',
      supabaseAnonKey: '',
      supportEmail: 'support@morpheuswire.io',
    }),
  }));
  await page.route('**/api/demo/featured', (route) => route.fulfill({
    status: 503,
    contentType: 'application/json',
    body: JSON.stringify({ detail: 'gateway intentionally absent in baseline smoke' }),
  }));
}

async function login(page: Page, email: string, password: string) {
  await page.goto('/');
  // Wait for the access portal to render
  await page.waitForSelector('text=Enter your email', { timeout: 10_000 });

  // Email lookup step
  await page.fill('input[type="email"]', email);
  await page.click('button:has-text("Continue")');

  // Wait for password field (credentials mode)
  await page.waitForSelector('input[type="password"]', { timeout: 10_000 });
  await page.fill('input[type="password"]', password);
  await page.click('button:has-text("Sign in")');

  // Wait for the home screen to load
  await page.waitForSelector('text=Projects', { timeout: 15_000 });
}

async function logout(page: Page) {
  // Open user menu and sign out
  const menuTrigger = page.locator('[aria-label="Open user menu"]').or(page.locator('text=Sign out'));
  if (await menuTrigger.isVisible().catch(() => false)) {
    await menuTrigger.click();
    await page.click('text=Sign out');
    await page.waitForSelector('text=Enter your email', { timeout: 10_000 });
  }
}

test.describe('@smoke Login Flow', () => {
  test('app loads and access portal renders', async ({ page }) => {
    test.setTimeout(60_000);
    await mockUnauthenticatedRuntime(page);
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible({ timeout: 45_000 });
    await expect(page.getByLabel('Email address')).toBeVisible();
  });

  test('successful login with an existing account', async ({ page }) => {
    test.skip(!process.env.CI && !process.env.MORPHEUS_TEST_EMAIL, 'Skip: no test user configured');
    await login(page, TEST_EMAIL, TEST_PASSWORD);
    await expect(page.locator('text=Projects')).toBeVisible();
    await logout(page);
  });
});

test.describe('@smoke Project Lifecycle', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!process.env.CI && !process.env.MORPHEUS_TEST_EMAIL, 'Skip: no test user configured');
    await login(page, TEST_EMAIL, TEST_PASSWORD);
  });

  test.afterEach(async ({ page }) => {
    await logout(page);
  });

  test('create new project from home screen', async ({ page }) => {
    await page.click('text=New Build');
    await page.waitForSelector('text=Onboarding', { timeout: 10_000 });
    await expect(page.locator('text=Onboarding')).toBeVisible();
  });

  test('select existing project and open workspace', async ({ page }) => {
    // If projects exist, click the first one
    const firstProject = page.locator('[data-testid^="project-card-"]').first();
    const hasProjects = await firstProject.isVisible().catch(() => false);

    test.skip(!hasProjects, 'Skip: no existing projects');

    await firstProject.click();
    await page.waitForSelector('text=Workspace', { timeout: 10_000 });
    await expect(page.locator('text=Workspace')).toBeVisible();
  });
});

test.describe('@smoke Onboarding Wizard', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!process.env.CI && !process.env.MORPHEUS_TEST_EMAIL, 'Skip: no test user configured');
    await login(page, TEST_EMAIL, TEST_PASSWORD);
  });

  test.afterEach(async ({ page }) => {
    await logout(page);
  });

  test('onboarding wizard renders with expected steps', async ({ page }) => {
    await page.click('text=New Build');
    await page.waitForSelector('text=Onboarding', { timeout: 10_000 });

    // Verify key onboarding elements exist
    await expect(page.locator('text=Idea')).toBeVisible();
    await expect(page.locator('text=Concept')).toBeVisible();
    await expect(page.locator('text=Outline')).toBeVisible();
  });
});

test.describe('@smoke Admin Console', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!process.env.CI && !process.env.MORPHEUS_TEST_EMAIL, 'Skip: no test user configured');
    await login(page, TEST_EMAIL, TEST_PASSWORD);
  });

  test.afterEach(async ({ page }) => {
    await logout(page);
  });

  test('navigate to admin console from studio', async ({ page }) => {
    // Click the admin console link in navigation
    const adminLink = page.locator('text=Admin Console');
    if (await adminLink.isVisible().catch(() => false)) {
      await adminLink.click();
      await page.waitForTimeout(1000);
      // Verify admin console surface loaded
      await expect(page.locator('text=Dashboard').or(page.locator('text=Jobs'))).toBeVisible();
    } else {
      test.skip(true, 'Skip: admin console link not visible (user may not be admin tier)');
    }
  });
});

test.describe('@smoke Pipeline Phases (UI presence)', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!process.env.CI && !process.env.MORPHEUS_TEST_EMAIL, 'Skip: no test user configured');
    await login(page, TEST_EMAIL, TEST_PASSWORD);
  });

  test.afterEach(async ({ page }) => {
    await logout(page);
  });

  test('Phase 1 kickoff button is present in project workspace', async ({ page }) => {
    // Open first project or create one
    const firstProject = page.locator('[data-testid^="project-card-"]').first();
    const hasProjects = await firstProject.isVisible().catch(() => false);
    test.skip(!hasProjects, 'Skip: no projects to open');

    await firstProject.click();
    await page.waitForSelector('text=Workspace', { timeout: 10_000 });

    // Look for phase-related actions (exact text varies by project state)
    const actionButtons = page.locator('button').filter({ hasText: /Generate|Start|Kickoff|Run|Approve/i });
    await expect(actionButtons.first()).toBeVisible();
  });

  test('agent chat panel renders in project workspace', async ({ page }) => {
    const firstProject = page.locator('[data-testid^="project-card-"]').first();
    const hasProjects = await firstProject.isVisible().catch(() => false);
    test.skip(!hasProjects, 'Skip: no projects to open');

    await firstProject.click();
    await page.waitForSelector('[data-testid="agent-panel"]', { timeout: 10_000 });
    await expect(page.locator('[data-testid="agent-panel"]')).toBeVisible();
  });
});

test.describe('@smoke Navigation & Layout', () => {
  test('home screen loads with navigation', async ({ page }) => {
    test.skip(!process.env.CI && !process.env.MORPHEUS_TEST_EMAIL, 'Skip: no test user configured');
    await login(page, TEST_EMAIL, TEST_PASSWORD);
    await expect(page.locator('text=Projects')).toBeVisible();
    await expect(page.locator('text=New Build')).toBeVisible();
    await logout(page);
  });

  test('video export wizard is present in DOM', async ({ page }) => {
    test.skip(!process.env.CI && !process.env.MORPHEUS_TEST_EMAIL, 'Skip: no test user configured');
    await login(page, TEST_EMAIL, TEST_PASSWORD);
    await expect(page.locator('[data-testid="video-export-wizard"]')).toBeAttached();
    await logout(page);
  });
});
