import { expect, test } from '@playwright/test';
import { generatingAssetsSnapshot } from './fixtures/workflow-fixtures';
import { mockAuthenticatedStudio } from './helpers/auth';
import { buildCloudProject, mockCloudBridge } from './helpers/cloud';
import { mockWorkflowApi } from './helpers/morpheus';

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function snapshotForProject(projectId: string, name: string) {
  const snapshot = clone(generatingAssetsSnapshot);
  snapshot.project.id = projectId;
  snapshot.project.name = name;
  snapshot.project.description = `Cloud-routed fixture for ${name}.`;
  snapshot.project.createdAt = '2026-04-12T20:00:00.000Z';
  snapshot.project.updatedAt = '2026-04-12T20:00:00.000Z';
  return snapshot;
}

test.beforeEach(async ({ page }) => {
  await mockAuthenticatedStudio(page);
});

test('browser cloud flow creates through /bridge and opens through /runtime', async ({ page }) => {
  const project = buildCloudProject({
    id: 'cloud-created-project',
    name: 'Cloud Setup Fixture',
    description: 'Created through the cloud bridge.',
    status: 'generating_assets',
  });
  const bridgeCalls = await mockCloudBridge(page, {
    projects: [],
    createProjectResult: project,
  });
  await mockWorkflowApi(page, {
    initialSnapshot: snapshotForProject(project.id, project.name),
    workers: [
      {
        id: 'worker-1',
        name: 'Preproduction Build',
        status: 'running',
        progress: 42,
        message: 'Cloud bridge runtime is warming up.',
      },
    ],
  });

  await page.goto('/');
  await page.getByTestId('home-start-creating').click();
  await page.getByTestId('create-project-name').fill(project.name);
  await page.getByTestId('create-project-submit').click();

  await expect(page.getByTestId('create-project-modal')).toHaveCount(0);
  await expect(page.getByTestId(`featured-project-${project.id}`)).toBeVisible();
  expect(bridgeCalls.createProject).toHaveLength(1);
  expect(bridgeCalls.selectProject).toEqual([project.id]);

  await page.getByTestId(`featured-project-${project.id}`).click();

  await expect(page.getByTestId('project-workspace')).toBeVisible();
  await expect(page.getByTestId('nav-worker-strip')).toBeVisible();
  await expect(page.getByText('Cloud bridge runtime is warming up.')).toBeVisible();
  expect(bridgeCalls.selectProject).toEqual([project.id, project.id]);
});

test('graph saves from the browser use the runtime-scoped cloud endpoint', async ({ page }) => {
  const project = buildCloudProject({
    id: 'cloud-graph-project',
    name: 'Cloud Graph Fixture',
    description: 'Graph patch routing fixture.',
    status: 'generating_assets',
  });
  await mockCloudBridge(page, {
    projects: [project],
  });

  const graphPatchRequests: Array<{
    path: string;
    nodeType: string;
    nodeId: string;
    updates: Record<string, unknown>;
  }> = [];
  const updatedSnapshot = snapshotForProject(project.id, project.name);
  const updatedEntity = updatedSnapshot.entities.find((entity) => entity.id === 'cast-mara');
  if (updatedEntity) {
    updatedEntity.description = 'Updated through the cloud runtime.';
  }

  await mockWorkflowApi(page, {
    initialSnapshot: snapshotForProject(project.id, project.name),
    graphPatchResponses: {
      'cast:cast-mara': updatedSnapshot,
    },
    onGraphPatch: (request) => {
      graphPatchRequests.push(request);
    },
  });

  await page.goto('/');
  await page.getByTestId(`featured-project-${project.id}`).click();
  await expect(page.getByTestId('project-workspace')).toBeVisible();

  await page.getByRole('button', { name: 'Cast' }).click();
  await page.getByTestId('entity-card-cast-mara').click();
  await page.getByPlaceholder('Description').fill('Updated through the cloud runtime.');
  await page.getByRole('button', { name: 'Save' }).click();

  await expect
    .poll(() => graphPatchRequests.length, {
      message: 'expected a graph PATCH request to be sent through the runtime route',
    })
    .toBe(1);

  expect(graphPatchRequests[0]?.path).toBe(
    `/runtime/${project.id}/api/projects/${project.id}/graph/cast/cast-mara`,
  );
  expect(graphPatchRequests[0]?.nodeType).toBe('cast');
  expect(graphPatchRequests[0]?.nodeId).toBe('cast-mara');
  expect(graphPatchRequests[0]?.updates.description).toBe('Updated through the cloud runtime.');
});
