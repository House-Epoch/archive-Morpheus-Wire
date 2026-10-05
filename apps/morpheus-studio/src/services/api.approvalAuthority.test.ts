import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  API,
  ApiProblemError,
  configureBackendBase,
  resetApprovalAuthorityState,
  setApiAccessToken,
} from './api';
import { ProductionRunsAPI } from './api';

const PROJECT_ID = 'authority-project';
const reviewEvidence = {
  source_assets: [{ assetId: 'source-1', revision: 'sha256:source-a' }],
  review_assets: [{ assetId: 'review-1', revision: 'sha256:review-a' }],
  producer_jobs: [{ jobKey: 'script_generation', jobId: 'job-1' }],
};

function workspace(revision: number, evidence = reviewEvidence) {
  return {
    project: {
      id: PROJECT_ID,
      name: 'Authority fixture',
      createdAt: '2026-10-03T00:00:00Z',
      updatedAt: '2026-10-03T00:00:00Z',
      status: 'script_review',
    },
    entities: [],
    storyboardFrames: [],
    timelineFrames: [],
    dialogueBlocks: [],
    workers: [],
    messages: [],
    workflow: { continueGate: 'script' },
    approvalAuthority: {
      approvalRevision: revision,
      gates: { script: { evidence } },
    },
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function pathOf(input: RequestInfo | URL): string {
  return new URL(String(input), 'http://studio.test').pathname;
}

beforeEach(() => {
  configureBackendBase(`/runtime/${PROJECT_ID}`);
  setApiAccessToken('test-token');
  resetApprovalAuthorityState();
  if (typeof window !== 'undefined') window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  setApiAccessToken(null);
  resetApprovalAuthorityState();
  if (typeof window !== 'undefined') window.sessionStorage.clear();
});

describe('checkpoint approval authority transport', () => {
  it('binds approve to the reviewed snapshot and sends no client spend authorization', async () => {
    const bodies: Record<string, unknown>[] = [];
    const calls: string[] = [];
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      calls.push(path);
      if (path.endsWith('/workspace')) return jsonResponse(workspace(12));
      if (path.endsWith('/approve')) {
        bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
        return jsonResponse({ ...workspace(13), approvalCommandReplayed: false });
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await API.workflow.approve(PROJECT_ID, 'script');

    expect(calls.some((path) => path.includes('/media-spend-'))).toBe(false);
    expect(calls.filter((path) => path.endsWith('/workspace'))).toHaveLength(1);
    expect(bodies).toHaveLength(1);
    expect(bodies[0]).toMatchObject({
      gate: 'script',
      expectedApprovalRevision: 12,
      reviewBinding: reviewEvidence,
    });
    expect(bodies[0].commandId).toMatch(/^[0-9a-f]{8}-[0-9a-f-]{27}$/i);
  });

  it('reuses the exact command ID and payload after a lost acknowledgement', async () => {
    const bodies: Record<string, unknown>[] = [];
    let postCount = 0;
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      if (path.endsWith('/workspace')) return jsonResponse(workspace(21));
      if (path.endsWith('/approve')) {
        postCount += 1;
        bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
        if (postCount === 1) throw new TypeError('simulated lost acknowledgement');
        return jsonResponse({ ...workspace(22), approvalCommandReplayed: true });
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await expect(API.workflow.approve(PROJECT_ID, 'script')).rejects.toThrow('simulated lost acknowledgement');
    // Simulate a page reload: volatile maps clear, while the safe metadata
    // entry in sessionStorage survives and restores the same UUID.
    resetApprovalAuthorityState();
    await API.workspace.get(PROJECT_ID);
    await API.workflow.approve(PROJECT_ID, 'script');

    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toEqual(bodies[0]);
  });

  it('gives changed feedback its own command while binding both clicks to the same reviewed revision', async () => {
    const bodies: Record<string, unknown>[] = [];
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      if (path.endsWith('/workspace')) return jsonResponse(workspace(31));
      if (path.endsWith('/request-changes')) {
        bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
        return jsonResponse(workspace(32));
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await Promise.all([
      API.workflow.requestChanges(PROJECT_ID, 'script', 'Adjust the ending.'),
      API.workflow.requestChanges(PROJECT_ID, 'script', 'Clarify the ending.'),
    ]);

    expect(bodies).toHaveLength(2);
    expect(bodies[1].commandId).not.toBe(bodies[0].commandId);
    expect(bodies.map((body) => body.expectedApprovalRevision)).toEqual([31, 31]);
    expect(bodies[0]).toMatchObject({
      gate: 'script',
      expectedApprovalRevision: 31,
      reviewBinding: reviewEvidence,
    });
    expect(new Set(bodies.map((body) => body.feedback))).toEqual(new Set(['Adjust the ending.', 'Clarify the ending.']));
  });

  it('clears stale command state on a definitive revision conflict and requires a new snapshot', async () => {
    const bodies: Record<string, unknown>[] = [];
    let revision = 41;
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      if (path.endsWith('/workspace')) return jsonResponse(workspace(revision));
      if (path.endsWith('/approve')) {
        bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
        if (bodies.length === 1) {
          return jsonResponse({ detail: { error: 'checkpoint_revision_conflict', message: 'Refresh review.' } }, 409);
        }
        return jsonResponse({ ...workspace(42), approvalCommandReplayed: false });
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await expect(API.workflow.approve(PROJECT_ID, 'script')).rejects.toBeInstanceOf(ApiProblemError);
    await expect(API.workflow.approve(PROJECT_ID, 'script')).rejects.toThrow('Refresh this project');
    expect(bodies).toHaveLength(1);

    revision = 42;
    await API.workspace.get(PROJECT_ID);
    await API.workflow.approve(PROJECT_ID, 'script');
    expect(bodies).toHaveLength(2);
    expect(bodies[1].expectedApprovalRevision).toBe(42);
    expect(bodies[1].commandId).not.toBe(bodies[0].commandId);
  });

  it('replays the same native admission after lost acknowledgement for safe stage recovery', async () => {
    const events: string[] = [];
    const bodies: Record<string, unknown>[] = [];
    let commandAttempts = 0;
    vi.spyOn(ProductionRunsAPI, 'mode').mockResolvedValue({ enabled: true });
    vi.spyOn(ProductionRunsAPI, 'startFromProject').mockImplementation(async () => {
      events.push('production-start');
      return {};
    });
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      events.push(path);
      if (path.endsWith('/workspace')) return jsonResponse(workspace(51));
      if (path.endsWith('/approval-command')) {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        bodies.push(body);
        commandAttempts += 1;
        if (commandAttempts === 1) throw new TypeError('simulated lost native acknowledgement');
        return jsonResponse({
          command: {
            approvalRevision: 52,
            admission: {
              revision: 52,
              command_id: String(body.commandId),
              required_gate: 'script',
              source_assets: reviewEvidence.source_assets,
            },
          },
          workspace: workspace(52),
          replayed: true,
        });
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await expect(API.workflow.approve(PROJECT_ID, 'script')).rejects.toThrow('simulated lost native acknowledgement');
    await API.workflow.approve(PROJECT_ID, 'script');
    expect(bodies[0]).toEqual(bodies[1]);
    expect(bodies[0].expectedApprovalRevision).toBe(51);
    expect(ProductionRunsAPI.startFromProject).toHaveBeenCalledTimes(1);
    expect(ProductionRunsAPI.startFromProject).toHaveBeenCalledWith(PROJECT_ID, 'frames', {
      revision: 52,
      command_id: bodies[0].commandId,
      required_gate: 'script',
      source_assets: reviewEvidence.source_assets,
    });
  });

  it('commits native gate authority before starting sequential production', async () => {
    const events: string[] = [];
    vi.spyOn(ProductionRunsAPI, 'mode').mockResolvedValue({ enabled: true });
    vi.spyOn(ProductionRunsAPI, 'startFromProject').mockImplementation(async () => {
      events.push('production-start');
      return {};
    });
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      events.push(path);
      if (path.endsWith('/workspace')) return jsonResponse(workspace(61));
      if (path.endsWith('/approval-command')) {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        return jsonResponse({
          command: {
            approvalRevision: 62,
            admission: {
              revision: 62,
              command_id: String(body.commandId),
              required_gate: 'script',
              source_assets: reviewEvidence.source_assets,
            },
          },
          workspace: workspace(62),
          replayed: false,
        });
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await API.workflow.approve(PROJECT_ID, 'script');
    const commandAt = events.findIndex((path) => path.endsWith('/approval-command'));
    const productionAt = events.indexOf('production-start');
    expect(commandAt).toBeGreaterThanOrEqual(0);
    expect(commandAt).toBeLessThan(productionAt);
    expect(ProductionRunsAPI.startFromProject).toHaveBeenCalledTimes(1);
  });

  it('retains the original native command when stage dispatch loses acknowledgement', async () => {
    const bodies: Record<string, unknown>[] = [];
    let commandAttempts = 0;
    let stageAttempts = 0;
    let workspaceReads = 0;
    const admission = {
      revision: 67,
      command_id: '',
      required_gate: 'script',
      source_assets: reviewEvidence.source_assets,
    };
    vi.spyOn(ProductionRunsAPI, 'mode').mockResolvedValue({ enabled: true });
    vi.spyOn(ProductionRunsAPI, 'startFromProject').mockImplementation(async (_id, _preferred, passed) => {
      expect(passed).toMatchObject({ revision: 67, required_gate: 'script' });
      stageAttempts += 1;
      if (stageAttempts === 1) throw new TypeError('simulated lost stage acknowledgement');
      return {};
    });
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      if (path.endsWith('/workspace')) {
        workspaceReads += 1;
        return jsonResponse(workspace(workspaceReads === 1 ? 51 : 53));
      }
      if (path.endsWith('/approval-command')) {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        bodies.push(body);
        commandAttempts += 1;
        admission.command_id = String(body.commandId);
        return jsonResponse({
          command: { admission },
          workspace: workspace(commandAttempts === 1 ? 52 : 53),
          replayed: commandAttempts > 1,
        });
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await expect(API.workflow.approve(PROJECT_ID, 'script')).rejects.toThrow('simulated lost stage acknowledgement');
    await API.workflow.approve(PROJECT_ID, 'script');

    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toEqual(bodies[0]);
    expect(bodies[0].expectedApprovalRevision).toBe(51);
    expect(ProductionRunsAPI.startFromProject).toHaveBeenCalledTimes(2);
  });

  it('stops historical native replay after withdrawal and clears pending recovery', async () => {
    const bodies: Record<string, unknown>[] = [];
    let commandAttempts = 0;
    vi.spyOn(ProductionRunsAPI, 'mode').mockResolvedValue({ enabled: true });
    const start = vi.spyOn(ProductionRunsAPI, 'startFromProject').mockResolvedValue({});
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      if (path.endsWith('/workspace')) return jsonResponse(workspace(71));
      if (path.endsWith('/approval-command')) {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        bodies.push(body);
        commandAttempts += 1;
        if (commandAttempts === 1) throw new TypeError('simulated lost native acknowledgement');
        return jsonResponse({
          command: {
            approvalRevision: 72,
            dispatchCurrent: false,
            currentApprovalRevision: 73,
            admission: {
              revision: 72,
              command_id: String(body.commandId),
              required_gate: 'script',
              source_assets: reviewEvidence.source_assets,
            },
          },
          workspace: workspace(73),
          replayed: true,
        });
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await expect(API.workflow.approve(PROJECT_ID, 'script')).rejects.toThrow('simulated lost native acknowledgement');
    await expect(API.workflow.approve(PROJECT_ID, 'script')).rejects.toMatchObject({
      code: 'checkpoint_withdrawn',
      status: 409,
    });

    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toEqual(bodies[0]);
    expect(start).not.toHaveBeenCalled();
    const storedKeys = Array.from({ length: window.sessionStorage.length }, (_, index) =>
      window.sessionStorage.key(index) || '');
    expect(storedKeys.some((key) => key.startsWith('morpheuswire.native-stage-recovery.v1:'))).toBe(false);
    expect(storedKeys.some((key) => key.startsWith('morpheuswire.approval-command.v1:'))).toBe(false);
  });

  it('forwards native command admission to the production stage request', async () => {
    let sentBody: Record<string, unknown> | undefined;
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (pathOf(input).endsWith('/stages')) {
        sentBody = JSON.parse(String(init?.body)) as Record<string, unknown>;
      }
      return jsonResponse({ queued: true });
    }));
    const run = {
      user_id: 'authority-owner',
      run_id: 'run-1',
      version: 4,
      context: { authoring_revision: 'authoring-7' },
    } as Parameters<typeof ProductionRunsAPI.approveStage>[1];
    const admission = {
      revision: 73,
      command_id: '00000000-0000-4000-8000-000000000073',
      required_gate: 'timeline',
      source_assets: reviewEvidence.source_assets,
    };

    await ProductionRunsAPI.approveStage(PROJECT_ID, run, 'clips', admission);

    expect(sentBody).toMatchObject({
      stage: 'clips',
      approvalAuthority: admission,
    });
  });

  it('falls back to empty reviewBinding and expected revision when gate evidence is null', async () => {
    const bodies: Record<string, unknown>[] = [];
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = pathOf(input);
      if (path.endsWith('/workspace')) {
        const snap = workspace(15);
        snap.approvalAuthority = {
          approvalRevision: 15,
          gates: {
            skeleton: { evidence: null },
          },
        };
        return jsonResponse(snap);
      }
      if (path.endsWith('/approve')) {
        bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
        return jsonResponse({ ...workspace(16), approvalCommandReplayed: false });
      }
      return jsonResponse({});
    }));

    await API.workspace.get(PROJECT_ID);
    await API.workflow.approve(PROJECT_ID, 'skeleton');

    expect(bodies).toHaveLength(1);
    expect(bodies[0]).toMatchObject({
      gate: 'skeleton',
      expectedApprovalRevision: 15,
      reviewBinding: {},
    });
    expect(bodies[0].commandId).toMatch(/^[0-9a-f]{8}-[0-9a-f-]{27}$/i);
  });
});
