import { webcrypto } from 'node:crypto';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import API, { configureBackendBase, resetWorkspaceSourceTracking, setApiAccessToken } from './api';
import { resetEditCommandState } from './checkpointEdits';

const projectId = 'observed_project';
function pair(revision = 1) {
  return { workspace: { project: { id: projectId, name: 'Observed', status: 'timeline_review',
      createdAt: '2026-10-03T00:00:00Z', updatedAt: '2026-10-03T00:00:00Z' },
    entities: [], storyboardFrames: [], timelineFrames: [{ id: 'f_one', sequence: 1 }],
    dialogueBlocks: [], workers: [], messages: [],
    approvalAuthority: { approvalRevision: revision, gates: { timeline: { evidence: { publication_id: 'proof' } } } } },
    authority: { ownerUserId: 'owner', approvalRevision: revision, sourceAssets: [], sourceContext: {}, nativeRun: null,
      publications: [{ gate: 'timeline', publicationId: '11111111-1111-4111-8111-111111111111',
        inputRevision: 'i1', outputRevision: 'o1', reviewAssets: [] }],
      humanEditPolicies: [{ path_pattern: '^logs/ui_timeline_overrides[.]json$', gate: 'timeline' }] } };
}
function response(body: unknown) { return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } }); }
beforeEach(() => { vi.stubGlobal('crypto', webcrypto); sessionStorage.clear(); resetEditCommandState();
  resetWorkspaceSourceTracking(); setApiAccessToken(null); configureBackendBase('/runtime/' + projectId); });
afterEach(() => { vi.unstubAllGlobals(); resetEditCommandState(); });

it('uses the displayed paired workspace without fetching new authority at mutation time', async () => {
  const requests: Array<{ url: string; init?: RequestInit }> = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    requests.push({ url, init });
    return url.endsWith('/edit-workspace') ? response(pair()) : response({ beatId: 'beat', selectedFrameId: 'f_one' });
  }));
  const workspace = await API.workspace.get(projectId);
  expect(workspace.approvalAuthority?.approvalRevision).toBe(1);
  await API.timeline.selectHeroFrame(projectId, 'beat', 'f_one');
  expect(requests).toHaveLength(2);
  const headers = new Headers(requests[1].init?.headers);
  expect(headers.get('X-Morpheus-Command-Id')).toBe(headers.get('Idempotency-Key'));
  expect(JSON.parse(headers.get('X-Morpheus-Edit-Authority') || '{}').approvalRevision).toBe(1);
});

it('an actual API lost ACK preserves both JSON body and authority through a displayed refresh', async () => {
  const mutations: RequestInit[] = [];
  let revision = 1;
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith('/edit-workspace')) return response(pair(revision));
    mutations.push(init || {});
    if (mutations.length === 1) throw new Error('acknowledgement lost');
    return response([]);
  }));
  await API.workspace.get(projectId);
  const fields = [{ frameId: 'f_one', duration: 3 }];
  await expect(API.timeline.updateFrames(projectId, fields)).rejects.toThrow('lost');
  revision = 2; await API.workspace.get(projectId);
  await API.timeline.updateFrames(projectId, fields);
  expect(mutations[1].body).toBe(mutations[0].body);
  expect(new Headers(mutations[1].headers).get('X-Morpheus-Edit-Authority'))
    .toBe(new Headers(mutations[0].headers).get('X-Morpheus-Edit-Authority'));
  expect(new Headers(mutations[1].headers).get('X-Morpheus-Command-Id'))
    .toBe(new Headers(mutations[0].headers).get('X-Morpheus-Command-Id'));
});

it('freezes a mutable batch body before asynchronous command hashing', async () => {
  const requests: RequestInit[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith('/edit-workspace')) return response(pair());
    requests.push(init || {}); return response([]);
  }));
  await API.workspace.get(projectId);
  const fields = [{ frameId: 'f_one', duration: 3 }];
  const saved = API.timeline.updateFrames(projectId, fields);
  fields[0].duration = 9;
  await saved;
  expect(JSON.parse(String(requests[0].body))).toEqual({ frames: [{ frameId: 'f_one', duration: 3 }] });
});

it('keeps legacy reads available but refuses edits without paired authority', async () => {
  const writes = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method && init.method !== 'GET') writes();
    return response(pair().workspace);
  }));
  expect((await API.workspace.get(projectId)).project.id).toBe(projectId);
  await expect(API.timeline.selectHeroFrame(projectId, 'beat', 'f_one')).rejects.toThrow('Refresh');
  expect(writes).not.toHaveBeenCalled();
});

it('native actual API retry retains the old target and sends explicit stable dispatch UUID', async () => {
  const requests: Array<{ url: string; init: RequestInit }> = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
    requests.push({ url, init });
    if (requests.length === 1) throw new Error('lost');
    return response({ dispatchCurrent: true, status: 'queued', currentJob: { status: 'queued' } });
  }));
  const run = { user_id: 'owner', run_id: '11111111-1111-4111-8111-111111111111', version: 1,
    status: 'ready' as const, context_reference: {}, context: { format: 'ms.director_runtime/v1' as const,
      mode: 'ms.director' as const, project_id: projectId, authoring_revision: 'o1', revision_stamp: {}, refs: {}, prerequisites: [] } };
  const approval = { command_id: '22222222-2222-4222-8222-222222222222', revision: 1, required_gate: 'script', source_assets: [] };
  await expect(API.productionRuns.approveStage(projectId, run, 'frames', approval)).rejects.toThrow('lost');
  await API.productionRuns.approveStage(projectId, { ...run, version: 7, run_id: 'new-run' }, 'frames', approval);
  expect(requests[1].url).toBe(requests[0].url);
  expect(requests[1].init.body).toBe(requests[0].init.body);
  const body = JSON.parse(String(requests[0].init.body));
  expect(body.expected_version).toBe(1);
  expect(body.dispatchCommandId).toBe(new Headers(requests[0].init.headers).get('Idempotency-Key'));
});
