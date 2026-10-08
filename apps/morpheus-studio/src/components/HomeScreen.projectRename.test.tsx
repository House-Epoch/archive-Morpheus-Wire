// @vitest-environment jsdom
import { webcrypto } from 'node:crypto';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { HomeScreen } from './HomeScreen';
import { bridgeService, BridgeRequestError } from '../services/bridge';
import { useMorpheusStore } from '../store';
import { setClientUserId } from '../lib/clientIdentity';
import type { Project } from '../types';
import type { ProjectRenameCommand, ProjectRenameResult } from '../types/bridge';

vi.mock('./HomeNewsStrip', () => ({ HomeNewsStrip: () => null }));
vi.mock('./MediaImage', () => ({ MediaImage: () => null }));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() } }));

const BASE = useMorpheusStore.getState();
const ID = 'project_01j00000000000000000000000';
const project = { id: ID, name: 'Observed title', metadataRevision: 7, description: '', status: 'draft',
  progress: 0, projectScope: 'film', projectScopes: ['film'], creativityLevel: 'balanced', beatBudget: 'auto',
  generationMode: 'assisted', createdAt: new Date('2026-10-08T00:00:00Z'), updatedAt: new Date('2026-10-08T00:00:00Z'),
} as Project;

function accepted(command: ProjectRenameCommand): ProjectRenameResult {
  return { envelope_schema_version: 1, replayed: false, current_matches_receipt: true,
    receipt: { schema_version: 1, command_id: command.command_id, project_id: ID, command_type: 'project.rename',
      request_sha256: 'a'.repeat(64), expected_metadata_revision: command.expected_metadata_revision,
      applied_metadata_revision: command.expected_metadata_revision + 1, name: command.name,
      committed_at: '2026-10-08T12:00:00Z' },
    current: { project_id: ID, name: command.name, metadata_revision: command.expected_metadata_revision + 1,
      updated_at: '2026-10-08T12:00:00Z' } };
}
function page(items = [project]) { return { items, total: items.length, offset: 0, limit: 16, nextOffset: null }; }
async function openRename() {
  const grid = await screen.findByTestId('home-project-page-grid');
  fireEvent.click(screen.getByTestId('home-manage-projects-toggle'));
  fireEvent.click(within(grid).getByRole('button', { name: 'Edit name' }));
  return { grid, input: grid.querySelector('.directory-project-card-rename-input') as HTMLInputElement };
}
function propose(input: HTMLInputElement, name = 'Proposed title') {
  fireEvent.change(input, { target: { value: name } });
  fireEvent.keyDown(input, { key: 'Enter' });
}
beforeEach(() => {
  localStorage.clear(); sessionStorage.clear(); sessionStorage.setItem('morpheus-home-splash-seen', '1');
  vi.stubGlobal('crypto', webcrypto);
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('Unexpected test network')));
  setClientUserId('c4f6ab08-3252-4d70-aa7e-49d09c2e82cb');
  useMorpheusStore.setState({ ...BASE, currentProject: null, currentView: 'home', projects: [project] });
  vi.spyOn(bridgeService, 'isAvailable').mockReturnValue(true);
  vi.spyOn(bridgeService, 'isLocalMode').mockReturnValue(false);
  vi.spyOn(bridgeService, 'listProjects').mockResolvedValue(page());
  vi.spyOn(bridgeService, 'updateProject').mockImplementation(async (_id, command) => accepted(command));
  vi.spyOn(bridgeService, 'getProjectCommand').mockResolvedValue({ envelope_schema_version: 1, receipt: null });
  vi.spyOn(bridgeService, 'getProjectMetadata').mockResolvedValue({ ...project, name: 'Other editor title', metadataRevision: 8 });
});
afterEach(() => {
  cleanup(); setClientUserId(null); useMorpheusStore.setState({ ...BASE, currentProject: null });
  vi.restoreAllMocks(); vi.unstubAllGlobals();
});

describe('directory rename is an observed metadata command', () => {
  it('retains the observed display name until a verified response and prevents an older workspace from undoing it', async () => {
    let finish!: (value: ProjectRenameResult) => void;
    vi.mocked(bridgeService.updateProject).mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    render(<HomeScreen />);
    const { grid, input } = await openRename();
    propose(input);
    await waitFor(() => expect(bridgeService.updateProject).toHaveBeenCalledTimes(1));
    expect(within(grid).getByText('Observed title')).toBeTruthy();
    expect(within(grid).queryByText('Proposed title')).toBeNull();
    const command = vi.mocked(bridgeService.updateProject).mock.calls[0][1];
    expect(command.expected_metadata_revision).toBe(7);
    await act(async () => finish(accepted(command)));
    expect(within(grid).getByText('Proposed title')).toBeTruthy();
    expect(useMorpheusStore.getState().projects[0]).toMatchObject({ name: 'Proposed title', metadataRevision: 8 });
    act(() => useMorpheusStore.getState().setProjects([{ ...project, progress: 55 }]));
    expect(useMorpheusStore.getState().projects[0]).toMatchObject({ name: 'Proposed title', metadataRevision: 8, progress: 55 });
  });

  it('makes an unknown result checkable and retries only the saved UUID and revision after confirmed absence', async () => {
    vi.mocked(bridgeService.updateProject).mockRejectedValueOnce(new TypeError('lost response'));
    render(<HomeScreen />);
    const { grid, input } = await openRename();
    propose(input);
    const check = await within(grid).findByRole('button', { name: 'Check rename' });
    await waitFor(() => expect(bridgeService.updateProject).toHaveBeenCalledTimes(1));
    const command = vi.mocked(bridgeService.updateProject).mock.calls[0][1];
    fireEvent.click(check);
    const retry = await within(grid).findByRole('button', { name: 'Retry rename' });
    expect(bridgeService.updateProject).toHaveBeenCalledTimes(1);
    expect(bridgeService.getProjectCommand).toHaveBeenCalledWith(ID, command.command_id);
    fireEvent.click(retry);
    await waitFor(() => expect(within(grid).getByText('Proposed title')).toBeTruthy());
    expect(vi.mocked(bridgeService.updateProject).mock.calls.map(call => call[1])).toEqual([command, command]);
  });

  it('does not auto-rebase a conflict and requires review plus a new submission', async () => {
    vi.mocked(bridgeService.updateProject).mockRejectedValueOnce(new BridgeRequestError('Conflict', 409, {
      code: 'project_metadata_conflict', outcome_unknown: false, retryable: false,
    }));
    render(<HomeScreen />);
    const { grid, input } = await openRename();
    propose(input);
    const review = await within(grid).findByRole('button', { name: 'Review name' });
    expect(bridgeService.updateProject).toHaveBeenCalledTimes(1);
    expect(bridgeService.getProjectMetadata).not.toHaveBeenCalled();
    const oldCommand = vi.mocked(bridgeService.updateProject).mock.calls[0][1];
    fireEvent.click(review);
    await waitFor(() => expect(grid.querySelector('.directory-project-card-rename-input')).toBeTruthy());
    const reviewedInput = grid.querySelector('.directory-project-card-rename-input') as HTMLInputElement;
    expect(reviewedInput.value).toBe('Proposed title');
    expect(bridgeService.updateProject).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(reviewedInput, { key: 'Enter' });
    await waitFor(() => expect(bridgeService.updateProject).toHaveBeenCalledTimes(2));
    const next = vi.mocked(bridgeService.updateProject).mock.calls[1][1];
    expect(next.command_id).not.toBe(oldCommand.command_id);
    expect(next.expected_metadata_revision).toBe(8);
    const { retainedProjectRenameIntent } = await import('../services/projectRename');
    expect(retainedProjectRenameIntent(ID, oldCommand.command_id)?.command).toEqual(oldCommand);
    expect(retainedProjectRenameIntent(ID, next.command_id)?.supersedes_command_id).toBe(oldCommand.command_id);
  });

  it('keeps a valid canonical local card outside the cloud rename controls', async () => {
    vi.mocked(bridgeService.listProjects).mockResolvedValue(page([{ ...project, localPath: 'C:\\MorpheusFixture' }]));
    render(<HomeScreen />);
    const grid = await screen.findByTestId('home-project-page-grid');
    fireEvent.click(screen.getByTestId('home-manage-projects-toggle'));
    expect(within(grid).queryByRole('button', { name: 'Edit name' })).toBeNull();
    expect(bridgeService.updateProject).not.toHaveBeenCalled();
  });
});
