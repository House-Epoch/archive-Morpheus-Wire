import { describe, expect, it } from 'vitest';
import type { PipelineBlockedRecord, Project, WorkerStatus } from '../types';
import {
  STATUS_UNAVAILABLE_WORKER_ID,
  fallbackWorkers,
  getWorkerDisplayState,
  isPipelineRecoveryWait,
  isPrerequisiteRecoveryWait,
  isProviderRetryWait,
  isStoryAtomLeftoverWait,
  isRetryCurrentRevisionExecution,
  isRevisionRetrackWait,
  isStatusUnavailableWorker,
  REVISION_RETRACK_WAIT_COPY,
  workerStatusUnavailable,
  projectExecutionForDisplay,
} from './workerActivityState';

function project(status: string, progress = 0): Project {
  return { id: 'p1', name: 'Test', status, progress } as Project;
}

describe('projectExecutionForDisplay', () => {
  it('does not treat unknown paid authoring as superseded by the reference phase', () => {
    const failed: WorkerStatus = { id: 'atom_outline', name: 'Story', status: 'error', progress: 0, targetPhase: 1,
      execution: { state: 'failed', jobKey: 'atom_outline', reasonCode: 'storyatom_outcome_unknown', requiresUserInput: false,
        recoveryMode: 'system', action: 'none', retryable: false, displayMessage: 'Request needs reconciliation' } };
    const display = getWorkerDisplayState(project('generating_references'), [failed], null,
      { state: 'generating', jobKey: 'reference_build', action: 'wait', retryable: false, displayMessage: 'Making references' });
    expect(display.primaryWorker?.id).toBe('atom_outline');
    expect(display.primaryWorker?.status).toBe('error');
    expect(display.statusLabel).toBe('Needs attention');
    expect(display.supportingMessage).toBe('Request needs reconciliation');
  });
  it('keeps historical failures out of the current display and falls back without workers', () => {
    const current: WorkerStatus = { id: 'atom_outline', name: 'Story', status: 'running', progress: 10,
      execution: { state: 'generating', jobKey: 'atom_outline', action: 'wait', retryable: false, displayMessage: 'Writing' } };
    const historical: WorkerStatus = { id: 'old', name: 'Earlier', status: 'error', progress: 0,
      execution: { state: 'failed', statusClass: 'failed_nonblocking', action: 'none', retryable: false, displayMessage: 'Earlier failure' } };
    expect(projectExecutionForDisplay([historical, current])?.state).toBe('generating');
    expect(projectExecutionForDisplay([historical], current.execution)).toBe(current.execution);
    expect(projectExecutionForDisplay([], current.execution)).toBe(current.execution);
    expect(projectExecutionForDisplay([])).toBeNull();
  });
});

describe('workerStatusUnavailable', () => {
  it('marks the placeholder row as a status-poll failure, not a failed job', () => {
    const [row] = workerStatusUnavailable(new Error('503 queue lookup failed'));
    expect(row.id).toBe(STATUS_UNAVAILABLE_WORKER_ID);
    expect(row.subProgress?.kind).toBe('status_unavailable');
    expect(row.subProgress?.retryable).toBe(false);
    expect(row.subProgress?.lastFailureMessage).toBe(
      'Pipeline queue status is temporarily unavailable. Reconnecting…',
    );
    expect(isStatusUnavailableWorker(row)).toBe(true);
  });

  it('converts runtime revision evidence without inspecting worker prose', () => {
    const row: WorkerStatus = {
      id: 'video_generation',
      name: 'Film Render',
      status: 'error',
      progress: 0,
      message: 'arbitrary backend text that may change',
      expectedAuthoringRevision: 'rev-old',
      currentAuthoringRevision: 'rev-current',
      revisionState: 'stale',
      replanRequired: true,
      resolutionAction: 'retry_current_revision',
    };
    const state = getWorkerDisplayState(project('generating_video'), [row]);
    expect(state.primaryWorker?.execution).toMatchObject({
      state: 'replanning',
      reasonCode: 'authoring_revision_mismatch',
      action: 'wait',
      retryable: false,
      resolutionAction: 'wait_current_revision',
      displayMessage: REVISION_RETRACK_WAIT_COPY,
      revisions: { current: 'rev-current', expected: 'rev-old', match: false },
    });
    expect(isRetryCurrentRevisionExecution(state.primaryWorker?.execution)).toBe(false);
    expect(isRevisionRetrackWait(state.primaryWorker?.execution)).toBe(true);
    expect(state.statusLabel).toBe('Refreshing changes');
    expect(state.supportingMessage).not.toContain('arbitrary backend');
  });

  it('does not turn an automatic revision handoff into a retry action', () => {
    const execution = {
      state: 'queued' as const,
      displayMessage: 'Waiting in the generation queue.',
      action: 'wait' as const,
      retryable: false,
      revisionState: 'replanned',
      resolutionAction: 'execute_current_revision',
    };
    expect(isRetryCurrentRevisionExecution(execution)).toBe(false);
  });

  it('treats a recovered prerequisite refusal as a wait, not a retry', () => {
    const execution = {
      state: 'blocked' as const,
      reasonCode: 'worker_prerequisite_incomplete',
      displayMessage: 'An earlier stage finished. Waiting to continue this step.',
      action: 'wait' as const,
      retryable: false,
      resolutionAction: 'wait_producer_ready',
    };
    expect(isPrerequisiteRecoveryWait(execution)).toBe(true);
    expect(isPipelineRecoveryWait(execution)).toBe(true);
    expect(isRetryCurrentRevisionExecution(execution)).toBe(false);
  });

  it('treats an open Replicate leftover window as a wait, not a red retry', () => {
    const execution = {
      state: 'blocked' as const,
      reasonCode: 'provider_transient',
      displayMessage: 'Things are busy right now. Retrying leftover references shortly.',
      action: 'wait' as const,
      retryable: true,
      resolutionAction: 'wait_provider_retry',
    };
    expect(isProviderRetryWait(execution)).toBe(true);
    expect(isPipelineRecoveryWait(execution)).toBe(true);
    expect(isRetryCurrentRevisionExecution(execution)).toBe(false);
  });

  it('converts the runtime project fence into a typed wait', () => {
    const row: WorkerStatus = {
      id: 'frame_generation',
      name: 'Frame Images',
      status: 'queued',
      progress: 0,
      message: 'Waiting for video_generation to finish',
      waitReason: 'project_fence',
      blockedByJobKey: 'video_generation',
    };
    const state = getWorkerDisplayState(project('generating_frames'), [row]);
    expect(state.primaryWorker?.execution).toMatchObject({
      state: 'blocked',
      reasonCode: 'project_execution_fence_busy',
      displayMessage: 'Waiting for another task in this project to finish.',
    });
    expect(state.statusLabel).toBe('Waiting for project');
  });

  it('keeps a fence-blocked sibling waiting even when its revision is now stale', () => {
    const row: WorkerStatus = {
      id: 'frame_generation',
      name: 'Frame Images',
      status: 'queued',
      progress: 0,
      message: 'opaque queue diagnostics',
      expectedAuthoringRevision: 'rev-a',
      currentAuthoringRevision: 'rev-b',
      revisionState: 'stale',
      replanRequired: true,
      resolutionAction: 'retry_current_revision',
      waitReason: 'project_fence',
      blockedByJobKey: 'active_authoring_job',
    };

    const state = getWorkerDisplayState(project('generating_frames'), [row]);
    expect(state.primaryWorker?.execution).toMatchObject({
      state: 'blocked',
      action: 'wait',
      retryable: false,
      reasonCode: 'project_execution_fence_busy',
    });
    expect(isRetryCurrentRevisionExecution(state.primaryWorker?.execution)).toBe(false);
  });

  it('does not match genuine pipeline failures', () => {
    const failed: WorkerStatus = {
      id: 'job-42',
      name: 'Story Atom Frame Images',
      status: 'error',
      progress: 40,
      message: 'Replicate rejected every frame',
      subProgress: { kind: 'failure', retryable: true, lastFailureMessage: 'boom' },
    };
    expect(isStatusUnavailableWorker(failed)).toBe(false);
    expect(isStatusUnavailableWorker(null)).toBe(false);
  });
});

describe('getWorkerDisplayState with an unavailable status poll', () => {
  it('keeps the placeholder out of errorWorkers and flags the connectivity state', () => {
    const state = getWorkerDisplayState(
      project('generating_assets', 0),
      workerStatusUnavailable(new Error('Failed to fetch')),
    );
    expect(state.statusUnavailable).toBe(true);
    expect(state.errorWorkers).toHaveLength(0);
    expect(state.statusLabel).toBe('Reconnecting');
    // The placeholder id must never reach API.workers.retry.
    expect(state.primaryWorker?.id).toBe(STATUS_UNAVAILABLE_WORKER_ID);
  });

  it('keeps the strip mounted at a review status so "Reconnecting" is reachable', () => {
    const state = getWorkerDisplayState(
      project('script_review', 60),
      workerStatusUnavailable(new Error('Failed to fetch')),
    );
    // No active/error/paused rows and a non-generating status: without the
    // placeholder as an activation condition the strip returns null.
    expect(state.activeWorkers).toHaveLength(0);
    expect(state.errorWorkers).toHaveLength(0);
    expect(state.showAsActive).toBe(true);
    expect(state.statusLabel).toBe('Reconnecting');
  });

  it('still reports genuine worker failures', () => {
    const failed: WorkerStatus = {
      id: 'job-42',
      name: 'Film Render',
      status: 'error',
      progress: 62,
      message: 'Clip render failed',
      // targetPhase keeps the row out of the "preproduction recovered" filter.
      targetPhase: 6,
      subProgress: { kind: 'failure', retryable: true, lastFailureMessage: 'Clip render failed' },
    };
    const state = getWorkerDisplayState(project('generating_video', 62), [failed]);
    expect(state.statusUnavailable).toBe(false);
    expect(state.errorWorkers).toHaveLength(1);
    expect(state.statusLabel).toBe('Issue');
    expect(state.primaryWorker?.id).toBe('job-42');
  });

  it('suppresses a stale reference failure after durable artifacts open review', () => {
    const staleReferenceFailure: WorkerStatus = {
      id: 'reference_build',
      name: 'Entity Reference Rendering',
      status: 'error',
      progress: 100,
      message: 'The old reference attempt failed.',
      targetPhase: 4,
      subProgress: {
        kind: 'failure',
        retryable: true,
        lastFailureMessage: 'The old reference attempt failed.',
      },
    };
    const completedOutline: WorkerStatus = {
      id: 'atom_outline',
      name: 'Atom Outline',
      status: 'complete',
      progress: 100,
      message: 'Pipeline job completed',
      targetPhase: 1,
    };

    const state = getWorkerDisplayState(
      project('reference_review', 58),
      [staleReferenceFailure, completedOutline],
    );

    expect(state.displayWorkers).toEqual([completedOutline]);
    expect(state.errorWorkers).toHaveLength(0);
    expect(state.showAsActive).toBe(false);
  });

  it('does not let a recovered lower-phase failure outrank current generation', () => {
    const oldPreproductionFailure: WorkerStatus = {
      id: 'preproduction_build',
      name: 'Spatial Scene Plan',
      status: 'error',
      progress: 100,
      message: 'An earlier spatial attempt failed.',
      targetPhase: 3,
    };
    const currentReferenceRun: WorkerStatus = {
      id: 'reference_build',
      name: 'Entity Reference Rendering',
      status: 'running',
      progress: 40,
      message: 'Rendering entity references...',
      targetPhase: 4,
    };

    const state = getWorkerDisplayState(
      project('generating_references', 50),
      [oldPreproductionFailure, currentReferenceRun],
    );

    expect(state.displayWorkers).toEqual([currentReferenceRun]);
    expect(state.errorWorkers).toHaveLength(0);
    expect(state.primaryWorker?.id).toBe('reference_build');
    expect(state.statusLabel).toBe('In progress');
  });

  it('prefers an in-flight worker over an older failure at the same phase', () => {
    const oldScriptFailure: WorkerStatus = {
      id: 'script_generation',
      name: 'Script Authoring',
      status: 'error',
      progress: 100,
      message: 'An earlier script attempt failed.',
      targetPhase: 5,
    };
    const currentFrameRun: WorkerStatus = {
      id: 'frame_generation',
      name: 'Story Atom Frame Images',
      status: 'queued',
      progress: 0,
      message: 'Waiting in queue',
      targetPhase: 5,
    };

    const state = getWorkerDisplayState(
      project('generating_frames', 68),
      [oldScriptFailure, currentFrameRun],
    );

    expect(state.displayWorkers).toEqual([currentFrameRun]);
    expect(state.errorWorkers).toHaveLength(0);
    expect(state.primaryWorker?.id).toBe('frame_generation');
  });

  it('reports a blocked pipeline ledger as a typed wait', () => {
    const blocked: PipelineBlockedRecord = {
      phase: 5,
      phaseLabel: 'Phase 5',
      reason: 'composed_frames_incomplete',
      blockedAt: '2026-07-24T00:00:00Z',
    } as PipelineBlockedRecord;
    const state = getWorkerDisplayState(project('generating_frames', 30), [], blocked);
    expect(state.statusUnavailable).toBe(false);
    expect(state.errorWorkers).toHaveLength(1);
    expect(state.statusLabel).toBe('Waiting');
    expect(state.primaryWorker?.execution?.state).toBe('blocked');
  });
});

describe('tail pipeline worker fallback', () => {
  it('keeps deliverable assembly visible while export is generating', () => {
    expect(fallbackWorkers('generating_export', 96)).toEqual([
      expect.objectContaining({
        id: 'phase-export',
        name: 'Final package',
        status: 'running',
        progress: 96,
      }),
    ]);
  });
});

describe('typed execution/readiness semantics', () => {
  it('renders stale authoring as replanning, not a red failure', () => {
    const state = getWorkerDisplayState(
      project('generating_video', 85),
      [],
      null,
      {
        state: 'replanning',
        readiness: 'stale',
        reasonCode: 'authoring_revision_mismatch',
        displayMessage: 'Story changes were detected. The generation plan is being refreshed.',
        action: 'replan',
        retryable: false,
        lane: 'clips',
        revisions: { current: 'B', expected: 'A', match: false },
      },
    );

    expect(state.statusLabel).toBe('Refreshing changes');
    expect(state.supportingMessage).toContain('generation plan is being refreshed');
    expect(state.errorWorkers).toHaveLength(0);
    expect(state.primaryWorker?.execution?.readiness).toBe('stale');
  });

  it.each([
    ['project_execution_fence_busy', 'Waiting for project'],
    ['worker_build_revision_mismatch', 'Waiting for worker'],
    ['required_reference_missing', 'Waiting for references'],
  ])('maps %s without parsing a backend message', (reasonCode, expectedLabel) => {
    const worker: WorkerStatus = {
      id: 'video_generation',
      name: 'Video render',
      status: 'queued',
      progress: 0,
      message: 'opaque diagnostics that may change',
      execution: {
        state: 'blocked',
        reasonCode,
        displayMessage: 'Waiting safely.',
        action: 'wait',
        retryable: false,
      },
    };

    expect(getWorkerDisplayState(project('generating_video'), [worker]).statusLabel)
      .toBe(expectedLabel);
  });

  it('uses safe failed-state copy instead of a provider traceback', () => {
    const worker: WorkerStatus = {
      id: 'video_generation',
      name: 'Video render',
      status: 'error',
      progress: 20,
      targetPhase: 6,
      message: 'Traceback: PUT /storage/v1/object/private -> 500',
      execution: {
        state: 'failed',
        reasonCode: 'execution_failed',
        displayMessage: 'This step stopped before it finished.',
        action: 'retry',
        retryable: true,
      },
    };

    const state = getWorkerDisplayState(project('generating_video'), [worker]);
    expect(state.statusLabel).toBe('Needs attention');
    expect(state.supportingMessage).toBe('This step stopped before it finished.');
    expect(state.supportingMessage).not.toContain('storage');
  });

  it('treats leftover Story Atom clips as a wait, not Try again', () => {
    const execution = {
      state: 'blocked' as const,
      reasonCode: 'waiting_for_story_atom',
      displayMessage: 'Some clips are waiting for Story Atom. Ready clips already rendered.',
      action: 'wait' as const,
      retryable: false,
      resolutionAction: 'wait_story_atom',
    };
    expect(isStoryAtomLeftoverWait(execution)).toBe(true);
    expect(isPipelineRecoveryWait(execution)).toBe(true);

    const worker: WorkerStatus = {
      id: 'video_generation',
      name: 'Video render',
      status: 'error',
      progress: 85,
      message: 'Some clips are waiting for Story Atom. Ready clips already rendered.',
      execution,
    };
    const state = getWorkerDisplayState(project('generating_video'), [worker]);
    expect(state.errorWorkers).toEqual([]);
    expect(state.statusLabel).not.toBe('Needs attention');
    expect(state.statusLabel).not.toBe('Issue');
  });
});
