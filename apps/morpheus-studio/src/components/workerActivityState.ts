import type { PipelineBlockedRecord, Project, WorkerStatus } from '../types';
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
      message: 'Building the outline and spatial scene plan...',
    },
    generating_references: {
      id: 'phase-references',
      name: PIPELINE_WORKER_NAMES.referencePopulate,
      status: 'running',
      progress,
      message: 'Rendering cast, location, and prop references...',
    },
    generating_script: {
      id: 'phase-script',
      name: PIPELINE_WORKER_NAMES.scriptAuthoring,
      status: 'running',
      progress,
      message: 'Writing beats and spatial action...',
    },
    generating_frames: {
      id: 'phase-frames',
      name: PIPELINE_WORKER_NAMES.frameGeneration,
      status: 'running',
      progress,
      message: 'Generating six spatial camera frames for each beat...',
    },
    generating_video: {
      id: 'phase-video',
      name: PIPELINE_WORKER_NAMES.videoGeneration,
      status: 'running',
      progress,
      message: 'Rendering film clips from approved timeline frames...',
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

function blockedWorker(
  blocked: PipelineBlockedRecord,
  progress: number,
): WorkerStatus {
  const phase = Math.max(1, Math.min(7, Number(blocked.phase) || 1));
  const [id, targetPhase, name] =
    phase <= 1
      ? ['skeleton_generation', 1, PIPELINE_WORKER_NAMES.creativeOutline]
      : phase <= 3
        ? ['preproduction_build', 3, PIPELINE_WORKER_NAMES.creativeBuild]
        : phase === 4
          ? ['reference_build', 4, PIPELINE_WORKER_NAMES.referencePopulate]
          : phase === 5
            ? ['frame_generation', 5, PIPELINE_WORKER_NAMES.frameGeneration]
            : ['video_generation', 6, PIPELINE_WORKER_NAMES.videoGeneration];
  const detailMessage =
    blocked.details && typeof blocked.details.message === 'string'
      ? blocked.details.message.trim()
      : '';
  const reason = blocked.reason.replace(/_/g, ' ').replace(/\b\w/g, (value) => value.toUpperCase());
  const message = detailMessage || `${blocked.phaseLabel} blocked — ${reason}`;

  return {
    id,
    name,
    status: 'error',
    progress: clampProgress(progress),
    message,
    targetPhase,
    activePhase: phase,
    cancellable: false,
    subProgress: {
      kind: 'failure',
      retryable: true,
      lastFailureMessage: message,
    },
    statusAsOf: blocked.blockedAt ?? null,
  };
}

export function getWorkerDisplayState(
  currentProject: Project | null,
  workers: WorkerStatus[],
  pipelineBlocked: PipelineBlockedRecord | null = null,
) {
  // Entity Approval is entered only after the preproduction transaction has
  // committed. A durable queue row can still contain an earlier failed
  // preproduction attempt (for example after deterministic recovery), but it
  // must not keep the shell in a blocked state once the project has advanced
  // past Phase 3. Keep that history in diagnostics; suppress it from the live
  // operator strip so the active review gate remains actionable.
  const preproductionRecovered = new Set([
    'entity_review',
    'generating_references',
    'reference_review',
    'generating_script',
    'script_review',
    'generating_frames',
    'timeline_review',
    'generating_video',
    'complete',
  ]).has(currentProject?.status ?? '');
  // A timeline review is only reachable once the frame gate is satisfied.
  // A cold replica can retain an older inferred Phase-5 block while its
  // media is serving from Storage; do not let that stale diagnostic obscure
  // the actionable timeline approval. Diagnostics retains the history.
  const framesRecovered = new Set([
    'timeline_review',
    'generating_video',
    'complete',
  ]).has(currentProject?.status ?? '');
  const liveWorkers = preproductionRecovered
    ? workers.filter((worker) => !(worker.status === 'error' && (worker.targetPhase ?? 0) <= 3))
    : workers;
  const liveBlocked = (
    (preproductionRecovered && (pipelineBlocked?.phase ?? 0) <= 3)
    || (framesRecovered && (pipelineBlocked?.phase ?? 0) <= 5)
  )
    ? null
    : pipelineBlocked;
  const displayWorkers = liveWorkers.length
    ? liveWorkers
    : liveBlocked
      ? [blockedWorker(liveBlocked, currentProject?.progress ?? 0)]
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
  // Error rows must win the headline: if the backend has already marked
  // the job failed, showing an older running/queued row hides the only state
  // that needs user action.
  const primaryWorker =
    errorWorkers[0] ??
    activeWorkers.find((worker) => worker.status === 'running') ??
    activeWorkers.find((worker) => worker.status === 'queued') ??
    pausedWorkers[0] ??
    activeWorkers[0] ??
    displayWorkers[0];
  const isQueuedOnly =
    !!primaryWorker &&
    primaryWorker.status === 'queued' &&
    !displayWorkers.some((worker) => worker.status === 'running');

  const allComplete = displayWorkers.length > 0 && completedWorkers.length === displayWorkers.length;
  const targetProgress = (() => {
    if (!primaryWorker) {
      return 0;
    }
    if (allComplete) {
      return 100;
    }
    if (isQueuedOnly) {
      return 0;
    }
    if (primaryWorker.status === 'error') {
      return Math.min(clampProgress(primaryWorker.progress), 99);
    }
    return clampProgress(primaryWorker.progress);
  })();

  const hasOperatorWaitReason = Boolean(
    primaryWorker?.waitReason ||
      (primaryWorker?.message &&
        /not a free-slot|build revision|sidecar preflight|preflight|requeued|waiting for/i.test(
          primaryWorker.message,
        )),
  );

  const statusLabel =
    allComplete
      ? 'Complete'
      : primaryWorker?.status === 'running'
        ? hasOperatorWaitReason && /preflight/i.test(primaryWorker?.message || '')
          ? 'Waiting (preflight)'
          : 'In progress'
        : primaryWorker?.status === 'queued'
          ? hasOperatorWaitReason
            ? /revision/i.test(primaryWorker?.message || '')
              ? 'Waiting (revision)'
              : /preflight/i.test(primaryWorker?.message || '')
                ? 'Waiting (preflight)'
                : 'Waiting'
            : (primaryWorker.queuePosition ?? null) !== null && (primaryWorker.queuePosition ?? 0) <= 0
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
    allComplete
      ? 'All workers complete'
      : primaryWorker?.name || 'Worker queue';

  // Queued jobs get a specific supporting message that includes the
  // queue position when the backend supplied one. Prefer operator wait
  // reasons (revision pin, sidecar preflight, backoff) over generic
  // "slot available" copy — that string hid multi-minute thrash.
  let supportingMessage: string;
  if (primaryWorker?.status === 'queued' || primaryWorker?.status === 'running') {
    if (hasOperatorWaitReason && primaryWorker?.message) {
      supportingMessage = primaryWorker.message;
    } else if (primaryWorker?.status === 'queued') {
      const pos = primaryWorker.queuePosition ?? null;
      if (pos !== null && pos <= 0) {
        supportingMessage = 'Starting shortly — a worker slot is available.';
      } else if (pos && pos > 1) {
        const ahead = pos - 1;
        // Copy is deliberately vague about *how many* workers run in
        // parallel — the cap lives in MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS
        // and can change per deploy. "Will start shortly" matches reality
        // whether the backend has 1 or N slots.
        supportingMessage = `Waiting in queue — ${ahead} job${ahead === 1 ? '' : 's'} ahead.`;
      } else {
        supportingMessage = 'Next up — starting as soon as a slot frees up.';
      }
    } else {
      supportingMessage =
        primaryWorker?.message ||
        `${activeWorkers.length} worker${activeWorkers.length === 1 ? '' : 's'} active`;
    }
  } else {
    supportingMessage =
      primaryWorker?.message ||
      (allComplete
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
