import { expect, test } from '@playwright/test';
import { referenceReviewSnapshot, timelineReviewSnapshot } from './fixtures/workflow-fixtures';
import { mockAuthenticatedStudio } from './helpers/auth';
import { buildDesktopProject, mockDesktopBridge } from './helpers/desktop';
import { mockWorkflowApi } from './helpers/morpheus';

test.beforeEach(async ({ page }) => {
  await mockAuthenticatedStudio(page);
});

test('shows an inline error when a workflow approval request fails', async ({ page }) => {
  await mockDesktopBridge(page, {
    projects: [
      buildDesktopProject({
        ...referenceReviewSnapshot.project,
        projectDir: `/tmp/${referenceReviewSnapshot.project.id}`,
      }),
    ],
  });
  await mockWorkflowApi(page, {
    initialSnapshot: referenceReviewSnapshot,
    approvalResponses: {
      references: {
        status: 500,
        message: 'Approval pipeline is temporarily unavailable.',
      },
    },
  });

  await page.goto('/');
  await expect(page.locator('.home-splash')).toHaveCount(0);
  await page.getByTestId(`featured-project-${referenceReviewSnapshot.project.id}`).click();
  await expect(page.getByTestId('workflow-continue-button')).toBeVisible();
  await page.getByTestId('workflow-continue-button').click();

  await expect(page.getByTestId('workflow-continue-error')).toHaveText('Approval pipeline is temporarily unavailable.');
});

test('shows an inline error when the top-bar continue action fails during timeline review', async ({ page }) => {
  await mockDesktopBridge(page, {
    projects: [
      buildDesktopProject({
        ...timelineReviewSnapshot.project,
        projectDir: `/tmp/${timelineReviewSnapshot.project.id}`,
      }),
    ],
  });
  await mockWorkflowApi(page, {
    initialSnapshot: timelineReviewSnapshot,
    approvalResponses: {
      timeline: {
        status: 500,
        message: 'Timeline approval failed while the render queue is locked.',
      },
    },
  });

  await page.goto('/');
  await expect(page.locator('.home-splash')).toHaveCount(0);
  await page.getByTestId(`featured-project-${timelineReviewSnapshot.project.id}`).click();
  await expect(page.getByTestId('workflow-continue-button')).toBeVisible();
  await page.getByTestId('workflow-continue-button').click();

  await expect(page.getByTestId('workflow-continue-error')).toHaveText('Timeline approval failed while the render queue is locked.');
});
