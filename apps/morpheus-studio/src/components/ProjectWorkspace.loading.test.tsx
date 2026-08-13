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
    legacyTakeoverAvailable: false as boolean | undefined,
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
      connect: vi.fn(),
      disconnect: vi.fn(),
      on: vi.fn(() => vi.fn()),
    },
  },
}));

vi.mock('../services/bridge', () => ({
  bridgeService: {
    listProjects: mocks.bridgeListProjects,
    isAvailable: () => true,
    returnToProjects: vi.fn().mockResolvedValue(null),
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
    mocks.project.legacyTakeoverAvailable = false;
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

  it('shows a free takeover banner for a sealed v5 snapshot', async () => {
    mocks.project.legacyTakeoverAvailable = true;
    mocks.project.storySource = 'legacy_v5';
    mocks.workspaceGet.mockResolvedValue({ project: mocks.project, workers: [] });

    render(<ProjectWorkspace />);

    await act(async () => {
      await Promise.resolve();
    });

    expect(screen.getByTestId('legacy-takeover-banner')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Start free takeover' })).toBeTruthy();

    mocks.project.legacyTakeoverAvailable = false;
    mocks.project.storySource = undefined;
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
