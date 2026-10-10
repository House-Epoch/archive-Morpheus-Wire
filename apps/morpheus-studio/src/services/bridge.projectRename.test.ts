// @vitest-environment jsdom
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest';
import { bridgeService, BridgeRequestError, saveLocalFallbackProject, setBridgeAccessToken } from './bridge';
import { configureProjectSurfaceReader, setLocalOnlyProjectSurface } from './projectSurface';
import type { ProjectRenameCommand } from '../types/bridge';
import type { Project } from '../types';

const ID = 'project_01j00000000000000000000000';
const command: ProjectRenameCommand = {
  command_id: '424d6c81-5ec2-4fce-a8b7-ce2c3dfd8185', expected_metadata_revision: 7, name: 'New title',
};
const fetchMock = vi.fn<typeof fetch>();
function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}
beforeEach(() => {
  localStorage.clear();
  configureProjectSurfaceReader(() => null);
  setLocalOnlyProjectSurface(false);
  setBridgeAccessToken('fixture-user-session');
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => { setBridgeAccessToken(null); setLocalOnlyProjectSurface(false); bridgeService.setLocalMode(false); vi.unstubAllGlobals(); });

describe('actual bridge metadata transports', () => {
  it('lists only local Electron projects without sending a cloud request in local-only mode', async () => {
    const listLocalProjects = vi.fn().mockResolvedValue([
      { id: 'disk-project', name: 'Disk Project', createdAt: '2026-10-08T00:00:00Z', updatedAt: '2026-10-09T00:00:00Z' },
    ]);
    window.electronAPI = { isElectron: true, listLocalProjects } as unknown as NonNullable<Window['electronAPI']>;
    bridgeService.setLocalMode(true);
    setLocalOnlyProjectSurface(true);

    const page = await bridgeService.listProjects({ limit: 10 });

    expect(page.items.map(project => project.id)).toEqual(['disk-project']);
    expect(listLocalProjects).toHaveBeenCalledOnce();
    expect(fetchMock).not.toHaveBeenCalled();
    delete window.electronAPI;
  });

  it('sends the stable command envelope and preserves the shared response', async () => {
    const response = { envelope_schema_version: 1, replayed: true, fixture: 'server envelope' };
    fetchMock.mockResolvedValue(json(response));
    expect(await bridgeService.updateProject(ID, command)).toEqual(response);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain('/bridge/projects/' + ID);
    expect(init?.method).toBe('PATCH');
    expect(JSON.parse(String(init?.body))).toEqual(command);
  });

  it('does not silently retry a mutation on 503 and preserves structured uncertainty', async () => {
    const detail = { code: 'project_record_service_unavailable', message: 'Shared records unavailable.',
      action: 'retry_same_command', retryable: true, outcome_unknown: true, command_id: command.command_id };
    fetchMock.mockResolvedValue(json({ detail }, 503));
    await expect(bridgeService.updateProject(ID, command)).rejects.toMatchObject({
      status: 503, detail,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('reads the owned command receipt without a PATCH', async () => {
    fetchMock.mockResolvedValue(json({ envelope_schema_version: 1, receipt: null }));
    expect(await bridgeService.getProjectCommand(ID, command.command_id)).toEqual({ envelope_schema_version: 1, receipt: null });
    expect(String(fetchMock.mock.calls[0][0])).toContain('/commands/' + command.command_id);
    expect(fetchMock.mock.calls[0][1]?.method ?? 'GET').toBe('GET');
  });

  it('keeps canonical metadata review separate from cached/local fallback on a failed read', async () => {
    saveLocalFallbackProject({ id: ID, name: 'Cached title', metadataRevision: 1 } as Project);
    fetchMock.mockResolvedValue(json({ detail: 'Unavailable' }, 500));
    await expect(bridgeService.getProjectMetadata(ID)).rejects.toBeInstanceOf(BridgeRequestError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([undefined, null, '7', -1])('does not manufacture revision zero for an unversioned canonical row (%s)', async revision => {
    fetchMock.mockResolvedValue(json({ items: [{ id: ID, name: 'Canonical title', metadataRevision: revision,
      updatedAt: '2026-10-08T12:00:00Z' }] }));
    await expect(bridgeService.getProjectMetadata(ID)).rejects.toThrow('could not be verified');
  });

  it('returns the exact safe canonical revision observed in the row', async () => {
    fetchMock.mockResolvedValue(json({ items: [{ id: ID, name: 'Canonical title', metadataRevision: 7,
      updatedAt: '2026-10-08T12:00:00Z' }] }));
    expect((await bridgeService.getProjectMetadata(ID))?.metadataRevision).toBe(7);
  });

  it.each([
    { name: '' }, { name: ' leading space' }, { name: 'bad\u0000name' }, { name: 'x'.repeat(257) },
    { updatedAt: null }, { updatedAt: '2026-02-31T12:00:00Z' }, { updatedAt: '2026-10-08T12:00:00' },
  ])('rejects malformed canonical name/timestamp before converting it for reconciliation', async invalid => {
    fetchMock.mockResolvedValue(json({ items: [{ id: ID, name: 'Canonical title', metadataRevision: 9,
      updatedAt: '2026-10-08T12:00:00Z', ...invalid }] }));
    await expect(bridgeService.getProjectMetadata(ID)).rejects.toThrow('could not be verified');
  });

  it('rejects duplicate rows for the requested canonical identity', async () => {
    const row = { id: ID, name: 'Canonical title', metadataRevision: 9, updatedAt: '2026-10-08T12:00:00Z' };
    fetchMock.mockResolvedValue(json({ items: [row, { ...row }] }));
    await expect(bridgeService.getProjectMetadata(ID)).rejects.toThrow('could not be verified');
  });
});
