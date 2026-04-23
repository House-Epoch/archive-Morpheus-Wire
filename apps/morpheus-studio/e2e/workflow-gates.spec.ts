import { expect, test, type Page } from '@playwright/test';
import {
  generatingAssetsSnapshot,
  generatingFramesSnapshot,
  generatingVideoSnapshot,
  referenceReviewSnapshot,
  skeletonReviewSnapshot,
  timelineReviewSnapshot,
} from './fixtures/workflow-fixtures';
import { mockAuthenticatedStudio } from './helpers/auth';
import { buildDesktopProject, mockDesktopBridge } from './helpers/desktop';
import { mockWorkflowApi } from './helpers/morpheus';

test.beforeEach(async ({ page }) => {
  await mockAuthenticatedStudio(page);
});

async function openFixtureProject(page: Page, snapshot: typeof generatingAssetsSnapshot) {
  await mockDesktopBridge(page, {
    projects: [
      buildDesktopProject({
        ...snapshot.project,
        projectDir: `/tmp/${snapshot.project.id}`,
      }),
    ],
  });

  await page.goto('/');
  await page.getByTestId(`featured-project-${snapshot.project.id}`).click();
  await expect(page.getByTestId('project-workspace')).toBeVisible();
}

test('preproduction build keeps the workspace in a loading state until references are ready', async ({ page }) => {
  await mockWorkflowApi(page, {
    initialSnapshot: generatingAssetsSnapshot,
  });
  await openFixtureProject(page, generatingAssetsSnapshot);

  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
  // During generating_* states the Continue button is hidden (not just
  // disabled) so the worker strip is the unambiguous surface for the
  // in-flight run.
  await expect(page.getByTestId('workflow-continue-button')).toHaveCount(0);
});

test('skeleton review enables continue for the phase 1 approval handoff', async ({ page }) => {
  await mockWorkflowApi(page, {
    initialSnapshot: skeletonReviewSnapshot,
    approvalResponses: {
      skeleton: generatingAssetsSnapshot,
    },
  });
  await openFixtureProject(page, skeletonReviewSnapshot);

  await expect(page.getByTestId('workflow-continue-button')).toBeEnabled();
  await page.getByTestId('workflow-continue-button').click();

  await expect(page.getByTestId('workflow-continue-button')).toHaveCount(0);
  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
});

test('reference gate advances to frame generation from the top-bar continue button', async ({ page }) => {
  await mockWorkflowApi(page, {
    initialSnapshot: referenceReviewSnapshot,
    approvalResponses: {
      references: generatingFramesSnapshot,
    },
  });
  await openFixtureProject(page, referenceReviewSnapshot);

  await expect(page.getByTestId('workflow-continue-button')).toBeEnabled();
  await page.getByTestId('workflow-continue-button').click();

  await expect(page.getByTestId('workflow-continue-button')).toHaveCount(0);
  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
});

test('reference review exposes explicit entity image drop targets on every entity card', async ({ page }) => {
  await mockWorkflowApi(page, {
    initialSnapshot: referenceReviewSnapshot,
  });
  await openFixtureProject(page, referenceReviewSnapshot);
  await page.getByRole('button', { name: 'Cast' }).click();
  await expect(page.getByTestId('entity-dropzone-cast-mara')).toBeVisible();

  await page.getByRole('button', { name: 'Locations' }).click();
  await expect(page.getByTestId('entity-dropzone-location-clocktower')).toBeVisible();

  await page.getByRole('button', { name: 'Props' }).click();
  await expect(page.getByTestId('entity-dropzone-prop-key')).toBeVisible();
});

test('timeline gate keeps media toggles working and advances to video generation', async ({ page }) => {
  await mockWorkflowApi(page, {
    initialSnapshot: timelineReviewSnapshot,
    approvalResponses: {
      timeline: generatingVideoSnapshot,
    },
  });
  await openFixtureProject(page, timelineReviewSnapshot);

  await expect(page.getByTestId('workflow-continue-button')).toBeEnabled();
  await expect(page.getByTestId('timeline-bar')).toBeVisible();
  await expect(page.getByTestId('timeline-linear-strip')).toBeVisible();
  await expect(page.getByTestId('timeline-dialogue-overlay-frame-1')).toBeVisible();

  await page.getByTestId('timeline-media-toggle-prompt').click();
  await expect(page.getByText('Mara runs through rain-slick neon alley toward the clocktower.')).toBeVisible();

  await page.getByTestId('timeline-media-toggle-image').click();
  await expect(page.locator('img[alt="Frame 1"]')).toBeVisible();
  await page.getByTestId('timeline-dialogue-toggle').click();
  await expect(page.getByTestId('timeline-dialogue-overlay-frame-1')).toHaveCount(0);
  await page.getByTestId('timeline-dialogue-toggle').click();
  await expect(page.getByTestId('timeline-dialogue-overlay-frame-1')).toBeVisible();

  await page.getByTestId('workflow-continue-button').click();

  await expect(page.getByTestId('workflow-continue-button')).toHaveCount(0);
  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
});
