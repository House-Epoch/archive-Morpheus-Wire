import { expect, test } from '@playwright/test';
import { mockAuthenticatedStudio, openGeneratingProject } from './scenarios';

test.beforeEach(async ({ page }) => {
  await mockAuthenticatedStudio(page);
});

test('golden path opens an active project with worker, timeline, detail, and chat surfaces', async ({ page }) => {
  await openGeneratingProject(page);

  await expect(page.getByTestId('project-workspace')).toBeVisible();
  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
  await expect(page.getByTestId('timeline-bar')).toBeVisible();
  await expect(page.getByTestId('detail-panel')).toBeVisible();
  await expect(page.getByTestId('agent-panel')).toBeVisible();
});
