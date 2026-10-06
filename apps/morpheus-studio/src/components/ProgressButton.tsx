import { useEffect, useState, type CSSProperties } from 'react';
import { Loader2, Pause, Play } from 'lucide-react';
import type { ExecutionState, ProjectStatus, WorkerStatus } from '../types';
import {
  OUTLINE_WAIT_MINUTES,
  type ProgressWave,
  type ScriptWaitMinutes,
  type WorkflowGate,
  executionStateLabel,
  isOutlineJobPending,
  outlineWaitLabel,
  progressButtonState,
  progressDetailLabels,
  scriptWaitLabel,
  scriptWaitMinutesForProjectSize,
} from '../lib/pipelineDisplay';

/** How often wave labels swap with the detail / wait estimate. */
const WAIT_LABEL_ROTATE_MS = 2800;

export interface ProgressButtonProps {
  status?: ProjectStatus | string | null;
  projectProgress?: number | null;
  workers?: WorkerStatus[];
  /** True when a review gate can be approved (maps to continueGate). */
  canApprove?: boolean;
  /**
   * Reference uploads still in flight for this project. While any are, the
   * approve gate reads "uploading" and refuses the click: approving here would
   * hand the pipeline an entity whose photograph is still on the wire, and it
   * would render an invention of someone the operator had already supplied.
   */
  uploadsPending?: number;
  /** Gate used for aria / tooltips when in approve mode. */
  continueGate?: WorkflowGate | null;
  /** Opens an existing production review; the modal owns the actual decision. */
  reviewLabel?: string | null;
  /** Read-only autonomous media progress, including a blocked run. */
  progressView?: boolean;
  /** Pipeline blocked or a worker is in error — surfaces red RETRY. */
  hasFailed?: boolean;
  /** Authored-revision fence — retry outranks an open review gate. */
  forceRetry?: boolean;
  failureMessage?: string | null;
  isBusy?: boolean;
  disabled?: boolean;
  /** Final complete export action. */
  isExport?: boolean;
  exportReady?: boolean;
  /**
   * Backend-authoritative resumable pause. Shows pause icon next to a Resume
   * label; click re-queues the exact paused operation.
   */
  isPaused?: boolean;
  execution?: ExecutionState | null;
  /** Optional size signals for scripting wait copy (~10min vs ~30min). */
  castCount?: number | null;
  locationCount?: number | null;
  propCount?: number | null;
  sceneCount?: number | null;
  beatBudget?: number | string | null;
  title?: string;
  ariaLabel?: string;
  onClick?: () => void;
  className?: string;
  'data-testid'?: string;
}

/**
 * Unified progress + next control.
 *
 * Label typography matches the center project-name pill. While generating,
 * white text fills left→right with an animated site-theme gradient (chrome
 * never paints a progress bar). At stage completion: approve. On failure:
 * retry in red. Export uses produce when the film is ready.
 *
 * Frame stills + film render stages also expose a play/pause transport:
 * play head while actioning, pause icon while paused — both next to the
 * progress wave label.
 */
export function ProgressButton({
  status,
  projectProgress = 0,
  workers = [],
  canApprove = false,
  uploadsPending = 0,
  continueGate = null,
  reviewLabel = null,
  progressView = false,
  hasFailed = false,
  forceRetry = false,
  failureMessage = null,
  isBusy = false,
  disabled = false,
  isExport = false,
  exportReady = false,
  isPaused = false,
  execution = null,
  castCount = null,
  locationCount = null,
  propCount = null,
  sceneCount = null,
  beatBudget = null,
  title,
  ariaLabel,
  onClick,
  className = '',
  'data-testid': testId = 'workflow-progress-button',
}: ProgressButtonProps) {
  const running = workers.filter((w) => w.status === 'running' || w.status === 'queued');
  const progressWorkers = workers.filter((w) => {
    const st = String(w.status || '').toLowerCase();
    return st === 'running' || st === 'queued' || st === 'paused' || st === 'idle';
  });
  const hasActiveWorkers = progressWorkers.length > 0;
  const workerProgress = hasActiveWorkers
    ? Math.max(...progressWorkers.map((w) => Math.max(0, Math.min(100, Number(w.progress) || 0))))
    : null;
  // Real backend detail beats any client-side guess. Prefer the running row
  // (queued rows have not started counting yet), then any other active row.
  const detailWorker =
    progressWorkers.find((w) => String(w.status || '').toLowerCase() === 'running') ??
    progressWorkers[0] ??
    null;
  const detail = progressDetailLabels({
    subProgress: detailWorker?.subProgress ?? null,
    etaSeconds: detailWorker?.etaSeconds ?? null,
    currentActivity: detailWorker?.currentActivity ?? null,
  });
  // "17/26 frames" reads better than an ETA on a narrow pill, so the counter
  // wins the rotation slot; the title/aria copy carries both.
  const detailLabel = detail.counter ?? detail.eta;
  const detailSummary = [detail.counter, detail.eta].filter(Boolean).join(' · ');
  const executionLabel = executionStateLabel(execution);
  const revisionRetryRequested = Boolean(
    execution?.state === 'replanning' &&
      execution.retryable &&
      (execution.action === 'retry' ||
        execution.resolutionAction === 'retry_current_revision' ||
        execution.resolutionAction === 'replan_retry'),
  );

  const state = progressButtonState({
    status,
    projectProgress: projectProgress ?? 0,
    workerProgress,
    canApprove: canApprove && !isPaused,
    isExport,
    exportReady,
    // A raw queued sibling cannot make an explicit revision retry disappear:
    // that queued attempt is fenced until the plan is refreshed.
    hasFailed: hasFailed && (!running.length || revisionRetryRequested) && !isPaused,
    forceRetry: forceRetry || revisionRetryRequested || (hasFailed && execution?.state === 'failed'),
    isPaused,
    hasActiveWorkers,
    // Disambiguates the ladder's two `generating_assets` points:
    // atom_outline (phase 1) vs preproduction_build (phase 3+).
    activeTargetPhase: detailWorker?.targetPhase ?? null,
    subProgress: detailWorker?.subProgress ?? null,
    currentActivity: detailWorker?.currentActivity ?? null,
  });
  // The shell may retain a higher-priority failure from another operation.
  // Name the actual transport worker without changing that failure's actions.
  const displayedJobKey = detailWorker
    ? detailWorker.execution?.jobKey || detailWorker.id
    : execution?.jobKey;
  const preparation = displayedJobKey === 'production_prepare';
  const preparationRunning = detailWorker
    ? detailWorker.status === 'running'
    : execution?.state === 'generating';
  const waveLabel = preparation ? 'preparing' : state.wave;

  const scriptWaitMinutes: ScriptWaitMinutes = scriptWaitMinutesForProjectSize({
    castCount,
    locationCount,
    propCount,
    sceneCount,
    beatBudget,
  });
  // Backend detail present: alternate wave word ↔ "17/26 frames" / "~4m left".
  const rotateDetail = state.mode === 'progress' && !isBusy && Boolean(detailLabel);
  // While scripting generates, alternate wave word ↔ "~Nmin wait". Only used
  // as a fallback — a real counter/ETA always wins.
  const rotateScriptWait =
    !rotateDetail &&
    state.mode === 'progress' &&
    state.wave === 'scripting' &&
    !isBusy &&
    String(status || '').toLowerCase() === 'generating_script';
  // Outline pass: alternate "outlining" ↔ "~5min wait" from project startup
  // through generating_assets so cold open still communicates wall-clock.
  const rotateOutlineWait =
    !rotateDetail &&
    state.mode === 'progress' &&
    state.wave === 'outlining' &&
    !isBusy &&
    (isOutlineJobPending(status) || hasActiveWorkers);
  const rotateWaitLabel = rotateDetail || rotateScriptWait || rotateOutlineWait;
  const [showWaitEstimate, setShowWaitEstimate] = useState(false);
  useEffect(() => {
    if (!rotateWaitLabel) return undefined;
    const id = window.setInterval(() => {
      setShowWaitEstimate((prev) => !prev);
    }, WAIT_LABEL_ROTATE_MS);
    return () => {
      window.clearInterval(id);
      setShowWaitEstimate(false);
    };
  }, [rotateWaitLabel, scriptWaitMinutes, rotateOutlineWait, detailLabel]);

  // Only the approve gate takes the upload lock. During generation the button
  // is already non-interactive and carries the pipeline's real progress —
  // overwriting that with "uploading" would hide the run to report a detail.
  const uploadLocked = uploadsPending > 0 && state.mode === 'approve';

  const fillPct = state.mode === 'progress' ? state.fillPercent : 100;
  // A 1–2% fill would otherwise be a sub-pixel sliver. Widen the *rendering*
  // only — fillPct (the number we report in copy/aria) stays untouched.
  const fillWidth = fillPct > 0 ? `max(3px, ${fillPct}%)` : '0';
  const hasTransport = state.transport === 'playing' || state.transport === 'paused';
  const isRetryMode = state.mode === 'retry';
  const isRevisionRetry = Boolean(
    isRetryMode &&
      revisionRetryRequested,
  );
  const systemRepair = execution?.requiresUserInput === false &&
    (execution.recoveryMode === 'automatic' || execution.recoveryMode === 'system');
  const isAuthoringRepair = isRetryMode && (
    execution?.reasonCode === 'storyatom_authoring_incomplete' ||
    execution?.resolutionAction === 'resume_from_checkpoint'
  );
  const clickable =
    !disabled &&
    (!systemRepair || isRetryMode) &&
    !isBusy &&
    !uploadLocked &&
    (progressView || (state.mode === 'approve' && canApprove) ||
      (state.mode === 'export' && exportReady) ||
      isRetryMode ||
      // Frame/video: click toggles pause (while playing) or resume (while paused).
      hasTransport);

  const waitLabel = detailLabel
    ? detailLabel
    : rotateOutlineWait
      ? outlineWaitLabel(OUTLINE_WAIT_MINUTES)
      : scriptWaitLabel(scriptWaitMinutes);
  // Sentence-case to match .nav-project-name-pill (no all-caps UI chrome).
  const baseLabel = (systemRepair && !isRetryMode)
    ? execution?.recoveryMode === 'automatic' ? 'repairing story' : 'story needs repair'
    : uploadLocked
    ? 'uploading'
    : isBusy
      ? state.mode === 'export'
        ? 'exporting'
        : isRetryMode
          ? isRevisionRetry
            ? 'refreshing'
            : 'retrying'
          : hasTransport
            ? state.transport === 'paused'
              ? 'resuming'
              : 'pausing'
            : 'approving'
      : isRevisionRetry
        ? 'refresh & retry'
      : isAuthoringRepair
        ? 'resume story'
      : isRetryMode
        ? (state.label || 'retry')
      // A revision refresh is supporting work inside the active production
      // phase. Keep the button on that phase (scripting/framing/rendering)
      // instead of making the whole run appear to have changed stages.
      : state.mode === 'progress' && execution?.state === 'blocked'
        ? executionLabel || state.label
        : progressView
          ? 'progress'
        : reviewLabel && state.mode === 'approve'
          ? reviewLabel === 'Retry production' ? 'retry' : 'review'
          : preparation && state.mode === 'progress' && state.transport !== 'paused'
            ? waveLabel
            : state.label;
  const label =
    rotateWaitLabel && showWaitEstimate ? waitLabel : baseLabel;
  const isHollowProgress = state.mode === 'progress' && !isBusy;
  // Same chrome as an in-flight approve — spinner plus word. The wait is real
  // work the operator started, so it should look like the studio doing it.
  const showBusyChrome = isBusy || uploadLocked;
  const uploadLockTitle =
    uploadsPending === 1
      ? 'Uploading a reference — you can approve once it finishes'
      : `Uploading ${uploadsPending} references — you can approve once they finish`;

  const transportIcon =
    state.transport === 'paused' ? (
      <Pause
        size={14}
        className="progress-button-transport-icon"
        aria-hidden="true"
        strokeWidth={2.4}
      />
    ) : state.transport === 'playing' ? (
      <Play
        size={14}
        className="progress-button-transport-icon is-play"
        aria-hidden="true"
        strokeWidth={2.4}
      />
    ) : null;

  // Progress copy: real backend detail when the worker supplies it, the
  // honest percent otherwise. Never a fabricated number.
  const progressStatusText = detailSummary
    ? `${detailSummary} · ${fillPct}%`
    : state.indeterminate
      ? preparation && preparationRunning
        ? 'preparation is running'
        : 'waiting to start'
      : `${fillPct}%`;

  const transportTitle =
    state.transport === 'paused'
      ? `Paused · ${waveLabel} · ${progressStatusText} — click to pick it back up`
      : state.transport === 'playing'
        ? `${waveLabel} · ${progressStatusText} — click to pause`
        : null;

  return (
    <button
      type="button"
      className={[
        'progress-button',
        `progress-button--${state.mode}`,
        `progress-button--wave-${state.wave}`,
        state.indeterminate ? 'progress-button--indeterminate' : '',
        state.transport ? `progress-button--transport-${state.transport}` : '',
        clickable ? 'is-clickable' : 'is-idle',
        showBusyChrome ? 'is-busy' : '',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
      data-testid={testId}
      data-wave={state.wave}
      data-mode={state.mode}
      data-transport={state.transport || undefined}
      data-indeterminate={state.indeterminate ? 'true' : undefined}
      data-progress-detail={detailSummary || undefined}
      data-script-wait={rotateScriptWait ? scriptWaitMinutes : undefined}
      data-outline-wait={rotateOutlineWait ? OUTLINE_WAIT_MINUTES : undefined}
      data-script-wait-visible={rotateScriptWait && showWaitEstimate ? 'true' : undefined}
      data-outline-wait-visible={rotateOutlineWait && showWaitEstimate ? 'true' : undefined}
      data-execution-state={execution?.state || undefined}
      data-reason-code={execution?.reasonCode || undefined}
      data-uploads-pending={uploadLocked ? uploadsPending : undefined}
      disabled={!clickable}
      aria-busy={showBusyChrome || undefined}
      aria-pressed={
        state.transport === 'playing' ? true : state.transport === 'paused' ? false : undefined
      }
      aria-label={
        (systemRepair ? execution?.displayMessage : null) || ariaLabel || (isAuthoringRepair ? 'Resume story authoring from preserved work' : null) ||
        (uploadLocked ? uploadLockTitle : '') ||
        (reviewLabel && state.mode === 'approve' ? reviewLabel : '') ||
        (isRevisionRetry
          ? `Refresh the plan and try again: ${execution?.displayMessage || 'Story changes were detected.'}`
          : '') ||
        (execution?.state === 'blocked'
          ? `${executionLabel || 'Waiting'}: ${execution.displayMessage}`
          : '') ||
        (state.mode === 'complete'
          ? 'Project complete'
          : state.mode === 'export'
          ? 'Export film'
          : state.mode === 'retry'
            ? failureMessage
              ? `Try again: ${failureMessage}`
              : 'Try again'
            : state.mode === 'approve'
              ? `Approve ${state.wave} and continue${state.hadFailure ? ' (one item did not finish — check the activity strip)' : ''}`
              : state.transport === 'paused'
                ? `${waveLabel} paused at ${fillPct} percent — resume`
                : state.transport === 'playing'
                  ? `${waveLabel} in progress, ${progressStatusText} — pause`
                  : detailSummary
                    ? `${waveLabel} in progress, ${detailSummary}, ${fillPct}%`
                    : rotateOutlineWait
                      ? `Outlining in progress, about ${OUTLINE_WAIT_MINUTES} minutes, ${fillPct}%`
                      : rotateScriptWait
                        ? `Scripting in progress, about ${scriptWaitMinutes} minutes, ${fillPct}%`
                        : state.indeterminate
                          ? preparation ? `${waveLabel}, ${progressStatusText}` : `${state.wave} starting, waiting for the first progress update`
                          : `${waveLabel} in progress, ${fillPct}%`)
      }
      title={
        (systemRepair ? execution?.displayMessage : null) ||
        // While the lock holds, why the button will not move is the only thing
        // worth explaining — so the lock copy outranks everything below it. The
        // caller's own title still wins over the generic wording when it has
        // one, because it can name the entity being uploaded and this cannot.
        (uploadLocked ? title || uploadLockTitle : '') ||
        (isRevisionRetry ? execution?.displayMessage || 'Refresh the plan and try again.' : '') ||
        (execution?.state === 'blocked'
          ? execution.displayMessage
          : '') ||
        title ||
        transportTitle ||
        (state.mode === 'retry'
          ? failureMessage
            ? `Try again: ${failureMessage}`
            : 'Try again'
          : state.mode === 'progress'
            ? detailSummary
              ? `${state.wave} · ${detailSummary} · ${fillPct}%`
              : rotateOutlineWait
                ? `Outlining · about ${OUTLINE_WAIT_MINUTES} minutes · ${fillPct}%`
                : rotateScriptWait
                  ? `Scripting · about ${scriptWaitMinutes} minutes · ${fillPct}%`
                  : `${state.wave} · ${progressStatusText}`
            : state.mode === 'export'
              ? exportReady
                ? 'Download or share your film'
                : 'Ready to download once the render finishes'
              : continueGate
                ? `Approve ${state.wave} and continue${state.hadFailure ? ' (one item did not finish — check the activity strip)' : ''}`
                : 'You can approve once this step finishes')
      }
      onClick={() => {
        if (clickable) onClick?.();
      }}
      style={
        {
          '--progress-button-fill': `${fillPct}%`,
        } as CSSProperties
      }
    >
      <span className="progress-button-label">
        {showBusyChrome ? (
          <span className="progress-button-busy">
            <Loader2 size={14} className="btn-spinner" />
            {transportIcon}
            <span>{label}</span>
          </span>
        ) : isHollowProgress ? (
          <>
            {transportIcon}
            <span
              className={`progress-button-fill-text${
                rotateWaitLabel && showWaitEstimate ? ' is-wait-estimate' : ''
              }`}
            >
              <span className="progress-button-fill-text-outline">{label}</span>
              <span className="progress-button-fill-text-solid" style={{ width: fillWidth }}>
                <span>{label}</span>
              </span>
            </span>
          </>
        ) : (
          <span className="progress-button-solid-text">{label}</span>
        )}
      </span>
    </button>
  );
}

export type { ProgressWave };
