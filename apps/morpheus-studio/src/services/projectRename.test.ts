// @vitest-environment jsdom
import { webcrypto } from 'node:crypto';
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest';
import type { Project } from '../types';
import type { ProjectRenameCommand, ProjectRenameResult } from '../types/bridge';

const state = vi.hoisted(() => ({ owner: 'c4f6ab08-3252-4d70-aa7e-49d09c2e82cb' as string | null,
  selected: null as { id: string; localPath?: string } | null }));
const transport = vi.hoisted(() => ({ updateProject: vi.fn(), getProjectCommand: vi.fn(), getProjectMetadata: vi.fn() }));
vi.mock('../lib/clientIdentity', () => ({ getClientUserId: () => state.owner }));
vi.mock('./bridge', () => ({
  bridgeService: transport,
  BridgeRequestError: class extends Error {
    status: number; detail: Record<string, unknown> | null;
    constructor(message: string, status: number, detail: Record<string, unknown> | null) {
      super(message); this.status = status; this.detail = detail;
    }
  },
}));

const ID = 'project_01j00000000000000000000000';
const project = { id: ID, name: 'Observed title', metadataRevision: 7,
  updatedAt: new Date('2026-10-08T00:00:00Z') } as Project;
let commands: typeof import('./projectRename');
let BridgeRequestError: typeof import('./bridge').BridgeRequestError;

function getStorageKeys(): string[] {
  const keys: string[] = [];
  for (let i = 0; i < window.localStorage.length; i++) {
    const k = window.localStorage.key(i);
    if (k) keys.push(k);
  }
  return keys;
}

function result(command: ProjectRenameCommand): ProjectRenameResult {
  return { envelope_schema_version: 1, replayed: false, current_matches_receipt: true,
    receipt: { schema_version: 1, command_id: command.command_id, project_id: ID,
      command_type: 'project.rename', request_sha256: 'a'.repeat(64),
      expected_metadata_revision: command.expected_metadata_revision,
      applied_metadata_revision: command.expected_metadata_revision + 1,
      name: command.name, committed_at: '2026-10-08T12:00:00Z' },
    current: { project_id: ID, name: command.name, metadata_revision: command.expected_metadata_revision + 1,
      updated_at: '2026-10-08T12:00:00Z' } };
}

async function reloadModule() {
  vi.resetModules();
  commands = await import('./projectRename');
  ({ BridgeRequestError } = await import('./bridge'));
  const { configureProjectSurfaceReader } = await import('./projectSurface');
  configureProjectSurfaceReader(() => state.selected);
}

beforeEach(async () => {
  localStorage.clear();
  state.owner = 'c4f6ab08-3252-4d70-aa7e-49d09c2e82cb'; state.selected = null;
  vi.stubGlobal('crypto', webcrypto);
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('Unexpected fixture network')));
  Object.values(transport).forEach(mock => mock.mockReset());
  transport.updateProject.mockImplementation(async (_id, command) => result(command));
  await reloadModule();
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe('observed revision and durable command identity', () => {
  it('persists the exact observed intent before the first write and applies verified metadata only', async () => {
    transport.updateProject.mockImplementation(async (id, command) => {
      expect(id).toBe(ID);
      expect(command).toMatchObject({ expected_metadata_revision: 7, name: 'New title' });
      expect(command.command_id).toMatch(/^[0-9a-f-]{36}$/);
      expect(commands.pendingProjectRename(ID)?.command).toEqual(command);
      return result(command);
    });
    await expect(commands.renameProject(project, '  New title  ')).resolves.toMatchObject({
      id: ID, name: 'New title', metadataRevision: 8,
    });
    expect(transport.getProjectMetadata).not.toHaveBeenCalled(); // Never fetch latest inside a write.
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
    expect(commands.pendingProjectRename(ID)).toBeNull();
  });

  it('coalesces Enter and blur into the same command and HTTP write', async () => {
    const first = commands.renameProject(project, 'New title');
    const second = commands.renameProject(project, 'New title');
    expect(first).toBe(second);
    await Promise.all([first, second]);
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
  });

  it.each([undefined, null, -1, 1.5, Number.MAX_SAFE_INTEGER, '7', true])(
    'refuses an absent or invalid observed revision (%s) without reading or writing', async revision => {
      await expect(Promise.resolve().then(() => commands.renameProject(
        { ...project, metadataRevision: revision } as Project, 'New title',
      ))).rejects.toThrow('Refresh and review');
      expect(transport.updateProject).not.toHaveBeenCalled();
      expect(transport.getProjectMetadata).not.toHaveBeenCalled();
      expect(localStorage.length).toBe(0);
    },
  );

  it('refuses before HTTP if it cannot preserve the command for recovery', async () => {
    vi.spyOn(window.localStorage, 'setItem').mockImplementation(() => { throw new DOMException('quota'); });
    await expect(Promise.resolve().then(() => commands.renameProject(project, 'New title'))).rejects.toThrow('recovery');
    expect(transport.updateProject).not.toHaveBeenCalled();
  });

  it.each(['bad\u0000name', 'bad\ud800name', ' '.repeat(4), 'x'.repeat(257)])(
    'rejects a name the shared contract cannot accept before writing', async name => {
      await expect(Promise.resolve().then(() => commands.renameProject(project, name))).rejects.toBeInstanceOf(Error);
      expect(transport.updateProject).not.toHaveBeenCalled();
    },
  );
});

describe('uncertain outcomes, restart and reconciliation', () => {
  it('recovers after a module restart using the original receipt and current row without another write', async () => {
    transport.updateProject.mockRejectedValue(new TypeError('connection lost after commit'));
    await expect(commands.renameProject(project, 'Accepted earlier')).rejects.toThrow('not yet known');
    const pending = commands.pendingProjectRename(ID)!;
    await reloadModule();
    expect(commands.pendingProjectRename(ID)?.command).toEqual(pending.command);
    transport.getProjectCommand.mockResolvedValue({ envelope_schema_version: 1, receipt: result(pending.command).receipt });
    transport.getProjectMetadata.mockResolvedValue({ ...project, name: 'A later accepted name', metadataRevision: 9 });
    await expect(commands.reconcileProjectRename(ID)).resolves.toMatchObject({ name: 'A later accepted name', metadataRevision: 9 });
    expect(transport.getProjectCommand).toHaveBeenCalledWith(ID, pending.command.command_id);
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
    expect(commands.pendingProjectRename(ID)).toBeNull();
  });

  it('checks a confirmed absence and waits for an explicit retry of the identical command', async () => {
    transport.updateProject.mockRejectedValueOnce(new TypeError('lost response'));
    await expect(commands.renameProject(project, 'New title')).rejects.toThrow();
    const original = commands.pendingProjectRename(ID)!.command;
    transport.getProjectCommand.mockResolvedValue({ envelope_schema_version: 1, receipt: null });
    expect(await commands.reconcileProjectRename(ID)).toBeNull();
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
    expect(commands.pendingProjectRename(ID)?.phase).toBe('retry');
    await commands.retryProjectRename(ID);
    expect(transport.updateProject.mock.calls.map(call => call[1])).toEqual([original, original]);
  });

  it('retains uncertain identity and refuses a different proposal before receipt reconciliation', async () => {
    transport.updateProject.mockRejectedValue(new TypeError('lost response'));
    await expect(commands.renameProject(project, 'First proposed name')).rejects.toThrow();
    const saved = commands.pendingProjectRename(ID);
    await expect(Promise.resolve().then(() => commands.renameProject(
      { ...project, metadataRevision: 99 }, 'Different name',
    ))).rejects.toThrow('not yet known');
    expect(commands.pendingProjectRename(ID)).toEqual(saved);
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
    expect(transport.getProjectMetadata).not.toHaveBeenCalled();
  });

  it('does not accept a receipt for different command inputs or erase the recovery evidence', async () => {
    transport.updateProject.mockRejectedValue(new TypeError('lost response'));
    await expect(commands.renameProject(project, 'New title')).rejects.toThrow();
    const saved = commands.pendingProjectRename(ID)!;
    transport.getProjectCommand.mockResolvedValue({ envelope_schema_version: 1,
      receipt: { ...result(saved.command).receipt, name: 'Someone else’s command' } });
    await expect(commands.reconcileProjectRename(ID)).rejects.toThrow('does not match');
    expect(commands.pendingProjectRename(ID)).toEqual(saved);
    expect(transport.getProjectMetadata).not.toHaveBeenCalled();
  });

  it('does not apply a malformed success body and retains its command as uncertain', async () => {
    transport.updateProject.mockImplementation(async (_id, command) => ({ ...result(command),
      current: { ...result(command).current, metadata_revision: 7 } }));
    await expect(commands.renameProject(project, 'New title')).rejects.toThrow('not yet known');
    expect(commands.pendingProjectRename(ID)?.phase).toBe('uncertain');
  });

  it('preserves another tab’s independent command evidence when one receipt is reconciled', async () => {
    transport.updateProject.mockRejectedValue(new TypeError('lost response'));
    await expect(commands.renameProject(project, 'This tab proposal')).rejects.toThrow();
    const first = commands.pendingProjectRename(ID)!;
    const other = { ...first, command: { ...first.command,
      command_id: '091b5f5b-de8e-46f4-8d11-cad0431db88a', name: 'Other tab proposal' } };
    const prefix = 'morpheus:project-rename:v1:' + state.owner + ':' + encodeURIComponent(ID) + ':';
    window.localStorage.setItem(prefix + other.command.command_id, JSON.stringify(other));
    expect(getStorageKeys().filter(key => key.startsWith(prefix))).toHaveLength(2);
    const selected = commands.pendingProjectRename(ID)!;
    const remaining = selected.command.command_id === first.command.command_id ? other : first;
    transport.getProjectCommand.mockResolvedValue({ envelope_schema_version: 1, receipt: result(selected.command).receipt });
    transport.getProjectMetadata.mockResolvedValue({ ...project, name: 'Later name', metadataRevision: 9 });
    await commands.reconcileProjectRename(ID);
    expect(getStorageKeys().filter(key => key.startsWith(prefix))).toHaveLength(1);
    expect(commands.retainedProjectRenameIntent(ID, selected.command.command_id)?.command).toEqual(selected.command);
    expect(commands.pendingProjectRename(ID)?.command).toEqual(remaining.command);
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
  });

  it.each([
    { name: '   ' }, { name: 'bad\u0000name' }, { name: 'bad\ud800name' },
    { updatedAt: new Date('invalid') }, { updatedAt: 'not a server timestamp' },
  ])('retains the receipt when a newer recalled row has invalid display metadata', async malformed => {
    transport.updateProject.mockRejectedValue(new TypeError('lost response'));
    await expect(commands.renameProject(project, 'New title')).rejects.toThrow();
    const saved = commands.pendingProjectRename(ID)!;
    transport.getProjectCommand.mockResolvedValue({ envelope_schema_version: 1, receipt: result(saved.command).receipt });
    transport.getProjectMetadata.mockResolvedValue({ ...project, metadataRevision: 9, ...malformed });
    await expect(commands.reconcileProjectRename(ID)).rejects.toThrow('could not be verified');
    expect(commands.pendingProjectRename(ID)).toEqual(saved);
  });

  it('notifies the directory about another tab’s journal changes without executing them', () => {
    const listener = vi.fn();
    const unsubscribe = commands.subscribeProjectRenames(listener);
    window.dispatchEvent(new StorageEvent('storage', { key: 'morpheus:project-rename:v1:another-record' }));
    expect(listener).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new StorageEvent('storage', { key: 'unrelated-preference' }));
    expect(listener).toHaveBeenCalledTimes(1);
    unsubscribe();
    window.dispatchEvent(new StorageEvent('storage', { key: null }));
    expect(listener).toHaveBeenCalledTimes(1);
    expect(transport.updateProject).not.toHaveBeenCalled();
    expect(transport.getProjectCommand).not.toHaveBeenCalled();
  });
});

describe('conflict and location/account boundaries', () => {
  it('requires explicit recall/review after a conflict and mints a new command only after a new submission', async () => {
    transport.updateProject.mockRejectedValueOnce(new BridgeRequestError('Conflict', 409, {
      code: 'project_metadata_conflict', outcome_unknown: false, retryable: false, current: { metadata_revision: 8 },
    }));
    await expect(commands.renameProject(project, 'My proposal')).rejects.toThrow('changed elsewhere');
    const oldCommand = commands.pendingProjectRename(ID)!.command;
    expect(transport.getProjectMetadata).not.toHaveBeenCalled();
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
    await expect(Promise.resolve().then(() => commands.retryProjectRename(ID))).rejects.toThrow();
    transport.getProjectMetadata.mockResolvedValue({ ...project, name: 'Other editor title', metadataRevision: 8 });
    const review = await commands.reviewProjectRename(ID);
    expect(review.draft).toBe('My proposal');
    expect(review.project.name).toBe('Other editor title');
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
    expect(review.supersedesCommandId).toBe(oldCommand.command_id);
    expect(commands.retainedProjectRenameIntent(ID, oldCommand.command_id)?.command).toEqual(oldCommand);
    await commands.renameProject(review.project, review.draft, review.supersedesCommandId);
    const nextCommand = transport.updateProject.mock.calls[1][1];
    expect(nextCommand.command_id).not.toBe(oldCommand.command_id);
    expect(nextCommand.expected_metadata_revision).toBe(8);
    await reloadModule();
    expect(commands.pendingProjectRename(ID)).toBeNull();
    expect(commands.retainedProjectRenameIntent(ID, oldCommand.command_id)?.command).toEqual(oldCommand);
    expect(commands.retainedProjectRenameIntent(ID, nextCommand.command_id)).toMatchObject({
      command: nextCommand, supersedes_command_id: oldCommand.command_id,
    });
    expect(nextCommand).not.toHaveProperty('supersedes_command_id');
  });

  it('refuses to replace frozen input under an existing UUID or discard its pending recovery record', async () => {
    transport.updateProject.mockRejectedValueOnce(new TypeError('lost response'));
    await expect(commands.renameProject(project, 'Original proposal')).rejects.toThrow();
    const saved = commands.pendingProjectRename(ID)!;
    const prefix = 'morpheus:project-rename:v1:' + state.owner + ':' + encodeURIComponent(ID) + ':';
    localStorage.setItem(prefix + saved.command.command_id, JSON.stringify({ ...saved, phase: 'retry',
      command: { ...saved.command, name: 'Replaced input' } }));
    await expect(commands.retryProjectRename(ID)).rejects.toThrow();
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
    expect(commands.retainedProjectRenameIntent(ID, saved.command.command_id)?.command).toEqual(saved.command);
    expect(commands.pendingProjectRename(ID)).not.toBeNull();
  });

  it('keeps retained conflict evidence in its original account partition', async () => {
    transport.updateProject.mockRejectedValueOnce(new BridgeRequestError('Conflict', 409, {
      code: 'project_metadata_conflict', outcome_unknown: false, retryable: false,
    }));
    await expect(commands.renameProject(project, 'Original proposal')).rejects.toThrow();
    const saved = commands.pendingProjectRename(ID)!;
    transport.getProjectMetadata.mockResolvedValue({ ...project, metadataRevision: 8 });
    await commands.reviewProjectRename(ID);
    state.owner = '091b5f5b-de8e-46f4-8d11-cad0431db88a';
    expect(commands.retainedProjectRenameIntent(ID, saved.command.command_id)).toBeNull();
    await expect(Promise.resolve().then(() => commands.renameProject(project, 'New proposal', saved.command.command_id)))
      .rejects.toThrow('earlier proposal is missing');
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
  });

  it('blocks both local cards and stale cloud callbacks while a same-ID local copy is selected', async () => {
    const local = { ...project, localPath: 'C:\\MorpheusFixture' };
    await expect(Promise.resolve().then(() => commands.renameProject(local, 'New title'))).rejects.toThrow('Local');
    state.selected = local;
    await expect(Promise.resolve().then(() => commands.renameProject(project, 'New title'))).rejects.toThrow('Local');
    expect(transport.updateProject).not.toHaveBeenCalled();
  });

  it('keeps a late cloud result out of a newly selected same-ID local copy', async () => {
    transport.updateProject.mockImplementation(async (_id, command) => {
      state.selected = { id: ID, localPath: 'C:\\MorpheusFixture' };
      return result(command);
    });
    await expect(commands.renameProject(project, 'New title')).rejects.toThrow('not yet known');
    expect(commands.pendingProjectRename(ID)?.phase).toBe('uncertain');
  });

  it('partitions recovery by account and does not replay a previous account’s saved command', async () => {
    transport.updateProject.mockRejectedValue(new TypeError('lost response'));
    await expect(commands.renameProject(project, 'New title')).rejects.toThrow();
    state.owner = '091b5f5b-de8e-46f4-8d11-cad0431db88a';
    expect(commands.pendingProjectRename(ID)).toBeNull();
    await expect(Promise.resolve().then(() => commands.retryProjectRename(ID))).rejects.toThrow();
    expect(transport.updateProject).toHaveBeenCalledTimes(1);
  });
});
