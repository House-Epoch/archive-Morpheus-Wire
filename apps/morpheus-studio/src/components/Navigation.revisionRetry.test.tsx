// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('./MorpheusLogo', () => ({
  AnimatedLogo: () => <span data-testid="mock-logo" />,
  Wordmark: () => <span data-testid="mock-wordmark" />,
}));
vi.mock('./HelpMenu', () => ({ HelpMenu: () => null }));
vi.mock('./CreditsBadge', () => ({ CreditsBadge: () => null }));
vi.mock('./ProjectSpendTracker', () => ({ ProjectSpendTracker: () => null }));
vi.mock('./GateCostEstimate', () => ({ GateCostEstimate: () => null }));
vi.mock('./GateNotifyBell', () => ({ GateNotifyBell: () => null }));
vi.mock('sonner', () => ({ toast: { error: vi.fn() } }));

import API from '../services/api';
import { bridgeService } from '../services';
import { useMorpheusStore } from '../store';
import type { Project, WorkerStatus, WorkspaceSnapshot } from '../types';
import { Navigation } from './Navigation';

const BASE_STATE = useMorpheusStore.getState();

const project = {
  id: 'project_1',
  name: 'Revision retry',
  description: '',
  status: 'generating_video',
  progress: 82,
  createdAt: new Date('2026-08-17T12:00:00Z'),
  updatedAt: new Date('2026-08-17T12:00:00Z'),
} as Project;

const queuedWorker: WorkerStatus = {
  id: 'queued_alias_transport',
  name: 'Queued transport',
  status: 'queued',
  progress: 0,
  message: 'Raw queue transport',
};

const revisionWorker: WorkerStatus = {
  id: 'video_generation',
  name: 'Film render',
  status: 'error',
  progress: 82,
  message: 'Traceback /private/project token=do-not-render',
  expectedAuthoringRevision: 'revision-a',
  currentAuthoringRevision: 'revision-b',
  revisionState: 'stale',
  replanRequired: true,
  resolutionAction: 'wait_current_revision',
  execution: {
    state: 'replanning',
    readiness: 'stale',
    reasonCode: 'authoring_revision_mismatch',
    displayMessage: 'Story Atom is refreshing the package. Waiting to continue on the current revision.',
    action: 'wait',
    retryable: false,
    jobKey: 'video_generation',
    revisionState: 'stale',
    replanRequired: true,
    resolutionAction: 'wait_current_revision',
  },
};

function refreshedWorkspace(): WorkspaceSnapshot {
  return {
    project,
    creativeConcept: null,
    skeletonPlan: null,
    scriptText: '',
    entities: [],
    storyboardFrames: [],
    timelineFrames: [],
    dialogueBlocks: [],
    workers: [queuedWorker, revisionWorker],
    messages: [],
  } as unknown as WorkspaceSnapshot;
}

beforeEach(() => {
  useMorpheusStore.setState({
    ...BASE_STATE,
    currentView: 'project',
    currentProject: project,
    projects: [project],
    activeTab: 'video',
    workers: [queuedWorker, revisionWorker],
    executionState: revisionWorker.execution ?? null,
    pipelineBlocked: null,
    reports: {},
    timelineFrames: [],
    beatFrameSets: [],
    referenceUploads: [],
    openOverlays: [],
  });
  vi.spyOn(bridgeService, 'isAvailable').mockReturnValue(false);
  vi.spyOn(bridgeService, 'cancelProjectJobsViaBridge').mockResolvedValue({
    cancelled: [],
    count: 0,
  });
  vi.spyOn(API.workers, 'retry').mockResolvedValue(undefined);
  vi.spyOn(API.workers, 'cancelAll').mockResolvedValue({ cancelled: [] });
  vi.spyOn(API.workers, 'getStatus').mockResolvedValue([queuedWorker, revisionWorker]);
  vi.spyOn(API.workspace, 'get').mockResolvedValue(refreshedWorkspace());
  vi.spyOn(API.workflow, 'approve').mockResolvedValue(refreshedWorkspace());
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useMorpheusStore.setState(BASE_STATE, true);
});

describe('Navigation revision recovery precedence', () => {
  it.each(['queued', 'running'] as const)(
    'waits for a revision refresh instead of retrying beside an unrelated %s row',
    async (transportStatus) => {
      const transportWorker = { ...queuedWorker, status: transportStatus };
      useMorpheusStore.setState({
        workers: [transportWorker, revisionWorker],
      });
      vi.mocked(API.workers.getStatus).mockResolvedValue([
        transportWorker,
        revisionWorker,
      ]);
      render(<Navigation />);

      const button = screen.getByTestId('workflow-continue-button') as HTMLButtonElement;
      expect(button.textContent).toMatch(/produce|framing|rendering/i);
      expect(button.textContent).not.toContain('Refreshing changes');
      expect(button.textContent).not.toContain('refresh & retry');
      expect(button.getAttribute('title')).not.toContain('do-not-render');
      expect(API.workers.retry).not.toHaveBeenCalled();
    },
  );

  it('does not force a retry when a leftover revision wait sits on an open review gate', async () => {
    const preproductionWorker: WorkerStatus = {
      ...revisionWorker,
      id: 'preproduction_build',
      name: 'Spatial scene plan',
      execution: {
        ...revisionWorker.execution!,
        jobKey: 'preproduction_build',
      },
    };
    useMorpheusStore.setState({
      currentProject: { ...project, status: 'entity_review', progress: 42 },
      workers: [preproductionWorker],
      executionState: preproductionWorker.execution ?? null,
    });
    vi.mocked(API.workers.getStatus).mockResolvedValue([preproductionWorker]);
    render(<Navigation />);

    const button = screen.getByTestId('workflow-continue-button') as HTMLButtonElement;
    expect(button.textContent).not.toContain('refresh & retry');
    fireEvent.click(button);

    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(API.workers.retry).not.toHaveBeenCalled();
  });

  it('resumes a paused reference build from the main progress control', async () => {
    const pausedReferenceWorker: WorkerStatus = {
      id: 'reference_build',
      name: 'Reference build',
      status: 'paused',
      progress: 100,
      message: 'Generation is paused.',
      execution: {
        state: 'paused',
        readiness: 'ready',
        reasonCode: 'job_cancelled',
        displayMessage: 'Generation is paused.',
        action: 'resume',
        retryable: true,
        jobKey: 'reference_build',
        statusClass: 'cancelled',
      },
    };
    const referenceProject = {
      ...project,
      status: 'generating_references' as const,
      progress: 58,
    };
    useMorpheusStore.setState({
      currentProject: referenceProject,
      workers: [pausedReferenceWorker],
      executionState: pausedReferenceWorker.execution ?? null,
    });
    vi.mocked(API.workers.getStatus).mockResolvedValue([pausedReferenceWorker]);
    vi.mocked(API.workspace.get).mockResolvedValue({
      ...refreshedWorkspace(),
      project: referenceProject,
      workers: [pausedReferenceWorker],
    });

    render(<Navigation />);

    const button = screen.getByTestId('workflow-continue-button') as HTMLButtonElement;
    expect(button.textContent).toContain('resume');
    expect(button.disabled).toBe(false);
    expect(button.getAttribute('aria-label')).toContain('resume');

    fireEvent.click(button);

    await waitFor(() => {
      expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'reference_build');
    });
    expect(API.workers.cancelAll).not.toHaveBeenCalled();
  });

  it('does not show Retry for a leftover prerequisite refusal after the producer finished', () => {
    const historicalReference: WorkerStatus = {
      id: 'reference_build',
      name: 'Reference build',
      status: 'error',
      progress: 100,
      message: 'An earlier attempt failed. The durable result later completed.',
      execution: {
        state: 'failed',
        reasonCode: 'historical_failed_attempt',
        displayMessage: 'An earlier attempt failed. The durable result later completed.',
        action: 'none',
        retryable: false,
        statusClass: 'failed_nonblocking',
      },
    };
    const waitingScript: WorkerStatus = {
      id: 'script_generation',
      name: 'Script',
      status: 'error',
      progress: 100,
      message: 'An earlier stage finished. Waiting to continue this step.',
      waitReason: 'worker_prerequisite_incomplete',
      execution: {
        state: 'blocked',
        reasonCode: 'worker_prerequisite_incomplete',
        displayMessage: 'An earlier stage finished. Waiting to continue this step.',
        action: 'wait',
        retryable: false,
        statusClass: 'waiting',
        resolutionAction: 'wait_producer_ready',
      },
    };
    useMorpheusStore.setState({
      currentProject: { ...project, status: 'generating_script', progress: 62 },
      workers: [historicalReference, waitingScript],
      executionState: waitingScript.execution ?? null,
    });
    vi.mocked(API.workers.getStatus).mockResolvedValue([
      historicalReference,
      waitingScript,
    ]);
    render(<Navigation />);

    const button = screen.getByTestId('workflow-continue-button') as HTMLButtonElement;
    expect(button.textContent?.toLowerCase()).not.toContain('retry');
    expect(button.textContent?.toLowerCase()).not.toContain('try again');
  });
});
