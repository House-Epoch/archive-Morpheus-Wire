// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
vi.mock('./components/Navigation', () => ({ Navigation: () => null }));
vi.mock('./components/HomeScreen', () => ({ HomeScreen: () => <div data-testid="directory" /> }));
vi.mock('./components/ProjectWorkspace', () => ({ ProjectWorkspace: () => <div data-testid="workspace" /> }));
vi.mock('./components/OnboardingWizard', () => ({ OnboardingWizard: () => <div data-testid="onboarding" /> }));
vi.mock('./components/GrainOverlay', () => ({ GrainOverlay: () => null }));
import { StudioRuntime } from './App';
import { bridgeService } from './services';
import { useMorpheusStore } from './store';
import type { Project } from './types';
import type { AuthViewerState } from './types/auth';

const BASE_STATE = useMorpheusStore.getState();
const ID = 'project_shared_copy';
const project = { id: ID, name: 'Saved project', description: '', status: 'timeline_review',
  createdAt: new Date('2026-10-08T00:00:00Z'), updatedAt: new Date('2026-10-08T00:00:00Z'),
  progress: 60 } as Project;
const localProject = { ...project, localPath: 'C:/fixtures/saved-project' };
const viewer = { allowed: true, email: 'fixture@example.invalid', role: 'user' } as AuthViewerState;
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(done => { resolve = done; });
  return { promise, resolve };
}
const page = { items: [project], total: 1, limit: 16, offset: 0, nextOffset: null };
function mount() {
  return render(<StudioRuntime viewer={viewer} profile={null} onOpenAdminConsole={() => {}}
    onOpenLanding={() => {}} onOpenNewsMore={() => {}} onOpenProfile={() => {}} onSignOut={() => {}} />);
}
beforeEach(() => {
  localStorage.clear(); sessionStorage.clear();
  window.history.replaceState({}, '', '/?surface=studio');
  useMorpheusStore.setState({ ...BASE_STATE, currentView: 'home', currentProject: null,
    projects: [], openOverlays: [], isExportWizardOpen: false,
    billing: { ...BASE_STATE.billing, open: false } });
  vi.spyOn(bridgeService, 'isAvailable').mockReturnValue(true);
  vi.spyOn(bridgeService, 'getBackendState').mockResolvedValue({ currentProjectId: null } as never);
  vi.spyOn(bridgeService, 'listProjects').mockResolvedValue(page);
  vi.spyOn(bridgeService, 'getProject').mockResolvedValue(project);
  vi.spyOn(bridgeService, 'selectProject').mockImplementation(async () => {
    vi.mocked(bridgeService.getBackendState).mockResolvedValue({ currentProjectId: ID } as never);
    return { projectId: ID, apiBaseUrl: '/runtime/' + ID } as never;
  });
  vi.spyOn(bridgeService, 'returnToProjects').mockResolvedValue({} as never);
});
afterEach(() => {
  cleanup();
  useMorpheusStore.setState({ ...BASE_STATE, currentProject: null, projects: [], currentView: 'home' });
  vi.restoreAllMocks();
  window.history.replaceState({}, '', '/');
});
describe('Studio runtime selection authority', () => {
  it('discards pending cloud startup reconciliation after the same project is opened locally', async () => {
    const pending = deferred<typeof page>();
    vi.mocked(bridgeService.listProjects).mockReturnValue(pending.promise);
    mount();
    await waitFor(() => expect(bridgeService.listProjects).toHaveBeenCalledOnce());
    act(() => useMorpheusStore.setState({ currentProject: localProject, currentView: 'project', projects: [localProject] }));
    // Flush the cold React.lazy module while the cloud lookup remains unresolved.
    await act(async () => { await vi.dynamicImportSettled(); });
    await screen.findByTestId('workspace');
    await act(async () => { pending.resolve(page); await pending.promise; });
    expect(useMorpheusStore.getState().currentProject).toEqual(localProject);
    expect(useMorpheusStore.getState().projects).toEqual([localProject]);
    expect(bridgeService.selectProject).not.toHaveBeenCalled();
    expect(bridgeService.returnToProjects).not.toHaveBeenCalled();
    expect(new URL(window.location.href).searchParams.has('project')).toBe(false);
  });

  it('still opens an explicitly linked cloud project and retains its URL', async () => {
    window.history.replaceState({}, '', '/?surface=studio&project=' + ID);
    mount();
    await screen.findByTestId('workspace');
    await waitFor(() => expect(useMorpheusStore.getState().currentProject?.id).toBe(ID));
    expect(useMorpheusStore.getState().currentProject?.localPath).toBeUndefined();
    expect(bridgeService.selectProject).toHaveBeenCalledWith(ID);
    expect(new URL(window.location.href).searchParams.get('project')).toBe(ID);
    expect(useMorpheusStore.getState().currentView).toBe('project');
  });

  it('ignores a late explicit cloud lookup when a local folder became the selected surface', async () => {
    window.history.replaceState({}, '', '/?surface=studio&project=' + ID);
    vi.mocked(bridgeService.listProjects).mockResolvedValue({ ...page, items: [], total: 0 });
    const pending = deferred<Project | null>();
    vi.mocked(bridgeService.getProject).mockReturnValue(pending.promise);
    mount();
    await waitFor(() => expect(bridgeService.getProject).toHaveBeenCalledWith(ID));
    act(() => useMorpheusStore.setState({ currentProject: localProject, currentView: 'project', projects: [localProject] }));
    await act(async () => { pending.resolve(project); await pending.promise; });
    expect(useMorpheusStore.getState().currentProject).toEqual(localProject);
    expect(bridgeService.selectProject).not.toHaveBeenCalled();
    expect(new URL(window.location.href).searchParams.has('project')).toBe(false);
  });

  it('leaves a local workspace through the directory without rebinding a cloud history entry', async () => {
    mount();
    await waitFor(() => expect(useMorpheusStore.getState().projects).toHaveLength(1));
    act(() => useMorpheusStore.setState({ currentProject: localProject, currentView: 'project', projects: [localProject] }));
    await screen.findByTestId('workspace');
    vi.mocked(bridgeService.getProject).mockClear();
    vi.mocked(bridgeService.selectProject).mockClear();
    act(() => {
      window.history.replaceState({ morpheusStudioView: 'project', morpheusProjectId: ID }, '', '/?surface=studio&project=' + ID);
      window.dispatchEvent(new PopStateEvent('popstate', { state: window.history.state }));
    });
    await screen.findByTestId('directory');
    expect(useMorpheusStore.getState().currentProject).toBeNull();
    expect(bridgeService.getProject).not.toHaveBeenCalled();
    expect(bridgeService.selectProject).not.toHaveBeenCalled();
    expect(bridgeService.returnToProjects).not.toHaveBeenCalled();
    expect(new URL(window.location.href).searchParams.has('project')).toBe(false);
  });
});
