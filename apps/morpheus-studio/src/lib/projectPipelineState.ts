import { GENERATING_PROJECT_STATUSES, executionStateLabel, humanizeWorkerFailure } from './pipelineDisplay';
import type { Project } from '../types';

export type ProjectPipelineAttentionTone = 'error' | 'paused' | 'waiting';

export interface ProjectPipelineAttention {
  tone: ProjectPipelineAttentionTone;
  label: string;
  detail: string;
}

/**
 * A durable review/complete status outranks an old queue failure.
 *
 * Queue rows are an execution log, not the workflow authority. They are only
 * actionable while the reconciled project status says that stage is still
 * generating; otherwise the Story Atom approval/artifact state has already
 * moved the project beyond that attempt.
 */
export function isPipelineFailureActionable(
  status: Project['status'],
  workerStatus?: string | null,
  _options: { hasAuthoritativeStageArtifacts?: boolean } = {},
): boolean {
  const failed = String(workerStatus || '').trim().toLowerCase();
  return (
    (failed === 'error' || failed === 'failed') &&
    GENERATING_PROJECT_STATUSES.includes(status)
  );
}

/**
 * True when a queue row failed but the durable result later completed.
 *
 * A completed-after-failure reference_build can stay `error` on the queue
 * while plates are complete and the review gate is open. That row must not
 * keep painting the continue control as a live failure.
 */
export function isHistoricalPipelineFailure(
  execution?: {
    statusClass?: string | null;
    reasonCode?: string | null;
    action?: string | null;
  } | null,
): boolean {
  if (!execution) return false;
  return (
    execution.statusClass === 'failed_nonblocking' ||
    execution.reasonCode === 'historical_failed_attempt' ||
    (execution.reasonCode === 'worker_prerequisite_incomplete' &&
      execution.action === 'wait')
  );
}

/**
 * Compact dashboard health derived from the latest durable queue row.
 * Creative status alone cannot distinguish active generation from a failed
 * or cancelled worker, which previously left stale cards looking healthy.
 */
export function projectPipelineAttention(
  project: Pick<Project, 'status' | 'pipelineJob'>,
): ProjectPipelineAttention | null {
  if (!GENERATING_PROJECT_STATUSES.includes(project.status)) {
    return null;
  }

  const job = project.pipelineJob;
  if (!job) {
    return {
      tone: 'waiting',
      label: 'Waiting for worker',
      detail: 'No active pipeline job is attached to this generating stage.',
    };
  }

  const execution = job.execution;
  if (isHistoricalPipelineFailure(execution)) {
    return {
      tone: 'waiting',
      label: executionStateLabel(execution) || 'Waiting',
      detail:
        execution?.displayMessage ||
        'An earlier attempt failed. The durable result later completed.',
    };
  }
  if (execution?.state === 'replanning') {
    return {
      tone: execution.retryable && execution.action === 'retry' ? 'error' : 'waiting',
      label: executionStateLabel(execution) || 'Refreshing changes',
      detail: execution.displayMessage,
    };
  }
  if (execution?.state === 'blocked' || execution?.state === 'awaiting_user_gate') {
    return {
      tone: 'waiting',
      label: executionStateLabel(execution) || 'Waiting',
      detail: execution.displayMessage,
    };
  }
  if (execution?.state === 'paused') {
    return {
      tone: 'paused',
      label: 'Paused',
      detail: execution.displayMessage,
    };
  }
  if (execution?.state === 'failed') {
    return {
      tone: 'error',
      label: 'Needs attention',
      detail: execution.displayMessage,
    };
  }

  const status = job.status.trim().toLowerCase();
  if (job.cancelRequested || status === 'cancel_requested' || status === 'cancelled') {
    return {
      tone: 'paused',
      label: 'Paused',
      detail: 'Pipeline work is paused and can be resumed from the workspace.',
    };
  }
  if (status === 'error' || status === 'failed') {
    return {
      tone: 'error',
      label: 'Needs attention',
      detail: humanizeWorkerFailure(job.message || 'The latest pipeline job failed.'),
    };
  }
  if (status === 'complete') {
    return {
      tone: 'waiting',
      label: 'Waiting to resume',
      detail: 'The latest job completed, but the project has not advanced to its next checkpoint.',
    };
  }
  return null;
}
