// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ProjectWorkspace } from './ProjectWorkspace';

const mocks = vi.hoisted(() => {
  const project = {
    id: 'project-comic',
    name: 'comic test',
    status: 'complete',
    progress: 100,
    projectScope: 'comic',
    projectScopes: ['comic'],
    createdAt: new Date('2026-08-12T00:00:00Z'),
    updatedAt: new Date('2026-08-12T00:00:00Z'),
    lastOpenedAt: null,
    storySource: undefined as string | undefined,
    localPath: undefined as string | undefined,
  };
  return {
    project,
    workspaceGet: vi.fn(),
    workerGetStatus: vi.fn(),
    workerGetEvents: vi.fn(),
    bridgeListProjects: vi.fn(),
    showFullErrorToast: vi.fn(),
    hydrateWorkspace: vi.fn(),
    storeAction: vi.fn(),
    wsConnect: vi.fn(),
    wsOn: vi.fn(() => vi.fn()),
    bridgeReturn: vi.fn().mockResolvedValue(null),
  };
});

vi.mock('../store', () => {
  const useMorpheusStore = Object.assign(
    () => ({
      currentProject: mocks.project,
      mobileView: 'chat',
      isTimelineTrayOpen: false,
      workers: [],
      hydrateWorkspace: mocks.hydrateWorkspace,
      setWorkers: mocks.storeAction,
      updateWorkerStatus: mocks.storeAction,
      updateProjectStatus: mocks.storeAction,
      updateProjectProgress: mocks.storeAction,
      uploadEntityImage: mocks.storeAction,
      updateFrameImage: mocks.storeAction,
      addMessage: mocks.storeAction,
      selectProject: mocks.storeAction,
      setCurrentView: mocks.storeAction,
      updateFrameQcStatus: mocks.storeAction,
    }),
    { getState: () => ({ currentProject: mocks.project }) },
  );
  return { useMorpheusStore };
});

vi.mock('../hooks/useWindowSize', () => ({
  useWindowSize: () => ({ isMobile: false }),
}));

vi.mock('../services/api', () => ({
  default: {
    workspace: { get: mocks.workspaceGet },
    workers: {
      getStatus: mocks.workerGetStatus,
      getEvents: mocks.workerGetEvents,
    },
    ws: {
      connect: mocks.wsConnect,
      disconnect: vi.fn(),
      on: mocks.wsOn,
    },
  },
}));

vi.mock('../services/bridge', () => ({
  bridgeService: {
    listProjects: mocks.bridgeListProjects,
    isAvailable: () => true,
    returnToProjects: mocks.bridgeReturn,
  },
}));

vi.mock('../lib/errorToast', () => ({
  showFullErrorToast: mocks.showFullErrorToast,
}));

vi.mock('./LoadingScreen', () => ({
  LoadingScreen: ({
    statusNote,
    onBack,
    backLabel,
  }: {
    statusNote?: { title?: string; detail?: string };
    onBack?: () => void;
    backLabel?: string;
  }) => (
    <div>
      {statusNote?.title} {statusNote?.detail}
      {onBack ? (
        <button type="button" onClick={onBack}>
          {backLabel || 'Back'}
        </button>
      ) : null}
    </div>
  ),
}));

vi.mock('./DetailPanel', () => ({ DetailPanel: () => <div>detail</div> }));
vi.mock('./AgentChat', () => ({ AgentChat: () => <div>chat</div> }));
vi.mock('./TimelineBar', () => ({ TimelineBar: () => <div>timeline</div> }));
vi.mock('./ComicPageStrip', () => ({ ComicPageStrip: () => <div>pages</div> }));
vi.mock('./MobileAgentChat', () => ({ MobileAgentChat: () => <div>mobile chat</div> }));
vi.mock('./MobileTimelineTray', () => ({ MobileTimelineTray: () => <div>mobile timeline</div> }));
vi.mock('./MobileDetailView', () => ({ MobileDetailView: () => <div>mobile detail</div> }));

describe('ProjectWorkspace initial hydration', () => {
  let requestSignal: AbortSignal | undefined;

  beforeEach(() => {
    vi.useFakeTimers();
    requestSignal = undefined;
    mocks.workspaceGet.mockImplementation((_projectId: string, signal?: AbortSignal) => {
      requestSignal = signal;
      return new Promise((_resolve, reject) => {
        signal?.addEventListener(
          'abort',
          () => reject(new DOMException('aborted', 'AbortError')),
          { once: true },
        );
      });
    });
    mocks.workerGetStatus.mockResolvedValue([]);
    mocks.workerGetEvents.mockResolvedValue({ supported: false, items: [] });
    mocks.bridgeListProjects.mockResolvedValue({
      items: [mocks.project],
      total: 1,
      limit: 16,
      offset: 0,
      nextOffset: null,
    });
    mocks.showFullErrorToast.mockReturnValue('Workspace fetch timed out after 75s');
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.useRealTimers();
    mocks.project.storySource = undefined;
  });

  it('aborts a timed-out request and leaves a stable recoverable error surface', async () => {
    render(<ProjectWorkspace />);

    expect(screen.getByText(/Opening comic test/)).toBeTruthy();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(75_001);
    });

    expect(requestSignal?.aborted).toBe(true);
    expect(screen.getByText("Couldn't open comic test")).toBeTruthy();
    expect(screen.getByText('Workspace fetch timed out after 75s')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(1);

    // A polling tick or pending trailing refresh must not reset the error
    // screen back to the loader before the user explicitly retries.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Couldn't open comic test")).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(2);
    expect(screen.getByText(/Opening comic test/)).toBeTruthy();
  });

  it('bounds the status fallback without hiding the retry surface', async () => {
    let fallbackSignal: AbortSignal | undefined;
    mocks.bridgeListProjects.mockImplementation((options?: { signal?: AbortSignal }) => {
      fallbackSignal = options?.signal;
      return new Promise((_resolve, reject) => {
        options?.signal?.addEventListener(
          'abort',
          () => reject(new DOMException('aborted', 'AbortError')),
          { once: true },
        );
      });
    });

    render(<ProjectWorkspace />);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(75_001);
    });
    expect(screen.getByText("Couldn't open comic test")).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    expect(fallbackSignal?.aborted).toBe(false);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(8_000);
    });
    expect(fallbackSignal?.aborted).toBe(true);
    expect(screen.getByText("Couldn't open comic test")).toBeTruthy();
  });

  it('sends Back on the opening splash to the project directory, not history', async () => {
    render(<ProjectWorkspace />);

    expect(screen.getByText(/Opening comic test/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Back to projects' }));

    expect(mocks.storeAction).toHaveBeenCalledWith(null);
    expect(mocks.storeAction).toHaveBeenCalledWith('home');
  });

  it('hydrates from the workspace worker payload without a duplicate worker request', async () => {
    const snapshot = { project: mocks.project, workers: [{ id: 'export', status: 'complete' }] };
    mocks.workspaceGet.mockResolvedValue(snapshot);
    mocks.workerGetStatus.mockImplementation(() => new Promise(() => undefined));

    render(<ProjectWorkspace />);

    await act(async () => {
      await Promise.resolve();
    });

    expect(mocks.hydrateWorkspace).toHaveBeenCalledWith(snapshot);
    expect(mocks.workerGetStatus).not.toHaveBeenCalled();
    expect(screen.getByText('detail')).toBeTruthy();
  });

  it('surfaces an exhausted gateway timeout without multiplying it through retries', async () => {
    mocks.workspaceGet.mockRejectedValue(new Error('Request failed with status 504'));
    mocks.showFullErrorToast.mockReturnValue('Request failed with status 504');

    render(<ProjectWorkspace />);

    await act(async () => {
      await Promise.resolve();
    });

    expect(mocks.workspaceGet).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Couldn't open comic test")).toBeTruthy();
    expect(screen.getByText('Request failed with status 504')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  });
});

describe('ProjectWorkspace local recall isolation', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    mocks.project.localPath = 'C:/projects/saved-comic';
    mocks.workerGetEvents.mockResolvedValue({ supported: false, items: [] });
    mocks.showFullErrorToast.mockImplementation((_title: string, error: unknown) => error instanceof Error ? error.message : String(error));
  });
  afterEach(() => {
    cleanup();
    delete window.electronAPI;
    mocks.project.localPath = undefined;
    vi.clearAllMocks();
    vi.useRealTimers();
  });

  function localReader(value: unknown) {
    const reader = vi.fn().mockResolvedValue(value);
    window.electronAPI = { getWorkspaceSnapshot: reader } as unknown as NonNullable<Window['electronAPI']>;
    return reader;
  }

  it('hydrates the exact local project without cloud reads or subscriptions', async () => {
    const snapshot = { project: { ...mocks.project, localPath: undefined }, workers: [] };
    const reader = localReader(snapshot);
    render(<ProjectWorkspace />);
    await act(async () => { await Promise.resolve(); });
    expect(reader).toHaveBeenCalledWith('C:/projects/saved-comic');
    expect(mocks.hydrateWorkspace).toHaveBeenCalledWith({
      ...snapshot, project: { ...snapshot.project, localPath: 'C:/projects/saved-comic' },
    });
    expect(mocks.workspaceGet).not.toHaveBeenCalled();
    expect(mocks.workerGetEvents).not.toHaveBeenCalled();
    expect(mocks.bridgeListProjects).not.toHaveBeenCalled();
    expect(mocks.wsConnect).not.toHaveBeenCalled();
    expect(mocks.wsOn).not.toHaveBeenCalled();
  });

  it('rejects a wrong local snapshot and offers recovery without cloud fallback', async () => {
    localReader({ project: { ...mocks.project, id: 'wrong-project' }, workers: [] });
    render(<ProjectWorkspace />);
    await act(async () => { await Promise.resolve(); });
    expect(mocks.hydrateWorkspace).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    expect(mocks.workspaceGet).not.toHaveBeenCalled();
    expect(mocks.bridgeListProjects).not.toHaveBeenCalled();
  });

  it('does not hydrate a pending read after the same ID is selected from a different folder', async () => {
    let resolveRead!: (value: unknown) => void;
    const reader = localReader(null);
    reader.mockImplementationOnce(() => new Promise((resolve) => { resolveRead = resolve; }));
    render(<ProjectWorkspace />);
    mocks.project.localPath = 'C:/projects/other-copy';
    await act(async () => { resolveRead({ project: { ...mocks.project, localPath: undefined }, workers: [] }); });
    expect(mocks.hydrateWorkspace).not.toHaveBeenCalled();
    expect(mocks.workspaceGet).not.toHaveBeenCalled();
  });

  it('times out a hanging local reader without opening a cloud runtime', async () => {
    const reader = localReader(null);
    reader.mockImplementation(() => new Promise(() => undefined));
    render(<ProjectWorkspace />);
    await act(async () => { await vi.advanceTimersByTimeAsync(75_001); });
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
    expect(mocks.bridgeListProjects).not.toHaveBeenCalled();
    expect(mocks.workspaceGet).not.toHaveBeenCalled();
  });

  it('leaves a local workspace without changing the cloud runtime selection', () => {
    localReader(new Promise(() => undefined));
    render(<ProjectWorkspace />);
    fireEvent.click(screen.getByRole('button', { name: 'Back to projects' }));
    expect(mocks.storeAction).toHaveBeenCalledWith(null);
    expect(mocks.storeAction).toHaveBeenCalledWith('home');
    expect(mocks.bridgeReturn).not.toHaveBeenCalled();
  });
});
