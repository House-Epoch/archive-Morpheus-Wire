import type { Project, WorkerStatus } from '../types';
import { GENERATING_PROJECT_STATUSES, PIPELINE_WORKER_NAMES } from '../lib/pipelineDisplay';

function clampProgress(value: number): number {
  return Math.max(0, Math.min(100, value));
}

export function fallbackWorkers(status: string | undefined, progress: number): WorkerStatus[] {
  if (!status) {
    return [];
  }

  const workerMap: Record<string, WorkerStatus> = {
    generating_assets: {
      id: 'phase-assets',
      name: PIPELINE_WORKER_NAMES.creativeBuild,
      status: 'running',
      progress,
      message: 'Writing scenes with REP coordination and preparing the timeline...',
    },
    generating_references: {
      id: 'phase-references',
      name: PIPELINE_WORKER_NAMES.referencePopulate,
      status: 'running',
      progress,
      message: 'Populating cast, location, and prop reference images...',
    },
    generating_frames: {
      id: 'phase-frames',
      name: 'Frame Generation',
      status: 'running',
      progress,
      message: 'Generating timeline frames...',
    },
    generating_video: {
      id: 'phase-video',
      name: 'Video Generation',
      status: 'running',
      progress,
      message: 'Rendering video outputs...',
    },
  };

  return workerMap[status] ? [workerMap[status]] : [];
}

export function workerStatusUnavailable(error: unknown): WorkerStatus[] {
  const detail = error instanceof Error && error.message.trim()
    ? error.message.trim()
    : 'Pipeline queue status is unavailable.';
  return [
    {
      id: 'pipeline-queue-status',
      name: 'Pipeline Queue',
      status: 'error',
      progress: 0,
      message: 'Pipeline queue status unavailable',
      subProgress: {
        kind: 'failure',
        retryable: false,
        lastFailureMessage: detail,
      },
      statusAsOf: new Date().toISOString(),
    },
  ];
}

export function getWorkerDisplayState(currentProject: Project | null, workers: WorkerStatus[]) {
  const displayWorkers = workers.length
    ? workers
    : fallbackWorkers(currentProject?.status, currentProject?.progress ?? 0);
  // activeWorkers surfaces anything ticking toward completion — including
  // queued rows, so the overlay keeps rendering while we wait for the
  // worker to claim the job. Queued jobs are visually distinct downstream
  // (separate statusLabel + progress-bar styling).
  const activeWorkers = displayWorkers.filter(
    (worker) => worker.status === 'running' || worker.status === 'idle' || worker.status === 'queued',
  );
  const completedWorkers = displayWorkers.filter((worker) => worker.status === 'complete');
  const errorWorkers = displayWorkers.filter((worker) => worker.status === 'error');
  // Paused workers keep the strip rendered (so the user sees "Paused" +
  // Resume) but are not "active" forward-progress workers.
  const pausedWorkers = displayWorkers.filter((worker) => worker.status === 'paused');
  // Prefer a running worker over a queued one when picking the primary —
  // that way if the user has two jobs, one in flight and one waiting, the
  // headline follows the one actually doing work. Falls back to the queued
  // row if nothing is running yet.
  const primaryWorker =
    activeWorkers.find((worker) => worker.status === 'running') ??
    activeWorkers.find((worker) => worker.status === 'queued') ??
    pausedWorkers[0] ??
    activeWorkers[0] ??
    displayWorkers[0];
  const isQueuedOnly =
    !!primaryWorker &&
    primaryWorker.status === 'queued' &&
    !displayWorkers.some((worker) => worker.status === 'running');

  // Queued jobs report progress=0 from the backend; including them
  // would drag a running job's % down. Error jobs report progress=100
  // (a worker-side "this row is finalized" sentinel set by
  // `update_pipeline_job(status='error', progress=100)`); including
  // them in the average makes a single-failed-job project render the
  // bar at 100% next to a "Failed" badge — visually contradictory and
  // the source of the user-reported "progress bar shows a failure
  // when there isn't one" complaint (2026-04-28). Exclude both so the
  // bar reflects only workers that can still make real forward
  // progress. The Failed badge already communicates the error state
  // separately via `subProgress.kind === 'failure'`.
  const progressWorkers = displayWorkers.filter(
    (worker) =>
      worker.status !== 'queued' &&
      worker.status !== 'error' &&
      worker.status !== 'paused',
  );
  const derivedProgress =
    progressWorkers.length === 0
      ? 0
      : progressWorkers.reduce((total, worker) => {
          const workerProgress = worker.status === 'complete' ? 100 : clampProgress(worker.progress);
          return total + workerProgress;
        }, 0) / progressWorkers.length;
  const targetProgress = clampProgress(
    Math.max(currentProject?.progress ?? 0, derivedProgress),
  );

  const statusLabel =
    completedWorkers.length === displayWorkers.length
      ? 'Complete'
      : primaryWorker?.status === 'running'
        ? 'In progress'
        : primaryWorker?.status === 'queued'
          ? (primaryWorker.queuePosition ?? null) !== null && (primaryWorker.queuePosition ?? 0) <= 0
            ? 'Starting shortly'
            : 'Waiting in queue'
          : primaryWorker?.status === 'idle'
            ? 'Queued'
            : primaryWorker?.status === 'paused'
              ? 'Paused'
              : primaryWorker?.status === 'error'
                ? 'Issue'
                : 'Standby';
  const headline =
    completedWorkers.length === displayWorkers.length
      ? 'All workers complete'
      : primaryWorker?.name || 'Worker queue';

  // Queued jobs get a specific supporting message that includes the
  // queue position when the backend supplied one. This is the primary
  // "don't think work is happening yet" signal the user asked for.
  let supportingMessage: string;
  if (primaryWorker?.status === 'queued') {
    const pos = primaryWorker.queuePosition ?? null;
    if (pos !== null && pos <= 0) {
      supportingMessage = 'A worker slot is available; this build should start on the next worker poll.';
    } else if (pos && pos > 1) {
      const ahead = pos - 1;
      // Copy is deliberately vague about *how many* workers run in
      // parallel — the cap lives in SCREENWIRE_WORKER_MAX_CONCURRENT_JOBS
      // and can change per deploy. "Will start shortly" matches reality
      // whether the backend has 1 or N slots.
      supportingMessage = `Waiting in queue — ${ahead} job${ahead === 1 ? '' : 's'} ahead. Will start shortly as a worker slot frees up.`;
    } else {
      supportingMessage = 'Next up — will start as soon as a worker slot frees up.';
    }
  } else {
    supportingMessage =
      primaryWorker?.message ||
      (completedWorkers.length === displayWorkers.length
        ? 'Pipeline pass finished successfully.'
        : `${activeWorkers.length} worker${activeWorkers.length === 1 ? '' : 's'} active`);
  }

  const showAsActive =
    activeWorkers.length > 0 ||
    errorWorkers.length > 0 ||
    pausedWorkers.length > 0 ||
    GENERATING_PROJECT_STATUSES.includes(currentProject?.status ?? 'draft');

  return {
    displayWorkers,
    activeWorkers,
    completedWorkers,
    errorWorkers,
    primaryWorker,
    targetProgress,
    statusLabel,
    headline,
    supportingMessage,
    showAsActive,
    // Flag for the overlay so it can switch to a "queue placeholder"
    // visual (no filled progress bar, pulsing copy) instead of rendering
    // a green/amber 0%→100% bar.
    isQueuedOnly,
  };
}
