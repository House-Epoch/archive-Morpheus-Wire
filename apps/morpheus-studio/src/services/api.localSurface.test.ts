// @vitest-environment jsdom

import { webcrypto } from 'node:crypto';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import API, {
  configureBackendBase,
  openSharedProject,
  resetApprovalAuthorityState,
  resetWorkspaceSourceTracking,
  resolveApiRequestUrl,
  resolveLightboxMediaUrl,
  setApiAccessToken,
  setApiShareToken,
} from './api';
import { bridgeFetch, bridgeService, saveLocalFallbackProject, setBridgeAccessToken } from './bridge';
import { resetEditCommandState } from './checkpointEdits';
import { LocalProjectSurfaceError } from './projectSurface';
import { useMorpheusStore } from '../store';
import type { Project, WorkspaceSnapshot } from '../types';

// One real-format canonical ID deliberately represents both surfaces. The
// refusal must come from the selected location, never an invalid ID or 403.
const SHARED_ID = 'project_01j00000000000000000000000';
const LOCAL_PATH = String.raw`C:\MorpheusFixtures\project_01j00000000000000000000000`;
const BASE_STATE = useMorpheusStore.getState();
const cloudProject = {
  id: SHARED_ID, name: 'Shared project', description: '', status: 'timeline_review', progress: 72,
  projectScope: 'film', projectScopes: ['film'], creativityLevel: 'balanced',
  createdAt: new Date('2026-10-08T00:00:00Z'), updatedAt: new Date('2026-10-08T00:00:00Z'),
} as Project;
const localProject = { ...cloudProject, localPath: LOCAL_PATH };

function selectLocal() {
  useMorpheusStore.setState({ currentProject: localProject, currentView: 'project' });
}

function selectCloud() {
  useMorpheusStore.setState({ currentProject: cloudProject, currentView: 'project' });
}

function json(body: unknown, status = 200, extraHeaders: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status, headers: { 'content-type': 'application/json', ...extraHeaders },
  });
}

function deferred<T>() {
  let resolve!: (value: T | PromiseLike<T>) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

// Reuses the paired workspace/authority fixture shape exercised by
// api.checkpointEdits.test.ts. These are test records, with no provider IO.
function workspacePair() {
  return {
    workspace: {
      project: { ...cloudProject, createdAt: '2026-10-08T00:00:00Z', updatedAt: '2026-10-08T00:00:00Z' },
      creativeConcept: null, skeletonPlan: null, scriptText: 'Cloud source',
      entities: [], storyboardFrames: [], timelineFrames: [{ id: 'f_one', sequence: 1 }],
      dialogueBlocks: [], workers: [], messages: [],
      approvalAuthority: { approvalRevision: 1, gates: { timeline: { evidence: { publication_id: 'proof' } } } },
    },
    authority: {
      ownerUserId: 'fixture-owner', approvalRevision: 1, sourceAssets: [], sourceContext: {}, nativeRun: null,
      publications: [{ gate: 'timeline', publicationId: '11111111-1111-4111-8111-111111111111',
        inputRevision: 'input-1', outputRevision: 'output-1', reviewAssets: [] }],
      humanEditPolicies: [{ path_pattern: '^logs/ui_timeline_overrides[.]json$', gate: 'timeline' }],
    },
  };
}

const fetchMock = vi.fn<typeof fetch>();
const socketConstructor = vi.fn(function MockWebSocket() {
  return { readyState: 0, close: vi.fn(), send: vi.fn() };
});
Object.assign(socketConstructor, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 });

beforeEach(() => {
  vi.stubGlobal('crypto', webcrypto);
  vi.stubGlobal('fetch', fetchMock);
  vi.stubGlobal('WebSocket', socketConstructor);
  fetchMock.mockReset().mockRejectedValue(new Error('Unexpected fixture network request'));
  socketConstructor.mockClear();
  localStorage.clear(); sessionStorage.clear();
  resetEditCommandState(); resetApprovalAuthorityState(); resetWorkspaceSourceTracking();
  useMorpheusStore.setState({ ...BASE_STATE, currentProject: null, projects: [], currentView: 'home',
    messages: [], timelineFrames: [], storyboardFrames: [], entities: [], workers: [],
    scriptText: '', openOverlays: [], isObserver: false });
  configureBackendBase('/runtime/' + SHARED_ID);
  setApiAccessToken('fixture-access-token'); setBridgeAccessToken('fixture-access-token');
  setApiShareToken(null);
});

afterEach(() => {
  API.ws.disconnect();
  useMorpheusStore.setState({ ...BASE_STATE, currentProject: null, projects: [], currentView: 'home' });
  setApiAccessToken(null); setApiShareToken(null); setBridgeAccessToken(null);
  resetEditCommandState(); resetApprovalAuthorityState(); resetWorkspaceSourceTracking();
  vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals();
});

async function expectLocalRefusal(action: () => unknown) {
  await expect(Promise.resolve().then(action)).rejects.toBeInstanceOf(LocalProjectSurfaceError);
  expect(fetchMock).not.toHaveBeenCalled();
  expect(socketConstructor).not.toHaveBeenCalled();
}

describe('real project transports with a local selection', () => {
  it.each([
    ['project read', () => API.projects.get(SHARED_ID)],
    ['gateway rename', () => API.projects.update(SHARED_ID, { name: 'Changed locally' })],
    ['gateway delete', () => API.projects.delete(SHARED_ID)],
    ['workspace read and its fallback chain', () => API.workspace.get(SHARED_ID)],
    ['entity reference upload', () => API.entities.uploadImage(SHARED_ID, 'cast_one', new File(['fixture'], 'reference.png', { type: 'image/png' }))],
    ['entity reference removal', () => API.entities.clearImage(SHARED_ID, 'cast_one', 'state_one')],
    ['entity generation', () => API.entities.generateImage(SHARED_ID, 'cast_one')],
    ['graph edit', () => API.graph.updateNode(SHARED_ID, 'cast', 'cast_one', { name: 'Changed locally' })],
    ['timeline regeneration', () => API.timeline.regenerateFrame(SHARED_ID, 'f_one')],
    ['video generation', () => API.video.generate(SHARED_ID)],
    ['worker retry', () => API.workers.retry(SHARED_ID, 'frame_generation')],
    ['project cancel', () => API.workers.cancelAll(SHARED_ID)],
    ['worker-only cancel route', () => API.workers.cancel('cloud-worker-one')],
    ['job-only status route', () => API.video.getJobStatus('cloud-job-one')],
    ['chat turn', () => API.chat.sendMessage(SHARED_ID, { content: 'Develop this scene', mode: 'suggest' })],
    ['conversation creation', () => API.chat.createConversation(SHARED_ID)],
    ['Director start', () => API.productionRuns.startFromProject(SHARED_ID)],
    ['authenticated ZIP download', () => API.storyboard.downloadImagesZip(SHARED_ID)],
    ['authenticated video download', () => API.video.downloadClipsZip(SHARED_ID)],
  ] as const)('blocks %s before any HTTP request', async (_label, action) => {
    selectLocal();
    await expectLocalRefusal(action);
  });

  it('blocks a stale callback for another cloud project while a local folder is selected', async () => {
    selectLocal();
    await expectLocalRefusal(() => API.entities.generateImage('project_01j11111111111111111111111', 'cast_one'));
  });

  it('blocks before automatic runtime rebinding even when the saved base targets another project', async () => {
    configureBackendBase('/runtime/previous-cloud-project');
    selectLocal();
    await expectLocalRefusal(() => API.entities.generateImage(SHARED_ID, 'cast_one'));
    expect(resolveApiRequestUrl('/api/projects')).toBe('/runtime/previous-cloud-project/api/projects');
  });

  it.each([
    ['hero selection', () => API.timeline.selectHeroFrame(SHARED_ID, 'beat_one', 'f_one')],
    ['timeline timing edit', () => API.timeline.updateFrames(SHARED_ID, [{ frameId: 'f_one', duration: 4 }])],
    ['reviewed approval', () => API.workflow.approve(SHARED_ID, 'timeline')],
  ] as const)('blocks %s even with previously valid cloud edit authority', async (_label, action) => {
    selectCloud();
    fetchMock.mockResolvedValue(json(workspacePair()));
    await API.workspace.get(SHARED_ID);
    fetchMock.mockClear();
    selectLocal();
    await expectLocalRefusal(action);
  });

  it.each([
    ['rename', () => bridgeService.updateProject(SHARED_ID, { name: 'Changed locally' })],
    ['delete', () => bridgeService.deleteProject(SHARED_ID)],
    ['cover generation', () => bridgeService.regenerateProjectCover(SHARED_ID)],
    ['cover upload', () => bridgeService.uploadProjectCover(SHARED_ID, new File(['fixture'], 'cover.png', { type: 'image/png' }))],
    ['share creation', () => bridgeService.createShareLink(SHARED_ID)],
    ['share removal', () => bridgeService.revokeShareLink(SHARED_ID, 'share-one')],
    ['notification edit', () => bridgeService.setProjectNotify(SHARED_ID, false)],
    ['bridge cancellation', () => bridgeService.cancelProjectJobsViaBridge(SHARED_ID)],
    ['runtime selection', () => bridgeService.selectProject(SHARED_ID)],
    ['runtime state', () => bridgeService.getBackendState()],
    ['runtime return', () => bridgeService.returnToProjects()],
    ['query-based project lookup', () => bridgeService.getProject(SHARED_ID)],
    ['creation', () => bridgeService.createProject({ name: 'Forbidden local fallback', description: '',
      creationRequestId: '33333333-3333-4333-8333-333333333333', creativityLevel: 'balanced' })],
  ] as const)('preserves the local refusal through bridge %s recovery catches', async (_label, action) => {
    saveLocalFallbackProject(localProject);
    const savedFallback = localStorage.getItem('morpheus-local-projects');
    selectLocal();
    await expectLocalRefusal(action);
    expect(localStorage.getItem('morpheus-local-projects')).toBe(savedFallback);
  });

  it('blocks the direct shared-project bind route', async () => {
    selectLocal();
    await expectLocalRefusal(() => openSharedProject('fixture-share-token'));
  });

  it('does not open a socket or rebind when a nested caller requests cloud events locally', async () => {
    selectLocal();
    // A synchronous refusal or a no-op are both safe for this void API.
    try { API.ws.connect(SHARED_ID); }
    catch (error) { expect(error).toBeInstanceOf(LocalProjectSurfaceError); }
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(socketConstructor).not.toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('does not sign a local media reference through the direct cloud batch endpoint', async () => {
    vi.useFakeTimers();
    selectLocal();
    const resolved = Promise.resolve()
      .then(() => resolveLightboxMediaUrl('/api/projects/' + SHARED_ID + '/file/frames/composed/local-fixture.png'))
      .catch(error => { expect(error).toBeInstanceOf(LocalProjectSurfaceError); return undefined; });
    await vi.advanceTimersByTimeAsync(100);
    const value = await resolved;
    expect(fetchMock).not.toHaveBeenCalled();
    // A retained file URL is available to Electron's verified local resolver.
    if (value) expect(new URL(value, window.location.href).pathname).toContain('/file/frames/composed/local-fixture.png');
  });

  it('bypasses an already cached cloud signed URL when opening the local copy', async () => {
    vi.useFakeTimers();
    selectCloud();
    const source = '/api/projects/' + SHARED_ID + '/file/frames/composed/cached-before-local.png';
    const signed = 'https://fixture-storage.invalid/signed/cached-before-local.png?token=cloud-only';
    fetchMock.mockResolvedValue(json({ items: [{ index: 0, signedUrl: signed, ttlSeconds: 3600, ok: true }] }));
    const cloudRead = resolveLightboxMediaUrl(source);
    await vi.advanceTimersByTimeAsync(20);
    expect(await cloudRead).toBe(signed);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toContain('/media/signed-urls');

    selectLocal();
    expect(await resolveLightboxMediaUrl(source)).toBe(source);
    expect(await resolveLightboxMediaUrl('/runtime/' + SHARED_ID + source + '?access_token=fixture&share_token=fixture'))
      .toBe(source);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('retains account and financial HTTP access without treating them as project operations', async () => {
    selectLocal();
    const payload = { fixture: 'account-owned response' };
    fetchMock.mockImplementation(async () => json(payload));
    await expect(bridgeFetch('/api/profile')).resolves.toEqual(payload);
    await expect(bridgeFetch('/api/economy/balance')).resolves.toEqual(payload);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('allows an explicitly selected cloud card with the exact same canonical ID', async () => {
    selectCloud();
    fetchMock.mockResolvedValue(json({ imageUrl: 'https://fixture.invalid/generated.png' }));
    await expect(API.entities.generateImage(SHARED_ID, 'cast_one'))
      .resolves.toEqual({ imageUrl: 'https://fixture.invalid/generated.png' });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toContain('/api/projects/' + SHARED_ID + '/entities/cast_one/generate');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST');
  });
});

describe('cloud responses that arrive after selecting the local copy', () => {
  it('rejects a JSON body completing after the same canonical project becomes local', async () => {
    selectCloud();
    const body = deferred<unknown>();
    const readingBody = deferred<void>();
    fetchMock.mockResolvedValue({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
      json: () => { readingBody.resolve(undefined); return body.promise; },
    } as Response);
    const outcome = API.projects.get(SHARED_ID).then(value => ({ value }), error => ({ error }));
    await readingBody.promise;
    selectLocal();
    body.resolve(workspacePair().workspace.project);
    expect(await outcome).toEqual({ error: expect.any(LocalProjectSurfaceError) });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(useMorpheusStore.getState().currentProject?.localPath).toBe(LOCAL_PATH);
  });

  it('rejects a bridge body completing after the same canonical project becomes local', async () => {
    selectCloud();
    const body = deferred<unknown>();
    const readingBody = deferred<void>();
    fetchMock.mockResolvedValue({ ok: true, status: 200, headers: new Headers({ 'content-type': 'application/json' }),
      json: () => { readingBody.resolve(undefined); return body.promise; },
    } as Response);
    const beforeBase = resolveApiRequestUrl('/api/projects');
    const outcome = bridgeService.selectProject(SHARED_ID).then(value => ({ value }), error => ({ error }));
    await readingBody.promise;
    selectLocal();
    body.resolve({ projectId: SHARED_ID, apiBaseUrl: '/runtime/late-cloud-binding' });
    expect(await outcome).toEqual({ error: expect.any(LocalProjectSurfaceError) });
    expect(resolveApiRequestUrl('/api/projects')).toBe(beforeBase);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('stops a scheduled recovery retry after switching to a local selection', async () => {
    vi.useFakeTimers();
    selectCloud();
    fetchMock.mockResolvedValue(json({ message: 'temporary unavailable' }, 503, { 'retry-after': '1' }));
    const outcome = API.projects.get(SHARED_ID).then(value => ({ value }), error => ({ error }));
    await vi.advanceTimersByTimeAsync(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    selectLocal();
    await vi.advanceTimersByTimeAsync(1001);
    expect(await outcome).toEqual({ error: expect.any(LocalProjectSurfaceError) });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([undefined, String.raw`C:\AnotherLocalCopy`])(
    'does not hydrate a selected local project from cloud or a different local path (%s)', incomingPath => {
      selectLocal();
      useMorpheusStore.setState({ projects: [localProject], scriptText: 'Local source remains selected' });
      const snapshot = { ...workspacePair().workspace,
        project: { ...cloudProject, name: 'Incoming title', ...(incomingPath ? { localPath: incomingPath } : {}) },
      } as unknown as WorkspaceSnapshot;
      useMorpheusStore.getState().hydrateWorkspace(snapshot);
      expect(useMorpheusStore.getState().currentProject).toEqual(localProject);
      expect(useMorpheusStore.getState().scriptText).toBe('Local source remains selected');
      expect(useMorpheusStore.getState().projects).toEqual([localProject]);
    },
  );

  it.each([undefined, String.raw`C:\AnotherLocalCopy`])(
    'keeps a saved local card intact when a background snapshot from another location arrives (%s)', incomingPath => {
      const otherProject = { ...cloudProject, id: 'project_01j11111111111111111111111', name: 'Other selected project' };
      useMorpheusStore.setState({ currentProject: otherProject, currentView: 'project',
        projects: [localProject, otherProject], scriptText: 'Other project source' });
      const snapshot = { ...workspacePair().workspace,
        project: { ...cloudProject, name: 'Background cloud title', ...(incomingPath ? { localPath: incomingPath } : {}) },
      } as unknown as WorkspaceSnapshot;
      useMorpheusStore.getState().hydrateWorkspace(snapshot);
      expect(useMorpheusStore.getState().projects).toEqual([localProject, otherProject]);
      expect(useMorpheusStore.getState().currentProject).toEqual(otherProject);
      expect(useMorpheusStore.getState().scriptText).toBe('Other project source');
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it('still refreshes a matching cloud card in the background without rebinding the selected workspace', () => {
    const otherProject = { ...cloudProject, id: 'project_01j11111111111111111111111', name: 'Other selected project' };
    useMorpheusStore.setState({ currentProject: otherProject, currentView: 'project',
      projects: [cloudProject, otherProject], scriptText: 'Other project source' });
    const snapshot = { ...workspacePair().workspace,
      project: { ...cloudProject, name: 'Refreshed cloud title' },
    } as unknown as WorkspaceSnapshot;
    useMorpheusStore.getState().hydrateWorkspace(snapshot);
    expect(useMorpheusStore.getState().projects).toEqual([
      { ...cloudProject, name: 'Refreshed cloud title' }, otherProject,
    ]);
    expect(useMorpheusStore.getState().currentProject).toEqual(otherProject);
    expect(useMorpheusStore.getState().scriptText).toBe('Other project source');
  });
});
