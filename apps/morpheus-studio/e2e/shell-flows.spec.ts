import { expect, test } from '@playwright/test';
import { fixtureProjectId, generatingAssetsSnapshot, onboardingProject } from './fixtures/workflow-fixtures';
import { mockAuthenticatedStudio } from './helpers/auth';
import { buildBridgeProject, mockBridgeApi, readBridgeCallLog } from './helpers/bridge';
import { mockWorkflowApi } from './helpers/morpheus';

test.beforeEach(async ({ page }) => {
  await mockAuthenticatedStudio(page);
});

test('create-project flow validates required fields and leaves the user in the directory on success', async ({ page }) => {
  const createdProject = buildBridgeProject({
    id: 'created-project',
    name: 'Neon Meridian',
    description: 'A neon chase through a collapsing skyline.',
    status: 'onboarding',
  });

  await mockBridgeApi(page, {
    projects: [],
    createProjectResult: createdProject,
    selectProjectResult: {
      projectId: createdProject.id,
      apiBaseUrl: 'http://127.0.0.1:8000',
    },
  });

  await page.goto('/');
  await page.getByTestId('home-start-creating').click();

  const submit = page.getByTestId('create-project-submit');
  await expect(submit).toBeDisabled();

  await page.getByTestId('create-project-name').fill(createdProject.name);
  await expect(submit).toBeEnabled();

  await submit.click();

  await expect(page.getByTestId('create-project-modal')).toHaveCount(0);
  await expect(page.getByTestId(`featured-project-${createdProject.id}`)).toBeVisible();
  await expect(page.getByTestId('onboarding-wizard')).toHaveCount(0);

  const calls = await readBridgeCallLog(page);
  expect(calls.createProject).toHaveLength(1);
  expect(calls.createProject[0]?.name).toBe(createdProject.name);
  expect(calls.selectProject).toEqual([createdProject.id]);
});

test('create-project flow surfaces bridge creation errors without leaving the modal', async ({ page }) => {
  await mockBridgeApi(page, {
    projects: [],
    createProjectError: 'Project workspace is not writable.',
  });

  await page.goto('/');
  await page.getByTestId('home-start-creating').click();
  await page.getByTestId('create-project-name').fill('Write-Protected Project');
  await page.getByTestId('create-project-submit').click();

  await expect(page.getByTestId('create-project-error')).toHaveText('Project workspace is not writable.');
  await expect(page.getByTestId('create-project-modal')).toBeVisible();
});

test('see-how-it-works modal opens, advances, and closes from the home screen', async ({ page }) => {
  await mockBridgeApi(page, { projects: [] });
  await page.goto('/');

  await page.getByTestId('home-see-how-it-works').click();
  await expect(page.getByTestId('how-it-works-modal')).toBeVisible();
  await expect(page.getByText('Upload')).toBeVisible();

  await page.getByTestId('how-it-works-next').click();
  await expect(page.getByText('Extract')).toBeVisible();

  await page.getByTestId('how-it-works-close').click();
  await expect(page.getByTestId('how-it-works-modal')).toHaveCount(0);
});

test('existing project selection hydrates the workspace, shows worker state, and returns home', async ({ page }) => {
  const desktopProject = buildBridgeProject({
    ...generatingAssetsSnapshot.project,
  });

  await mockBridgeApi(page, {
    projects: [desktopProject],
  });
  await mockWorkflowApi(page, {
    initialSnapshot: generatingAssetsSnapshot,
    workers: [
      {
        id: 'storyboard_generation',
        name: 'Storyboard Generation',
        status: 'running',
        progress: 42,
        message: 'Rendering storyboard passes...',
      },
    ],
  });

  await page.goto('/');
  await expect(page.locator('.home-splash')).toHaveCount(0);
  await page.getByTestId(`featured-project-${fixtureProjectId}`).click();

  await expect(page.getByTestId('project-workspace')).toBeVisible();
  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
  await expect(page.getByText('Rendering storyboard passes...')).toBeVisible();

  await page.getByTestId('nav-back-to-projects').click();
  await expect(page.getByText('All film builds')).toBeVisible();

  const calls = await readBridgeCallLog(page);
  expect(calls.returnToProjects).toBe(1);
});

test('completed worker rows do not render a stalled-feed banner', async ({ page }) => {
  const desktopProject = buildBridgeProject({
    ...generatingAssetsSnapshot.project,
    status: 'generating_video',
    progress: 75,
  });

  await mockBridgeApi(page, {
    projects: [desktopProject],
  });
  await mockWorkflowApi(page, {
    initialSnapshot: {
      ...generatingAssetsSnapshot,
      project: {
        ...generatingAssetsSnapshot.project,
        status: 'generating_video',
        progress: 75,
      },
    },
    workers: [
      {
        id: 'video_generation',
        name: 'Video Generation',
        status: 'complete',
        progress: 100,
        message: 'Pipeline job completed',
        statusAsOf: '2026-04-12T20:00:00.000Z',
      },
    ],
  });

  await page.goto('/');
  await page.getByTestId(`featured-project-${fixtureProjectId}`).click();

  await expect(page.getByTestId('project-workspace')).toBeVisible();
  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
  await expect(page.getByTestId('nav-worker-stale-banner')).toHaveCount(0);
  await expect(page.getByText('feed stalled')).toHaveCount(0);
  await expect(page.getByText('Pipeline job completed')).toBeVisible();
});

test('running worker rows with old heartbeats still show stalled-feed banner', async ({ page }) => {
  const desktopProject = buildBridgeProject({
    ...generatingAssetsSnapshot.project,
  });

  await mockBridgeApi(page, {
    projects: [desktopProject],
  });
  await mockWorkflowApi(page, {
    initialSnapshot: generatingAssetsSnapshot,
    workers: [
      {
        id: 'preproduction_build',
        name: 'Preproduction Build',
        status: 'running',
        progress: 41,
        message: 'Generating cast references...',
        statusAsOf: '2026-04-12T20:00:00.000Z',
      },
    ],
  });

  await page.goto('/');
  await page.getByTestId(`featured-project-${fixtureProjectId}`).click();

  await expect(page.getByTestId('project-workspace')).toBeVisible();
  await expect(page.getByTestId('nav-worker-stale-banner')).toHaveText('feed stalled');
});

test('project selection surfaces backend start failures on the home screen', async ({ page }) => {
  const desktopProject = buildBridgeProject({
    ...generatingAssetsSnapshot.project,
  });

  await mockBridgeApi(page, {
    projects: [desktopProject],
    selectProjectError: 'Project backend failed to start.',
  });

  await page.goto('/');
  await expect(page.locator('.home-splash')).toHaveCount(0);
  await page.getByTestId(`featured-project-${fixtureProjectId}`).click();

  await expect(page.getByTestId('home-action-error')).toHaveText('Project backend failed to start.');
  await expect(page.getByTestId('project-workspace')).toHaveCount(0);
});

test('onboarding submit surfaces backend failures and keeps the user in setup', async ({ page }) => {
  await mockBridgeApi(page, {
    projects: [
      buildBridgeProject({
        ...onboardingProject,
      }),
    ],
  });
  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());

    if (url.pathname === `/api/projects/${onboardingProject.id}/concept` && request.method() === 'POST') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ ok: true }),
      });
    }

    if (url.pathname === `/api/projects/${onboardingProject.id}/skeleton/generate` && request.method() === 'POST') {
      return route.fulfill({
        status: 500,
        contentType: 'application/json',
        body: JSON.stringify({ message: 'Skeleton generation failed while bootstrapping the project.' }),
      });
    }

    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({}),
    });
  });

  await page.goto('/');
  await expect(page.locator('.home-splash')).toHaveCount(0);
  await page.getByTestId(`featured-project-${onboardingProject.id}`).click();
  await expect(page.getByTestId('onboarding-wizard')).toBeVisible();
  await page.getByTestId('onboarding-idea').fill('A contained sci-fi chase through a blackout district.');
  await page.getByTestId('onboarding-next').click();
  await page.getByTestId('onboarding-submit').click();

  await expect(page.getByTestId('onboarding-submit-error')).toHaveText(
    'Skeleton generation failed while bootstrapping the project.',
  );
  await expect(page.getByTestId('onboarding-wizard')).toBeVisible();
});
