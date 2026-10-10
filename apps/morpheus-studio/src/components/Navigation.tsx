import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useMorpheusStore } from '../store';
import API, { isPipelineWaitConflict } from '../services/api';
import { bridgeService } from '../services';
import { resolveEffectiveBeatFrameSets, areTimelineFramesReady } from '../lib/beatFrameSets';
import { errorMessageFromUnknown, showFullErrorToast } from '../lib/errorToast';
import { clearStudioProjectLinkFromLocation } from '../lib/studioProjectHistory';
import {
  ChevronLeft,
  Activity,
  HelpCircle,
  Loader2,
  LogOut,
  Newspaper,
  Plus,
  Settings,
  Shield,
  UserCircle,
  Wallet,
  Zap,
} from 'lucide-react';
import { Wordmark } from './MorpheusLogo';
import { HelpMenu } from './HelpMenu';
import { CreditsBadge } from './CreditsBadge';
import { ProjectSpendTracker } from './ProjectSpendTracker';
import { ProgressButton } from './ProgressButton';
import { ProductionRunModal } from './ProductionRunModal';
import { LocalAdaptersModal } from './LocalAdaptersModal';
import { GateCostEstimate } from './GateCostEstimate';
import {
  isRetryCurrentRevisionExecution,
  isPipelineRecoveryWait,
  isStatusUnavailableWorker,
  workerStatusUnavailable,
  workerWithRuntimeExecution,
  projectExecutionForDisplay,
} from './workerActivityState';
import { getEconomyBalance, type EconomyBalance } from '../lib/economyApi';
import type { ExecutionState } from '../types';
import type { AuthViewerState, UserProfile } from '../types/auth';
import {
  gateLabelForScopes,
  continueTitleForGate,
  humanizeMissingMediaRetry,
  humanizeWorkerFailure,
  type WorkflowGate,
} from '../lib/pipelineDisplay';
import { pendingUploadsForProject, referenceUploadLockTitle } from '../lib/referenceUploads';
import {
  isHistoricalPipelineFailure,
  isPipelineFailureActionable,
} from '../lib/projectPipelineState';

function readyDirectorPlan(projectId: string, runId: string,
  full: Awaited<ReturnType<typeof API.productionRuns.get>>) {
  const job = full.latest_job;
  if (full.run.run_id !== runId || full.run.status !== 'ready'
    || full.run.context.mode !== 'ms.director' || full.run.context.project_id !== projectId
    || full.diagnostic || job === undefined
    || (full.next_stage !== 'frames' && full.next_stage !== 'clips' && full.next_stage !== null)) return null;
  if (job !== null && (job.run_id !== runId || !job.id || job.status !== 'complete'
    || !['production_prepare', 'frame_generation', 'video_generation'].includes(job.job_key))) return null;
  return { projectId, jobKey: job?.job_key ?? null, stage: full.next_stage,
    videoPending: Boolean(full.video_pending) };
}

function getContinueGate(
  status?: string | null,
  execution?: ExecutionState | null,
): Extract<WorkflowGate, 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video'> | null {
  if (status === 'skeleton_review') {
    return 'skeleton';
  }
  // Reference-upload park: after the spatial build the pipeline waits so the
  // user can drop their own reference images onto entity/state cards.
  // Approving the entity gate renders whatever references are still missing.
  if (status === 'entity_review') {
    return 'entity_review';
  }
  if (status === 'reference_review') {
    return 'references';
  }
  if (status === 'script_review') {
    return 'script';
  }
  if (status === 'timeline_review') {
    return 'timeline';
  }
  // Fifth and final human rung. The backend emits `video_review`
  // (workspace_progress_v5.ensemble_phase_status) and the display layer has
  // always handled the 'video' gate -- WorkflowGate includes it and
  // continueButtonLabelForGate returns 'Approve' for it -- but this mapping
  // was never added, so the Approve button stayed permanently disabled and a
  // finished project could not be approved into export.
  if (status === 'video_review') {
    return 'video';
  }

  // Status can lag while script_generation finishes packaging after Story Atom
  // already opened SCRIPT_READY. Trust the authoritative execution fence so
  // Approve is not stuck behind a generating_* label.
  if (String(execution?.state || '').trim().toLowerCase() === 'awaiting_user_gate') {
    const gate = String(execution?.gate || '').trim().toLowerCase();
    if (gate === 'skeleton' || gate === 'outline') return 'skeleton';
    if (gate === 'entity' || gate === 'entity_review') return 'entity_review';
    if (gate === 'references' || gate === 'reference') return 'references';
    if (gate === 'script') return 'script';
    if (gate === 'timeline' || gate === 'frames') return 'timeline';
    if (gate === 'video') return 'video';
  }
  return null;
}

interface NavigationProps {
  viewer?: AuthViewerState | null;
  profile?: UserProfile | null;
  onOpenAdminConsole?(): void;
  onOpenLanding?(): void;
  onOpenNewsMore?(): void;
  onOpenProfile?(): void;
  /** Boots the studio onboarding tour overlay (TutorialOverlay in App). */
  onStartTour?(): void;
  /** Sign out + return to landing. Wired to App.resetAccessFlow which
   *  clears the supabase session, broadcasts to other tabs, and routes
   *  back to the landing page. */
  onSignOut?(): void;
}

function formatBlockedReason(reason: string): string {
  // Machine-readable failure_cause values become one plain sentence that
  // says what stopped and what to do next — no vendor names, no internal
  // phase numbers, no jargon the reader has to decode. Unknown reasons
  // fall back to a sentence-cased version so a new code shipped on the
  // backend without a UI release still renders something readable.
  const mapping: Record<string, string> = {
    reference_assets_incomplete: 'Some reference images did not come out. Retry to make the missing ones.',
    video_clips_incomplete: 'No clips came out of this render. Retry to try again.',
    composed_frames_incomplete: 'No images came out of this render. Retry to try again.',
    // Soft, recoverable validator gates — phrased as "needs your input"
    // so a user knows the work is paused waiting on a fix, not crashed.
    graph_validation: 'Something in the story needs a fix. Ask Morpheus in chat to sort it out.',
    pipeline_fail: 'This step stopped early. Check the activity feed, or ask Morpheus to retry it.',
    phase_4_references_blocked: 'The reference images stopped early. Retry, or ask Morpheus to remake them.',
    phase_6_video_generation_blocked: 'Video is unavailable right now. Try again in a few minutes.',
    unknown: 'This step stopped early. Check the activity feed for details.',
    provider_transient: 'Things are busy right now. Try again in a minute.',
    waiting_for_story_atom: 'Some clips are waiting for Story Atom. Ready clips already rendered.',
    storyatom_package_incomplete: 'The story package was not ready for this step.',
  };
  if (mapping[reason]) {
    return mapping[reason];
  }
  return reason
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatAccountTier(tier?: string | null): string {
  return tier ? tier.replace(/_/g, ' ') : 'member';
}

export function Navigation({ viewer, profile, onOpenAdminConsole, onOpenLanding, onOpenNewsMore, onOpenProfile, onStartTour, onSignOut }: NavigationProps) {
  const [directorReviewStage, setDirectorReviewStage] = useState<'frames' | 'clips' | 'look' | null>(null);
  const [directorAutomatic, setDirectorAutomatic] = useState(false);
  const [directorNeedsInputProject, setDirectorNeedsInputProject] = useState<string | null>(null);
  const [directorNeedsInputMessage, setDirectorNeedsInputMessage] = useState<string | null>(null);
  const [directorReplacement, setDirectorReplacement] = useState<{ projectId: string; stage: 'frames' | 'clips' } | null>(null);
  const [replacementDialog, setReplacementDialog] = useState<{ projectId: string; stage: 'frames' | 'clips' } | null>(null);
  const [directorRefresh, setDirectorRefresh] = useState(0);
  const [directorReadyPlan, setDirectorReadyPlan] = useState<{
    projectId: string; jobKey: string | null; stage: 'frames' | 'clips' | null; videoPending: boolean;
  } | null>(null);
  const {
    currentView,
    setCurrentView,
    currentProject,
    selectProject,
    hydrateWorkspace,
    addMessage,
    activeTab,
    timelineFrames,
    beatFrameSets,
    selectedFrameId,
    reports,
    pipelineBlocked,
    executionState,
    workers,
    setWorkers,
    openBilling,
    entities,
    skeletonPlan,
    referenceUploads,
    openOverlays,
  } = useMorpheusStore();
  // Back does not step back one level — it closes the project and returns to
  // the directory. With a dialog or a full-screen viewer up, it is also the
  // nearest thing to a "close" button on screen, so reaching for it threw
  // people out of the project they were working in. It stands down until
  // whatever is on top has been dismissed.
  const overlayOpen = openOverlays.length > 0;
  // Reference drops no longer hold the operator in the detail panel, so the
  // gate is the last thing standing between an in-flight photograph and a
  // phase that would generate a stand-in for it. Approve stays shut until the
  // uploads land.
  const uploadsInFlight = pendingUploadsForProject(referenceUploads, currentProject?.id);
  const uploadLockTitle = referenceUploadLockTitle(uploadsInFlight);
  const castCount = entities.filter(
    (e) => e.type === 'cast' || e.type === 'cast_variant',
  ).length;
  const locationCount = entities.filter((e) => e.type === 'location').length;
  const propCount = entities.filter((e) => e.type === 'prop').length;
  const sceneCount =
    skeletonPlan?.summary?.sceneCount ||
    skeletonPlan?.outlineSections?.find((s) => s.kind === 'beats' || s.kind === 'scenes')
      ?.items?.length ||
    skeletonPlan?.scenes?.length ||
    0;
  const visibleWorkers = (workers || []).map(workerWithRuntimeExecution);
  const shellExecution = projectExecutionForDisplay(workers || [], executionState);
  const hasInflightWorker = visibleWorkers.some((w) => {
    const status = String(w?.status || '').toLowerCase();
    return status === 'running' || status === 'queued' || status === 'idle';
  });
  const projectStatus = String(currentProject?.status || '').toLowerCase();
  // A failed `/workers` poll is a connectivity blip, not a failed pipeline
  // job: its synthetic id is not queueable, so RETRY could never succeed.
  // Skip it here so a transient 503 cannot turn the button red.
  const failedWorker =
    visibleWorkers.find(
      (w) =>
        !isHistoricalPipelineFailure(w.execution) &&
        !isPipelineRecoveryWait(w.execution) &&
        (w.execution
          ? w.execution.state === 'failed'
          : isPipelineFailureActionable(currentProject?.status || 'draft', w?.status)) &&
        !isStatusUnavailableWorker(w),
    ) || null;
  const revisionRetryWorker =
    !failedWorker ? visibleWorkers.find((worker) => isRetryCurrentRevisionExecution(worker.execution)) || null : null;
  const revisionWaitWorker =
    visibleWorkers.find((worker) => isPipelineRecoveryWait(worker.execution)) || null;
  const revisionRetryExecution =
    !failedWorker ? revisionRetryWorker?.execution ||
    (isRetryCurrentRevisionExecution(shellExecution) ? shellExecution : null) : null;
  const revisionRetryWorkerId =
    revisionRetryWorker?.id || revisionRetryExecution?.jobKey || null;
  const hasRevisionRetryAction = Boolean(
    revisionRetryExecution && revisionRetryWorkerId,
  );
  const isRevisionWait =
    !failedWorker && (Boolean(revisionWaitWorker) || isPipelineRecoveryWait(shellExecution));
  // An explicit revision fence is not a historical worker failure: the queued
  // transport is exactly the attempt that cannot run against the new story.
  // Its refresh-and-retry action therefore outranks raw queued/running rows.
  // Generic failures keep the old no-inflight guard to avoid flashing RETRY
  // during healthy auto-heal.
  const hasFailed =
    !isRevisionWait &&
    (hasRevisionRetryAction ||
      (!hasInflightWorker &&
        (Boolean(failedWorker) ||
          Boolean(pipelineBlocked) ||
          (shellExecution?.state === 'failed' &&
            !isHistoricalPipelineFailure(shellExecution)))));
  // The queue stores the worker's raw failure text, and this went straight
  // into the retry button's tooltip and its screen-reader label. Seen live on
  // a finished comic: `Worker error: Supabase request failed: PUT
  // /storage/v1/object/project-assets/…/comic_pages.zip -> 400
  // {"statusCode":"413","error":"Payload too large",…}`. humanizeWorkerFailure
  // already existed for exactly this and every other panel used it — the top
  // bar was the one place that didn't.
  const rawFailure = failedWorker?.message || failedWorker?.subProgress?.lastFailureMessage || null;
  const failureMessage =
    (revisionRetryExecution?.displayMessage ||
    (shellExecution?.state === 'failed'
      ? shellExecution.displayMessage
      : failedWorker?.execution?.displayMessage
        ? failedWorker.execution.displayMessage
        : failedWorker
          ? humanizeMissingMediaRetry(rawFailure, failedWorker.retryTargets)
          : rawFailure
            ? humanizeWorkerFailure(rawFailure)
            : null)) ||
    (pipelineBlocked
      ? `${pipelineBlocked.phaseLabel}: ${formatBlockedReason(pipelineBlocked.reason)}`
      : null);
  const retryWorkerId =
    revisionRetryWorkerId ||
    failedWorker?.id ||
    (shellExecution?.state === 'failed' ? shellExecution.jobKey : null) ||
    visibleWorkers.find((w) => w.status === 'error' || w.execution?.state === 'failed')?.id ||
    null;
  // Frame stills + film render can be paused while running. Any operation the
  // backend explicitly reports as paused can be resumed from the same control.
  const isFrameOrVideoStage =
    projectStatus === 'generating_frames' || projectStatus === 'generating_video';
  const pausedWorker =
    visibleWorkers.find((w) => {
      const st = String(w?.status || '').toLowerCase();
      const kind = String(w?.subProgress?.kind || '').toLowerCase();
      const executionState = String(w?.execution?.state || '').toLowerCase();
      return st === 'paused' || kind === 'paused' || executionState === 'paused';
    }) || null;
  const isStagePaused = Boolean(pausedWorker);
  const transportWorker =
    pausedWorker ||
    visibleWorkers.find((w) => {
      const st = String(w?.status || '').toLowerCase();
      return st === 'running' || st === 'queued' || st === 'idle';
    }) ||
    null;
  const [isContinuing, setIsContinuing] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [isTransportBusy, setIsTransportBusy] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [walletPortalTarget, setWalletPortalTarget] = useState<HTMLElement | null>(null);
  // Wallet snapshot shown at the top of the profile menu. null means the
  // economy endpoint is unavailable; keep that distinct from a real zero.
  const [menuBalance, setMenuBalance] = useState<EconomyBalance | null>(null);
  const [menuBalanceLoading, setMenuBalanceLoading] = useState(false);
  const profileRef = useRef<HTMLDivElement | null>(null);
  // handleBackToProjects is now synchronous (no awaited backend), so
  // the transitional "Returning…" state is never visible. Keeping the
  // ref here just for the (inevitable) future need to gate a double-click.

  const [continueError, setContinueError] = useState<string | null>(null);
  const [showAdaptersModal, setShowAdaptersModal] = useState(false);

  useEffect(() => {
    const syncTarget = () => {
      const target = document.getElementById('agent-wallet-slot');
      setWalletPortalTarget((current) => current === target ? current : target);
    };
    syncTarget();
    const observer = new MutationObserver(syncTarget);
    observer.observe(document.body, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [currentProject?.id, currentView]);
  const isLocalProject = Boolean(currentProject?.localPath);
  const showProjectChrome = currentView === 'project' && Boolean(currentProject);
  const directorProjectId = showProjectChrome && !isLocalProject ? currentProject?.id : undefined;
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    setDirectorAutomatic(false);
    setDirectorReviewStage(null);
    setDirectorNeedsInputProject(null);
    setDirectorNeedsInputMessage(null);
    setDirectorReadyPlan(null);
    setDirectorReplacement(null);
    if (!directorProjectId) return;
    const projectId = directorProjectId;
    const refresh = async () => {
      try {
        const mode = await API.productionRuns.mode(projectId);
        if (!active) return;
        if (!mode.enabled) {
          setDirectorReplacement(null);
          setDirectorReviewStage(null);
          setDirectorNeedsInputProject(null);
          setDirectorNeedsInputMessage(null);
          setDirectorReadyPlan(null);
          return;
        }
        const current = await API.productionRuns.current(projectId);
        if (!active) return;
        if (current.enabled && current.run) {
          const full = await API.productionRuns.get(projectId, current.run.run_id);
          if (active) {
            setDirectorAutomatic(true);
            setDirectorReviewStage(null);
            // The owned run endpoint exposes a diagnostic only for its latest
            // needs_input result. Reviewing it must precede a new stage grant.
            const needsInput = full.run.run_id === current.run.run_id
              && full.run.status !== 'closed' && full.run.context.mode === 'ms.director'
              && full.run.context.project_id === projectId
              && Boolean(full.diagnostic);
            setDirectorNeedsInputProject(needsInput ? projectId : null);
            setDirectorReplacement(needsInput && full.diagnostic?.replacement
              ? { projectId, stage: full.diagnostic.replacement.stage === 'clips' ? 'clips' : 'frames' } : null);
            const reason = String(full.diagnostic?.reason || '');
            setDirectorNeedsInputMessage(needsInput ? (full.diagnostic?.message || formatBlockedReason(reason)) : null);
            setDirectorReadyPlan(readyDirectorPlan(projectId, current.run.run_id, full));
          }
        } else if (active) {
          setDirectorReplacement(null);
          setDirectorReviewStage(null);
          setDirectorNeedsInputProject(null);
          setDirectorNeedsInputMessage(null);
          setDirectorReadyPlan(null);
        }
        if (active && current.enabled) timer = setTimeout(() => void refresh(), 10000);
      } catch {
        // An older deployment has no director endpoint. Existing gates keep
        // their behavior; a configured run still fails closed on the server.
      }
    };
    void refresh();
    return () => { active = false; if (timer) clearTimeout(timer); };
  }, [directorProjectId, directorRefresh]);
  const selectedFrame = selectedFrameId
    ? timelineFrames.find((frame) => frame.id === selectedFrameId) ?? null
    : null;
  const exportUrl =
    reports.finalExport ||
    selectedFrame?.videoUrl ||
    timelineFrames.find((frame) => frame.videoUrl)?.videoUrl ||
    null;
  const showExportAction = showProjectChrome && !isLocalProject && currentProject?.status === 'complete' && activeTab === 'video';
  // Home has no project to name, so the centre pill says where you are
  // instead of naming the runtime that serves the page.
  const runtimeLabel = 'Your projects';

  const continueGate = showProjectChrome
    ? getContinueGate(currentProject?.status, shellExecution)
    : null;
  // A comic reaches timeline_review with executable page packages, not
  // selected film-frame sets. Requiring the latter left the visible framing
  // approval permanently disabled at 0/N pages despite a valid Story Atom
  // page handoff.
  const isComicProject = currentProject?.projectScopes?.includes('comic')
    || currentProject?.projectScope === 'comic';
  const effectiveBeatFrameSets = useMemo(
    () => resolveEffectiveBeatFrameSets(beatFrameSets, timelineFrames),
    [beatFrameSets, timelineFrames]
  );
  const finalFramesReady = currentProject?.status !== 'timeline_review'
    || areTimelineFramesReady(beatFrameSets, timelineFrames, isComicProject);
  const continueDisabled = showExportAction
    ? true
    : !showProjectChrome || !currentProject || !continueGate || isContinuing || !finalFramesReady;
  // ProgressButton always shows in project chrome: solid white wave text fills
  // while generating, then flips to APPROVE at stage gates (and produce/export
  // at complete). No more hiding the primary control mid-run.
  const showProgressButton = showProjectChrome && Boolean(currentProject) && !isLocalProject;
  const showCreateAction = currentView === 'home' && !showProjectChrome;
  const continueErrorLabel =
    continueError && continueError.length > 96 ? `${continueError.slice(0, 93)}...` : continueError;

  const handleStartCreating = () => {
    window.dispatchEvent(new CustomEvent('morpheus:new-project'));
  };

  // Refresh the wallet snapshot every time the menu opens so the balance a
  // user acts on (Add credits / Usage) is current, not the 60s badge poll.
  useEffect(() => {
    if (!profileOpen) return;
    let cancelled = false;
    setMenuBalanceLoading(true);
    void getEconomyBalance().then((value) => {
      if (!cancelled) setMenuBalance(value);
    }).finally(() => {
      if (!cancelled) setMenuBalanceLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [profileOpen]);

  useEffect(() => {
    if (!profileOpen) return;
    const onDocClick = (event: MouseEvent) => {
      if (event.target instanceof Node && profileRef.current?.contains(event.target)) {
        return;
      }
      setProfileOpen(false);
    };
    const onEsc = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setProfileOpen(false);
    };
    window.addEventListener('mousedown', onDocClick);
    window.addEventListener('keydown', onEsc);
    return () => {
      window.removeEventListener('mousedown', onDocClick);
      window.removeEventListener('keydown', onEsc);
    };
  }, [profileOpen]);

  const handleBackToProjects = () => {
    // Belt and braces with the `disabled` attribute: a keyboard activation
    // landing in the same tick a dialog opens must not leave the project.
    if (overlayOpen) {
      return;
    }
    setContinueError(null);
    // Navigate back to the directory IMMEDIATELY. Previously we
    // awaited bridgeService.returnToProjects() before setting
    // currentView='home', which parks the user on the project view
    // with a "Returning…" spinner while the sidecar shuts down
    // (10-30s in prod). The sidecar shutdown is advisory — nothing
    // about the UI requires it to finish before the user sees the
    // directory. Fire-and-forget it in the background.
    selectProject(null);
    setCurrentView('home');
    clearStudioProjectLinkFromLocation();
    if (!isLocalProject && bridgeService.isAvailable()) {
      void bridgeService.returnToProjects().catch((error) => {
        console.warn('Background returnToProjects failed (non-fatal):', error);
      });
    }
  };

  const handleOpenLandingPage = () => {
    // Same reasoning as Back: the wordmark leaves the studio too.
    if (overlayOpen) {
      return;
    }
    setContinueError(null);
    const shouldNotifyBackend = !isLocalProject && (Boolean(currentProject) || currentView !== 'home');
    if (currentProject) {
      selectProject(null);
    }
    if (currentView !== 'home') {
      setCurrentView('home');
    }
    if (shouldNotifyBackend && bridgeService.isAvailable()) {
      void bridgeService.returnToProjects().catch((error) => {
        console.warn('Background returnToProjects failed (non-fatal):', error);
      });
    }
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
    onOpenLanding?.();
  };

  useEffect(() => {
    setContinueError(null);
  }, [currentProject?.id, currentProject?.status]);

  const handleContinue = async () => {
    if (!currentProject || currentProject.localPath || !continueGate) {
      return;
    }
    setContinueError(null);
    setIsContinuing(true);
    try {
      const snapshot = await API.workflow.approve(currentProject.id, continueGate);
      hydrateWorkspace(snapshot);
      if (continueGate === 'skeleton') {
        // Approving the outline opens the reference-upload window, and that
        // window is easy to walk straight past — the next gate looks like more
        // waiting rather than the one moment your own images can still lead the
        // render. Say so in chat, where the user is already looking.
        //
        // Tagged to `entity_review` because that is the gate the project just
        // moved to, which is what keeps the note on screen: `setMessages`
        // preserves system checkpoints only while their gate is the active one.
        addMessage({
          role: 'system',
          content: 'Now is the time to upload references if you have them.',
          checkpoint: {
            gate: 'entity_review',
            actions: [],
            projectId: currentProject.id,
          },
        });
      }
    } catch (error) {
      if (isPipelineWaitConflict(error)) {
        try {
          const [snapshot, workerState] = await Promise.all([
            API.workspace.get(currentProject.id),
            API.workers.getStatus(currentProject.id).catch((pollError) =>
              workerStatusUnavailable(pollError),
            ),
          ]);
          hydrateWorkspace({ ...snapshot, workers: workerState });
          setWorkers(workerState);
        } catch (refreshError) {
          console.warn('Wait-conflict workspace refresh failed:', refreshError);
        }
        return;
      }
      console.error(`Failed to continue ${continueGate}:`, error);
      const message = errorMessageFromUnknown(error, 'Failed to continue the pipeline.');
      setContinueError(message);
      showFullErrorToast(`Could not continue from ${gateLabelForScopes(continueGate, currentProject?.projectScopes)}`, message, {
        id: `continue-gate:${currentProject.id}:${continueGate}`,
      });
    } finally {
      setIsContinuing(false);
    }
  };

  const handleRetry = async () => {
    if (!currentProject || currentProject.localPath || !retryWorkerId) {
      return;
    }
    setContinueError(null);
    setIsRetrying(true);
    const projectId = currentProject.id;
    try {
      await API.workers.retry(projectId, retryWorkerId);
    } catch (error) {
      if (isPipelineWaitConflict(error)) {
        return;
      }
      console.error('Worker retry failed:', error);
      const message = errorMessageFromUnknown(error, 'The failed project could not be re-queued.');
      setContinueError(message);
      showFullErrorToast('Could not retry project', message, {
        id: `worker-retry:${projectId}:${retryWorkerId}`,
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
      } finally {
        setIsRetrying(false);
      }
    }
  };

  const handleTransportToggle = async () => {
    if (!currentProject || currentProject.localPath || (!isStagePaused && !isFrameOrVideoStage)) {
      return;
    }
    const projectId = currentProject.id;
    setIsTransportBusy(true);
    setContinueError(null);
    try {
      if (isStagePaused) {
        const workerId = pausedWorker?.id || transportWorker?.id;
        if (!workerId) {
          throw new Error('No paused job to resume.');
        }
        await API.workers.retry(projectId, workerId);
      } else {
        // Pause = cancel_requested on the active job (same path as WorkerStopButton).
        try {
          const result = await API.workers.cancelAll(projectId);
          // A 200 carrying an empty `cancelled` list is the runtime declining,
          // not obeying — it walks the project's active jobs and skips any it
          // does not consider stoppable. WorkerStopButton already treats that
          // as a failure and falls through to the bridge; this path did not,
          // so Pause could report success while generation carried on.
          if (!result?.cancelled?.length) {
            throw new Error('The runtime paused no jobs.');
          }
        } catch (primaryError) {
          console.warn('Runtime pause failed, falling back to bridge:', primaryError);
          await bridgeService.cancelProjectJobsViaBridge(projectId);
        }
      }
    } catch (error) {
      console.error('ProgressButton transport toggle failed:', error);
      const action = isStagePaused ? 'resume' : 'pause';
      const stageLabel = isStagePaused
        ? 'project'
        : projectStatus === 'generating_video'
          ? 'video stage'
          : 'frame stage';
      showFullErrorToast(`Could not ${action} ${stageLabel}`, error, {
        fallback: `The ${action} request failed.`,
        id: `progress-transport:${projectId}:${action}`,
      });
      setContinueError(errorMessageFromUnknown(error, `Failed to ${action} generation.`));
    } finally {
      try {
        const [snapshot, workerState] = await Promise.all([
          API.workspace.get(projectId),
          API.workers.getStatus(projectId).catch((error) => workerStatusUnavailable(error)),
        ]);
        hydrateWorkspace({ ...snapshot, workers: workerState });
        setWorkers(workerState);
      } catch (refreshError) {
        console.error('Post-transport workspace refresh failed:', refreshError);
      } finally {
        setIsTransportBusy(false);
      }
    }
  };

  // One definition of "the gate is open", used by the label, the click handler
  // and the disabled state alike. Splitting it across those three is how the
  // approve dead-end survived two fixes: progressButtonState said approve,
  // canApprove said interactive, and the click handler still retried.
  const gateOpen =
    Boolean(continueGate) && finalFramesReady && !showExportAction && !isStagePaused
    && shellExecution?.state !== 'failed' && !hasRevisionRetryAction;

  // A retained diagnostic can outlive the next stage's start. It must never
  // take over the active Pause/Stop control or an explicitly paused transport.
  const directorNeedsInputAction = directorNeedsInputProject === directorProjectId
    && Boolean(directorProjectId) && !hasInflightWorker && !isStagePaused;
  const directorReviewAction = !hasInflightWorker && !isStagePaused ? directorReviewStage : null;
  // The current run's queue and acceptance pointers supersede only the old
  // video failure. Other current failures, including export, retain recovery.
  const directorIdlePlan = directorReadyPlan?.projectId === directorProjectId
    && Boolean(directorProjectId) && !hasInflightWorker && !isStagePaused
    && !hasRevisionRetryAction && !directorNeedsInputAction && !directorReviewAction
    && !pipelineBlocked
    && !(shellExecution?.state === 'failed'
      && (shellExecution.jobKey !== 'video_generation' || shellExecution.jobKey === directorReadyPlan?.jobKey))
    && !visibleWorkers.some(worker => !isHistoricalPipelineFailure(worker.execution)
      && (worker.status === 'error' || worker.execution?.state === 'failed')
      && (worker.id !== 'video_generation' || worker.id === directorReadyPlan?.jobKey));
  const directorReadyAction = directorIdlePlan && Boolean(directorReadyPlan?.stage);
  const directorVideoPending = directorIdlePlan && directorReadyPlan?.stage === null && directorReadyPlan.videoPending;
  const directorCompleted = directorIdlePlan && directorReadyPlan?.stage === null && !directorReadyPlan.videoPending;
  const lookRepairAttention = directorNeedsInputAction && Boolean(directorNeedsInputMessage);
  const autonomousProgressView = directorAutomatic && !lookRepairAttention && (hasInflightWorker || (directorNeedsInputAction && directorReviewAction !== 'look')
    || directorReviewAction === 'frames' || directorReviewAction === 'clips');
  const directorReviewLabel = lookRepairAttention
    ? 'Retry production'
    : directorAutomatic ? null : directorReviewAction
    ? `Review the production ${directorReviewAction === 'look' ? 'look' : directorReviewAction === 'frames' ? 'frame' : 'clip'}`
    : directorNeedsInputAction ? 'Retry production'
    : directorReadyAction ? 'Continue production' : null;

  const handleProgressButtonClick = () => {
    if (useMorpheusStore.getState().currentProject?.localPath || directorCompleted) return;
    if (directorNeedsInputAction && directorReplacement?.projectId === directorProjectId) {
      setReplacementDialog(directorReplacement);
      return;
    }
    if (directorNeedsInputAction || directorReadyAction || directorReviewAction) {
      if (!currentProject) return;
      setContinueError(null);
      setIsContinuing(true);
      void API.productionRuns.startFromProject(
        currentProject.id,
        directorReadyPlan?.stage || (directorReviewAction === 'clips' ? 'clips' : 'frames'),
      ).then(async () => {
        const snapshot = await API.workspace.get(currentProject.id);
        hydrateWorkspace(snapshot);
      }).catch((error) => {
        const message = errorMessageFromUnknown(error, 'Failed to continue the pipeline.');
        setContinueError(message);
        showFullErrorToast('Could not continue production', message, {
          id: `director-continue:${currentProject.id}`,
        });
      }).finally(() => setIsContinuing(false));
      return;
    }
    // Belt and braces with ProgressButton's own lock: a keyboard activation
    // that lands in the same tick an upload starts must not slip through.
    if (uploadsInFlight.length > 0 && gateOpen) {
      return;
    }
    // A revision fence is an explicit API action, not a transport toggle.
    // Keep it ahead of Pause/Cancel even while another raw row says queued.
    // It also outranks an open review gate: entity_review can open from
    // leftover artifacts while preproduction still failed the fence, and
    // approving then starts the next paid stage against a stale graph.
    if (hasRevisionRetryAction) {
      void handleRetry();
      return;
    }
    // A paused preparation is the exact operation named by Resume. Retained
    // failures from the prior video pipeline cannot change that job target.
    if (!hasInflightWorker && pausedWorker?.id === 'production_prepare'
      && (!pausedWorker.execution?.jobKey || pausedWorker.execution.jobKey === pausedWorker.id)
      && failedWorker?.id !== pausedWorker.id) {
      void handleTransportToggle();
      return;
    }
    // A non-blocking failure must not hijack an open gate. Retry still wins
    // when the gate is shut -- that is the genuine recovery path.
    if (hasFailed && !gateOpen) {
      void handleRetry();
      return;
    }
    // Completion is a terminal status indicator, not a second export action.
    // The Video workspace owns download/export so the user never has two
    // competing controls for the same finished film.
    if (showExportAction) return;
    // Frame/video progress: play head ↔ pause transport (not gate approve).
    if (isStagePaused || (isFrameOrVideoStage && hasInflightWorker)) {
      void handleTransportToggle();
      return;
    }
    void handleContinue();
  };

  const menuCreditCount = menuBalance?.credits ?? null;
  const menuCreditsEmpty = menuCreditCount != null && menuCreditCount <= 0;
  const menuCreditsLabel = menuCreditCount == null
    ? '—'
    : menuCreditCount.toLocaleString('en-US', { maximumFractionDigits: 2 });

  return (
    <nav className="navigation">
      <div className="nav-side nav-side-left">
        {!showProjectChrome ? <button
          className={`nav-brand ${overlayOpen ? 'nav-exit-muted' : ''}`.trim()}
          type="button"
          data-testid="nav-brand-home"
          aria-label="Open Morpheus Wire landing page"
          onClick={handleOpenLandingPage}
          disabled={overlayOpen}
          aria-disabled={overlayOpen}
        >
          <Wordmark size={36} tagline="Dream · Prompt · See" />
        </button> : null}
        {showProjectChrome && currentProject ? (
          <div className="nav-project-controls">
            <button
              className={`nav-back-btn ${overlayOpen ? 'nav-exit-muted' : ''}`.trim()}
              data-testid="nav-back-to-projects"
              onClick={handleBackToProjects}
              disabled={overlayOpen}
              aria-disabled={overlayOpen}
              title={overlayOpen ? 'Close what is open first' : 'Back to your projects'}
            >
              <ChevronLeft size={18} />
              <span className="nav-back-text">Back</span>
            </button>
            {isLocalProject ? <span role="status">Local project</span> : <ProjectSpendTracker
              projectId={currentProject.id}
              projectName={currentProject.name}
              onClick={() => openBilling('usage')}
            />}
          </div>
        ) : null}
      </div>

      <div className="nav-center">
        {/* Center pill: project name in studio; runtime label on home. Stage
            progress lives on ProgressButton (outlining / approve / …). */}
        {!showProjectChrome || !currentProject ? (
          <div className="nav-runtime-pill" data-tour="project-status">
            {runtimeLabel}
          </div>
        ) : (
          <div
            className="nav-runtime-pill nav-project-name-pill"
            data-tour="project-status"
            data-testid="nav-project-name-pill"
            title={currentProject.name}
          >
            {currentProject.name}
          </div>
        )}
        {/* Help menu sits next to the center pill. Tour boots joyride in App.tsx. */}
        <HelpMenu onStartTour={onStartTour} />
      </div>

      <div className="nav-actions">
        <div className="nav-actions-row">
          {showCreateAction ? (
            <button
              className="btn-accent nav-create-btn"
              type="button"
              data-testid="home-start-creating"
              aria-label="Start a new project"
              title="Start a new project"
              onClick={handleStartCreating}
            >
              <Plus size={16} />
              <span className="nav-create-label">New project</span>
            </button>
          ) : showProjectChrome && currentProject ? (
            <>
              {showProgressButton ? (
                <GateCostEstimate
                  projectId={currentProject.id}
                  gate={continueGate}
                  visible={gateOpen && !directorAutomatic}
                />
              ) : null}
              {showProgressButton ? (
                directorVideoPending ? (
                  <span className="nav-video-pending" role="status">
                    Frames are ready. Video generation is not available yet.
                  </span>
                ) : <ProgressButton
                  className="nav-progress-button"
                  status={currentProject.status}
                  projectProgress={currentProject.progress}
                  workers={workers}
                  execution={shellExecution}
                  // `!hasFailed` used to be part of this. It made the control
                  // inert whenever any job row was in error -- including when
                  // the gate had legitimately opened and only a non-blocking
                  // item had failed, so the button read "Approve ... and
                  // continue" and then did nothing on click. `continueGate` is
                  // the real precondition (it is derived from a *_review
                  // status), and `continueDisabled` above already guards the
                  // click handler without consulting hasFailed.
                  canApprove={Boolean(directorNeedsInputAction || directorReadyAction || directorReviewAction) || (gateOpen && !hasRevisionRetryAction)}
                  reviewLabel={directorReviewLabel}
                  progressView={autonomousProgressView}
                  uploadsPending={uploadsInFlight.length}
                  continueGate={lookRepairAttention ? null : directorReviewAction ? (directorReviewAction === 'look' ? 'script' : directorReviewAction === 'frames' ? 'timeline' : 'video') : continueGate}
                  hasFailed={!directorReviewAction && !directorNeedsInputAction && !directorReadyAction && !directorCompleted && hasFailed && (!isStagePaused || hasRevisionRetryAction)}
                  forceRetry={hasRevisionRetryAction && !directorNeedsInputAction}
                  failureMessage={failureMessage}
                  isBusy={isContinuing || isRetrying || isTransportBusy}
                  isPaused={isStagePaused && !hasRevisionRetryAction}
                  disabled={
                    directorCompleted ? true : directorNeedsInputAction || directorReadyAction || directorReviewAction ? isContinuing : hasRevisionRetryAction
                      ? isRetrying
                      : isStagePaused
                        ? isTransportBusy
                      : hasFailed && !gateOpen
                      ? !retryWorkerId || isRetrying
                      : isFrameOrVideoStage && hasInflightWorker
                        ? isTransportBusy
                        : continueDisabled
                  }
                  isExport={directorCompleted || showExportAction || currentProject.status === 'complete'}
                  exportReady={Boolean(exportUrl)}
                  castCount={castCount}
                  locationCount={locationCount}
                  propCount={propCount}
                  sceneCount={sceneCount}
                  beatBudget={currentProject.beatBudget}
                  title={
                    // Names the entity being uploaded, which the button's own
                    // generic lock copy cannot; ProgressButton prefers this.
                    directorAutomatic && hasInflightWorker
                      ? 'Production is running. Click to pause.'
                      : directorCompleted
                      ? 'All generated work is ready. Export from the Video workspace.'
                      : directorReviewLabel
                      ? directorReviewLabel
                      : directorNeedsInputAction
                      ? directorNeedsInputMessage || 'Production needs attention. Click to resume from saved work.'
                      : uploadLockTitle
                      ? uploadLockTitle
                      : hasRevisionRetryAction
                        ? failureMessage || 'Story changes were detected. Refresh the plan and try again.'
                      : hasFailed && !isStagePaused
                      ? failureMessage || 'Something stopped early. Click to try again.'
                      : isStagePaused
                        ? 'Paused. Click to pick up where it left off.'
                        : isFrameOrVideoStage && hasInflightWorker
                          ? 'Click to pause'
                          : showExportAction
                            ? 'All clips are complete. Export from the Video workspace.'
                            : continueGate
                              ? finalFramesReady
                                ? continueTitleForGate(continueGate)
                                : `Every scene still needs its frames ready — ${effectiveBeatFrameSets.filter((beatSet) => beatSet.ready).length} of ${effectiveBeatFrameSets.length} done`
                              : undefined
                  }
                  onClick={handleProgressButtonClick}
                  data-testid="workflow-continue-button"
                />
              ) : null}
            </>
          ) : null}
          {viewer?.email ? (
            <>
              {walletPortalTarget ? createPortal(<CreditsBadge
                onClick={() => {
                  setProfileOpen(false);
                  openBilling('wallet');
                }}
              />, walletPortalTarget) : null}
              <div className="nav-profile-menu" ref={profileRef}>
                <button
                  className={`nav-profile-trigger ${profile?.avatar_url ? 'has-avatar' : ''}`.trim()}
                  type="button"
                  onClick={() => setProfileOpen((open) => !open)}
                  aria-haspopup="menu"
                  aria-expanded={profileOpen}
                  title={profile?.display_name || viewer.email}
                  data-testid="nav-profile-trigger"
                >
                  {profile?.avatar_url ? (
                    <img src={profile.avatar_url} alt="" className="nav-profile-avatar" />
                  ) : (
                    <UserCircle size={20} />
                  )}
                </button>
                {profileOpen ? (
                <div className="nav-profile-dropdown" role="menu" data-testid="nav-profile-dropdown">
                  <div className="nav-profile-card">
                    {profile?.avatar_url ? (
                      <img src={profile.avatar_url} alt="" className="nav-profile-card-avatar" />
                    ) : (
                      <UserCircle size={28} />
                    )}
                    <div>
                      <strong>{viewer.email}</strong>
                      {profile?.display_name ? <span className="nav-profile-card-email">{profile.display_name}</span> : null}
                    </div>
                    <em className="nav-profile-role">{formatAccountTier(menuBalance?.tier || viewer.effectiveRole)}</em>
                  </div>

                  <div className="nav-wallet-card" data-testid="nav-wallet-card">
                      <div
                        className={`nav-wallet-balance ${menuBalanceLoading && !menuBalance ? 'is-loading' : ''} ${menuCreditsEmpty ? 'is-empty' : ''}`.trim()}
                      >
                        {menuBalanceLoading && !menuBalance ? <Loader2 size={15} className="btn-spinner" /> : <Wallet size={15} />}
                        <strong>{menuCreditsLabel}</strong>
                        <span>{menuCreditCount == null && !menuBalanceLoading ? 'unavailable' : 'credits'}</span>
                      </div>
                      <button
                        type="button"
                        className="nav-wallet-add"
                        onClick={() => {
                          setProfileOpen(false);
                          openBilling('credits');
                        }}
                      >
                        <Plus size={13} /> Add credits
                      </button>
                    </div>

                  <div className="nav-profile-section" aria-hidden="true">Credits</div>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    data-testid="nav-menu-usage"
                    onClick={() => {
                      setProfileOpen(false);
                      openBilling('usage');
                    }}
                  >
                    <Activity size={14} />
                    <span>Usage</span>
                    <em>What you spent</em>
                  </button>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      openBilling('wallet');
                    }}
                  >
                    <Wallet size={14} />
                    <span>Billing</span>
                  </button>

                  <div className="nav-profile-section" aria-hidden="true">Account</div>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      onOpenProfile?.();
                    }}
                  >
                    <Settings size={14} />
                    <span>Settings</span>
                  </button>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      setShowAdaptersModal(true);
                    }}
                  >
                    <Zap size={14} style={{ color: '#38bdf8' }} />
                    <span>Local Adapters</span>
                    <em>Provider settings</em>
                  </button>
                  {onOpenNewsMore ? (
                    <button
                      type="button"
                      className="nav-profile-row"
                      role="menuitem"
                      onClick={() => {
                        setProfileOpen(false);
                        onOpenNewsMore();
                      }}
                    >
                      <Newspaper size={14} />
                      <span>What&rsquo;s new</span>
                    </button>
                  ) : null}
                  {viewer?.canSeeAdminPanel && onOpenAdminConsole ? (
                    <button
                      type="button"
                      className="nav-profile-row"
                      role="menuitem"
                      onClick={() => {
                        setProfileOpen(false);
                        onOpenAdminConsole();
                      }}
                    >
                      <Shield size={14} />
                      <span>Admin console</span>
                      <em>Staff</em>
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      window.dispatchEvent(new CustomEvent('morpheus:open-help-menu'));
                    }}
                  >
                    <HelpCircle size={14} />
                    <span>Help</span>
                  </button>

                  {onSignOut ? (
                    <>
                      <div className="nav-profile-divider" aria-hidden="true" />
                      <button
                        type="button"
                        className="nav-profile-row is-danger"
                        role="menuitem"
                        onClick={() => {
                          setProfileOpen(false);
                          onSignOut();
                        }}
                      >
                        <LogOut size={14} />
                        <span>Sign out</span>
                      </button>
                    </>
                  ) : null}
                </div>
                ) : null}
              </div>
            </>
          ) : null}

          <button
            type="button"
            className="nav-profile-trigger"
            onClick={() => setShowAdaptersModal(true)}
            title="Local Subscriptions & Adapters (Grok, Codex, Claude, Kimi, Higgsfield MCP)"
            style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}
            aria-label="Local Adapters"
          >
            <Zap size={16} style={{ color: '#38bdf8' }} />
          </button>
        </div>
        {continueError ? (
          <div
            className="nav-inline-error"
            data-testid="workflow-continue-error"
            title={continueError}
            aria-live="polite"
          >
            {continueErrorLabel}
          </div>
        ) : null}
      </div>
      {replacementDialog && replacementDialog.projectId === directorProjectId ? (
        <ProductionRunModal projectId={replacementDialog.projectId} stage={replacementDialog.stage}
          onClose={() => setReplacementDialog(null)}
          onChanged={() => setDirectorRefresh(value => value + 1)} />
      ) : null}

      <LocalAdaptersModal
        isOpen={showAdaptersModal}
        onClose={() => setShowAdaptersModal(false)}
      />
    </nav>
  );
}
