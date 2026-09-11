// @vitest-environment jsdom
//
// Live 2026-09-01 (reliability_proof_0901…): script_generation completed at
// 22:58:37Z and user_projects flipped to script_review, but the ProgressButton
// kept rendering "Scripting in progress" for more than two minutes until a
// manual reload. The completed worker row reached the studio within the
// socket's 2 s worker cadence; nothing turned it into a workspace read, and
// the only reads in that window were the 30 s socket-era poll. This covers
// the transition: worker completion -> immediate gate read -> keep reading at
// the stage cadence until the status leaves the wave -> back to 30 s.
import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  workspaceGet: vi.fn(),
  workerGetStatus: vi.fn(),
  workerGetEvents: vi.fn(),
  wsHandlers: new Map<string, (data: unknown) => void>(),
}));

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
      on: vi.fn((event: string, handler: (data: unknown) => void) => {
        mocks.wsHandlers.set(event, handler);
        return () => {
          mocks.wsHandlers.delete(event);
        };
      }),
    },
  },
}));

vi.mock('../services/bridge', () => ({
  bridgeService: {
    listProjects: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 16, offset: 0, nextOffset: null }),
    isAvailable: () => false,
    returnToProjects: vi.fn().mockResolvedValue(null),
  },
}));

vi.mock('../lib/errorToast', () => ({
  showFullErrorToast: vi.fn(() => 'toast'),
}));

vi.mock('./PageLoader', () => ({
  PageLoader: ({ title }: { title?: string }) => <div>{title || 'loading'}</div>,
}));
vi.mock('./DetailPanel', () => ({ DetailPanel: () => <div>detail</div> }));
vi.mock('./AgentChat', () => ({ AgentChat: () => <div>chat</div> }));
vi.mock('./TimelineBar', () => ({ TimelineBar: () => <div>timeline</div> }));
vi.mock('./ComicPageStrip', () => ({ ComicPageStrip: () => <div>pages</div> }));
vi.mock('./MobileAgentChat', () => ({ MobileAgentChat: () => <div>mobile chat</div> }));
vi.mock('./MobileTimelineTray', () => ({ MobileTimelineTray: () => <div>mobile timeline</div> }));
vi.mock('./MobileDetailView', () => ({ MobileDetailView: () => <div>mobile detail</div> }));

import { useMorpheusStore } from '../store';
import type { Project, WorkerStatus, WorkspaceSnapshot } from '../types';
import { ProjectWorkspace } from './ProjectWorkspace';

const BASE_STATE = useMorpheusStore.getState();

const project = {
  id: 'reliability_proof_0901',
  name: 'Reliability proof',
  description: '',
  status: 'generating_script',
  progress: 55,
  projectScope: 'film',
  projectScopes: ['film'],
  createdAt: new Date('2026-09-01T22:40:00Z'),
  updatedAt: new Date('2026-09-01T22:40:00Z'),
} as Project;

const scriptRunning: WorkerStatus = {
  id: 'script_generation',
  name: 'Script authoring',
  status: 'running',
  progress: 0,
  message: 'Writing each scene frame by frame...',
  targetPhase: 3,
};

// Exactly what the queue projects for a finished script job: same id, no
// per-item counter, status flipped. (Frame jobs also bump completedCount.)
const scriptComplete: WorkerStatus = {
  ...scriptRunning,
  status: 'complete',
  progress: 100,
  message: 'This generation pass completed.',
};

function snapshot(status: Project['status'], workers: WorkerStatus[]): WorkspaceSnapshot {
  return {
    project: { ...project, status },
    creativeConcept: null,
    skeletonPlan: null,
    scriptText: '',
    entities: [],
    storyboardFrames: [],
    timelineFrames: [],
    beatFrameSets: [],
    dialogueBlocks: [],
    workers,
    messages: [],
    workflow: { approvals: {}, changeRequests: [] },
  } as unknown as WorkspaceSnapshot;
}

function currentStatus(): string | undefined {
  return useMorpheusStore.getState().currentProject?.status;
}

async function flush(ms = 0): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe('ProjectWorkspace gate refresh on worker completion', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    mocks.wsHandlers.clear();
    useMorpheusStore.setState({
      ...BASE_STATE,
      currentView: 'project',
      currentProject: project,
      projects: [project],
      workers: [],
    });
    mocks.workerGetStatus.mockResolvedValue([]);
    mocks.workerGetEvents.mockResolvedValue({ supported: false, items: [] });
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.useRealTimers();
    useMorpheusStore.setState(BASE_STATE, true);
  });

  it('reads the gate when the script worker completes and keeps reading until the wave closes', async () => {
    // Reads 1-2: initial open and progressive refresh. Read 3: completion, on which
    // the pod has not yet seen stage4_packaged, so the "keep the script wave
    // open until pictures are packaged" rule still reports generating_script.
    // Read 4: the fact flipped, the rule re-evaluates, script_review.
    mocks.workspaceGet
      .mockResolvedValueOnce(snapshot('generating_script', [scriptRunning]))
      .mockResolvedValueOnce(snapshot('generating_script', [scriptRunning]))
      .mockResolvedValueOnce(snapshot('generating_script', [scriptComplete]))
      .mockResolvedValue(snapshot('script_review', [scriptComplete]));

    render(<ProjectWorkspace />);
    // The socket connects during the open, as it does live.
    act(() => {
      mocks.wsHandlers.get('connected')?.({});
    });
    await flush();
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(1);
    expect(currentStatus()).toBe('generating_script');
    expect(screen.getByText('timeline')).toBeTruthy();

    // Active generation reconciles partial wave data every 4 s, even with
    // the socket connected. Completion arrives between scheduled reads.
    await flush(4_000);
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(2);
    expect(currentStatus()).toBe('generating_script');
    await flush(1_000);

    // The feed's 2 s worker cadence delivers the completed row.
    act(() => {
      mocks.wsHandlers.get('worker_snapshot')?.([scriptComplete]);
    });
    await flush();
    // Completion is an immediate gate read, before the next 4 s poll.
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(3);
    // …but the pod still had the wave open (pictures not packaged there yet).
    expect(currentStatus()).toBe('generating_script');

    // A finished worker parked on a generating status is a settle, not idle:
    // the stage cadence (4 s for scripting) applies even with the socket up.
    await flush(4_000);
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(4);
    expect(currentStatus()).toBe('script_review');

    // The gate is open: back to the 30 s socket-era cadence.
    await flush(10_000);
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(4);
    await flush(20_000);
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(5);
  });

  it('does not mistake running progress for completion, but keeps progressive refresh active', async () => {
    mocks.workspaceGet.mockResolvedValue(snapshot('generating_script', [scriptRunning]));

    render(<ProjectWorkspace />);
    act(() => {
      mocks.wsHandlers.get('connected')?.({});
    });
    await flush();
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(1);

    // Progress churn on a running row is not a completion.
    act(() => {
      mocks.wsHandlers.get('worker_snapshot')?.([{ ...scriptRunning, progress: 40 }]);
    });
    await flush();
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(1);
    await flush(3_999);
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(1);
    await flush(1);
    expect(mocks.workspaceGet).toHaveBeenCalledTimes(2);
    expect(currentStatus()).toBe('generating_script');
  });
});
