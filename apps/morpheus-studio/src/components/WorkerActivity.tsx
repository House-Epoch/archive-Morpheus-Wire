import { useEffect, useState } from 'react';
import {
  AlertCircle,
  Check,
  Clock3,
  FileText,
  Film,
  Image,
  Loader2,
  MapPin,
  PauseCircle,
  Play,
  RefreshCw,
  Square,
} from 'lucide-react';
import { useMorpheusStore } from '../store';
import {
  getWorkerDisplayState,
  isRetryCurrentRevisionExecution,
  isPipelineRecoveryWait,
  isStatusUnavailableWorker,
  REVISION_RETRACK_WAIT_COPY,
  workerStatusUnavailable,
} from './workerActivityState';
import type { WorkerStatus } from '../types';
import API, { isPipelineWaitConflict } from '../services/api';
import { bridgeService } from '../services/bridge';
import { showFullErrorToast } from '../lib/errorToast';
import {
  humanizeWorkerFailure,
  pipelineOperationCopy,
  subProgressKindLabel,
} from '../lib/pipelineDisplay';

function getWorkerIcon(worker: WorkerStatus, size = 14) {
  // Running → always show a spinner so the nav strip reads as "work in
  // progress" at a glance. The category-specific icons (Image, Film, MapPin,
  // etc.) only surface on terminal states (complete/error) or when the worker
  // is idle/waiting. Previously an Image or FileText icon stayed put for the
  // whole run which made active generation look stale.
  if (worker.status === 'complete') {
    return <Check size={size - 4} />;
  }
  if (worker.status === 'paused') {
    return <PauseCircle size={size} />;
  }
  if (worker.status === 'error') {
    return <AlertCircle size={size} />;
  }
  if (worker.status === 'running') {
    return <Loader2 size={size} className="worker-icon-spinner" />;
  }
  const id = worker.id.toLowerCase();
  const name = worker.name.toLowerCase();
  if (id.includes('wait') || name.includes('waiting')) {
    return <Clock3 size={size} />;
  }
  if (id.includes('frame') || name.includes('frame')) {
    return <Image size={size} />;
  }
  if (id.includes('location') || name.includes('location')) {
    return <MapPin size={size} />;
  }
  if (id.includes('video') || name.includes('video')) {
    return <Film size={size} />;
  }
  if (id.includes('cast') || name.includes('cast')) {
    return <Image size={size} />;
  }
  return <FileText size={size} />;
}

export function WorkerStopButton({ compact = false }: { compact?: boolean }) {
  const { currentProject, workers, hydrateWorkspace, setWorkers, isObserver } = useMorpheusStore();
  const [isStopping, setIsStopping] = useState(false);

  // Trust `cancellable` alone. It is the backend's single answer to "may the
  // user stop this", already folding in status and phase (see
  // web/sidecar_pipeline_jobs.target_phase_is_user_stoppable), and the cancel
  // routes act on the same predicate. Re-testing `status === 'running'` here
  // narrowed it a second time and hid the button for a job still queued —
  // which is both the longest part of many generation runs and the cheapest
  // moment to stop one, since no worker has spent anything on it yet.
  const canStop =
    Boolean(currentProject) && workers.some((worker) => worker.cancellable);

  if (!currentProject || !canStop || isObserver) {
    return null;
  }

  const handleStop = async () => {
    setIsStopping(true);
    // Two-tier cancel. The primary path goes through the per-project
    // runtime sidecar (which tears down the live pipeline subprocess in
    // addition to flagging the row). But that sidecar can be wedged —
    // earlier 502s on /bridge/.../media/signed-url showed the runtime
    // partially down while the web gateway was healthy. In that state the
    // first call errors out, isStopping flips back to false, and the user
    // thinks Stop did nothing. The bridge fallback hits the web gateway
    // directly and sets cancel_requested=true on every active pipeline_job
    // so the worker's poll loop can still end the run on its own.
    const projectId = currentProject.id;
    let primaryError: unknown = null;
    try {
      const result = await API.workers.cancelAll(projectId);
      // A 200 carrying an empty `cancelled` list is the runtime declining, not
      // obeying: it walks the project's active jobs and skips the ones it does
      // not consider stoppable. Treating that as success is how Stop came to
      // do nothing at all while reporting that it had worked — take the same
      // fallback a thrown error takes, which flags every active row directly.
      if (!result?.cancelled?.length) {
        throw new Error('The runtime cancelled no jobs.');
      }
    } catch (error) {
      primaryError = error;
      console.warn('Runtime cancel did not take, falling back to bridge:', error);
      try {
        await bridgeService.cancelProjectJobsViaBridge(projectId);
      } catch (fallbackError) {
        console.error('Bridge cancel fallback also failed:', fallbackError);
        showFullErrorToast('Could not stop generation', fallbackError, {
          fallback: 'The stop request failed through both the runtime and bridge paths.',
          id: `worker-stop:${projectId}`,
        });
        setIsStopping(false);
        return;
      }
    }
    try {
      const [snapshot, workerState] = await Promise.all([
        API.workspace.get(projectId),
        API.workers.getStatus(projectId).catch((error) => workerStatusUnavailable(error)),
      ]);
      hydrateWorkspace({ ...snapshot, workers: workerState });
      setWorkers(workerState);
    } catch (error) {
      console.warn('Workspace hydrate after cancel failed:', error, '(primary=', primaryError, ')');
      showFullErrorToast('Could not refresh after stop', error, {
        fallback: 'The stop request was sent, but the workspace could not refresh.',
        id: `worker-stop-refresh:${projectId}`,
      });
    } finally {
      setIsStopping(false);
    }
  };

  return (
    <button
      type="button"
      className={`worker-stop-btn ${compact ? 'is-compact' : ''}`.trim()}
      onClick={() => void handleStop()}
      disabled={isStopping}
      aria-label="Stop active generation"
      title="Stop active generation"
    >
      <Square size={compact ? 11 : 12} />
      <span>{isStopping ? 'Stopping...' : 'Stop'}</span>
    </button>
  );
}

const STALENESS_TICK_MS = 15_000;

function useNow(intervalMs = STALENESS_TICK_MS): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}

export function WorkerNavStrip() {
  const { currentProject, workers, pipelineBlocked, executionState } = useMorpheusStore();
  const now = useNow();
  const {
    displayWorkers,
    completedWorkers,
    primaryWorker,
    targetProgress,
    headline,
    supportingMessage,
    showAsActive,
  } = getWorkerDisplayState(currentProject, workers, pipelineBlocked, executionState);

  // Prefer the live activity line over the static "supportingMessage" so the
  // strip reflects what's happening *right now* (e.g. "calling replicate for
  // cast_lyron") instead of a stale per-phase summary. Fall back through
  // substage \u2192 message \u2192 headline so we always have something to show.
  const subStage = primaryWorker?.subStage ?? null;
  // Prefer the user-facing substage label over the raw per-asset
  // activity line. The activity line used to surface here directly
  // ("edit cast_mei:game", "generate loc_lu_xian") which leaks internal
  // slugs. The substage already names what's happening and the
  // sub-counter shows how far, so the activity adds noise.
  const formattedSubStage = pipelineOperationCopy(subStage?.label);
  const lineCopy =
    primaryWorker?.execution?.displayMessage ||
    formattedSubStage ||
    supportingMessage ||
    headline;

  // Stale-review-gate override — if the last worker status update is
  // >60 s old AND the project is parked at a *_review gate, the frozen
  // progress message is misleading (looks like a hang). Replace it with
  // a clear call-to-action. `now` comes from useNow() which ticks every
  // 15 s so the staleness check stays live without manual polling.
  const _lastStatusTs = primaryWorker?.statusAsOf
    ? Date.parse(primaryWorker.statusAsOf)
    : null;
  const _lastMessageAgeSeconds =
    _lastStatusTs != null && Number.isFinite(_lastStatusTs)
      ? Math.max(0, (now - _lastStatusTs) / 1000)
      : null;
  const canReportStaleFeed =
    primaryWorker?.status === 'running' || primaryWorker?.status === 'idle';
  const isStaleReviewGate =
    canReportStaleFeed &&
    _lastMessageAgeSeconds !== null &&
    _lastMessageAgeSeconds > 60 &&
    /_review$/.test(currentProject?.status ?? '');

  // CONCURRENCY_ROADMAP F3 + F6 — structured sub-counter + ETA rendered
  // next to the percent. Falls back gracefully when either is null.
  //
  // Workflow ledger observability — the `subProgress` slot
  // now also carries failure / stalled sentinels from the backend. We
  // branch on `kind` before rendering the counter so those two terminal
  // states get their own (red / amber) affordance instead of being
  // shoehorned into the "17/26 frames" text.
  const subProgress = primaryWorker?.subProgress ?? null;
  // Treat an explicit paused worker.status as authoritative — even if a
  // legacy/cached subProgress arrives with kind='failure', a user-cancel
  // worker.status='paused' should suppress the red Failed render.
  const isPausedSentinel =
    subProgress?.kind === 'paused' ||
    primaryWorker?.status === 'paused' ||
    primaryWorker?.execution?.state === 'paused';
  // The `/workers` poll failing is a connectivity problem — no pipeline job
  // failed, so it gets its own quiet notice instead of the red Failed state.
  const isStatusUnavailable = isStatusUnavailableWorker(primaryWorker);
  const isRevisionRetrySentinel =
    !isPausedSentinel &&
    !isStatusUnavailable &&
    isRetryCurrentRevisionExecution(primaryWorker?.execution);
  const isRevisionWaitSentinel =
    !isPausedSentinel &&
    !isStatusUnavailable &&
    !isRevisionRetrySentinel &&
    isPipelineRecoveryWait(primaryWorker?.execution);
  const isFailureSentinel =
    !isPausedSentinel &&
    !isStatusUnavailable &&
    (primaryWorker?.execution
      ? primaryWorker.execution.state === 'failed'
      : subProgress?.kind === 'failure' || primaryWorker?.status === 'error');
  const isStalledSentinel = subProgress?.kind === 'stalled';
  const failureMessage = isFailureSentinel
    ? primaryWorker?.execution?.displayMessage ||
      humanizeWorkerFailure(
        subProgress?.kind === 'failure'
          ? subProgress.lastFailureMessage || primaryWorker?.message || lineCopy
          : primaryWorker?.message || lineCopy,
      )
    : null;
  const failureToastId =
    currentProject && primaryWorker && failureMessage
      ? `pipeline-failure:${currentProject.id}:${primaryWorker.id}:${primaryWorker.statusAsOf ?? ''}:${failureMessage.slice(0, 240)}`
      : null;
  const etaSeconds = primaryWorker?.etaSeconds ?? null;
  const subCounterText =
    subProgress &&
    !isFailureSentinel &&
    !isRevisionRetrySentinel &&
    !isRevisionWaitSentinel &&
    !isPausedSentinel &&
    !isStalledSentinel &&
    !isStatusUnavailable
      ? `${subProgress.done ?? 0}/${subProgress.expected ?? 0} ${subProgressKindLabel(subProgress.kind)}`
      : null;
  const etaText =
    etaSeconds != null &&
    !isFailureSentinel &&
    !isRevisionRetrySentinel &&
    !isRevisionWaitSentinel &&
    !isPausedSentinel &&
    !isStalledSentinel &&
    !isStatusUnavailable
      ? formatEtaRelative(etaSeconds)
      : null;

  useEffect(() => {
    if (!failureToastId || !failureMessage) {
      return;
    }
    showFullErrorToast('Pipeline failed', failureMessage, { id: failureToastId });
  }, [failureMessage, failureToastId]);

  if (!currentProject || !showAsActive || !displayWorkers.length) {
    return null;
  }

  // Paused state — user-initiated stop. Distinguished from failure by
  // backend signal (subProgress.kind === 'paused' or worker.status ===
  // 'paused'). Yellow pill, Resume CTA — no error framing because the
  // user did this on purpose.
  if (isPausedSentinel) {
    const pausedMessage =
      primaryWorker?.execution?.displayMessage ||
      'Generation is paused.';
    return (
      <div className="nav-worker-strip" data-testid="nav-worker-strip">
        <div className="nav-worker-strip-main">
          <div className="worker-icon-wrap is-paused">
            <PauseCircle size={12} />
          </div>
          <div className="nav-worker-strip-copy">
            <span className="nav-worker-strip-message">
              {pausedMessage}
            </span>
          </div>
        </div>
        <div className="nav-worker-strip-side">
          <span
            className="worker-events-badge is-paused"
            data-testid="nav-worker-paused-badge"
            title={pausedMessage || 'Paused by user'}
          >
            Paused
          </span>
          <WorkerResumeButton
            workerId={primaryWorker?.id ?? null}
            pausedMessage={pausedMessage || null}
          />
        </div>
      </div>
    );
  }

  // Queue status unavailable — the `/workers` poll itself failed (the sidecar
  // answers 503 when the queue lookup errors). Nothing is known to have
  // failed, and the placeholder row has no queueable job id, so this state
  // gets a neutral "reconnecting" notice and deliberately offers no Retry.
  if (isStatusUnavailable) {
    return (
      <div className="nav-worker-strip" data-testid="nav-worker-strip">
        <div className="nav-worker-strip-main">
          <div className="worker-icon-wrap">
            <Clock3 size={12} />
          </div>
          <div className="nav-worker-strip-copy">
            <span className="nav-worker-strip-message">
              Reconnecting to the pipeline queue...
            </span>
            <span className="nav-worker-strip-meta" data-testid="nav-worker-strip-meta">
              Pipeline progress will return automatically when the connection recovers.
            </span>
          </div>
        </div>
        <div className="nav-worker-strip-side">
          <span
            className="nav-worker-stale-banner"
            data-testid="nav-worker-status-unavailable"
            title="Pipeline queue status unavailable"
          >
            Status unavailable
          </span>
        </div>
      </div>
    );
  }

  // Story Atom moved the package fingerprint. Wait while Morpheus retraces
  // the current revision — do not offer retry or toast a client failure.
  if (isRevisionWaitSentinel) {
    const revisionMessage =
      primaryWorker?.execution?.displayMessage || REVISION_RETRACK_WAIT_COPY;
    return (
      <div className="nav-worker-strip" data-testid="nav-worker-strip">
        <div className="nav-worker-strip-main">
          <div className="worker-icon-wrap">
            <Loader2 size={12} className="worker-icon-spinner" />
          </div>
          <div className="nav-worker-strip-copy">
            <span className="nav-worker-strip-message">{revisionMessage}</span>
          </div>
        </div>
        <div className="nav-worker-strip-side">
          <span
            className="worker-events-badge is-warning"
            data-testid="nav-worker-revision-wait-badge"
            title={revisionMessage}
          >
            Updating story
          </span>
        </div>
      </div>
    );
  }

  // A revision mismatch is a safe planning transition, not a provider crash.
  // When the backend marks it retryable, expose the exact recovery action in
  // amber and keep it out of the red failure/toast path.
  if (isRevisionRetrySentinel) {
    const revisionMessage =
      primaryWorker?.execution?.displayMessage ||
      'Story changes were detected. Refresh the plan and try this step again.';
    return (
      <div className="nav-worker-strip" data-testid="nav-worker-strip">
        <div className="nav-worker-strip-main">
          <div className="worker-icon-wrap">
            <RefreshCw size={12} />
          </div>
          <div className="nav-worker-strip-copy">
            <span className="nav-worker-strip-message">{revisionMessage}</span>
          </div>
        </div>
        <div className="nav-worker-strip-side">
          <span
            className="worker-events-badge is-warning"
            data-testid="nav-worker-revision-badge"
            title={revisionMessage}
          >
            Story changed
          </span>
          <WorkerRetryButton
            workerId={primaryWorker?.id ?? primaryWorker?.execution?.jobKey ?? null}
            failureMessage={revisionMessage}
            revisionRefresh
            testId="nav-worker-revision-retry-btn"
          />
        </div>
      </div>
    );
  }

  // Failure state — `screenwire_pipeline_jobs.status === 'error'`. The
  // backend usually sets `subProgress.kind = "failure"`, but older rows
  // can arrive with status='error' only. Treat either shape as a hard
  // failure and surface the typed member-safe message in the inline copy +
  // toast. Raw worker exception prose is diagnostics-only.
  if (isFailureSentinel) {
    const recovery = primaryWorker?.execution;
    const systemRepair = recovery?.requiresUserInput === false &&
      (recovery.recoveryMode === 'system' || recovery.recoveryMode === 'automatic');
    return (
      <div className="nav-worker-strip" data-testid="nav-worker-strip">
        <div className="nav-worker-strip-main">
          <div className="worker-icon-wrap">
            <AlertCircle size={12} />
          </div>
          <div className="nav-worker-strip-copy">
            <span className="nav-worker-strip-message">
              {failureMessage || 'Project failed'}
            </span>
          </div>
        </div>
        <div className="nav-worker-strip-side">
          <span
            className="worker-events-badge is-error"
            data-testid="nav-worker-failure-badge"
            title={failureMessage || 'Project failed'}
          >
            Failed
          </span>
          {subProgress?.retryable !== false && recovery?.retryable !== false && !systemRepair ? (
            <WorkerRetryButton
              workerId={primaryWorker?.id ?? primaryWorker?.execution?.jobKey ?? null}
              failureMessage={failureMessage || null}
            />
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="nav-worker-strip" data-testid="nav-worker-strip">
      <div className="nav-worker-strip-main">
        <div
          className={`worker-icon-wrap ${
            completedWorkers.length === displayWorkers.length
              ? 'is-complete'
              : primaryWorker?.status === 'running'
                ? 'is-running'
                : ''
          }`}
        >
          {primaryWorker ? getWorkerIcon(primaryWorker, 12) : <FileText size={12} />}
        </div>
        <div className="nav-worker-strip-copy">
          <span className="nav-worker-strip-message">
            {isStaleReviewGate
              ? 'Ready for review — click Continue'
              : isStalledSentinel
                ? 'Investigating — project appears stalled'
                : lineCopy}
          </span>
          {(subCounterText || etaText) && (
            <span className="nav-worker-strip-meta" data-testid="nav-worker-strip-meta">
              {subCounterText}
              {subCounterText && etaText ? ' \u00b7 ' : ''}
              {etaText}
            </span>
          )}
        </div>
      </div>
      <div className="nav-worker-strip-side">
        <WorkerStopButton compact />
        {isStalledSentinel ? (
          <span
            className="nav-worker-stale-banner nav-worker-stalled-indicator"
            data-testid="nav-worker-stalled-indicator"
            title={`Project appears stalled (${Math.round(subProgress?.stalledForSeconds ?? 0)}s since last update)`}
          >
            Investigating
          </span>
        ) : staleBanner(primaryWorker?.statusAsOf, now, canReportStaleFeed) ? (
          <span
            className="nav-worker-stale-banner"
            data-testid="nav-worker-stale-banner"
            title={`Last update: ${primaryWorker?.statusAsOf}`}
          >
            {staleBanner(primaryWorker?.statusAsOf, now, canReportStaleFeed)}
          </span>
        ) : null}
        <span className="nav-worker-strip-progress">{Math.round(targetProgress)}%</span>
        <SimpleProgressBar
          totalProgress={targetProgress}
          complete={completedWorkers.length === displayWorkers.length}
        />
      </div>
    </div>
  );
}

/**
 * Resume CTA for paused (user-cancelled) jobs. Re-uses the same retry
 * endpoint as WorkerRetryButton because mechanically a "resume" is the
 * same operation: re-queue the job from where it was. The split exists
 * purely so the user-facing copy/affordance reflects "you stopped this
 * on purpose" instead of "something broke".
 */
function WorkerResumeButton({
  workerId,
  pausedMessage,
}: {
  workerId: string | null;
  pausedMessage: string | null;
}) {
  const { currentProject, hydrateWorkspace, setWorkers } = useMorpheusStore();
  const [isResuming, setIsResuming] = useState(false);

  if (!currentProject || !workerId) {
    return null;
  }

  const handleResume = async () => {
    setIsResuming(true);
    const projectId = currentProject.id;
    try {
      await API.workers.retry(projectId, workerId);
    } catch (error) {
      console.error('Worker resume failed:', error);
      showFullErrorToast('Could not resume project', error, {
        fallback: 'The paused project could not be resumed.',
        id: `worker-resume:${projectId}:${workerId}`,
      });
    } finally {
      try {
        const [snapshot, workerState] = await Promise.all([
          API.workspace.get(projectId),
          API.workers.getStatus(projectId).catch((error) => workerStatusUnavailable(error)),
        ]);
        hydrateWorkspace({ ...snapshot, workers: workerState });
        setWorkers(workerState);
      } catch (refreshError) {
        console.error('Post-resume workspace refresh failed:', refreshError);
        showFullErrorToast('Could not refresh after resume', refreshError, {
          fallback: 'The resume request finished, but the workspace could not refresh.',
          id: `worker-resume-refresh:${projectId}:${workerId}`,
        });
      } finally {
        setIsResuming(false);
      }
    }
  };

  return (
    <button
      type="button"
      className="worker-stop-btn worker-resume-btn is-compact"
      onClick={() => void handleResume()}
      disabled={isResuming}
      data-testid="nav-worker-resume-btn"
      data-worker-id={workerId}
      aria-label={pausedMessage ? `Resume paused project: ${pausedMessage}` : 'Resume paused project'}
      title={pausedMessage ? `Resume: ${pausedMessage}` : 'Resume paused project'}
    >
      <Play size={11} />
      <span>{isResuming ? 'Resuming...' : 'Resume'}</span>
    </button>
  );
}

/**
 * Workflow ledger observability — inline Retry CTA rendered
 * next to the failure badge. Retries go through the backend so the
 * failed queue row is explicitly re-queued instead of relying on
 * polling-side auto-catchup to silently revive the job.
 */
export function WorkerRetryButton({
  workerId,
  failureMessage,
  onRetrySuccess,
  testId = 'nav-worker-retry-btn',
  revisionRefresh = false,
}: {
  workerId: string | null;
  failureMessage: string | null;
  onRetrySuccess?: () => void | Promise<void>;
  testId?: string;
  revisionRefresh?: boolean;
}) {
  const { currentProject, hydrateWorkspace, setWorkers } = useMorpheusStore();
  const [isRetrying, setIsRetrying] = useState(false);

  if (!currentProject || !workerId) {
    return null;
  }

  const handleRetry = async () => {
    setIsRetrying(true);
    const projectId = currentProject.id;
    let retrySucceeded = false;
    try {
      await API.workers.retry(projectId, workerId);
      retrySucceeded = true;
    } catch (error) {
      if (isPipelineWaitConflict(error)) {
        retrySucceeded = true;
        return;
      }
      console.error('Worker retry failed:', error);
      showFullErrorToast(revisionRefresh ? 'Could not refresh the plan' : 'Could not retry project', error, {
        fallback: revisionRefresh
          ? 'The current story revision could not be re-queued.'
          : 'The failed project could not be re-queued.',
        id: `worker-retry:${projectId}:${workerId}`,
      });
    } finally {
      try {
        const [snapshot, workerState] = await Promise.all([
          API.workspace.get(projectId),
          API.workers.getStatus(projectId).catch((error) => workerStatusUnavailable(error)),
        ]);
        hydrateWorkspace({ ...snapshot, workers: workerState });
        setWorkers(workerState);
      } catch (refreshError) {
        console.error('Post-retry workspace refresh failed:', refreshError);
        showFullErrorToast('Could not refresh after retry', refreshError, {
          fallback: 'The retry request finished, but the workspace could not refresh.',
          id: `worker-retry-refresh:${projectId}:${workerId}`,
        });
      } finally {
        setIsRetrying(false);
        if (retrySucceeded && onRetrySuccess) {
          try {
            await onRetrySuccess();
          } catch (callbackError) {
            console.error('Post-retry success callback failed:', callbackError);
          }
        }
      }
    }
  };

  return (
    <button
      type="button"
      className="worker-stop-btn is-compact"
      onClick={() => void handleRetry()}
      disabled={isRetrying}
      data-testid={testId}
      data-worker-id={workerId}
      aria-label={
        revisionRefresh
          ? failureMessage
            ? `Refresh the plan and try again: ${failureMessage}`
            : 'Refresh the plan and try again'
          : failureMessage
            ? `Retry failed project: ${failureMessage}`
            : 'Retry failed project'
      }
      title={
        revisionRefresh
          ? failureMessage
            ? `Refresh and retry: ${failureMessage}`
            : 'Refresh the plan and try again'
          : failureMessage
            ? `Retry: ${failureMessage}`
            : 'Retry failed project'
      }
    >
      <RefreshCw size={11} />
      <span>
        {isRetrying
          ? revisionRefresh
            ? 'Refreshing...'
            : 'Retrying...'
          : revisionRefresh
            ? 'Refresh & retry'
            : 'Retry'}
      </span>
    </button>
  );
}

function SimpleProgressBar({ totalProgress, complete }: { totalProgress: number; complete: boolean }) {
  const clamped = Math.max(0, Math.min(100, totalProgress));
  const fillColor = complete ? 'var(--success)' : 'var(--accent)';
  return (
    <div
      className="nav-worker-segments"
      role="progressbar"
      aria-valuenow={Math.round(clamped)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <span
        className="nav-worker-segment-fill"
        style={{
          width: `${clamped}%`,
          background: fillColor,
        }}
      />
    </div>
  );
}

/** F8 — human label when status is older than the freshness threshold.
 *  Returns null when the timestamp is fresh enough, otherwise "Xm ago"
 *  style copy. Hidden by default (null); becomes visible only when the
 *  user really needs to know the feed is stuck. */
function staleBanner(
  statusAsOf: string | null | undefined,
  now: number,
  canReportStaleFeed: boolean,
): string | null {
  if (!canReportStaleFeed) return null;
  if (!statusAsOf) return null;
  const ts = Date.parse(statusAsOf);
  if (!Number.isFinite(ts)) return null;
  const ageSec = Math.max(0, (now - ts) / 1000);
  if (ageSec < 60) return null;
  if (ageSec < 60 * 5) {
    return `updated ${Math.round(ageSec / 60)}m ago`;
  }
  return 'feed stalled';
}

/** F6 — format a seconds-remaining count as "~2m 30s" / "~15s" / "~1h 5m".
 *  Kept deliberately ASCII so it works with the existing tiny-type UI.
 *  Not using Intl.RelativeTimeFormat because we want "remaining"
 *  language, not "in N minutes". */
function formatEtaRelative(seconds: number): string {
  if (seconds < 45) return `~${Math.max(1, Math.round(seconds))}s remaining`;
  if (seconds < 90) return `~1m remaining`;
  if (seconds < 60 * 60) {
    const m = Math.round(seconds / 60);
    return `~${m}m remaining`;
  }
  const h = Math.floor(seconds / 3600);
  const m = Math.round((seconds - h * 3600) / 60);
  return m > 0 ? `~${h}h ${m}m remaining` : `~${h}h remaining`;
}
