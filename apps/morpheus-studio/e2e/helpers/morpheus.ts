import type { Page, Route } from '@playwright/test';

export type Gate = 'skeleton' | 'entity_review' | 'references' | 'timeline' | 'video';

export type WorkflowSnapshot = {
  project: {
    id: string;
    name?: string;
    status?: string;
    progress?: number;
    creativityLevel: string;
    generationMode: string;
  };
  creativeConcept: unknown;
  skeletonPlan: unknown;
  scriptText: string;
  entities: unknown[];
  storyboardFrames: unknown[];
  timelineFrames: unknown[];
  dialogueBlocks: unknown[];
  workers?: unknown[];
  messages?: unknown[];
  workflow: {
    approvals: Record<string, string>;
    changeRequests: Array<{
      gate: string;
      feedback: string;
      timestamp: string;
    }>;
  };
  reports?: Record<string, unknown>;
};

type PersistedState = {
  projects: unknown[];
  currentProject: unknown | null;
  creativeConcept: unknown;
  creativityLevel: string;
  generationMode: string;
  skeletonPlan: unknown;
  scriptText: string;
  entities: unknown[];
  storyboardFrames: unknown[];
  timelineFrames: unknown[];
  dialogueBlocks: unknown[];
  videoExports: unknown[];
  workflow: {
    approvals: Record<string, string>;
    changeRequests: Array<{
      gate: string;
      feedback: string;
      timestamp: string;
    }>;
  };
  reports: Record<string, unknown>;
};

type ErrorResponse = {
  status: number;
  message: string;
};

export type WorkflowApiScenario = {
  initialSnapshot: WorkflowSnapshot;
  workers?: unknown[];
  conceptResponse?: unknown;
  skeletonGenerateResponse?: { jobId: string; status: string; message: string };
  frameContextResponses?: Record<string, unknown>;
  graphUpdateResponses?: Record<string, WorkflowSnapshot>;
  approvalResponses?: Partial<Record<Gate, WorkflowSnapshot | ErrorResponse>>;
  changeRequestResponses?: Partial<Record<Gate, { status?: number; message?: string }>>;
};

export type WorkflowCallLog = {
  conceptSet: unknown[];
  skeletonGenerate: number;
  approvals: Gate[];
  frameContext: string[];
  graphUpdates: Array<{ nodeType: string; nodeId: string; updates: unknown }>;
};

declare global {
  interface Window {
    __workflowCalls?: WorkflowCallLog;
  }
}

const callLogs = new WeakMap<Page, WorkflowCallLog>();
const STORAGE_KEY = 'morpheus-storage';
const FIXTURE_TIMESTAMP = '2026-04-12T20:00:00.000Z';

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function fulfillJson(route: Route, body: unknown, status = 200) {
  return route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  });
}

export function buildPersistedState(overrides: Partial<PersistedState>): PersistedState {
  return {
    projects: [],
    currentProject: null,
    creativeConcept: null,
    creativityLevel: 'balanced',
    generationMode: 'assisted',
    skeletonPlan: {
      scenes: [],
      totalScenes: 0,
      estimatedDuration: 0,
    },
    scriptText: '',
    entities: [],
    storyboardFrames: [],
    timelineFrames: [],
    dialogueBlocks: [],
    videoExports: [],
    workflow: {
      approvals: {},
      changeRequests: [],
    },
    reports: {},
    ...overrides,
  };
}

export function buildPersistedStateFromSnapshot(snapshot: WorkflowSnapshot): PersistedState {
  return buildPersistedState({
    projects: [snapshot.project],
    currentProject: snapshot.project,
    creativeConcept: snapshot.creativeConcept,
    creativityLevel: snapshot.project.creativityLevel,
    generationMode: snapshot.project.generationMode,
    skeletonPlan: snapshot.skeletonPlan,
    scriptText: snapshot.scriptText,
    entities: snapshot.entities,
    storyboardFrames: snapshot.storyboardFrames,
    timelineFrames: snapshot.timelineFrames,
    dialogueBlocks: snapshot.dialogueBlocks,
    workflow: snapshot.workflow,
    reports: snapshot.reports || {},
  });
}


export async function seedPersistedState(page: Page, state: PersistedState): Promise<void> {
  const persisted = {
    state,
    version: 3,
  };

  await page.addInitScript(
    ([storageKey, payload]) => {
      window.localStorage.setItem(storageKey, payload);
    },
    [STORAGE_KEY, JSON.stringify(persisted)],
  );
}

export async function mockWorkflowApi(page: Page, scenario: WorkflowApiScenario): Promise<void> {
  let currentSnapshot = clone(scenario.initialSnapshot);
  const workers = clone(scenario.workers || []);
  const projectId = currentSnapshot.project.id;
  const calls: WorkflowCallLog = {
    conceptSet: [],
    skeletonGenerate: 0,
    approvals: [],
    frameContext: [],
    graphUpdates: [],
  };
  callLogs.set(page, calls);

  await page.addInitScript(() => {
    window.__workflowCalls = {
      conceptSet: [],
      skeletonGenerate: 0,
      approvals: [],
      frameContext: [],
      graphUpdates: [],
    };
  });

  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();

    if (url.pathname === `/api/projects/${projectId}/workspace` && method === 'GET') {
      return fulfillJson(route, currentSnapshot);
    }

    if (url.pathname === `/api/projects/${projectId}/__e2e/snapshot` && method === 'POST') {
      currentSnapshot = clone(JSON.parse(request.postData() || '{}'));
      return fulfillJson(route, { ok: true });
    }

    if (url.pathname === `/api/projects/${projectId}/workers` && method === 'GET') {
      return fulfillJson(route, workers);
    }

    if (url.pathname === `/api/projects/${projectId}/concept` && method === 'POST') {
      const body = JSON.parse(request.postData() || '{}') as unknown;
      calls.conceptSet.push(body);
      const conceptResponse = scenario.conceptResponse || currentSnapshot.creativeConcept;
      if (conceptResponse) {
        currentSnapshot = {
          ...currentSnapshot,
          creativeConcept: conceptResponse,
        };
      }
      return fulfillJson(route, conceptResponse);
    }

    if (url.pathname === `/api/projects/${projectId}/skeleton/generate` && method === 'POST') {
      calls.skeletonGenerate += 1;
      currentSnapshot = {
        ...currentSnapshot,
        project: {
          ...currentSnapshot.project,
          status: 'generating_assets',
          progress: Math.max(currentSnapshot.project.progress || 0, 5),
        },
      };
      return fulfillJson(route, scenario.skeletonGenerateResponse || {
        jobId: 'preproduction-build',
        status: 'running',
        message: 'Wiring your idea into a visual production plan...',
      });
    }

    const frameContextMatch = url.pathname.match(new RegExp(`^/api/projects/${projectId}/graph/frame/([^/]+)/context$`));
    if (frameContextMatch && method === 'GET') {
      const frameId = decodeURIComponent(frameContextMatch[1]);
      calls.frameContext.push(frameId);
      const response = scenario.frameContextResponses?.[frameId];
      return fulfillJson(route, response || {
        frame: {},
        scene: null,
        dialogue: [],
        castStates: [],
        propStates: [],
        locationStates: [],
      });
    }

    const graphUpdateMatch = url.pathname.match(new RegExp(`^/api/projects/${projectId}/graph/([^/]+)/([^/]+)$`));
    if (graphUpdateMatch && method === 'PATCH') {
      const nodeType = decodeURIComponent(graphUpdateMatch[1]);
      const nodeId = decodeURIComponent(graphUpdateMatch[2]);
      const body = JSON.parse(request.postData() || '{}') as { updates?: unknown };
      calls.graphUpdates.push({ nodeType, nodeId, updates: body.updates });
      const response = scenario.graphUpdateResponses?.[`${nodeType}/${nodeId}`] || currentSnapshot;
      currentSnapshot = clone(response);
      return fulfillJson(route, currentSnapshot);
    }

    if (url.pathname === `/api/projects/${projectId}/approve` && method === 'POST') {
      const body = JSON.parse(request.postData() || '{}') as { gate?: Gate };
      const gate = body.gate as Gate | undefined;
      if (gate) {
        calls.approvals.push(gate);
      }
      const response = gate ? scenario.approvalResponses?.[gate] : undefined;

      if (response && 'status' in response && typeof response.status === 'number') {
        return fulfillJson(route, { message: response.message }, response.status);
      }

      if (response) {
        currentSnapshot = clone(response);
      }

      return fulfillJson(route, currentSnapshot);
    }

    if (url.pathname === `/api/projects/${projectId}/request-changes` && method === 'POST') {
      const body = JSON.parse(request.postData() || '{}') as { gate?: Gate; feedback?: string };
      const gate = body.gate as Gate | undefined;
      const response = gate ? scenario.changeRequestResponses?.[gate] : undefined;

      if (response?.status && response.status >= 400) {
        return fulfillJson(route, { message: response.message || 'Request failed' }, response.status);
      }

      const changeRequests = [
        ...currentSnapshot.workflow.changeRequests,
        {
          gate: gate || 'unknown',
          feedback: body.feedback || '',
          timestamp: FIXTURE_TIMESTAMP,
        },
      ];

      currentSnapshot = {
        ...currentSnapshot,
        workflow: {
          ...currentSnapshot.workflow,
          changeRequests,
        },
      };

      return fulfillJson(route, {
        ok: true,
        changeRequests,
      });
    }

    return fulfillJson(route, {});
  });
}



export async function setWorkflowSnapshot(page: Page, snapshot: WorkflowSnapshot): Promise<void> {
  await page.evaluate(async (nextSnapshot) => {
    await window.fetch(`/api/projects/${nextSnapshot.project.id}/__e2e/snapshot`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(nextSnapshot),
    });
  }, snapshot);
}

export async function installWorkflowWebSocketMock(
  page: Page,
  onConnect?: (send: (type: string, data: unknown, seq?: number) => void) => void,
): Promise<void> {
  await page.routeWebSocket(/\/ws\/projects\//, (ws) => {
    let seq = 1;
    const send = (type: string, data: unknown, explicitSeq?: number) => {
      const payload = explicitSeq === undefined ? { type, data } : { type, data, seq: explicitSeq };
      ws.send(JSON.stringify(payload));
    };
    send('connected', {});
    onConnect?.((type, data, explicitSeq) => {
      if (explicitSeq === undefined && type === 'workspace_update') {
        send(type, data, seq);
        seq += 1;
        return;
      }
      send(type, data, explicitSeq);
    });
  });
}

export async function readWorkflowCallLog(page: Page): Promise<WorkflowCallLog> {
  return callLogs.get(page) || page.evaluate(() => window.__workflowCalls as WorkflowCallLog);
}
