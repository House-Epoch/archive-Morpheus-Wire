import type { Page } from '@playwright/test';
import { fixtureProjectId, generatingAssetsSnapshot } from '../fixtures/workflow-fixtures';
import { mockAuthenticatedStudio } from '../helpers/auth';
import { buildDesktopProject, mockDesktopBridge } from '../helpers/desktop';
import { mockWorkflowApi } from '../helpers/morpheus';

export async function openGeneratingProject(page: Page): Promise<void> {
  await mockDesktopBridge(page, {
    projects: [
      buildDesktopProject({
        ...generatingAssetsSnapshot.project,
        projectDir: `/tmp/${fixtureProjectId}`,
      }),
    ],
  });
  await mockWorkflowApi(page, {
    initialSnapshot: generatingAssetsSnapshot,
  });
  await page.goto('/');
  await page.getByTestId(`featured-project-${fixtureProjectId}`).click();
}

export { mockAuthenticatedStudio };
