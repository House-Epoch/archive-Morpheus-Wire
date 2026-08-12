import { describe, expect, it } from 'vitest';
import type { PipelineBlockedRecord, Project, WorkerStatus } from '../types';
import {
  STATUS_UNAVAILABLE_WORKER_ID,
  fallbackWorkers,
  getWorkerDisplayState,
  isStatusUnavailableWorker,
  workerStatusUnavailable,
} from './workerActivityState';

function project(status: string, progress = 0): Project {
  return { id: 'p1', name: 'Test', status, progress } as Project;
}

describe('workerStatusUnavailable', () => {
  it('marks the placeholder row as a status-poll failure, not a failed job', () => {
    const [row] = workerStatusUnavailable(new Error('503 queue lookup failed'));
    expect(row.id).toBe(STATUS_UNAVAILABLE_WORKER_ID);
    expect(row.subProgress?.kind).toBe('status_unavailable');
    expect(row.subProgress?.retryable).toBe(false);
    expect(row.subProgress?.lastFailureMessage).toBe('503 queue lookup failed');
    expect(isStatusUnavailableWorker(row)).toBe(true);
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

  it('still reports a blocked pipeline ledger as a failure', () => {
    const blocked: PipelineBlockedRecord = {
      phase: 5,
      phaseLabel: 'Phase 5',
      reason: 'composed_frames_incomplete',
      blockedAt: '2026-07-24T00:00:00Z',
    } as PipelineBlockedRecord;
    const state = getWorkerDisplayState(project('generating_frames', 30), [], blocked);
    expect(state.statusUnavailable).toBe(false);
    expect(state.errorWorkers).toHaveLength(1);
    expect(state.statusLabel).toBe('Issue');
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
