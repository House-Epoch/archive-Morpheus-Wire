import { test, expect, Page } from '@playwright/test';

/**
 * Morpheus Studio — Minimum Viable Smoke Tests
 *
 * The baseline CI job starts Vite only and runs the access-portal test with
 * gateway responses mocked. Live-stack cases require an explicit base URL and
 * test credentials; they never fall back to a guessed production account.
 */

const TEST_EMAIL = process.env.TEST_ACCOUNT_USER || process.env.MORPHEUS_TEST_EMAIL || '';
const TEST_PASSWORD = process.env.TEST_USER_PASSWORD || process.env.MORPHEUS_TEST_PASSWORD || '';
const TEST_WORKSPACE_PROJECT_ID = process.env.TEST_WORKSPACE_PROJECT_ID || '';
const TEST_EXECUTOR_PROJECT_ID = process.env.TEST_EXECUTOR_PROJECT_ID || TEST_WORKSPACE_PROJECT_ID;
const LIVE_STACK_CONFIGURED = Boolean(
  process.env.PLAYWRIGHT_BASE_URL && TEST_EMAIL && TEST_PASSWORD,
);
const LIVE_STACK_SKIP_REASON =
  'Skip: set PLAYWRIGHT_BASE_URL plus TEST_ACCOUNT_USER/TEST_USER_PASSWORD for live-stack smoke';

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
  await page.goto('/?surface=landing');
  const landingSignIn = page.getByRole('link', { name: 'Sign in' });
  if (await landingSignIn.isVisible().catch(() => false)) {
    await landingSignIn.click();
  }
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible({ timeout: 15_000 });

  // Email lookup step
  await page.getByLabel('Email address').fill(email);
  await page.getByRole('button', { name: 'Continue' }).click();

  // Wait for password field (credentials mode)
  await expect(page.getByLabel('Password')).toBeVisible({ timeout: 10_000 });
  await page.getByLabel('Password').fill(password);
  // The access portal has a "Sign in" mode tab as well as the submit button;
  // only the form's own button submits.
  await page.locator('form').getByRole('button', { name: 'Sign in' }).click();

  // Wait for the home screen to load
  await expect(page.getByTestId('nav-brand-home')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId('home-projects-loading')).toBeHidden({ timeout: 30_000 });
}

/** The workspace budget the Studio itself enforces (ProjectWorkspace's 75 s attempt timeout). */
const WORKSPACE_OPEN_BUDGET_MS = 75_000;

async function selectExistingWorkspace(page: Page) {
  const project = TEST_WORKSPACE_PROJECT_ID
    ? page.getByTestId(`project-card-${TEST_WORKSPACE_PROJECT_ID}`)
    : page.locator('[data-testid^="project-card-"]').first();
  if (!TEST_WORKSPACE_PROJECT_ID) {
    test.skip(!await project.isVisible().catch(() => false), 'Skip: no existing projects');
  }
  // A specified test workspace must exist; never silently switch to another
  // project or treat an onboarding project as a loaded production workspace.
  await expect(project).toBeVisible({ timeout: 15_000 });
  await project.click();
}

async function openedWorkspace(page: Page) {
  // The loading splash carries data-morpheus-app-rendered="loading" until the
  // workspace snapshot lands; the shell then renders. An open slower than the
  // Studio's own budget is the live regression this smoke exists to catch.
  await expect(page.locator('[data-morpheus-app-rendered="loading"]')).toBeHidden({ timeout: WORKSPACE_OPEN_BUDGET_MS });
  await expect(page.getByTestId('project-workspace-shell').or(page.getByTestId('project-workspace-mobile'))).toBeVisible({
    timeout: 15_000,
  });
}

async function logout(page: Page) {
  // Open user menu and sign out
  const menuTrigger = page.getByTestId('nav-profile-trigger');
  if (await menuTrigger.isVisible().catch(() => false)) {
    await menuTrigger.click();
    await page.getByRole('menuitem', { name: 'Sign out' }).click();
    await expect(page.getByRole('link', { name: 'Sign in' })).toBeVisible({ timeout: 10_000 });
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
    test.skip(!LIVE_STACK_CONFIGURED, LIVE_STACK_SKIP_REASON);
    await login(page, TEST_EMAIL, TEST_PASSWORD);
    await expect(page.getByTestId('nav-brand-home')).toBeVisible();
    await logout(page);
  });
});

test.describe('@smoke Project Lifecycle', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!LIVE_STACK_CONFIGURED, LIVE_STACK_SKIP_REASON);
    await login(page, TEST_EMAIL, TEST_PASSWORD);
  });

  test.afterEach(async ({ page }) => {
    await logout(page);
  });

  test('open new project dialog from home screen', async ({ page }) => {
    await page.getByRole('button', { name: 'Start a new project' }).click();
    await expect(page.getByTestId('create-project-dialog')).toBeVisible();
    await expect(page.getByTestId('create-project-name')).toBeVisible();
    await page.getByTestId('create-project-cancel').click();
  });

  test('select existing project and open workspace', async ({ page }) => {
    await selectExistingWorkspace(page);
    await openedWorkspace(page);
  });

  test('film executor is available for a signed-in test project', async ({ page }) => {
    test.skip(!TEST_EXECUTOR_PROJECT_ID, 'Set TEST_EXECUTOR_PROJECT_ID to an owned film test project');
    const result = await page.evaluate(async (projectId) => {
      const sessionKey = Object.keys(localStorage).find((key) => /^sb-.*-auth-token$/.test(key));
      const session = sessionKey ? JSON.parse(localStorage.getItem(sessionKey) || '{}') : {};
      const response = await fetch(`/api/projects/${encodeURIComponent(projectId)}/production-runs/bootstrap`, {
        headers: { authorization: `Bearer ${session.access_token || ''}` },
      });
      return { status: response.status, body: await response.json() };
    }, TEST_EXECUTOR_PROJECT_ID);
    expect(result.status).toBe(200);
    expect(result.body.available, JSON.stringify(result.body.prerequisites)).toBe(true);
  });
});

test.describe('@smoke Onboarding Wizard', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!LIVE_STACK_CONFIGURED, LIVE_STACK_SKIP_REASON);
    await login(page, TEST_EMAIL, TEST_PASSWORD);
  });

  test.afterEach(async ({ page }) => {
    await logout(page);
  });

  test('new-project entry point exposes the current onboarding handoff', async ({ page }) => {
    await page.getByRole('button', { name: 'Start a new project' }).click();
    await expect(page.getByRole('heading', { name: 'New project' })).toBeVisible();
    await expect(page.getByText('You will add the idea, script, and reference images next.')).toBeVisible();
    await page.getByTestId('create-project-cancel').click();
  });
});

test.describe('@smoke Admin Console', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!LIVE_STACK_CONFIGURED, LIVE_STACK_SKIP_REASON);
    await login(page, TEST_EMAIL, TEST_PASSWORD);
  });

  test.afterEach(async ({ page }) => {
    await logout(page);
  });

  test('navigate to admin console from studio', async ({ page }) => {
    await page.getByTestId('nav-profile-trigger').click();
    const adminLink = page.getByRole('menuitem', { name: /Admin console/i });
    if (await adminLink.isVisible().catch(() => false)) {
      await adminLink.click();
      await expect(page.getByText('Dashboard').or(page.getByText('Jobs'))).toBeVisible();
    } else {
      test.skip(true, 'Skip: admin console link not visible (user may not be admin tier)');
    }
  });
});

test.describe('@smoke Pipeline Phases (UI presence)', () => {
  test.beforeEach(async ({ page }) => {
    test.skip(!LIVE_STACK_CONFIGURED, LIVE_STACK_SKIP_REASON);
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
    await openedWorkspace(page);

    // Look for phase-related actions (exact text varies by project state)
    const actionButtons = page.locator('button').filter({ hasText: /Generate|Start|Kickoff|Run|Approve/i });
    await expect(actionButtons.first()).toBeVisible();
  });

  test('agent chat panel renders in project workspace', async ({ page }) => {
    await selectExistingWorkspace(page);
    await openedWorkspace(page);
    await expect(page.locator('[data-testid="agent-panel"]')).toBeVisible({ timeout: 15_000 });
  });
});

test.describe('@smoke Navigation & Layout', () => {
  test('home screen loads with navigation', async ({ page }) => {
    test.skip(!LIVE_STACK_CONFIGURED, LIVE_STACK_SKIP_REASON);
    await login(page, TEST_EMAIL, TEST_PASSWORD);
    await expect(page.getByTestId('nav-brand-home')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Start a new project' })).toBeVisible();
    await logout(page);
  });

  test('video export wizard is present in DOM', async ({ page }) => {
    test.skip(!LIVE_STACK_CONFIGURED, LIVE_STACK_SKIP_REASON);
    await login(page, TEST_EMAIL, TEST_PASSWORD);
    // The wizard lives in the project workspace, not on the home screen.
    const firstProject = page.locator('[data-testid^="project-card-"]').first();
    const hasProjects = await firstProject.isVisible().catch(() => false);
    test.skip(!hasProjects, 'Skip: no projects to open');
    await firstProject.click();
    await openedWorkspace(page);
    await expect(page.locator('[data-testid="video-export-wizard"]')).toBeAttached({ timeout: 15_000 });
  });
});
