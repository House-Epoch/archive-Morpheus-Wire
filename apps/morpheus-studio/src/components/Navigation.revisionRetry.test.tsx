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
  resolutionAction: 'retry_current_revision',
  execution: {
    state: 'replanning',
    readiness: 'stale',
    reasonCode: 'authoring_revision_mismatch',
    displayMessage: 'Story changes were detected. Refresh the plan and try this step again.',
    action: 'retry',
    retryable: true,
    jobKey: 'video_generation',
    revisionState: 'stale',
    replanRequired: true,
    resolutionAction: 'retry_current_revision',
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
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useMorpheusStore.setState(BASE_STATE, true);
});

describe('Navigation revision recovery precedence', () => {
  it.each(['queued', 'running'] as const)(
    'retries the current-revision job instead of toggling an unrelated %s row',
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
      expect(button.textContent).toContain('refresh & retry');
      expect(button.disabled).toBe(false);
      expect(button.getAttribute('title')).not.toContain('do-not-render');

      fireEvent.click(button);

      await waitFor(() => {
        expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'video_generation');
      });
      expect(API.workers.cancelAll).not.toHaveBeenCalled();
      expect(bridgeService.cancelProjectJobsViaBridge).not.toHaveBeenCalled();
    },
  );

  it('retries the fenced job even when entity review is already open', async () => {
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
    expect(button.textContent).toContain('refresh & retry');
    fireEvent.click(button);

    await waitFor(() => {
      expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'preproduction_build');
    });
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

  it('does not warn that an item failed after a historical reference_build row', () => {
    const historicalReferenceWorker: WorkerStatus = {
      id: 'reference_build',
      name: 'Reference build',
      status: 'error',
      progress: 100,
      message: 'An earlier attempt failed. The durable result later completed.',
      execution: {
        state: 'failed',
        readiness: 'ready',
        reasonCode: 'historical_failed_attempt',
        displayMessage: 'An earlier attempt failed. The durable result later completed.',
        action: 'none',
        retryable: false,
        jobKey: 'reference_build',
        statusClass: 'failed_nonblocking',
        blocking: false,
      },
    };
    const gateExecution = {
      state: 'awaiting_user_gate' as const,
      readiness: 'awaiting_user_gate',
      reasonCode: 'gate_authorization_required',
      displayMessage: 'Review and approve this step to continue.',
      action: 'review_gate' as const,
      retryable: false,
      gate: 'references',
    };
    const reviewProject = {
      ...project,
      status: 'reference_review' as const,
      progress: 58,
    };
    useMorpheusStore.setState({
      currentProject: reviewProject,
      workers: [historicalReferenceWorker],
      executionState: gateExecution,
    });
    vi.mocked(API.workers.getStatus).mockResolvedValue([historicalReferenceWorker]);
    vi.mocked(API.workspace.get).mockResolvedValue({
      ...refreshedWorkspace(),
      project: reviewProject,
      workers: [historicalReferenceWorker],
    });

    render(<Navigation />);

    const button = screen.getByTestId('workflow-continue-button') as HTMLButtonElement;
    expect(button.getAttribute('aria-label')).toMatch(/Approve casting and continue/i);
    expect(button.getAttribute('aria-label')).not.toMatch(/one item did not finish/i);
    expect(button.getAttribute('title')).not.toMatch(/one item did not finish/i);
  });
});
