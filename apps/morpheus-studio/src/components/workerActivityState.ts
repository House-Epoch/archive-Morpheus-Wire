import type { ExecutionState, PipelineBlockedRecord, Project, WorkerStatus } from '../types';
import {
  GENERATING_PROJECT_STATUSES,
  PIPELINE_WORKER_NAMES,
  executionStateLabel,
  humanizeWorkerFailure,
} from '../lib/pipelineDisplay';
import { isHistoricalPipelineFailure, isPipelineFailureActionable } from '../lib/projectPipelineState';

/** Keep the header and story surfaces on the same current worker authority. */
export function projectExecutionForDisplay(workers: readonly WorkerStatus[], fallback?: ExecutionState | null): ExecutionState | null {
  const priority: Record<string, number> = { replanning: 80, failed: 90, generating: 70, queued: 60, blocked: 50, paused: 40 };
  return workers.map(workerWithRuntimeExecution)
    .map((worker) => worker.execution)
    .filter((value): value is ExecutionState => Boolean(value))
    .filter((value) => !isHistoricalPipelineFailure(value))
    .sort((left, right) => (priority[right.state] || 0) - (priority[left.state] || 0))[0] || fallback || null;
}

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
      message: 'Writing each scene frame by frame...',
    },
    generating_frames: {
      id: 'phase-frames',
      name: PIPELINE_WORKER_NAMES.frameGeneration,
      status: 'running',
      progress,
      message: 'Rendering Story Atom images for each authored frame...',
    },
    generating_video: {
      id: 'phase-video',
      name: PIPELINE_WORKER_NAMES.videoGeneration,
      status: 'running',
      progress,
      message: 'Produce: video agents done, rendering ready clips...',
    },
    generating_export: {
      id: 'phase-export',
      name: PIPELINE_WORKER_NAMES.exportAssembly,
      status: 'running',
      progress,
      message: 'Assembling final deliverables...',
    },
  };

  return workerMap[status] ? [workerMap[status]] : [];
}

/**
 * Synthetic id for the "we could not read the queue" placeholder row. It is
 * not a `morpheuswire_pipeline_jobs` id, so it must never be handed to
 * `API.workers.retry` — callers use `isStatusUnavailableWorker` to keep it
 * out of failure/retry paths.
 */
export const STATUS_UNAVAILABLE_WORKER_ID = 'pipeline-queue-status';

/**
 * A `/workers` poll that failed (the sidecar answers 503 when the queue
 * lookup errors) is a connectivity problem, not a failed pipeline job. The
 * row below reports that distinctly so the shell can say "reconnecting"
 * instead of flipping the ProgressButton to a red RETRY for a job id that
 * does not exist.
 */
export function workerStatusUnavailable(_error: unknown): WorkerStatus[] {
  const detail = 'Pipeline queue status is temporarily unavailable. Reconnecting…';
  return [
    {
      id: STATUS_UNAVAILABLE_WORKER_ID,
      name: 'Pipeline Queue',
      status: 'error',
      progress: 0,
      message: 'Pipeline queue status unavailable',
      subProgress: {
        kind: 'status_unavailable',
        retryable: false,
        lastFailureMessage: detail,
      },
      statusAsOf: new Date().toISOString(),
    },
  ];
}

/**
 * True for the placeholder above. Genuine pipeline failures (worker rows and
 * blocked-ledger rows) never match, so failure reporting is unaffected.
 */
export function isStatusUnavailableWorker(
  worker: Pick<WorkerStatus, 'id' | 'subProgress'> | null | undefined,
): boolean {
  if (!worker) return false;
  return (
    worker.subProgress?.kind === 'status_unavailable' ||
    worker.id === STATUS_UNAVAILABLE_WORKER_ID
  );
}

export const REVISION_RETRACK_WAIT_COPY =
  'Story Atom is refreshing the package. Waiting to continue on the current revision.';

/** A stale Story Atom fence that requires an explicit retry, not a passive wait. */
export function isRetryCurrentRevisionExecution(
  execution: ExecutionState | null | undefined,
): boolean {
  return Boolean(
    execution?.state === 'replanning' &&
      execution.retryable &&
      (execution.action === 'retry' ||
        execution.resolutionAction === 'retry_current_revision' ||
        execution.resolutionAction === 'replan_retry'),
  );
}

/** Story Atom moved the package fingerprint; Studio waits while Morpheus retraces. */
export function isRevisionRetrackWait(
  execution: ExecutionState | null | undefined,
): boolean {
  if (!execution) return false;
  if (isRetryCurrentRevisionExecution(execution)) return false;
  return (
    execution.reasonCode === 'authoring_revision_mismatch' ||
    execution.resolutionAction === 'wait_current_revision' ||
    (execution.state === 'replanning' && execution.action === 'wait')
  );
}

/** A leftover upstream error later completed; this consumer is waiting, not failed. */
export function isPrerequisiteRecoveryWait(
  execution: ExecutionState | null | undefined,
): boolean {
  if (!execution) return false;
  return (
    execution.reasonCode === 'worker_prerequisite_incomplete' &&
    (execution.action === 'wait' ||
      execution.resolutionAction === 'wait_producer_ready')
  );
}

/** Replicate high-demand leftover is still inside the auto-retry window. */
export function isProviderRetryWait(
  execution: ExecutionState | null | undefined,
): boolean {
  if (!execution) return false;
  return (
    execution.reasonCode === 'provider_transient' &&
    (execution.action === 'wait' ||
      execution.resolutionAction === 'wait_provider_retry')
  );
}

/** Leftover Story Atom clips are waiting; Produce stays on the wave, not Retry. */
export function isStoryAtomLeftoverWait(
  execution: ExecutionState | null | undefined,
): boolean {
  if (!execution) return false;
  if (execution.reasonCode !== 'waiting_for_story_atom') return false;
  if (execution.retryable) return false;
  return (
    execution.action === 'wait' ||
    execution.resolutionAction === 'wait_story_atom' ||
    execution.state === 'blocked'
  );
}

export function isPipelineRecoveryWait(
  execution: ExecutionState | null | undefined,
): boolean {
  return (
    isRevisionRetrackWait(execution) ||
    isPrerequisiteRecoveryWait(execution) ||
    isProviderRetryWait(execution) ||
    isStoryAtomLeftoverWait(execution)
  );
}

/** Fold runtime-added fence/revision evidence back into the typed DTO.
 *
 * The sidecar runtime verifies the current Story Atom revision and project
 * fence after the durable row has been converted. Keeping this adapter at the
 * client boundary means those orthogonal facts cannot fall back to parsing a
 * later copy-edited `message` field.
 */
export function workerWithRuntimeExecution(worker: WorkerStatus): WorkerStatus {
  const base = worker.execution;
  // The server classifies terminal attempts and their supported action. A
  // retained revision marker cannot turn that failure back into live work.
  if (worker.status === 'error' && base) return worker;
  const current = worker.currentAuthoringRevision || base?.revisions?.current || null;
  const expected = worker.expectedAuthoringRevision || base?.revisions?.expected || null;
  const revisions = {
    ...(base?.revisions || {}),
    current,
    expected,
    match: current && expected ? current === expected : base?.revisions?.match ?? null,
  };
  const revisionState = worker.revisionState || base?.revisionState || null;
  const isProjectFenceWait = Boolean(
    worker.waitReason === 'project_fence' ||
      worker.waitReason === 'project_execution_fence_busy' ||
      worker.blockedByJobKey,
  );

  if (!isProjectFenceWait && (worker.replanRequired || revisionState === 'stale')) {
    return {
      ...worker,
      execution: {
        ...(base || {}),
        state: 'replanning',
        readiness: 'stale',
        reasonCode: 'authoring_revision_mismatch',
        displayMessage: REVISION_RETRACK_WAIT_COPY,
        action: 'wait',
        retryable: false,
        revisions,
        revisionState,
        replanRequired: true,
        resolutionAction: 'wait_current_revision',
      },
    };
  }

  if (isProjectFenceWait) {
    return {
      ...worker,
      execution: {
        ...(base || {}),
        state: 'blocked',
        reasonCode: 'project_execution_fence_busy',
        displayMessage: 'Waiting for another task in this project to finish.',
        action: 'wait',
        retryable: false,
        revisions,
        revisionState,
        fence: {
          ...(base?.fence || {}),
          expiresAt: worker.projectFenceExpiresAt || base?.fence?.expiresAt || null,
          blockedByJobKey: worker.blockedByJobKey || base?.fence?.blockedByJobKey || null,
        },
      },
    };
  }

  if (expected && (revisionState === 'missing' || revisionState === 'unavailable')) {
    return {
      ...worker,
      execution: {
        ...(base || {}),
        state: 'blocked',
        reasonCode: 'authoring_revision_unavailable',
        displayMessage: 'Checking the current story revision before generation starts.',
        action: 'wait',
        retryable: false,
        revisions,
        revisionState,
      },
    };
  }

  if (base && (current || expected || revisionState)) {
    return {
      ...worker,
      execution: { ...base, revisions, revisionState },
    };
  }
  return worker;
}

function blockedWorker(
  blocked: PipelineBlockedRecord,
  progress: number,
): WorkerStatus {
  const phase = Math.max(1, Math.min(7, Number(blocked.phase) || 1));
  const [id, targetPhase, name] =
    phase <= 1
      ? ['atom_outline', 1, PIPELINE_WORKER_NAMES.atomOutline]
      : phase <= 3
        ? ['preproduction_build', 3, PIPELINE_WORKER_NAMES.creativeBuild]
        : phase === 4
        ? ['reference_build', 4, PIPELINE_WORKER_NAMES.referencePopulate]
        : phase === 5
          ? ['frame_generation', 5, PIPELINE_WORKER_NAMES.frameGeneration]
          : phase === 6
            ? ['video_generation', 6, PIPELINE_WORKER_NAMES.videoGeneration]
            : ['export', 7, PIPELINE_WORKER_NAMES.exportAssembly];
  const detailMessage =
    blocked.execution?.displayMessage || '';
  const reason = blocked.reason.replace(/_/g, ' ').replace(/\b\w/g, (value) => value.toUpperCase());
  const message = detailMessage || `${blocked.phaseLabel} blocked — ${reason}`;
  const execution: ExecutionState = blocked.execution || {
    state: 'blocked',
    reasonCode: blocked.reason || 'pipeline_blocked',
    displayMessage: 'This step is waiting for required output before it can continue.',
    action: 'retry',
    retryable: true,
  };

  return {
    id,
    name,
    status: 'error',
    progress: clampProgress(progress),
    message,
    execution,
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

function executionWorker(execution: ExecutionState, progress: number): WorkerStatus {
  const status: WorkerStatus['status'] =
    execution.state === 'failed'
      ? 'error'
      : execution.state === 'paused'
        ? 'paused'
        : execution.state === 'generating'
          ? 'running'
          : execution.state === 'queued' || execution.state === 'replanning' || execution.state === 'blocked'
            ? 'queued'
            : execution.state === 'complete'
              ? 'complete'
              : 'idle';
  return {
    id: execution.jobKey || `execution-${execution.lane || execution.state}`,
    name: execution.lane ? execution.lane.replace(/_/g, ' ') : 'Pipeline',
    status,
    progress: clampProgress(progress),
    message: execution.displayMessage,
    execution,
    waitReason: execution.reasonCode || null,
    retryTargets: execution.retryTargets || null,
    cancellable: false,
    subProgress: execution.state === 'failed'
      ? {
          kind: 'failure',
          retryable: execution.retryable,
          lastFailureMessage: execution.displayMessage,
        }
      : null,
  };
}

export function getWorkerDisplayState(
  currentProject: Project | null,
  workers: WorkerStatus[],
  pipelineBlocked: PipelineBlockedRecord | null = null,
  executionState: ExecutionState | null = null,
) {
  const normalizedWorkers = workers.map(workerWithRuntimeExecution);
  // Review/complete checkpoints are derived from durable Story Atom approvals
  // and production artifacts. Queue rows remain useful execution history, but
  // an older failed attempt must not keep the live operator strip red after
  // those authoritative facts have opened a review gate. Keep the row in
  // diagnostics while suppressing it from the live worker surface.
  const preproductionRecovered = new Set([
    'entity_review',
    'generating_references',
    'reference_review',
    'generating_script',
    'script_review',
    'generating_frames',
    'timeline_review',
    'generating_video',
    'video_review',
    'generating_export',
    'complete',
  ]).has(currentProject?.status ?? '');
  // A timeline review is only reachable once the frame gate is satisfied.
  // A cold replica can retain an older inferred Phase-5 block while its
  // media is serving from Storage; do not let that stale diagnostic obscure
  // the actionable timeline approval. Diagnostics retains the history.
  const framesRecovered = new Set([
    'timeline_review',
    'generating_video',
    'video_review',
    'generating_export',
    'complete',
  ]).has(currentProject?.status ?? '');
  // The status-unavailable placeholder also carries status 'error'. It is a
  // connectivity notice about the current poll, never pipeline history, so it
  // stays visible even while the project is at a review gate.
  const generatingPhaseFrontier: Record<string, number> = {
    generating_assets: 1,
    generating_references: 4,
    generating_script: 5,
    generating_frames: 5,
    generating_video: 6,
    generating_export: 7,
  };
  const statusPhaseFrontier = generatingPhaseFrontier[currentProject?.status ?? ''] ?? 0;
  const inFlightWorkers = normalizedWorkers.filter(
    (worker) =>
      worker.status === 'running' || worker.status === 'queued' || worker.status === 'idle',
  );
  const failureIsSuperseded = (worker: WorkerStatus): boolean => {
    // An inferred later stage cannot accept an incomplete source. Only a
    // newer durable execution result can clear this structural failure.
    if (worker.execution?.reasonCode === 'storyatom_authoring_incomplete' ||
      (worker.execution?.jobKey === 'atom_outline' && worker.execution.state === 'failed' &&
        !isHistoricalPipelineFailure(worker.execution))) return false;
    const failedPhase = worker.targetPhase ?? 0;
    if (failedPhase > 0 && failedPhase < statusPhaseFrontier) {
      return true;
    }
    return inFlightWorkers.some((active) => {
      if (active.id === worker.id) return false;
      const activePhase = active.targetPhase ?? 0;
      return failedPhase <= 0 || (activePhase > 0 && activePhase >= failedPhase);
    });
  };
  const liveWorkers = normalizedWorkers.filter(
    (worker) =>
      isStatusUnavailableWorker(worker) ||
      worker.status !== 'error' ||
      (
        (worker.execution?.state === 'failed' || isRetryCurrentRevisionExecution(worker.execution)
          || isPipelineFailureActionable(currentProject?.status ?? 'draft', worker.status)) &&
        !failureIsSuperseded(worker)
      ),
  );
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
      : executionState && !['idle', 'complete', 'awaiting_user_gate'].includes(executionState.state)
        ? [executionWorker(executionState, currentProject?.progress ?? 0)]
      : fallbackWorkers(currentProject?.status, currentProject?.progress ?? 0);
  // activeWorkers surfaces anything ticking toward completion — including
  // queued rows, so the overlay keeps rendering while we wait for the
  // worker to claim the job. Queued jobs are visually distinct downstream
  // (separate statusLabel + progress-bar styling).
  const activeWorkers = displayWorkers.filter(
    (worker) => worker.status === 'running' || worker.status === 'idle' || worker.status === 'queued',
  );
  const completedWorkers = displayWorkers.filter((worker) => worker.status === 'complete');
  // The status-poll placeholder keeps its own bucket: it is a connectivity
  // notice, so it must not join the error headline (red "Failed" + Retry for
  // an id the backend has never seen).
  const statusUnavailable = displayWorkers.some((worker) => isStatusUnavailableWorker(worker));
  const errorWorkers = displayWorkers.filter(
    (worker) =>
      worker.status === 'error' &&
      !isStatusUnavailableWorker(worker) &&
      !isPipelineRecoveryWait(worker.execution),
  );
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

  // State and copy are selected exclusively from the typed contract. A
  // backend message remains legacy display data, never a state discriminator.
  const execution = primaryWorker?.execution ?? executionState;
  const hasOperatorWaitReason = Boolean(
    execution && ['blocked', 'replanning', 'awaiting_user_gate'].includes(execution.state),
  );

  const statusLabel =
    allComplete
      ? 'Complete'
      : isStatusUnavailableWorker(primaryWorker)
        ? 'Reconnecting'
        : executionStateLabel(execution)
          ? executionStateLabel(execution)
          : primaryWorker?.status === 'running'
            ? 'In progress'
            : primaryWorker?.status === 'queued'
              ? hasOperatorWaitReason
                ? 'Waiting'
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
    if (hasOperatorWaitReason && execution?.displayMessage) {
      supportingMessage = execution.displayMessage;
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
      execution?.displayMessage ||
      (primaryWorker?.status === 'error' ? humanizeWorkerFailure(primaryWorker.message) : primaryWorker?.message) ||
      (allComplete
        ? 'Pipeline pass finished successfully.'
        : `${activeWorkers.length} worker${activeWorkers.length === 1 ? '' : 's'} active`);
  }

  // `statusUnavailable` is deliberately excluded from every bucket above, so
  // without it here the strip would unmount exactly when the poll fails at a
  // *_review / draft / onboarding / complete status — hiding the
  // "Reconnecting" notice the placeholder exists to render.
  const showAsActive =
    activeWorkers.length > 0 ||
    errorWorkers.length > 0 ||
    pausedWorkers.length > 0 ||
    statusUnavailable ||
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
    // True while the `/workers` poll is failing. Consumers render a
    // connectivity notice — never a failed-job affordance.
    statusUnavailable,
    // Flag for the overlay so it can switch to a "queue placeholder"
    // visual (no filled progress bar, pulsing copy) instead of rendering
    // a green/amber 0%→100% bar.
    isQueuedOnly,
  };
}
