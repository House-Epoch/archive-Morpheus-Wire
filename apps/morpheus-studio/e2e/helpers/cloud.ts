import type { Page, Route } from '@playwright/test';
import type {
  DesktopBackendState,
  DesktopCreateProjectRequest,
  DesktopProjectSummary,
} from '../../src/types/electron';

type SelectProjectResult = {
  projectId: string;
  projectDir?: string | null;
  apiBaseUrl: string;
};

type ErrorResponse = {
  status?: number;
  message: string;
};

export type CloudBridgeScenario = {
  projects?: DesktopProjectSummary[];
  backendState?: DesktopBackendState;
  createProjectResult?: DesktopProjectSummary | null;
  createProjectError?: ErrorResponse;
  selectProjectResult?: SelectProjectResult | null;
  selectProjectError?: ErrorResponse;
  returnToProjectsError?: ErrorResponse;
};

export type CloudBridgeCallLog = {
  listProjects: number;
  getBackendState: number;
  createProject: DesktopCreateProjectRequest[];
  selectProject: string[];
  returnToProjects: number;
};

function fulfillJson(route: Route, body: unknown, status = 200) {
  return route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  });
}

const FIXTURE_TIMESTAMP = '2026-04-12T20:00:00.000Z';

export function buildCloudProject(
  overrides: Partial<DesktopProjectSummary> = {},
): DesktopProjectSummary {
  return {
    id: 'cloud-project',
    name: 'Cloud Fixture Project',
    description: 'Cloud bridge fixture project.',
    status: 'onboarding',
    createdAt: FIXTURE_TIMESTAMP,
    updatedAt: FIXTURE_TIMESTAMP,
    creativityLevel: 'balanced',
    generationMode: 'assisted',
    progress: 0,
    projectDir: '',
    coverImageUrl: null,
    coverSummary: null,
    ...overrides,
  };
}

export async function mockCloudBridge(
  page: Page,
  scenario: CloudBridgeScenario,
): Promise<CloudBridgeCallLog> {
  const calls: CloudBridgeCallLog = {
    listProjects: 0,
    getBackendState: 0,
    createProject: [],
    selectProject: [],
    returnToProjects: 0,
  };

  let projects = [...(scenario.projects || [])];
  let backendState =
    scenario.backendState || {
      currentProjectId: null,
      apiBaseUrl: 'http://127.0.0.1:4173',
      running: false,
    };

  await page.route('**/bridge/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());

    if (url.pathname === '/bridge/backend-state') {
      calls.getBackendState += 1;
      return fulfillJson(route, backendState);
    }

    if (url.pathname === '/bridge/return-to-projects') {
      calls.returnToProjects += 1;
      if (scenario.returnToProjectsError) {
        return fulfillJson(
          route,
          { message: scenario.returnToProjectsError.message },
          scenario.returnToProjectsError.status || 500,
        );
      }
      backendState = {
        currentProjectId: null,
        apiBaseUrl: 'http://127.0.0.1:4173',
        running: false,
      };
      return fulfillJson(route, backendState);
    }

    if (url.pathname === '/bridge/projects') {
      if (request.method() === 'GET') {
        calls.listProjects += 1;
        const limit = Math.max(1, Number(url.searchParams.get('limit') || '20'));
        const offset = Math.max(0, Number(url.searchParams.get('offset') || '0'));
        const items = projects.slice(offset, offset + limit);
        const nextOffset = offset + limit < projects.length ? offset + limit : null;
        return fulfillJson(route, {
          items,
          total: projects.length,
          limit,
          offset,
          nextOffset,
        });
      }

      if (request.method() === 'POST') {
        const payload = JSON.parse(request.postData() || '{}') as DesktopCreateProjectRequest;
        calls.createProject.push(payload);
        if (scenario.createProjectError) {
          return fulfillJson(
            route,
            { message: scenario.createProjectError.message },
            scenario.createProjectError.status || 500,
          );
        }
        if (scenario.createProjectResult === null) {
          return fulfillJson(route, null);
        }

        const created =
          scenario.createProjectResult ||
          buildCloudProject({
            id: `created-${Date.now()}`,
            name: payload.name,
            description: payload.description || '',
          });
        projects = [created, ...projects.filter((project) => project.id !== created.id)];
        return fulfillJson(route, created);
      }

      return fulfillJson(route, {});
    }

    const selectMatch = url.pathname.match(/^\/bridge\/projects\/([^/]+)\/select$/);
    if (selectMatch) {
      const projectId = decodeURIComponent(selectMatch[1] || '');
      calls.selectProject.push(projectId);

      if (scenario.selectProjectError) {
        return fulfillJson(
          route,
          { message: scenario.selectProjectError.message },
          scenario.selectProjectError.status || 500,
        );
      }
      if (scenario.selectProjectResult === null) {
        return fulfillJson(route, null);
      }

      const result =
        scenario.selectProjectResult || {
          projectId,
          projectDir: null,
          apiBaseUrl: `http://127.0.0.1:4173/runtime/${projectId}`,
        };

      backendState = {
        currentProjectId: projectId,
        apiBaseUrl: result.apiBaseUrl,
        running: true,
      };

      return fulfillJson(route, {
        projectId: result.projectId,
        projectDir: result.projectDir || null,
        apiBaseUrl: result.apiBaseUrl,
      });
    }

    return fulfillJson(route, {});
  });

  return calls;
}
