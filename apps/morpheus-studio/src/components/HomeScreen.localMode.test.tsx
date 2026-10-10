/** @vitest-environment jsdom */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { toast } from 'sonner';
import { HomeScreen } from './HomeScreen';
import { useMorpheusStore } from '../store';
import { bridgeService } from '../services';
import type { Project, WorkspaceSnapshot } from '../types';

const mockLocalProjects: Project[] = [{
  id: 'proj_local_123', name: 'Local Cyberpunk Workspace',
  description: 'Direct local project from filesystem', status: 'generating_assets',
  progress: 60, projectScope: 'film', projectScopes: ['film'],
  createdAt: new Date('2026-10-06T00:00:00Z'), updatedAt: new Date('2026-10-06T00:00:00Z'),
  lastOpenedAt: new Date('2026-10-06T00:00:00Z'), localPath: 'scratch/test_local_proj',
}];

vi.mock('../services', () => ({
  bridgeService: {
    isAvailable: () => true, isLocalMode: () => true,
    listProjects: vi.fn().mockImplementation(() => Promise.resolve({
      items: mockLocalProjects, total: mockLocalProjects.length, limit: 16, offset: 0, nextOffset: null,
    })),
    selectProject: vi.fn().mockResolvedValue({ projectId: 'proj_local_123', apiBaseUrl: '' }),
  },
}));
vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() } }));

function installElectron(inspection: unknown, snapshot: unknown) {
  const api = {
    selectDirectory: vi.fn().mockResolvedValue('C:/download/real-project'),
    readProject: vi.fn().mockResolvedValue(inspection),
    getWorkspaceSnapshot: vi.fn().mockResolvedValue(snapshot),
    initProject: vi.fn(),
  };
  window.electronAPI = api as unknown as NonNullable<Window['electronAPI']>;
  return api;
}
const inspection = {
  outcome: 'ok', path: 'C:/download/real-project',
  identity: { projectId: 'existing-canonical', legacyProjectId: 'sw_lg_existing-canonical', format: 'cloud_manifest' },
  display: { name: 'Saved project' }, manifestFile: 'project_manifest.json',
  manifest: { projectId: 'sw_lg_existing-canonical' }, onboarding: null,
};
const snapshot = { project: { ...mockLocalProjects[0], id: 'existing-canonical', localPath: undefined } };

describe('HomeScreen Local File Mode', () => {
  let hydrate: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    vi.mocked(bridgeService.listProjects).mockResolvedValue({
      items: mockLocalProjects, total: mockLocalProjects.length, limit: 16, offset: 0, nextOffset: null,
    });
    sessionStorage.clear();
    localStorage.clear();
    sessionStorage.setItem('morpheus-home-splash-seen', '1');
    useMorpheusStore.setState({ currentProject: null, currentView: 'home', projects: [] });
    hydrate = vi.spyOn(useMorpheusStore.getState(), 'hydrateWorkspace').mockImplementation(() => undefined);
  });
  afterEach(() => {
    cleanup();
    delete window.electronAPI;
    delete (window as unknown as Record<string, unknown>).showDirectoryPicker;
    vi.restoreAllMocks();
    vi.clearAllMocks();
  });

  it('renders the local list without a database error or redundant local mode banner', async () => {
    render(<HomeScreen />);
    await waitFor(() => expect(screen.getAllByText('Local Cyberpunk Workspace').length).toBeGreaterThan(0));
    expect(screen.queryByTestId('local-mode-indicator')).toBeNull();
    expect(screen.queryByText(/Local File Mode Active/i)).toBeNull();
    expect(screen.queryByTestId('home-action-error')).toBeNull();
  });

  it('does not request a hosted cover for a local project', async () => {
    render(<HomeScreen localOnly />);
    await waitFor(() => expect(bridgeService.listProjects).toHaveBeenCalled());
    expect(document.querySelector('img[src*="/bridge/projects/"]')).toBeNull();
  });

  it('keeps the local directory to on-disk project actions', async () => {
    render(<HomeScreen localOnly />);
    expect(await screen.findByRole('button', { name: /open local folder/i })).toBeTruthy();
    expect(screen.getByRole('button', { name: /create local project/i })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /story discovery/i })).toBeNull();
    expect(screen.queryByRole('button', { name: /quick project/i })).toBeNull();
  });

  it('creates a verified local project through Electron IPC', async () => {
    const api = installElectron(inspection, snapshot);
    render(<HomeScreen localOnly />);
    fireEvent.click(await screen.findByRole('button', { name: /create local project/i }));
    fireEvent.change(screen.getByTestId('create-project-name'), { target: { value: 'New local story' } });
    fireEvent.click(screen.getByTestId('create-project-submit'));

    await waitFor(() => expect(api.initProject).toHaveBeenCalledWith(expect.objectContaining({
      targetDir: 'C:/download/real-project', name: 'New local story', scope: 'film', style: 'live_clear',
    })));
    expect(api.readProject).toHaveBeenCalledWith('C:/download/real-project');
    expect(api.getWorkspaceSnapshot).toHaveBeenCalledWith(inspection.path);
    expect(bridgeService.selectProject).not.toHaveBeenCalled();
    expect(useMorpheusStore.getState().currentProject).toMatchObject({
      id: 'existing-canonical', localPath: inspection.path,
    });
  });

  it('opens verified existing identity without initialization or cloud selection', async () => {
    const api = installElectron(inspection, snapshot);
    render(<HomeScreen />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open Local Folder' }, { timeout: 5000 }));
    await waitFor(() => expect(hydrate).toHaveBeenCalledTimes(1));
    expect(api.initProject).not.toHaveBeenCalled();
    expect(bridgeService.selectProject).not.toHaveBeenCalled();
    expect(api.getWorkspaceSnapshot).toHaveBeenCalledWith(inspection.path);
    expect(useMorpheusStore.getState().currentProject).toMatchObject({
      id: 'existing-canonical', name: 'Saved project', localPath: inspection.path,
    });
    expect(hydrate).toHaveBeenCalledWith(expect.objectContaining({
      project: expect.objectContaining({ id: 'existing-canonical', localPath: inspection.path }),
    }));
  });

  it.each(['missing', 'invalid', 'conflict'])('preserves a folder with %s identity', async (outcome) => {
    const api = installElectron({ outcome, path: inspection.path, error: { code: outcome } }, snapshot);
    render(<HomeScreen />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open Local Folder' }, { timeout: 5000 }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(api.initProject).not.toHaveBeenCalled();
    expect(api.getWorkspaceSnapshot).not.toHaveBeenCalled();
    expect(hydrate).not.toHaveBeenCalled();
    expect(useMorpheusStore.getState().currentProject).toBeNull();
  });

  it('rejects a workspace whose ID disagrees with the inspected folder', async () => {
    const api = installElectron(inspection, { project: { ...snapshot.project, id: 'another-project' } });
    render(<HomeScreen />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open Local Folder' }, { timeout: 5000 }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(api.initProject).not.toHaveBeenCalled();
    expect(hydrate).not.toHaveBeenCalled();
    expect(useMorpheusStore.getState().currentProject).toBeNull();
  });

  it('preserves files and selection when the workspace cannot be read', async () => {
    const api = installElectron(inspection, snapshot);
    api.getWorkspaceSnapshot.mockRejectedValue(new Error('Read interrupted'));
    render(<HomeScreen />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open Local Folder' }, { timeout: 5000 }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(api.initProject).not.toHaveBeenCalled();
    expect(hydrate).not.toHaveBeenCalled();
    expect(bridgeService.selectProject).not.toHaveBeenCalled();
  });

  it('requires Electron instead of inventing a browser folder project', async () => {
    const picker = vi.fn();
    (window as unknown as Record<string, unknown>).showDirectoryPicker = picker;
    render(<HomeScreen />);
    await waitFor(() => expect(screen.getAllByText('Local Cyberpunk Workspace').length).toBeGreaterThan(0));
    expect(screen.queryByRole('button', { name: 'Open Local Folder' })).toBeNull();
    expect(picker).not.toHaveBeenCalled();
    expect(hydrate).not.toHaveBeenCalled();
    expect(useMorpheusStore.getState().currentProject).toBeNull();
  });

  it('rejects a cached local card with a mismatched snapshot without cloud fallback', async () => {
    installElectron(inspection, snapshot);
    render(<HomeScreen />);
    await waitFor(() => expect(screen.getAllByText('Local Cyberpunk Workspace').length).toBeGreaterThan(0));
    fireEvent.click(screen.getAllByText('Local Cyberpunk Workspace')[0]);
    await waitFor(() => expect(screen.getByTestId('home-action-error')).toBeTruthy());
    expect(hydrate).not.toHaveBeenCalled();
    expect(bridgeService.selectProject).not.toHaveBeenCalled();
    expect(useMorpheusStore.getState().currentProject).toBeNull();
  });

  it('does not let a late local read failure clear a newer selected project', async () => {
    let rejectRead!: (error: Error) => void;
    const api = installElectron(inspection, snapshot);
    api.getWorkspaceSnapshot.mockImplementation(() => new Promise<WorkspaceSnapshot>((_resolve, reject) => { rejectRead = reject; }));
    render(<HomeScreen />);
    await waitFor(() => expect(screen.getAllByText('Local Cyberpunk Workspace').length).toBeGreaterThan(0));
    fireEvent.click(screen.getAllByText('Local Cyberpunk Workspace')[0]);
    await waitFor(() => expect(api.getWorkspaceSnapshot).toHaveBeenCalled());
    const newer = { ...mockLocalProjects[0], id: 'newer-project', localPath: 'C:/download/newer' };
    act(() => useMorpheusStore.setState({ currentProject: newer, currentView: 'project' }));
    await act(async () => rejectRead(new Error('A read failed late')));
    expect(useMorpheusStore.getState().currentProject).toBe(newer);
    expect(useMorpheusStore.getState().currentView).toBe('project');
    expect(bridgeService.selectProject).not.toHaveBeenCalled();
  });
});
