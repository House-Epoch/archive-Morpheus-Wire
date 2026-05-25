import { useEffect, useRef, useState } from 'react';
import { useMorpheusStore } from '../store';
import API from '../services/api';
import { bridgeService } from '../services';
import { errorMessageFromUnknown, showFullErrorToast } from '../lib/errorToast';
import {
  AtSign,
  BadgeDollarSign,
  ChevronLeft,
  CreditCard,
  Crown,
  HelpCircle,
  Loader2,
  LogOut,
  Newspaper,
  Plus,
  Settings,
  Shield,
  Store,
  ToggleLeft,
  UserCircle,
  Wallet,
} from 'lucide-react';
import { WorkerNavStrip } from './WorkerActivity';
import { Wordmark } from './MorpheusLogo';
import { HelpMenu } from './HelpMenu';
import type { AuthViewerState } from '../types/auth';
import {
  GENERATING_PROJECT_STATUSES,
  PROJECT_STATUS_LABELS,
  checkpointLabelForGate,
  continueButtonLabelForGate,
  continueTitleForGate,
  type WorkflowGate,
} from '../lib/pipelineDisplay';

function getContinueGate(status?: string | null): Extract<WorkflowGate, 'skeleton' | 'entity_review' | 'references' | 'timeline'> | null {
  if (status === 'skeleton_review') {
    return 'skeleton';
  }
  if (status === 'entity_review') {
    return 'entity_review';
  }
  if (status === 'reference_review') {
    return 'references';
  }
  if (status === 'timeline_review') {
    return 'timeline';
  }
  return null;
}

interface NavigationProps {
  viewer?: AuthViewerState | null;
  onOpenTeamConsole?(): void;
  onOpenLanding?(): void;
  onOpenNewsMore?(): void;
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

export function Navigation({ viewer, onOpenTeamConsole, onOpenLanding, onOpenNewsMore, onStartTour, onSignOut }: NavigationProps) {
  const {
    currentView,
    setCurrentView,
    currentProject,
    selectProject,
    hydrateWorkspace,
    setIsExportWizardOpen,
    activeTab,
    timelineFrames,
    selectedFrameId,
    reports,
    pipelineBlocked,
    workers,
    openCheckout,
    openEconomyPanel,
  } = useMorpheusStore();
  // Suppress the "blocked" banner while a worker is actively running.
  // Reasoning: when the pipeline auto-heals (Phase 2 schema coerce,
  // Phase 3 video-direction --fix), the prior failure briefly leaves
  // a stale block in the manifest until the next phase completes and
  // overwrites it. During that window, the worker strip shows
  // progress moving forward AND the blocked banner shows red — two
  // messages contradicting each other. The user's reading is "it's
  // failed", which scares them off a healthy auto-recovery. Only
  // surface the banner when nothing is in flight, so a fresh "needs
  // your input" surfaces unambiguously.
  const hasInflightWorker = (workers || []).some((w) => {
    const status = String(w?.status || '').toLowerCase();
    return status === 'running' || status === 'queued' || status === 'idle';
  });
  const [isContinuing, setIsContinuing] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [watermarkOff, setWatermarkOff] = useState(false);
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
  const continueDisabled = showExportAction
    ? !exportUrl
    : !showProjectChrome || !currentProject || !continueGate || isContinuing;
  // Hide the Continue button entirely while the pipeline is generating.
  // It's non-actionable during that window —
  // the worker strip already communicates "work in flight", and showing
  // a disabled-but-visible Continue confused users who thought it was
  // the thing to click to proceed. We keep it visible (disabled) only
  // for onboarding / draft transitional states where a short no-gate
  // pause is normal.
  const showContinueAction =
    showExportAction ||
    (showProjectChrome && continueGate !== null) ||
    (showProjectChrome &&
      !GENERATING_PROJECT_STATUSES.includes(currentProject?.status ?? 'draft'));
  const showCreateAction = currentView === 'home' && !showProjectChrome;
  const continueErrorLabel =
    continueError && continueError.length > 96 ? `${continueError.slice(0, 93)}...` : continueError;

  const handleStartCreating = () => {
    window.dispatchEvent(new CustomEvent('morpheus:new-project'));
  };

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
      showFullErrorToast(`Could not continue from ${checkpointLabelForGate(continueGate)}`, message, {
        id: `continue-gate:${currentProject.id}:${continueGate}`,
      });
    } finally {
      setIsContinuing(false);
    }
  };

  const handleExport = () => {
    if (!exportUrl) {
      return;
    }
    setContinueError(null);
    setIsExportWizardOpen(true);
  };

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
            <div className="nav-project-meta">
              <span className="nav-project-name">{currentProject.name}</span>
            </div>
          </div>
        ) : null}
      </div>

      <div className="nav-center">
        {!showProjectChrome || !currentProject ? (
          <div className="nav-runtime-pill" data-tour="project-status">{runtimeLabel}</div>
        ) : (
          <div className="nav-runtime-pill" data-tour="project-status">
            {PROJECT_STATUS_LABELS[currentProject.status] ?? currentProject.status}
          </div>
        )}
        {/* Help menu sits next to the project-status pill at the top —
            available everywhere the studio chrome is visible. The Tour
            entry-point boots the joyride overlay mounted in App.tsx. */}
        <HelpMenu onStartTour={onStartTour} />
      </div>

      <div className="nav-actions">
        <div className="nav-actions-row">
          {viewer?.email && !showProjectChrome ? (
            <div className="nav-profile-menu" ref={profileRef}>
              <button
                className="nav-profile-trigger"
                type="button"
                onClick={() => setProfileOpen((open) => !open)}
                aria-haspopup="menu"
                aria-expanded={profileOpen}
                title={viewer.email}
                data-testid="nav-profile-trigger"
              >
                <UserCircle size={20} />
              </button>
              {profileOpen ? (
                <div className="nav-profile-dropdown" role="menu">
                  <div className="nav-profile-card">
                    <UserCircle size={28} />
                    <div>
                      <strong>{viewer.email}</strong>
                      <span>{viewer.effectiveRole}</span>
                    </div>
                  </div>
                  <button type="button" className="nav-profile-row" role="menuitem">
                    <Settings size={14} />
                    <span>Account Settings</span>
                  </button>
                  {onOpenNewsMore && currentView === 'home' ? (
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
                  {viewer?.canSeeAdminPanel && onOpenTeamConsole && currentView === 'home' ? (
                    <button
                      type="button"
                      className="nav-profile-row"
                      role="menuitem"
                      onClick={() => {
                        setProfileOpen(false);
                        onOpenTeamConsole();
                      }}
                    >
                      <Shield size={14} />
                      <span>Team Console</span>
                    </button>
                  ) : null}
                  <button type="button" className="nav-profile-row" role="menuitem">
                    <AtSign size={14} />
                    <span>Social handle</span>
                    <em>Watermark</em>
                  </button>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitemcheckbox"
                    aria-checked={watermarkOff}
                    onClick={() => setWatermarkOff((value) => !value)}
                  >
                    <ToggleLeft size={14} />
                    <span>Watermark off</span>
                    <em>Premium</em>
                  </button>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      openEconomyPanel('wallet');
                    }}
                  >
                    <Wallet size={14} />
                    <span>Wallet</span>
                  </button>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      openEconomyPanel('shop');
                    }}
                  >
                    <Store size={14} />
                    <span>Shop</span>
                  </button>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      openEconomyPanel('subscription');
                    }}
                  >
                    <Crown size={14} />
                    <span>Subscription</span>
                  </button>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      openCheckout('credits');
                    }}
                  >
                    <BadgeDollarSign size={14} />
                    <span>Buy credits</span>
                  </button>
                  <button
                    type="button"
                    className="nav-profile-row"
                    role="menuitem"
                    onClick={() => {
                      setProfileOpen(false);
                      openCheckout('plan');
                    }}
                  >
                    <CreditCard size={14} />
                    <span>Upgrade plan</span>
                  </button>
                  <button type="button" className="nav-profile-row is-disabled" role="menuitem" disabled>
                    <Settings size={14} />
                    <span>Preferences</span>
                    <em>Coming soon</em>
                  </button>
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
                    <span>Help and Support</span>
                  </button>
                  {onSignOut ? (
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
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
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
              New Project
            </button>
          ) : showProjectChrome && currentProject ? (
            <>
              <WorkerNavStrip />
              {showContinueAction ? (
                <button
                  className={`btn-accent nav-continue-btn ${showExportAction ? 'nav-export-btn' : ''}`.trim()}
                  type="button"
                  data-testid="workflow-continue-button"
                  disabled={continueDisabled}
                  aria-busy={isContinuing}
                  aria-label={showExportAction ? 'Export film' : 'Continue project'}
                  title={
                    showExportAction
                      ? exportUrl
                        ? 'Export the current film output'
                        : 'Export becomes available once the render is ready'
                      : continueGate
                        ? continueTitleForGate(continueGate)
                        : 'Continue becomes available when the next review gate is ready'
                  }
                  onClick={showExportAction ? handleExport : () => void handleContinue()}
                >
                  {showExportAction ? (
                    'Export'
                  ) : isContinuing ? (
                    <>
                      <Loader2 size={14} className="btn-spinner" />
                      <span>Continuing…</span>
                    </>
	                  ) : (
	                    continueGate ? continueButtonLabelForGate(continueGate) : 'Continue'
	                  )}
	                </button>
              ) : null}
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
        {showProjectChrome && pipelineBlocked && !hasInflightWorker ? (
          <div
            className="nav-inline-error nav-pipeline-blocked"
            data-testid="pipeline-blocked-banner"
            data-pipeline-blocked-phase={pipelineBlocked.phase}
            data-pipeline-blocked-source={pipelineBlocked.source ?? 'manifest'}
            title={`${pipelineBlocked.phaseLabel} blocked: ${pipelineBlocked.reason}${
              pipelineBlocked.blockedAt ? ` (at ${pipelineBlocked.blockedAt})` : ''
            }`}
            aria-live="polite"
          >
            {pipelineBlocked.phaseLabel} blocked — {formatBlockedReason(pipelineBlocked.reason)}
          </div>
        ) : null}
      </div>
    </nav>
  );
}
