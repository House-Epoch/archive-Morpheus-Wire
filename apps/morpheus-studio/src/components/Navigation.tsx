import { useEffect, useRef, useState } from 'react';
import { useMorpheusStore } from '../store';
import API from '../services/api';
import { bridgeService } from '../services';
import { errorMessageFromUnknown, showFullErrorToast } from '../lib/errorToast';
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
} from 'lucide-react';
import { Wordmark } from './MorpheusLogo';
import { HelpMenu } from './HelpMenu';
import { CreditsBadge } from './CreditsBadge';
import { ProjectSpendTracker } from './ProjectSpendTracker';
import { ProgressButton } from './ProgressButton';
import { GateCostEstimate } from './GateCostEstimate';
import { isStatusUnavailableWorker, workerStatusUnavailable } from './workerActivityState';
import { getEconomyBalance, type EconomyBalance } from '../lib/economyApi';
import type { AuthViewerState, UserProfile } from '../types/auth';
import {
  gateLabelForScopes,
  continueTitleForGate,
  type WorkflowGate,
} from '../lib/pipelineDisplay';
import { pendingUploadsForProject, referenceUploadLockTitle } from '../lib/referenceUploads';

function getContinueGate(status?: string | null): Extract<WorkflowGate, 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video'> | null {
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
  // Map machine-readable failure_cause values onto human copy. Centralising
  // keeps the same vocabulary used by run_pipeline.block_phase + the worker's
  // _classify_failure_cause mapping. Unknown reasons fall back to a sentence-
  // cased version so a new code shipped on the backend without a UI release
  // still renders something readable.
  const mapping: Record<string, string> = {
    reference_assets_incomplete: 'Reference assets did not finish — some cast, location, or prop images failed to render',
    video_clips_incomplete: 'Video clip generation finished but produced no clips — the model API likely rejected every frame',
    composed_frames_incomplete: 'Frame composition finished but produced no images — the model API likely rejected every frame',
    // Soft, recoverable validator gates — phrased as "needs your input"
    // so a user knows the pipeline is paused waiting on a fix, not crashed.
    graph_validation: 'Validator needs your input — open chat in apply mode and ask Morpheus to fix the flagged item',
    pipeline_fail: 'Pipeline blocked — open the activity feed for the actionable detail and ask Morpheus to repair',
    phase_4_references_blocked: 'Reference project blocked — review the failed assets and re-run, or ask Morpheus to regenerate them',
    phase_6_video_generation_blocked: 'Video generation blocked — every clip failed (likely Replicate outage); retry shortly',
    unknown: 'Pipeline blocked — see the activity feed for details',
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
  const {
    currentView,
    setCurrentView,
    currentProject,
    selectProject,
    hydrateWorkspace,
    setIsExportWizardOpen,
    activeTab,
    timelineFrames,
    beatFrameSets,
    selectedFrameId,
    reports,
    pipelineBlocked,
    workers,
    setWorkers,
    openBilling,
    entities,
    skeletonPlan,
    referenceUploads,
  } = useMorpheusStore();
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
  const hasInflightWorker = (workers || []).some((w) => {
    const status = String(w?.status || '').toLowerCase();
    return status === 'running' || status === 'queued' || status === 'idle';
  });
  // A failed `/workers` poll is a connectivity blip, not a failed pipeline
  // job: its synthetic id is not queueable, so RETRY could never succeed.
  // Skip it here so a transient 503 cannot turn the button red.
  const failedWorker =
    (workers || []).find(
      (w) => String(w?.status || '').toLowerCase() === 'error' && !isStatusUnavailableWorker(w),
    ) || null;
  // Prefer recovery UI only when nothing is in flight (avoid flashing RETRY
  // during healthy auto-heal). Pipeline should rarely land here.
  const hasFailed =
    !hasInflightWorker &&
    (Boolean(failedWorker) || Boolean(pipelineBlocked));
  const failureMessage =
    failedWorker?.message ||
    failedWorker?.subProgress?.lastFailureMessage ||
    (pipelineBlocked
      ? `${pipelineBlocked.phaseLabel}: ${formatBlockedReason(pipelineBlocked.reason)}`
      : null);
  const retryWorkerId = failedWorker?.id || null;
  // Frame stills + film render: ProgressButton play/pause transport.
  const projectStatus = String(currentProject?.status || '').toLowerCase();
  const isFrameOrVideoStage =
    projectStatus === 'generating_frames' || projectStatus === 'generating_video';
  const pausedWorker =
    (workers || []).find((w) => {
      const st = String(w?.status || '').toLowerCase();
      const kind = String(w?.subProgress?.kind || '').toLowerCase();
      return st === 'paused' || kind === 'paused';
    }) || null;
  const isStagePaused = isFrameOrVideoStage && Boolean(pausedWorker);
  const transportWorker =
    pausedWorker ||
    (workers || []).find((w) => {
      const st = String(w?.status || '').toLowerCase();
      return st === 'running' || st === 'queued' || st === 'idle';
    }) ||
    null;
  const [isContinuing, setIsContinuing] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [isTransportBusy, setIsTransportBusy] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  // Wallet snapshot shown at the top of the profile menu. null means the
  // economy endpoint is unavailable; the menu displays the empty balance state.
  const [menuBalance, setMenuBalance] = useState<EconomyBalance | null>(null);
  const [menuBalanceLoading, setMenuBalanceLoading] = useState(false);
  const profileRef = useRef<HTMLDivElement | null>(null);
  // handleBackToProjects is now synchronous (no awaited backend), so
  // the transitional "Returning…" state is never visible. Keeping the
  // ref here just for the (inevitable) future need to gate a double-click.

  const [continueError, setContinueError] = useState<string | null>(null);
  const showProjectChrome = currentView === 'project' && Boolean(currentProject);
  const selectedFrame = selectedFrameId
    ? timelineFrames.find((frame) => frame.id === selectedFrameId) ?? null
    : null;
  const exportUrl =
    reports.finalExport ||
    selectedFrame?.videoUrl ||
    timelineFrames.find((frame) => frame.videoUrl)?.videoUrl ||
    null;
  const showExportAction = showProjectChrome && currentProject?.status === 'complete' && activeTab === 'video';
  const runtimeLabel = 'Morpheus Wire web runtime';

  const continueGate = showProjectChrome ? getContinueGate(currentProject?.status) : null;
  const finalFramesReady = currentProject?.status !== 'timeline_review'
    || (beatFrameSets.length > 0 && beatFrameSets.every((beatSet) => beatSet.ready && Boolean(beatSet.selectedFrameId)));
  const continueDisabled = showExportAction
    ? !exportUrl
    : !showProjectChrome || !currentProject || !continueGate || isContinuing || !finalFramesReady;
  // ProgressButton always shows in project chrome: solid white wave text fills
  // while generating, then flips to APPROVE at stage gates (and produce/export
  // at complete). No more hiding the primary control mid-run.
  const showProgressButton = showProjectChrome && Boolean(currentProject);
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
    if (bridgeService.isAvailable()) {
      void bridgeService.returnToProjects().catch((error) => {
        console.warn('Background returnToProjects failed (non-fatal):', error);
      });
    }
  };

  const handleOpenLandingPage = () => {
    setContinueError(null);
    const shouldNotifyBackend = Boolean(currentProject) || currentView !== 'home';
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
    if (!currentProject || !continueGate) {
      return;
    }
    setContinueError(null);
    setIsContinuing(true);
    try {
      const snapshot = await API.workflow.approve(currentProject.id, continueGate);
      hydrateWorkspace(snapshot);
    } catch (error) {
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
    if (!currentProject || !retryWorkerId) {
      return;
    }
    setContinueError(null);
    setIsRetrying(true);
    const projectId = currentProject.id;
    try {
      await API.workers.retry(projectId, retryWorkerId);
    } catch (error) {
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
    if (!currentProject || !isFrameOrVideoStage) {
      return;
    }
    const projectId = currentProject.id;
    setIsTransportBusy(true);
    setContinueError(null);
    try {
      if (isStagePaused) {
        const workerId = pausedWorker?.id || transportWorker?.id;
        if (!workerId) {
          throw new Error('No paused frame/video job to resume.');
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
      showFullErrorToast(`Could not ${action} ${projectStatus === 'generating_video' ? 'video' : 'frame'} stage`, error, {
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
    Boolean(continueGate) && finalFramesReady && !showExportAction && !isStagePaused;

  const handleProgressButtonClick = () => {
    // Belt and braces with ProgressButton's own lock: a keyboard activation
    // that lands in the same tick an upload starts must not slip through.
    if (uploadsInFlight.length > 0 && gateOpen) {
      return;
    }
    // A non-blocking failure must not hijack an open gate. Retry still wins
    // when the gate is shut -- that is the genuine recovery path.
    if (hasFailed && !gateOpen) {
      void handleRetry();
      return;
    }
    if (showExportAction) {
      handleExport();
      return;
    }
    // Frame/video progress: play head ↔ pause transport (not gate approve).
    if (isFrameOrVideoStage && (isStagePaused || hasInflightWorker)) {
      void handleTransportToggle();
      return;
    }
    void handleContinue();
  };

  const handleExport = () => {
    if (!exportUrl) {
      return;
    }
    setContinueError(null);
    setIsExportWizardOpen(true);
  };

  const menuCreditCount = menuBalance?.credits ?? null;
  const menuCreditsEmpty = menuCreditCount == null || menuCreditCount <= 0;
  const menuCreditsLabel = menuCreditsEmpty
    ? '000'
    : menuCreditCount.toLocaleString('en-US', { maximumFractionDigits: 2 });

  return (
    <nav className="navigation">
      <div className="nav-side nav-side-left">
        <button
          className="nav-brand"
          type="button"
          data-testid="nav-brand-home"
          aria-label="Open Morpheus Wire landing page"
          onClick={handleOpenLandingPage}
        >
          {showProjectChrome ? (
            <img className="nav-brand-icon-only" src="/morpheus-icon-canonical.svg" alt="" aria-hidden="true" />
          ) : (
            <Wordmark size={36} tagline="Dream · Prompt · See" />
          )}
        </button>
        {showProjectChrome && currentProject ? (
          <div className="nav-project-controls">
            <button
              className="nav-back-btn"
              data-testid="nav-back-to-projects"
              onClick={handleBackToProjects}
            >
              <ChevronLeft size={18} />
              <span className="nav-back-text">Back</span>
            </button>
            <ProjectSpendTracker
              projectId={currentProject.id}
              projectName={currentProject.name}
              onClick={() => openBilling('usage')}
            />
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
              aria-label="Create new film project"
              title="Create new film project"
              onClick={handleStartCreating}
            >
              <Plus size={16} />
              <span className="nav-create-label">New Project</span>
            </button>
          ) : showProjectChrome && currentProject ? (
            <>
              {showProgressButton ? (
                <GateCostEstimate
                  projectId={currentProject.id}
                  gate={continueGate}
                  visible={gateOpen}
                />
              ) : null}
              {showProgressButton ? (
                <ProgressButton
                  className="nav-progress-button"
                  status={currentProject.status}
                  projectProgress={currentProject.progress}
                  workers={workers}
                  // `!hasFailed` used to be part of this. It made the control
                  // inert whenever any job row was in error -- including when
                  // the gate had legitimately opened and only a non-blocking
                  // item had failed, so the button read "Approve ... and
                  // continue" and then did nothing on click. `continueGate` is
                  // the real precondition (it is derived from a *_review
                  // status), and `continueDisabled` above already guards the
                  // click handler without consulting hasFailed.
                  canApprove={gateOpen}
                  uploadsPending={uploadsInFlight.length}
                  continueGate={continueGate}
                  hasFailed={hasFailed && !isStagePaused}
                  failureMessage={failureMessage}
                  isBusy={isContinuing || isRetrying || isTransportBusy}
                  isPaused={isStagePaused}
                  disabled={
                    hasFailed && !gateOpen && !isStagePaused
                      ? !retryWorkerId || isRetrying
                      : isFrameOrVideoStage && (isStagePaused || hasInflightWorker)
                        ? isTransportBusy
                        : continueDisabled
                  }
                  isExport={showExportAction || currentProject.status === 'complete'}
                  exportReady={Boolean(exportUrl)}
                  castCount={castCount}
                  locationCount={locationCount}
                  propCount={propCount}
                  sceneCount={sceneCount}
                  beatBudget={currentProject.beatBudget}
                  title={
                    // Names the entity being uploaded, which the button's own
                    // generic lock copy cannot; ProgressButton prefers this.
                    uploadLockTitle
                      ? uploadLockTitle
                      : hasFailed && !isStagePaused
                      ? failureMessage || 'Retry failed project'
                      : isStagePaused
                        ? 'Paused — click to resume frame/video generation'
                        : isFrameOrVideoStage && hasInflightWorker
                          ? 'Click to pause frame/video generation'
                          : showExportAction
                            ? exportUrl
                              ? 'Export the current film output'
                              : 'Export becomes available once the render is ready'
                            : continueGate
                              ? finalFramesReady
                                ? continueTitleForGate(continueGate)
                                : `${beatFrameSets.filter((beatSet) => beatSet.ready).length}/${beatFrameSets.length} beats have all authored frame images and a timeline hero`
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
              <CreditsBadge
                onClick={() => {
                  setProfileOpen(false);
                  openBilling('wallet');
                }}
              />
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
                        <span>credits</span>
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

                  <div className="nav-profile-section" aria-hidden="true">Credits &amp; Usage</div>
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
                    <em>Per-job costs</em>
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
                    <span>Billing &amp; Credits</span>
                  </button>

                  <div className="nav-profile-section" aria-hidden="true">Workspace</div>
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
                    <span>Account Settings</span>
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
                      <span>News &amp; More</span>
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
                      <span>Admin Console</span>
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
                    <span>Help &amp; Support</span>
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
                        <span>Sign Out</span>
                      </button>
                    </>
                  ) : null}
                </div>
                ) : null}
              </div>
            </>
          ) : null}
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
    </nav>
  );
}
