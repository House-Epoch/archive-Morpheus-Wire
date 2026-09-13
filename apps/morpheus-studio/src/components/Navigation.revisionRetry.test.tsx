// @vitest-environment jsdom

import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('./MorpheusLogo', () => ({
  AnimatedLogo: () => <span data-testid="mock-logo" />,
  Wordmark: () => <span data-testid="mock-wordmark" />,
}));
vi.mock('./HelpMenu', () => ({ HelpMenu: () => null }));
vi.mock('./CreditsBadge', () => ({ CreditsBadge: () => null }));
vi.mock('./ProjectSpendTracker', () => ({ ProjectSpendTracker: () => null }));
vi.mock('./GateCostEstimate', () => ({ GateCostEstimate: ({ visible }: { visible: boolean }) => visible ? <span data-testid="gate-cost-estimate" /> : null }));
vi.mock('./GateNotifyBell', () => ({ GateNotifyBell: () => null }));
vi.mock('./ProductionRunModal', () => ({ ProductionRunModal: ({ projectId, stage, onClose }: {
  projectId: string; stage: string; onClose(): void;
}) => <div role="dialog" aria-label="Production recovery">{projectId}:{stage}
  <button onClick={onClose}>Close recovery</button></div> }));
vi.mock('sonner', () => ({ toast: { error: vi.fn() } }));

import API, { type ProductionRun } from '../services/api';
import { bridgeService } from '../services';
import { useMorpheusStore } from '../store';
import type { Project, WorkerStatus, WorkspaceSnapshot } from '../types';
import { Navigation } from './Navigation';

const BASE_STATE = useMorpheusStore.getState();

it('resumes failed chronology instead of approving stale casting or retrying its consumer', async () => {
  const outline: WorkerStatus = {
    id: 'atom_outline', name: 'Story authoring', status: 'error', progress: 42, targetPhase: 1,
    message: 'Chronology incomplete.',
    execution: { state: 'failed', reasonCode: 'storyatom_authoring_incomplete',
      displayMessage: 'Story authoring needs repair. Automatic continuation stopped.',
      action: 'retry', retryable: true, jobKey: 'atom_outline' },
  };
  const preparation: WorkerStatus = { ...revisionWorker, id: 'preproduction_build',
    execution: { ...revisionWorker.execution!, action: 'retry', retryable: true,
      resolutionAction: 'retry_current_revision', jobKey: 'preproduction_build' } };
  useMorpheusStore.setState({ currentProject: { ...project, status: 'entity_review' },
    workers: [preparation, outline], executionState: preparation.execution! });
  render(<Navigation />);
  const button = screen.getByTestId('workflow-continue-button') as HTMLButtonElement;
  expect(button.disabled).toBe(false);
  expect(button.textContent).toContain('resume story');
  fireEvent.click(button);
  await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith(project.id, 'atom_outline'));
  expect(API.workflow.approve).not.toHaveBeenCalled();
  expect(API.productionRuns.startFromProject).not.toHaveBeenCalled();
});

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
  vi.spyOn(API.productionRuns, 'mode').mockResolvedValue({ enabled: false });
  vi.spyOn(API.productionRuns, 'current').mockResolvedValue({ enabled: false, run: null });
  vi.spyOn(API.productionRuns, 'get');
  vi.spyOn(API.productionRuns, 'startFromProject').mockResolvedValue({} as ProductionRun);
});

const directorRun: ProductionRun = {
  run_id: 'run_1', version: 3, status: 'pending_preparation', context_reference: {},
  context: { format: 'ms.director_runtime/v1', mode: 'ms.director', project_id: 'project_1',
    authoring_revision: 'story_1', revision_stamp: {}, review_policy: 'human_every_frame',
    refs: {}, prerequisites: ['visual approval'] },
};
const directorWorker: WorkerStatus = {
  id: 'production_prepare', name: 'Preparation', status: 'error', progress: 0,
  message: 'This step needs your input.',
  execution: { state: 'failed', action: 'retry', retryable: true, jobKey: 'production_prepare' },
};

function enableDirectorDiagnostic(run = directorRun, stage: 'prepare' | 'frames' | 'clips' = 'prepare') {
  vi.mocked(API.productionRuns.mode).mockResolvedValue({ enabled: true });
  vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run: directorRun });
  vi.mocked(API.productionRuns.get).mockResolvedValue({ run, budget: {}, reviews: [],
    diagnostic: { job_id: 'job_1', message: 'The original provider cost remains reserved.',
      reference: { artifact_id: 'diagnostic_1' }, replacement: { attempt_id: 'attempt_1', stage } } });
  useMorpheusStore.setState({ workers: [directorWorker], executionState: directorWorker.execution ?? null });
}

describe('Navigation production recovery', () => {
  it('keeps stopped plan review reachable after a browser reload without resuming expired work', async () => {
    enableDirectorDiagnostic();
    const paused: WorkerStatus = { ...directorWorker, status: 'paused', execution: {
      state: 'paused', action: 'resume', retryable: true, jobKey: 'frame_generation',
    } };
    useMorpheusStore.setState({ workers: [paused], executionState: paused.execution! });
    vi.mocked(API.productionRuns.get).mockResolvedValue({ run: directorRun, budget: {}, reviews: [],
      execution: { automatic: true, status: 'stopped', stage: 'frames', requires_user_action: false,
        message: 'Production stopped; paid results are retained', lanes: {
          frames: { accepted: 0, total: 6, next_target: 'frame_1' },
          clips: { accepted: 0, total: 0, next_target: null } } } });
    render(<Navigation />);
    fireEvent.click(await screen.findByRole('button', { name: 'Production stopped. Review the saved plan to continue or end it.' }));
    expect(await screen.findByRole('dialog', { name: 'Production recovery' })).toBeTruthy();
    expect(API.productionRuns.startFromProject).not.toHaveBeenCalled();
    expect(API.workers.retry).not.toHaveBeenCalled();
  });

  it('opens expired plan review without dispatching paid work', async () => {
    enableDirectorDiagnostic();
    vi.mocked(API.productionRuns.get).mockResolvedValue({ run: directorRun, budget: {}, reviews: [],
      diagnostic: { job_id: 'job_1', stage: 'frames', message: 'Review this production plan.',
        resolution: { action: 'review_production_plan', stage: 'frames' } } });
    render(<Navigation />);
    fireEvent.click(await screen.findByRole('button', { name: 'Review this production plan.' }));
    expect(await screen.findByRole('dialog', { name: 'Production recovery' })).toBeTruthy();
    expect(API.productionRuns.startFromProject).not.toHaveBeenCalled();
  });

  it.each([undefined, { action: 'operator_attention' as const }])('blocks unapproved diagnostic recovery %j', async (resolution) => {
    enableDirectorDiagnostic();
    vi.mocked(API.productionRuns.get).mockResolvedValue({ run: directorRun, budget: {}, reviews: [],
      diagnostic: { job_id: 'job_1', reason: 'storyatom_stale_context',
        message: 'Morpheus must repair the saved Director response.', resolution } });
    render(<Navigation />);
    const button = await screen.findByRole('button', { name: 'Morpheus must repair the saved Director response.' });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(button);
    expect(API.productionRuns.startFromProject).not.toHaveBeenCalled();
    expect(API.workers.retry).not.toHaveBeenCalled();
  });

  it('resumes only the exact recovery authorized by the server', async () => {
    enableDirectorDiagnostic();
    vi.mocked(API.productionRuns.get).mockResolvedValue({ run: directorRun, budget: {}, reviews: [],
      diagnostic: { job_id: 'job_1', message: 'Resume the saved observation.',
        resolution: { action: 'resume_saved_work', stage: 'frames', attempt_ids: ['attempt_1'] } } });
    render(<Navigation />);
    fireEvent.click(await screen.findByRole('button', { name: 'Resume the saved observation.' }));
    await waitFor(() => expect(API.productionRuns.startFromProject).toHaveBeenCalledWith('project_1', 'frames'));
  });

  it('retries a failed status poll and cancels subsequent polls on unmount', async () => {
    vi.useFakeTimers();
    try {
      enableDirectorDiagnostic();
      vi.mocked(API.productionRuns.mode).mockRejectedValueOnce(new Error('temporary network failure'));
      const view = render(<Navigation />);
      await act(async () => { await vi.advanceTimersByTimeAsync(10000); });
      expect(API.productionRuns.mode).toHaveBeenCalledTimes(2);
      expect(API.productionRuns.get).toHaveBeenCalledTimes(1);
      view.unmount();
      await act(async () => { await vi.advanceTimersByTimeAsync(20000); });
      expect(API.productionRuns.mode).toHaveBeenCalledTimes(2);
    } finally { vi.useRealTimers(); }
  });

  const readyRun: ProductionRun = { ...directorRun, status: 'ready' };
  const completedJob = { id: 'current_job', job_key: 'production_prepare', status: 'complete', run_id: readyRun.run_id };
  const legacyVideo: WorkerStatus = { id: 'video_generation', name: 'Film render', status: 'error', progress: 100,
    message: 'This step stopped before it finished.', execution: {
      state: 'failed', jobKey: 'video_generation', reasonCode: 'pipeline_fail', action: 'retry', retryable: true,
      displayMessage: 'This step stopped before it finished.', resolutionAction: 'wait_story_atom',
    } };
  function enableReadyPlan(full: Awaited<ReturnType<typeof API.productionRuns.get>> = {
    run: readyRun, budget: {}, reviews: [], latest_job: completedJob, next_stage: 'frames',
  }) {
    vi.mocked(API.productionRuns.mode).mockResolvedValue({ enabled: true });
    vi.mocked(API.productionRuns.current).mockResolvedValue({ enabled: true, run: readyRun });
    vi.mocked(API.productionRuns.get).mockResolvedValue(full);
    useMorpheusStore.setState({ workers: [legacyVideo], executionState: legacyVideo.execution! });
  }

  it.each([completedJob, null])('continues the current ready plan from Progress Approve without a modal %j', async (job) => {
    enableReadyPlan({ run: readyRun, budget: {}, reviews: [], latest_job: job, next_stage: 'frames' });
    render(<Navigation />);
    const button = await screen.findByRole('button', { name: 'Continue production' });
    fireEvent.click(button);
    await waitFor(() => expect(API.productionRuns.startFromProject).toHaveBeenCalledWith('project_1', 'frames'));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(API.workers.retry).not.toHaveBeenCalled();
    expect(API.workers.cancelAll).not.toHaveBeenCalled();
    expect(API.workflow.approve).not.toHaveBeenCalled();
  });

  it('does not inherit the historical timeline gate as a clip approval when opening the ready plan', async () => {
    enableReadyPlan();
    useMorpheusStore.setState({ currentProject: { ...project, status: 'timeline_review' } });
    render(<Navigation />);
    fireEvent.click(await screen.findByRole('button', { name: 'Continue production' }));
    await waitFor(() => expect(API.productionRuns.startFromProject).toHaveBeenCalledWith('project_1', 'frames'));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(API.workflow.approve).not.toHaveBeenCalled();
    expect(API.workers.retry).not.toHaveBeenCalled();
  });

  it.each([
    { latest_job: undefined },
    { next_stage: undefined },
    { latest_job: { ...completedJob, run_id: 'other_run' } },
    { latest_job: { ...completedJob, job_key: 'unknown_stage' } },
    { latest_job: { ...completedJob, status: 'error' } },
    { latest_job: { ...completedJob, status: 'running' } },
    { latest_job: { ...completedJob, status: 'queued' } },
    { run: { ...readyRun, status: 'closed' as const } },
    { run: { ...readyRun, run_id: 'old_run' } },
    { run: { ...readyRun, context: { ...readyRun.context, project_id: 'other_project' } } },
  ])('does not infer a ready action from incomplete or different run state %j', async (override) => {
    enableReadyPlan({ run: readyRun, budget: {}, reviews: [], latest_job: completedJob, next_stage: 'frames', ...override });
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    expect(screen.queryByRole('button', { name: 'Continue production' })).toBeNull();
  });

  it('opens clips when the owned acceptance slots say clips are next, despite the latest preparation job', async () => {
    enableReadyPlan({ run: readyRun, budget: {}, reviews: [], latest_job: completedJob, next_stage: 'clips' });
    render(<Navigation />);
    fireEvent.click(await screen.findByRole('button', { name: 'Continue production' }));
    await waitFor(() => expect(API.productionRuns.startFromProject).toHaveBeenCalledWith('project_1', 'clips'));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(API.workflow.approve).not.toHaveBeenCalled();
    expect(API.workers.retry).not.toHaveBeenCalled();
  });

  it('shows completed output with no header action only for explicit all-accepted null', async () => {
    enableReadyPlan({ run: readyRun, budget: {}, reviews: [], latest_job: completedJob, next_stage: null });
    render(<Navigation />);
    const button = screen.getByTestId('workflow-continue-button') as HTMLButtonElement;
    await waitFor(() => expect(button.textContent).toContain('complete'));
    expect(button.disabled).toBe(true);
    expect(button.title).toBe('All required clips are accepted. Export from the Video workspace.');
    fireEvent.click(button);
    expect(API.workers.retry).not.toHaveBeenCalled();
    expect(API.workflow.approve).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it.each([true, false])('does not suppress a current export failure beneath the all-accepted indicator (worker DTO %s)', async (hasWorker) => {
    enableReadyPlan({ run: readyRun, budget: {}, reviews: [], latest_job: completedJob, next_stage: null });
    const exportFailure: WorkerStatus = { ...directorWorker, id: 'render_export', name: 'Export', execution: {
      state: 'failed', jobKey: 'render_export', action: 'retry', retryable: true,
    } };
    useMorpheusStore.setState({ workers: hasWorker ? [legacyVideo, exportFailure] : [], executionState: exportFailure.execution! });
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    expect(screen.getByTestId('workflow-continue-button').textContent).not.toContain('complete');
    expect(screen.queryByRole('button', { name: 'Continue production' })).toBeNull();
  });

  it.each(['running', 'queued', 'paused'] as const)('retains the exact %s transport when workers update after a ready-plan read', async (status) => {
    enableReadyPlan();
    render(<Navigation />);
    await screen.findByRole('button', { name: 'Continue production' });
    const currentWorker: WorkerStatus = { ...directorWorker, status, execution: {
      state: status === 'running' ? 'generating' : status, jobKey: 'production_prepare',
      action: status === 'paused' ? 'resume' : 'wait', retryable: status === 'paused',
    } };
    act(() => useMorpheusStore.setState({ workers: [legacyVideo, currentWorker] }));
    expect(screen.queryByRole('button', { name: 'Continue production' })).toBeNull();
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    if (status === 'paused') {
      await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'production_prepare'));
    } else {
      await waitFor(() => expect(API.workers.cancelAll).toHaveBeenCalledWith('project_1'));
    }
    expect(API.workers.retry).not.toHaveBeenCalledWith('project_1', 'video_generation');
    expect(API.workflow.approve).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('retains a current preparation failure and explicit revision recovery over a cached ready read', async () => {
    enableReadyPlan();
    render(<Navigation />);
    await screen.findByRole('button', { name: 'Continue production' });
    act(() => useMorpheusStore.setState({ workers: [directorWorker], executionState: directorWorker.execution! }));
    expect(screen.queryByRole('button', { name: 'Continue production' })).toBeNull();
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'production_prepare'));
    act(() => useMorpheusStore.setState({ workers: [{ ...legacyVideo, execution: {
      state: 'replanning', jobKey: 'video_generation', retryable: true, action: 'retry', resolutionAction: 'retry_current_revision',
    } }] }));
    expect(screen.queryByRole('button', { name: 'Continue production' })).toBeNull();
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'video_generation'));
    expect(API.workflow.approve).not.toHaveBeenCalled();
  });

  it.each(['queued', 'running', 'paused'] as const)(
    'names the active %s preparation while retaining a legacy video failure and the same transport',
    async (status) => {
      enableDirectorDiagnostic();
      const legacyVideo: WorkerStatus = {
        id: 'video_generation', name: 'Film render', status: 'error', progress: 100,
        execution: { state: 'failed', jobKey: 'video_generation', reasonCode: 'pipeline_fail',
          displayMessage: 'This step stopped before it finished.', action: 'retry', retryable: true,
          resolutionAction: 'wait_story_atom' },
      };
      const active: WorkerStatus = { ...directorWorker, status, targetPhase: 4, execution: {
        state: status === 'running' ? 'generating' : status,
        jobKey: 'production_prepare', action: status === 'paused' ? 'resume' : 'wait',
        retryable: status === 'paused',
      } };
      useMorpheusStore.setState({ workers: [legacyVideo, active], executionState: legacyVideo.execution! });
      render(<Navigation />);
      await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
      const button = screen.getByTestId('workflow-continue-button');
      expect(button.getAttribute('aria-label')).toBe(status === 'paused'
        ? 'preparing paused at 0 percent — resume'
        : `preparing in progress, ${status === 'running' ? 'preparation is running' : 'waiting to start'} — pause`);
      expect(button.getAttribute('data-execution-state')).toBe('failed');
      expect(useMorpheusStore.getState().workers[0].execution?.reasonCode).toBe('pipeline_fail');
      fireEvent.click(button);
      if (status === 'paused') {
        await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'production_prepare'));
        expect(API.workers.cancelAll).not.toHaveBeenCalled();
      } else {
        await waitFor(() => expect(API.workers.cancelAll).toHaveBeenCalledWith('project_1'));
        expect(API.workers.retry).not.toHaveBeenCalled();
      }
      expect(API.workflow.approve).not.toHaveBeenCalled();
      expect(screen.queryByRole('dialog', { name: 'Production recovery' })).toBeNull();
    },
  );

  it('uses the exact active worker ID when a partial worker DTO omits execution', async () => {
    enableDirectorDiagnostic();
    useMorpheusStore.setState({ workers: [{ ...directorWorker, status: 'running', execution: undefined }],
      executionState: { state: 'failed', jobKey: 'video_generation', action: 'retry', retryable: true } });
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    expect(screen.getByTestId('workflow-continue-button').getAttribute('aria-label'))
      .toBe('preparing in progress, preparation is running — pause');
  });

  it('keeps an explicit revision retry ahead of paused preparation transport', async () => {
    enableDirectorDiagnostic();
    const explicitRetry: WorkerStatus = { id: 'video_generation', name: 'Film render', status: 'error', progress: 0, execution: {
      state: 'replanning', jobKey: 'video_generation', retryable: true,
      action: 'retry', resolutionAction: 'retry_current_revision',
    } };
    const paused: WorkerStatus = { ...directorWorker, status: 'paused', execution: {
      state: 'paused', jobKey: 'production_prepare', action: 'resume', retryable: true,
    } };
    useMorpheusStore.setState({ workers: [explicitRetry, paused], executionState: explicitRetry.execution! });
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'video_generation'));
    expect(API.workers.retry).not.toHaveBeenCalledWith('project_1', 'production_prepare');
    expect(API.workers.cancelAll).not.toHaveBeenCalled();
    expect(API.workflow.approve).not.toHaveBeenCalled();
  });

  it('labels a pending look as review and continues production from Progress Approve', async () => {
    enableDirectorDiagnostic();
    vi.mocked(API.productionRuns.get).mockResolvedValue({ run: directorRun, budget: {}, reviews: [{
      id: 'review_1', stage: 'look', decision: 'pending', current: true,
    }] } as Awaited<ReturnType<typeof API.productionRuns.get>>);
    useMorpheusStore.setState({ executionState: {
      ...directorWorker.execution!, state: 'awaiting_user_gate', action: 'review_gate', retryable: false,
      reasonCode: 'ms_director_pending_review', displayMessage: 'Review the generated production draft to continue.',
    } });
    render(<Navigation />);
    const button = await screen.findByRole('button', { name: 'Review the production look' });
    expect(button.getAttribute('title')).toBe('Review the production look');
    expect(button.textContent).toContain('review');
    fireEvent.click(button);
    await waitFor(() => expect(API.productionRuns.startFromProject).toHaveBeenCalledWith('project_1', 'frames'));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(API.workers.retry).not.toHaveBeenCalled();
    expect(API.workflow.approve).not.toHaveBeenCalled();
  });

  it('retains Pause when a review response is stale after preparation resumed', async () => {
    enableDirectorDiagnostic();
    vi.mocked(API.productionRuns.get).mockResolvedValue({ run: directorRun, budget: {}, reviews: [{
      id: 'review_1', stage: 'look', decision: 'pending', current: true,
    }] } as Awaited<ReturnType<typeof API.productionRuns.get>>);
    const active: WorkerStatus = { ...directorWorker, status: 'running', execution: {
      state: 'generating', jobKey: 'production_prepare', action: 'wait', retryable: false,
    } };
    useMorpheusStore.setState({ workers: [active], executionState: active.execution! });
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    const button = screen.getByTestId('workflow-continue-button');
    expect(button.getAttribute('aria-label')).toContain('preparing in progress, preparation is running — pause');
    fireEvent.click(button);
    await waitFor(() => expect(API.workers.cancelAll).toHaveBeenCalled());
    expect(screen.queryByRole('dialog', { name: 'Production recovery' })).toBeNull();
  });

  it('continues an automatic look candidate from Progress Approve without a modal', async () => {
    enableDirectorDiagnostic();
    const run = { ...directorRun, context: { ...directorRun.context, review_policy: 'automatic_clear' as const } };
    vi.mocked(API.productionRuns.get).mockResolvedValue({ run, budget: {}, reviews: [{
      id: 'review_1', stage: 'look', decision: 'pending', current: true,
    }] } as Awaited<ReturnType<typeof API.productionRuns.get>>);
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    await waitFor(() => expect(API.productionRuns.startFromProject).toHaveBeenCalledWith('project_1', 'frames'));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(API.workers.retry).not.toHaveBeenCalled();
    expect(API.workflow.approve).not.toHaveBeenCalled();
  });

  it.each(['frames', 'clips'])('continues a blocked automatic %s candidate from Progress Approve', async (stage) => {
    enableDirectorDiagnostic();
    const run = { ...directorRun, context: { ...directorRun.context, review_policy: 'automatic_clear' as const } };
    vi.mocked(API.productionRuns.get).mockResolvedValue({ run, budget: {}, reviews: [{
      id: 'review_1', stage, decision: 'pending', current: true, machine_managed: true,
    }] } as Awaited<ReturnType<typeof API.productionRuns.get>>);
    render(<Navigation />);
    const button = await screen.findByTestId('workflow-continue-button');
    await waitFor(() => expect(button.textContent).toContain('progress'));
    expect(button.textContent).not.toContain('review');
    expect(screen.queryByTestId('gate-cost-estimate')).toBeNull();
    fireEvent.click(button);
    await waitFor(() => expect(API.productionRuns.startFromProject).toHaveBeenCalledWith(
      'project_1', stage === 'clips' ? 'clips' : 'frames'));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(API.workers.retry).not.toHaveBeenCalled();
    expect(API.workflow.approve).not.toHaveBeenCalled();
  });

  it.each(['prepare', 'frames', 'clips'] as const)('opens explicit %s replacement recovery without granting another stage', async (stage) => {
    enableDirectorDiagnostic(directorRun, stage);
    render(<Navigation />);
    const button = screen.getByTestId('workflow-continue-button') as HTMLButtonElement;
    await waitFor(() => expect(button.title).toBe('Retry production'));
    expect(button.getAttribute('aria-label')).toBe('Retry production');
    expect(button.disabled).toBe(false);
    fireEvent.click(button);
    expect((await screen.findByRole('dialog', { name: 'Production recovery' })).textContent)
      .toContain(`project_1:${stage === 'clips' ? 'clips' : 'frames'}`);
    expect(API.productionRuns.startFromProject).not.toHaveBeenCalled();
    expect(API.workers.retry).not.toHaveBeenCalled();
    expect(API.workflow.approve).not.toHaveBeenCalled();
    expect(API.workers.cancelAll).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Close recovery' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it.each(['running', 'queued'] as const)('keeps Pause for an active %s worker despite a retained diagnostic', async (status) => {
    enableDirectorDiagnostic();
    const active: WorkerStatus = { ...directorWorker, status, execution: undefined };
    useMorpheusStore.setState({ workers: [active], executionState: null });
    vi.mocked(API.workers.cancelAll).mockResolvedValue({ cancelled: ['job_1'] });
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    await waitFor(() => expect(API.workers.cancelAll).toHaveBeenCalledWith('project_1'));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(API.workers.retry).not.toHaveBeenCalled();
  });

  it('keeps explicit paused transport resume despite a retained diagnostic', async () => {
    enableDirectorDiagnostic();
    const paused: WorkerStatus = { ...directorWorker, status: 'paused', execution: {
      state: 'paused', action: 'resume', retryable: true, jobKey: 'production_prepare',
    } };
    useMorpheusStore.setState({ workers: [paused], executionState: paused.execution ?? null });
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'production_prepare'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it.each([
    { ...directorRun, status: 'closed' as const },
    { ...directorRun, run_id: 'older_run' },
    { ...directorRun, context: { ...directorRun.context, project_id: 'other_project' } },
  ])('ignores a closed or mismatched response instead of opening its recovery', async (run) => {
    enableDirectorDiagnostic(run);
    render(<Navigation />);
    await waitFor(() => expect(API.productionRuns.get).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'production_prepare'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('preserves ordinary retries when production mode is disabled', async () => {
    useMorpheusStore.setState({ workers: [directorWorker], executionState: directorWorker.execution ?? null });
    render(<Navigation />);
    fireEvent.click(screen.getByTestId('workflow-continue-button'));
    await waitFor(() => expect(API.workers.retry).toHaveBeenCalledWith('project_1', 'production_prepare'));
    expect(API.productionRuns.get).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).toBeNull();
  });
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
