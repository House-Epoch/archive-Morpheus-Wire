import { GENERATING_PROJECT_STATUSES } from './pipelineDisplay';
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
  options: { hasAuthoritativeStageArtifacts?: boolean } = {},
): boolean {
  const failed = String(workerStatus || '').trim().toLowerCase();
  return (
    (failed === 'error' || failed === 'failed') &&
    GENERATING_PROJECT_STATUSES.includes(status) &&
    !options.hasAuthoritativeStageArtifacts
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

  const status = job.status.trim().toLowerCase();
  if (job.cancelRequested || status === 'cancel_requested' || status === 'cancelled') {
    return {
      tone: 'paused',
      label: 'Paused',
      detail: job.message || 'Pipeline work was cancelled and can be resumed from the workspace.',
    };
  }
  if (status === 'error' || status === 'failed') {
    return {
      tone: 'error',
      label: 'Needs attention',
      detail: job.message || 'The latest pipeline job failed.',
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
