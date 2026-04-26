import type { Page } from '@playwright/test';
import type {
  BridgeBackendState,
  BridgeCreateProjectRequest,
  BridgeProjectSummary,
} from '../../src/types/bridge';

type BridgeSelectProjectResult = {
  projectId: string;
  projectDir: string;
  apiBaseUrl: string;
};

type BridgeScenario = {
  projects?: BridgeProjectSummary[];
  createProjectResult?: BridgeProjectSummary | null;
  createProjectError?: string;
  selectProjectResult?: BridgeSelectProjectResult | null;
  selectProjectError?: string;
  backendState?: BridgeBackendState;
};

export type BridgeCallLog = {
  createProject: BridgeCreateProjectRequest[];
  selectProject: string[];
  returnToProjects: number;
  listProjects: number;
};

declare global {
  interface Window {
    __screenwireCalls?: BridgeCallLog;
  }
}

const callLogs = new WeakMap<Page, BridgeCallLog>();
const FIXTURE_TIMESTAMP = '2026-04-12T20:00:00.000Z';
export function buildBridgeProject(overrides: Partial<BridgeProjectSummary> = {}): BridgeProjectSummary {
  return {
    id: 'bridge-project',
    name: 'Bridge Fixture Project',
    description: 'Web bridge fixture project.',
    status: 'onboarding',
    createdAt: FIXTURE_TIMESTAMP,
    updatedAt: FIXTURE_TIMESTAMP,
    creativityLevel: 'balanced',
    generationMode: 'assisted',
    progress: 0,
    projectDir: '/tmp/bridge-project',
    coverImageUrl: null,
    coverSummary: null,
    ...overrides,
  };
}

export async function mockBridgeApi(page: Page, scenario: BridgeScenario): Promise<void> {
  const calls: BridgeCallLog = {
    createProject: [],
    selectProject: [],
    returnToProjects: 0,
    listProjects: 0,
  };
  callLogs.set(page, calls);

  const apiBaseUrl = scenario.backendState?.apiBaseUrl || 'http://127.0.0.1:8000';
  let projects = [...(scenario.projects || [])];
  let backendState = scenario.backendState || {
    currentProjectId: null,
    apiBaseUrl,
    running: false,
  };

  await page.addInitScript(() => {
    window.__screenwireCalls = {
      createProject: [],
      selectProject: [],
      returnToProjects: 0,
      listProjects: 0,
    };
  });

  await page.route('**/bridge/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method().toUpperCase();

    const fulfillJson = (payload: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: 'application/json',
        body: JSON.stringify(payload),
      });

    if (path === '/bridge/backend-state' && method === 'GET') {
      return fulfillJson(backendState);
    }

    if (path === '/bridge/return-to-projects' && method === 'POST') {
      calls.returnToProjects += 1;
      backendState = {
        currentProjectId: null,
        apiBaseUrl,
        running: false,
      };
      return fulfillJson(backendState);
    }

    if (path === '/bridge/projects' && method === 'GET') {
      calls.listProjects += 1;
      const limit = Math.max(1, Number(url.searchParams.get('limit') || 20));
      const offset = Math.max(0, Number(url.searchParams.get('offset') || 0));
      const items = projects.slice(offset, offset + limit);
      const nextOffset = offset + limit < projects.length ? offset + limit : null;
      return fulfillJson({ items, total: projects.length, limit, offset, nextOffset });
    }

    if (path === '/bridge/projects' && method === 'POST') {
      const payload = (await request.postDataJSON()) as BridgeCreateProjectRequest;
      calls.createProject.push(payload);
      if (scenario.createProjectError) {
        return fulfillJson({ detail: scenario.createProjectError }, 500);
      }
      if (scenario.createProjectResult === null) {
        return fulfillJson(null);
      }
      const created = scenario.createProjectResult || {
        id: `created-${Date.now()}`,
        name: payload.name,
        description: payload.description || '',
        status: 'onboarding',
        createdAt: FIXTURE_TIMESTAMP,
        updatedAt: FIXTURE_TIMESTAMP,
        creativityLevel: payload.creativityLevel || 'balanced',
        generationMode: 'assisted',
        progress: 0,
        projectDir: `/tmp/${String(payload.name || 'project')
          .toLowerCase()
          .replace(/\s+/g, '_')}`,
        coverImageUrl: null,
        coverSummary: null,
      };
      projects = [created, ...projects.filter((project) => project.id !== created.id)];
      return fulfillJson(created);
    }

    const selectMatch = path.match(/^\/bridge\/projects\/([^/]+)\/select$/);
    if (selectMatch && method === 'POST') {
      const projectId = decodeURIComponent(selectMatch[1]);
      calls.selectProject.push(projectId);
      if (scenario.selectProjectError) {
        return fulfillJson({ detail: scenario.selectProjectError }, 500);
      }
      if (scenario.selectProjectResult === null) {
        return fulfillJson(null);
      }
      const result = scenario.selectProjectResult || {
        projectId,
        projectDir: `/tmp/${projectId}`,
        apiBaseUrl,
      };
      backendState = {
        currentProjectId: projectId,
        apiBaseUrl: result.apiBaseUrl,
        running: true,
      };
      return fulfillJson(result);
    }

    const deleteMatch = path.match(/^\/bridge\/projects\/([^/]+)$/);
    if (deleteMatch && method === 'DELETE') {
      const projectId = decodeURIComponent(deleteMatch[1]);
      projects = projects.filter((project) => project.id !== projectId);
      return fulfillJson({ deleted: projectId });
    }

    return fulfillJson({ detail: `Unhandled bridge mock route: ${method} ${path}` }, 404);
  });
}

export async function readBridgeCallLog(page: Page): Promise<BridgeCallLog> {
  return callLogs.get(page) || page.evaluate(() => window.__screenwireCalls as BridgeCallLog);
}
