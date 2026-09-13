import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  API,
  configureBackendBase,
  resetWorkspaceSourceTracking,
  workspaceGatewayIsProven,
} from './api';

const PROJECT_ID = 'storyatomgraphfilm_sync';

/**
 * The two workspace endpoints are two authorities. Everything below is about
 * one rule: within a session, the studio reads the project's state from one of
 * them, and a transport blip on the proven one is a skipped poll rather than a
 * silent handover to the other. The symptom that motivated it was the progress
 * button alternating between "approve" and the generating wave on successive
 * polls, because the runtime path's approvals lag the gateway's.
 */
function workspacePayload(status: string, gate: string | null) {
  return {
    project: {
      id: PROJECT_ID,
      name: 'Sync Film',
      createdAt: '2026-08-21T00:00:00Z',
      updatedAt: '2026-08-21T00:00:00Z',
      status,
    },
    entities: [],
    storyboardFrames: [],
    timelineFrames: [],
    dialogueBlocks: [],
    workers: [],
    messages: [],
    workflow: { continueGate: gate },
  };
}

/** Records which of the two authorities each call went to, in order. */
let calledPaths: string[] = [];

function respondWith(
  handler: (path: string) => { ok: boolean; body?: unknown },
): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const path = new URL(String(input), 'http://studio.test').pathname;
      calledPaths.push(path);
      const outcome = handler(path);
      if (!outcome.ok) {
        return new Response(JSON.stringify({ detail: 'gateway blip' }), {
          status: 503,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response(JSON.stringify(outcome.body), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }),
  );
}

const isGatewayPath = (path: string) => path.startsWith('/bridge/');

beforeEach(() => {
  calledPaths = [];
  resetWorkspaceSourceTracking();
  configureBackendBase(`/runtime/${PROJECT_ID}`);
});

afterEach(() => {
  vi.unstubAllGlobals();
  resetWorkspaceSourceTracking();
});

describe('workspace authority stays put across polls', () => {
  it('keeps omitted sections absent through normalization', async () => {
    respondWith(() => ({ ok: true, body: { project: workspacePayload('generating_frames', null).project } }));
    const snapshot = await API.workspace.get(PROJECT_ID);
    expect(snapshot).not.toHaveProperty('timelineFrames');
    expect(snapshot).not.toHaveProperty('comicPages');
    expect(snapshot).not.toHaveProperty('entities');
    expect(snapshot).not.toHaveProperty('beatFrameSets');
  });
  it('reads the gateway when it answers', async () => {
    respondWith((path) =>
      isGatewayPath(path)
        ? { ok: true, body: workspacePayload('references_review', 'references') }
        : { ok: true, body: workspacePayload('generating_assets', null) },
    );

    const snapshot = await API.workspace.get(PROJECT_ID);

    expect(snapshot.project.status).toBe('references_review');
    expect(calledPaths.every(isGatewayPath)).toBe(true);
    expect(workspaceGatewayIsProven(PROJECT_ID)).toBe(true);
  });

  it('falls back to the runtime on a cold open the gateway has never served', async () => {
    respondWith((path) =>
      isGatewayPath(path)
        ? { ok: false }
        : { ok: true, body: workspacePayload('generating_assets', null) },
    );

    const snapshot = await API.workspace.get(PROJECT_ID);

    expect(snapshot.project.status).toBe('generating_assets');
    expect(calledPaths.some((path) => !isGatewayPath(path))).toBe(true);
  });

  it('does not answer a proven project from the runtime when the gateway blips', async () => {
    respondWith((path) =>
      isGatewayPath(path)
        ? { ok: true, body: workspacePayload('references_review', 'references') }
        : { ok: true, body: workspacePayload('generating_assets', null) },
    );
    await API.workspace.get(PROJECT_ID);

    // The gate is open and the button says approve. Now the gateway blips.
    respondWith((path) =>
      isGatewayPath(path)
        ? { ok: false }
        : { ok: true, body: workspacePayload('generating_assets', null) },
    );
    calledPaths = [];

    // A rejected poll leaves the caller's last good snapshot on screen. Being
    // handed the runtime's "still generating" here is what flipped the button.
    await expect(API.workspace.get(PROJECT_ID)).rejects.toThrow();
    expect(calledPaths.every(isGatewayPath)).toBe(true);
  });

  it('degrades to the runtime once the gateway outage is sustained', async () => {
    respondWith((path) =>
      isGatewayPath(path)
        ? { ok: true, body: workspacePayload('references_review', 'references') }
        : { ok: true, body: workspacePayload('generating_assets', null) },
    );
    await API.workspace.get(PROJECT_ID);

    respondWith((path) =>
      isGatewayPath(path)
        ? { ok: false }
        : { ok: true, body: workspacePayload('generating_assets', null) },
    );

    // Two skipped polls, then the gateway is treated as gone rather than
    // freezing the studio on a snapshot that will never refresh.
    await expect(API.workspace.get(PROJECT_ID)).rejects.toThrow();
    await expect(API.workspace.get(PROJECT_ID)).rejects.toThrow();
    const snapshot = await API.workspace.get(PROJECT_ID);

    expect(snapshot.project.status).toBe('generating_assets');
  });

  it('forgets the outage as soon as the gateway answers again', async () => {
    respondWith((path) =>
      isGatewayPath(path)
        ? { ok: true, body: workspacePayload('references_review', 'references') }
        : { ok: true, body: workspacePayload('generating_assets', null) },
    );
    await API.workspace.get(PROJECT_ID);

    respondWith((path) => (isGatewayPath(path) ? { ok: false } : { ok: true, body: workspacePayload('generating_assets', null) }));
    await expect(API.workspace.get(PROJECT_ID)).rejects.toThrow();
    await expect(API.workspace.get(PROJECT_ID)).rejects.toThrow();

    respondWith((path) =>
      isGatewayPath(path)
        ? { ok: true, body: workspacePayload('references_review', 'references') }
        : { ok: true, body: workspacePayload('generating_assets', null) },
    );
    await API.workspace.get(PROJECT_ID);

    // The recovered poll resets the budget, so the next blip is again a
    // skipped poll and not a handover.
    respondWith((path) => (isGatewayPath(path) ? { ok: false } : { ok: true, body: workspacePayload('generating_assets', null) }));
    await expect(API.workspace.get(PROJECT_ID)).rejects.toThrow();
  });

  it('keeps an aborted poll from reaching the runtime at all', async () => {
    // A project switch aborts the in-flight poll. Retrying it against the
    // runtime would fetch a project the operator has already navigated away
    // from, and could land after the next project has hydrated.
    const controller = new AbortController();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        calledPaths.push(new URL(String(input), 'http://studio.test').pathname);
        controller.abort();
        throw new DOMException('The operation was aborted.', 'AbortError');
      }),
    );

    await expect(API.workspace.get(PROJECT_ID, controller.signal)).rejects.toThrow();
    expect(calledPaths).toHaveLength(1);
    expect(calledPaths.every(isGatewayPath)).toBe(true);
  });
});
