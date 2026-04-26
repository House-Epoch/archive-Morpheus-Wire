import type { Page } from '@playwright/test';
import { fixtureProjectId, generatingAssetsSnapshot } from '../fixtures/workflow-fixtures';
import { mockAuthenticatedStudio } from '../helpers/auth';
import { buildBridgeProject, mockBridgeApi } from '../helpers/bridge';
import { mockWorkflowApi } from '../helpers/morpheus';

export async function openGeneratingProject(page: Page): Promise<void> {
  await mockBridgeApi(page, {
    projects: [
      buildBridgeProject({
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
