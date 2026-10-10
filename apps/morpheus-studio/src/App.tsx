import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react';
import type { EmailOtpType, Session, SupabaseClient } from '@supabase/supabase-js';
import { useMorpheusStore } from './store';
import { useShallow } from 'zustand/react/shallow';
// Type-only import (erased at build) — keeps react-joyride in its lazy chunk.
import type { TutorialSurface } from './components/TutorialOverlay';
import { Navigation } from './components/Navigation';
import { HomeScreen } from './components/HomeScreen';
import { GrainOverlay } from './components/GrainOverlay';
import { LoadingScreen } from './components/LoadingScreen';
import { LocalDesktopWorkspace } from './components/LocalDesktopWorkspace';

// Surfaces a typical authed home view doesn't need at first paint
// are split into async chunks so the home cold-start ships ~200-300 KB
// less. React.lazy needs a default export, but our components are all
// named exports — wrap with `then(m => ({ default: m.X }))` to keep
// the named exports intact for tests / storybook.
const ProjectWorkspace = lazy(() =>
  import('./components/ProjectWorkspace').then((m) => ({ default: m.ProjectWorkspace })),
);
const AdminConsoleWorkspace = lazy(() =>
  import('./components/AdminConsoleWorkspace').then((m) => ({ default: m.AdminConsoleWorkspace })),
);
const VideoExportWizard = lazy(() =>
  import('./components/VideoExportWizard').then((m) => ({ default: m.VideoExportWizard })),
);
const BillingModal = lazy(() => import('./components/BillingModal'));
const OnboardingWizard = lazy(() =>
  import('./components/OnboardingWizard').then((m) => ({ default: m.OnboardingWizard })),
);
const LandingPage = lazy(() =>
  import('./components/LandingPage').then((m) => ({ default: m.LandingPage })),
);
const AuthActionPage = lazy(() =>
  import('./components/AuthActionPage').then((m) => ({ default: m.AuthActionPage })),
);
const TutorialOverlay = lazy(() =>
  import('./components/TutorialOverlay').then((m) => ({ default: m.TutorialOverlay })),
);
const NewsMorePage = lazy(() =>
  import('./components/NewsMorePage').then((m) => ({ default: m.NewsMorePage })),
);
const LegalPage = lazy(() =>
  import('./components/LegalPage').then((m) => ({ default: m.LegalPage })),
);
const ConsentGate = lazy(() =>
  import('./components/ConsentGate').then((m) => ({ default: m.ConsentGate })),
);
const ProfilePage = lazy(() =>
  import('./components/ProfilePage').then((m) => ({ default: m.ProfilePage })),
);
const ObserverView = lazy(() =>
  import('./components/ObserverView').then((m) => ({ default: m.ObserverView })),
);
import { bridgeService, setApiAccessToken, setAuthRefreshHandler, setBridgeAccessToken } from './services';
import { configureProfileApi } from './lib/profileApi';
import { profileBelongsToUser, resolveAccountProfile } from './lib/profileIdentity';
import { configureEconomyApi } from './lib/economyApi';
import {
  AUTH_ACTION_PATH,
  AUTH_CONFIRM_PATH,
  AUTH_RESET_PATH,
  buildAppRedirect,
  readAuthLocationState,
  readLegalDoc,
  replaceBrowserPath,
} from './lib/authRoutes';
import {
  createBrowserSupabaseClient,
  fetchAuthBootstrap,
  fetchAuthConfig,
  isPasswordRecoveryEvent,
  lookupAccountStatus,
  redeemTrialInvite,
  AuthRequestError,
  reportAuthTelemetry,
} from './lib/auth';
import { setClientUserId } from './lib/clientIdentity';
import {
  classifySessionLoss,
  onSessionLost,
  SESSION_LOST_COPY,
  signOutThisBrowser,
  type SessionLossReason,
} from './lib/sessionLoss';
import { PageLoader } from './components/PageLoader';
import {
  clearAuthFailures,
  clearRecoveryLocation,
  getAuthProtectionState,
  getPasswordPolicyIssues,
  isPasswordRecoveryLocation,
  registerAuthFailure,
} from './lib/authSecurity';
import { emitTabEvent, onTabEvent } from './lib/tabSync';
import { deepLinkProjectView, openDeepLinkedProject } from './lib/deepLinkProject';
import {
  pendingStudioProjectLinkId,
  reconcileStudioProjectDestination,
  retainStudioProjectLinkAfterAttempt,
} from './lib/studioProjectReconciliation';
import {
  clearStudioProjectLinkFromLocation,
  ownsStudioProjectHistoryNavigation,
  planStudioProjectHistoryEntry,
  useStudioProjectHistoryNavigationEpoch,
  useStudioProjectHistorySync,
} from './lib/studioProjectHistory';
import type { AuthBootstrapPayload, AuthEmailLookup, AuthRuntimeConfig, AuthViewerState, UserProfile } from './types/auth';
import type { Project } from './types';
import './App.css';
import './components/Compliance.css';

type AccessMode = 'lookup' | 'credentials' | 'forgot_password' | 'reset_password';
type AppSurface = 'studio' | 'admin_console' | 'landing' | 'news_more' | 'profile';
const STUDIO_PROJECT_HISTORY_VIEW = 'project';
const STUDIO_PROJECT_PAGE_LIMIT = 16;
const DEFAULT_SUPPORT_EMAIL = 'info@morpheuswire.io';

function formatAuthRedirectError() {
  const location = readAuthLocationState();
  const message = location.errorDescription || location.error;
  if (!message) {
    return null;
  }
  if (message.toLowerCase().includes('expired') || message.toLowerCase().includes('invalid')) {
    return 'This authentication link is invalid or has expired. Request a fresh email and use the newest link only.';
  }
  return message;
}

function mapEmailActionType(
  action: string | null,
): 'signup' | 'recovery' | 'invite' | 'email_change' | 'magiclink' | 'reauthentication' | 'unknown' {
  if (action === 'signup') {
    return 'signup';
  }
  if (action === 'email') {
    return 'signup';
  }
  if (action === 'recovery') {
    return 'recovery';
  }
  if (action === 'invite') {
    return 'invite';
  }
  if (action === 'email_change') {
    return 'email_change';
  }
  if (action === 'magiclink' || action === 'magic_link') {
    return 'magiclink';
  }
  if (action === 'reauthentication') {
    return 'reauthentication';
  }
  return 'unknown';
}

function isTrustedConfirmationUrl(confirmationUrl: string | null, supabaseUrl: string | null) {
  if (!confirmationUrl || !supabaseUrl) {
    return false;
  }

  try {
    const candidate = new URL(confirmationUrl);
    const expected = new URL(supabaseUrl);
    return (
      (candidate.protocol === 'https:' || candidate.protocol === 'http:') &&
      candidate.origin === expected.origin &&
      candidate.pathname.startsWith('/auth/v1/verify')
    );
  } catch {
    return false;
  }
}

function buildAuthActionContinueUrl(
  location: ReturnType<typeof readAuthLocationState>,
  supabaseUrl: string | null,
) {
  if (location.tokenHash && location.type) {
    return buildAppRedirect(AUTH_CONFIRM_PATH, {
      token_hash: location.tokenHash,
      type: location.type,
      next: location.nextPath,
    });
  }

  if (location.code) {
    return buildAppRedirect(AUTH_CONFIRM_PATH, {
      code: location.code,
      next: location.nextPath,
    });
  }

  if (isTrustedConfirmationUrl(location.confirmationUrl, supabaseUrl)) {
    return location.confirmationUrl;
  }

  return null;
}

function readSurfaceFromLocation(): AppSurface {
  if (typeof window === 'undefined') {
    return 'landing';
  }
  const url = new URL(window.location.href);
  const surface = url.searchParams.get('surface');
  if (surface === 'admin-console') {
    return 'admin_console';
  }
  if (surface === 'landing') {
    return 'landing';
  }
  if (surface === 'news-more') {
    return 'news_more';
  }
  if (surface === 'profile') {
    return 'profile';
  }
  if (surface === 'studio') {
    return 'studio';
  }
  const pathname = url.pathname.replace(/\/+$/, '') || '/';
  if (pathname === '/admin-console' || pathname === '/adminconsole') {
    return 'admin_console';
  }
  // Deep link /?project=<id> (and share tokens) should open the studio shell
  // rather than the marketing landing — otherwise authenticated users land on
  // "Open studio" and never enter the workspace without surface=studio.
  const projectId = url.searchParams.get('project')?.trim();
  const shareToken = url.searchParams.get('share')?.trim();
  if (projectId || shareToken) {
    return 'studio';
  }
  return 'landing';
}

function writeSurfaceToLocation(surface: AppSurface, replace = false) {
  if (typeof window === 'undefined') {
    return;
  }
  if (surface === 'landing') {
    clearStudioProjectLinkFromLocation();
  }
  const url = new URL(window.location.href);
  if (surface === 'admin_console') {
    url.searchParams.set('surface', 'admin-console');
  } else if (surface === 'news_more') {
    url.searchParams.set('surface', 'news-more');
  } else if (surface === 'profile') {
    url.searchParams.set('surface', 'profile');
  } else if (surface === 'studio') {
    url.searchParams.set('surface', 'studio');
  } else if (surface === 'landing') {
    // Keep landing explicit so a signed-in "view marketing" choice is not
    // re-derived as studio on the next auth bootstrap pass.
    url.searchParams.set('surface', 'landing');
  } else {
    url.searchParams.delete('surface');
  }
  // The /admin-console pathname alias re-derives admin_console on reload,
  // so leaving it in place while switching surface desyncs URL and UI
  // (e.g. "go to landing" deletes the param but keeps the path). Normalize
  // to / whenever we are not on the admin surface.
  const normalizedPath = url.pathname.replace(/\/+$/, '') || '/';
  if (
    surface !== 'admin_console' &&
    (normalizedPath === '/admin-console' || normalizedPath === '/adminconsole')
  ) {
    url.pathname = '/';
  }
  if (surface === 'landing') {
    // An explicit workspace target should not survive a landing transition.
    url.searchParams.delete('project');
  }
  // Landing-page fragments (#access-form, #top) are surface-local; carrying
  // them across pushes leaves stale anchors in every shared URL.
  url.hash = '';
  const next = `${url.pathname}${url.search}${url.hash}`;
  if (replace) {
    window.history.replaceState({}, document.title, next);
  } else {
    window.history.pushState({}, document.title, next);
  }
}

function isPlainHistoryState(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isStudioProjectHistoryState(value: unknown): boolean {
  return isPlainHistoryState(value) && value.morpheusStudioView === STUDIO_PROJECT_HISTORY_VIEW;
}

function pushStudioProjectHistoryEntry(projectId: string) {
  if (typeof window === 'undefined') {
    return;
  }
  const plan = planStudioProjectHistoryEntry(window.location.href, window.history.state, projectId);
  if (plan.method === 'none') {
    return;
  }
  window.history[plan.method === 'replace' ? 'replaceState' : 'pushState'](
    plan.state,
    document.title,
    plan.url,
  );
}

function readLiveStudioRouteState(): { currentView: string; currentProjectId: string | null } {
  const state = useMorpheusStore.getState();
  return {
    currentView: state.currentView,
    currentProjectId: state.currentProject?.localPath ? null : state.currentProject?.id ?? null,
  };
}

function readShareTokenFromLocation(): string | null {
  if (typeof window === 'undefined') {
    return null;
  }
  const url = new URL(window.location.href);
  const token = url.searchParams.get('share')?.trim();
  return token || null;
}

function readProjectIdFromLocation(): string | null {
  if (typeof window === 'undefined') {
    return null;
  }
  const url = new URL(window.location.href);
  const projectId = url.searchParams.get('project')?.trim();
  return projectId || null;
}

function readTrialInviteFromLocation(): { email: string; token: string } | null {
  if (typeof window === 'undefined') {
    return null;
  }
  const url = new URL(window.location.href);
  const token = url.searchParams.get('trial_invite')?.trim();
  const email = url.searchParams.get('email')?.trim().toLowerCase();
  if (!token || !email) {
    return null;
  }
  return { email, token };
}

function clearTrialInviteFromLocation() {
  if (typeof window === 'undefined') {
    return;
  }
  const url = new URL(window.location.href);
  url.searchParams.delete('trial_invite');
  url.searchParams.delete('email');
  window.history.replaceState({}, document.title, `${url.pathname}${url.search}${url.hash}`);
}

function AccessLoadingScreen({
  message,
  progress,
  showSlowNotice,
  onRetry,
}: {
  message: string;
  progress?: number;
  showSlowNotice?: boolean;
  onRetry?: () => void;
}) {
  // The boot splash is the LoadingScreen from ./components/LoadingScreen —
  // a full-bleed toroidal-ribbon canvas with a rotating headline. We pass
  // the auth state text in as the first headline so the user sees what's
  // being verified before the default "Warming the wire…" cycle takes over.
  // `progress` reflects the real boot milestone (config → session →
  // bootstrap) rather than a time-based fill, and the slow-notice gives the
  // user a way out if a step stalls.
  return (
    <LoadingScreen
      message={message}
      progress={progress}
      showSlowNotice={showSlowNotice}
      onRetry={onRetry}
      slowNoticeText="This is taking longer than expected. Check your connection or retry."
    />
  );
}

export function StudioRuntime({
  viewer,
  profile,
  onOpenAdminConsole,
  onOpenLanding,
  onOpenNewsMore,
  onOpenProfile,
  onSignOut,
}: {
  viewer: AuthViewerState;
  profile: UserProfile | null;
  onOpenAdminConsole(): void;
  onOpenLanding(): void;
  onOpenNewsMore(): void;
  onOpenProfile(): void;
  onSignOut(): void;
}) {
  const {
    currentView,
    setCurrentView,
    currentProject,
    selectProject,
    setProjects,
    isBillingOpen,
    isExportWizardOpen,
  } = useMorpheusStore(
    useShallow((s) => ({
      currentView: s.currentView,
      setCurrentView: s.setCurrentView,
      currentProject: s.currentProject,
      selectProject: s.selectProject,
      setProjects: s.setProjects,
      isBillingOpen: s.billing.open,
      isExportWizardOpen: s.isExportWizardOpen,
    })),
  );
  const currentProjectId = currentProject?.id ?? null;
  const currentProjectLocalPath = currentProject?.localPath ?? null;
  const currentProjectStatus = currentProject?.status ?? null;
  // /?project=<id> deep link. Captured once on mount and resolved by the first
  // reconciliation below so reloads reopen only the explicit, owner-validated target.
  const [initialDeepLinkProjectId] = useState(readProjectIdFromLocation);
  const deepLinkProjectIdRef = useRef<string | null>(initialDeepLinkProjectId);
  const deepLinkProjectPendingRef = useRef(Boolean(initialDeepLinkProjectId));
  const { begin: beginHistoryNavigation, isCurrent: isHistoryNavigationCurrent } =
    useStudioProjectHistoryNavigationEpoch();
  // A plain Studio entry is the directory. An explicit project URL is resolved
  // below and must not briefly expose an unrelated persisted workspace.
  const isInitialStudioEntryRef = useRef(true);
  const showNavigation = true;

  useLayoutEffect(() => {
    if (!isInitialStudioEntryRef.current) {
      return;
    }
    isInitialStudioEntryRef.current = false;
    if (!deepLinkProjectIdRef.current) {
      selectProject(null);
      setCurrentView('home');
    } else {
      setCurrentView('home');
    }
  }, [selectProject, setCurrentView]);

  useEffect(() => {
    const handler = () => onOpenNewsMore();
    window.addEventListener('morpheus:open-news-more', handler);
    return () => window.removeEventListener('morpheus:open-news-more', handler);
  }, [onOpenNewsMore]);

  // A 402 insufficient_credits from any API call (fetchApi dispatches this)
  // opens the Billing modal on the credits tab instead of leaving the user
  // with a dead-end error toast.
  useEffect(() => {
    const handler = () => useMorpheusStore.getState().openBilling('credits');
    window.addEventListener('morpheus:insufficient-credits', handler);
    return () => window.removeEventListener('morpheus:insufficient-credits', handler);
  }, []);

  useEffect(() => {
    if (currentProjectLocalPath || !bridgeService.isAvailable()) {
      return;
    }
    let cancelled = false;
    let expectedProjectId = currentProjectId;
    const isCancelled = () => {
      const selected = useMorpheusStore.getState().currentProject;
      return cancelled || Boolean(selected?.localPath)
        || (selected?.id ?? null) !== expectedProjectId;
    };
    const selectReconciledProject = (project: Project | null) => {
      if (isCancelled()) return;
      // A selection accepted by this reconciliation owns its synchronous store
      // update. A later user selection still cancels any remaining response.
      expectedProjectId = project?.id ?? null;
      selectProject(project);
    };

    async function reconcileBridgeState() {
      try {
        const [backendState, projectPage] = await Promise.all([
          bridgeService.getBackendState().catch(() => null),
          bridgeService
            .listProjects({ limit: STUDIO_PROJECT_PAGE_LIMIT })
            .catch(() => null),
        ]);
        if (isCancelled()) {
          return;
        }
        if (!projectPage) {
          // Leave current UI state alone if the list fetch fails — deselecting
          // here would kick the user out of a live project on a network blip.
          return;
        }

        const bridgeProjects = projectPage.items;
        // Read the live row inside the effect. Depending on the currentProject
        // object re-ran this reconcile on every wizard field write (Surprise
        // me mutates currentProject.creativityLevel) and rebound the server
        // default (`balanced`) over the pick.
        const liveProject = useMorpheusStore.getState().currentProject;
        const isTransientOnboardingProject =
          Boolean(currentProjectId && liveProject && currentView === 'onboarding') &&
          ['onboarding', 'draft'].includes(String(currentProjectStatus || '').toLowerCase());
        // This fetch only covers the first page of a paginated list, so a
        // project opened from pagination page 2+ is legitimately absent here.
        // Absence proves deletion only when the page holds the complete list.
        const pageHasAllProjects = projectPage.total <= bridgeProjects.length;
        const shouldCarryCurrentProject =
          Boolean(liveProject) &&
          !bridgeProjects.some((project) => project.id === currentProjectId) &&
          (!pageHasAllProjects || isTransientOnboardingProject);
        const reconciledProjects =
          shouldCarryCurrentProject && liveProject
            ? [liveProject, ...bridgeProjects]
            : bridgeProjects;
        setProjects(reconciledProjects);

        const pendingDeepLinkId = deepLinkProjectPendingRef.current
          ? deepLinkProjectIdRef.current
          : null;
        const deepLinkId = pendingStudioProjectLinkId(
          pendingDeepLinkId,
          readProjectIdFromLocation(),
        );
        if (pendingDeepLinkId && !deepLinkId) {
          // A deliberate exit clears the URL. Do not retry its old startup ID
          // when the resulting store update starts a fresh reconciliation.
          deepLinkProjectPendingRef.current = false;
          deepLinkProjectIdRef.current = null;
        }
        const destination = await reconcileStudioProjectDestination<Project>({
          explicitProjectId: deepLinkId,
          resolveExplicitProject: async (projectId) => {
            let target = reconciledProjects.find((project) => project.id === projectId) ?? null;
            if (!target) {
              // The first page holds only the newest projects, so fetch an
              // older target by ID before deciding whether it is valid.
              target = await bridgeService.getProject(projectId).catch(() => null);
              if (!isCancelled() && target) {
                setProjects([target, ...reconciledProjects]);
              }
            }
            return target;
          },
          openExplicitProject: (target) =>
            openDeepLinkedProject<Project>({
              target,
              currentProjectId,
              backendProjectId: backendState?.currentProjectId || null,
              bindProject: (projectId) => bridgeService.selectProject(projectId).catch(() => null),
              selectProject: selectReconciledProject,
              preserveProjectLink: pushStudioProjectHistoryEntry,
              openTargetView: (project) => setCurrentView(deepLinkProjectView(project.status)),
              isCancelled,
            }),
          rejectExplicitProject: () => {
            if (isCancelled()) return;
            // An explicit target that cannot be validated or bound must not
            // fall through and reopen an unrelated persisted project.
            selectReconciledProject(null);
            setCurrentView('home');
            clearStudioProjectLinkFromLocation();
          },
          reconcilePersistedSelection: async () => {
            if (isCancelled()) return;
            const persistedStillValid = currentProjectId
              ? reconciledProjects.some((project) => project.id === currentProjectId)
              : false;

            const persistedProject = currentProjectId
              ? reconciledProjects.find((project) => project.id === currentProjectId) || null
              : null;

            if (persistedProject && persistedStillValid && backendState) {
              // Only rebind when the backend-state fetch actually succeeded.
              // On a bridge blip backendState is null; treating that as "no
              // active project" would fire selectProject on every effect run —
              // an unbounded select/hydrate loop against a struggling gateway.
              const activeProjectId = backendState.currentProjectId || null;
              if (activeProjectId !== persistedProject.id) {
                const rebound = await bridgeService.selectProject(persistedProject.id).catch(() => null);
                if (isCancelled()) {
                  return;
                }
                if (rebound) {
                  selectReconciledProject(persistedProject);
                  return;
                }
              }
            }

            // NO auto-select. Reaching the directory with no project selected
            // is a destination, not a state to recover from.
            if (currentProjectId && !persistedStillValid) {
              selectReconciledProject(null);
              setCurrentView('home');
              clearStudioProjectLinkFromLocation();
              return;
            }

            if (!currentProjectId && currentView !== 'home') {
              setCurrentView('home');
            }
          },
          isCancelled,
        });
        if (deepLinkId) {
          deepLinkProjectIdRef.current = retainStudioProjectLinkAfterAttempt(
            deepLinkId,
            readProjectIdFromLocation(),
            destination,
          );
          deepLinkProjectPendingRef.current = deepLinkProjectIdRef.current !== null;
        }
        if (destination !== 'persisted-selection') {
          return;
        }
      } catch {
        // Leave current UI state alone if bridge reconciliation fails.
      }
    }

    void reconcileBridgeState();
    return () => {
      cancelled = true;
    };
  }, [
    currentProjectId,
    currentProjectLocalPath,
    currentProjectStatus,
    currentView,
    selectProject,
    setCurrentView,
    setProjects,
    viewer.allowed,
    viewer.email,
  ]);

  // The "resume the persisted project" effect that used to live here is gone.
  //
  // `currentProject` is persisted; `currentView` was NOT. So every reload came
  // back as view='home' holding a project, and this effect read that as "the
  // user was interrupted" and jumped into the workspace — which is why opening
  // the studio landed on the last project instead of the picker. Its only
  // guard was `userDismissedAutoSelect`, whose setter had no call sites, so it
  // never fired.
  //
  // `currentView` is persisted now (store partialize), which answers the same
  // question honestly: a reload inside a project comes back inside it because
  // that is where the user was, and Back writes view='home' so the next visit
  // opens the directory. Neither needs inferring from a leftover project.

  useEffect(() => {
    if (currentProjectLocalPath) clearStudioProjectLinkFromLocation();
  }, [currentProjectLocalPath]);

  useStudioProjectHistorySync({
    renderedView: currentView,
    renderedProjectId: currentProjectLocalPath ? null : currentProjectId,
    pendingProjectRef: deepLinkProjectPendingRef,
    readLiveRouteState: readLiveStudioRouteState,
    persistProjectLink: pushStudioProjectHistoryEntry,
  });

  useEffect(() => {
    const handleProjectHistoryNav = (event: PopStateEvent) => {
      const generation = beginHistoryNavigation();
      const startingRoute = useMorpheusStore.getState();
      const startingView = startingRoute.currentView;
      const startingProjectId = startingRoute.currentProject?.id ?? null;
      const startingLocalPath = startingRoute.currentProject?.localPath ?? null;
      const isCancelled = (targetProjectId: string) => {
        const liveState = useMorpheusStore.getState();
        return Boolean(liveState.currentProject?.localPath) || !ownsStudioProjectHistoryNavigation({
          generationCurrent: isHistoryNavigationCurrent(generation),
          targetProjectId,
          locationProjectId: readProjectIdFromLocation(),
          liveView: liveState.currentView,
          liveProjectId: liveState.currentProject?.id ?? null,
          startingView,
          startingProjectId,
        });
      };
      const returnToDirectory = () => {
        selectProject(null);
        setCurrentView('home');
        clearStudioProjectLinkFromLocation();
      };

      // Local selections do not create cloud project history entries. Leave
      // them through the directory instead of rebinding the same ID remotely.
      if (startingLocalPath) {
        returnToDirectory();
        return;
      }

      if (isStudioProjectHistoryState(event.state)) {
        // Navigating INTO a project history entry (browser Forward after
        // backing out, or Back/Forward between two project entries).
        // Without this branch those presses silently move the history
        // pointer while the UI stays put — Forward was permanently dead.
        const targetId =
          isPlainHistoryState(event.state) && typeof event.state.morpheusProjectId === 'string'
            ? event.state.morpheusProjectId
            : null;
        if (!targetId || readProjectIdFromLocation() !== targetId) {
          returnToDirectory();
          return;
        }
        if ((currentView === 'project' || currentView === 'onboarding') && targetId === currentProjectId) {
          return;
        }
        if (!bridgeService.isAvailable()) {
          returnToDirectory();
          return;
        }

        void (async () => {
          const target = await bridgeService.getProject(targetId).catch(() => null);
          if (isCancelled(targetId)) {
            return;
          }
          if (!target || target.id !== targetId) {
            returnToDirectory();
            return;
          }
          const backendState = await bridgeService.getBackendState().catch(() => null);
          if (isCancelled(targetId)) {
            return;
          }
          const opened = await openDeepLinkedProject<Project>({
            target,
            currentProjectId: useMorpheusStore.getState().currentProject?.id ?? null,
            backendProjectId: backendState?.currentProjectId || null,
            bindProject: (projectId) => bridgeService.selectProject(projectId).catch(() => null),
            selectProject,
            preserveProjectLink: pushStudioProjectHistoryEntry,
            openTargetView: (project) => setCurrentView(deepLinkProjectView(project.status)),
            isCancelled: () => isCancelled(targetId),
          });
          if (!isCancelled(targetId) && !opened) {
            returnToDirectory();
          }
        })();
        return;
      }
      if (currentView !== 'project' && currentView !== 'onboarding') {
        return;
      }
      returnToDirectory();
      if (bridgeService.isAvailable()) {
        void bridgeService.returnToProjects().catch((error) => {
          console.warn('Background returnToProjects failed (non-fatal):', error);
        });
      }
    };
    window.addEventListener('popstate', handleProjectHistoryNav);
    return () => {
      window.removeEventListener('popstate', handleProjectHistoryNav);
    };
  }, [beginHistoryNavigation, currentProjectId, currentView, isHistoryNavigationCurrent, selectProject, setCurrentView]);

  // Studio onboarding tour, react-joyride@3 (React 19 compatible).
  // The Help menu's "Tour the studio" button calls handleStartTour
  // which sets tourRunning=true; TutorialOverlay clears it from its
  // finish callback. Surface ('home' vs 'project') decides which
  // step set runs.
  //
  // Auto-run on first home visit was tried in commit ecb65f2 and
  // pulled back: the Joyride backdrop swallowed the next click on
  // Help / Admin Console / project cards (live audit reproduced it
  // every time), giving operators what looked like a hung studio.
  // Tour now opens only via explicit Help → Tour the studio click.
  // A single nullable surface drives the tour: null = closed, otherwise the
  // step set to run. The Help menu's "Tour the studio" picks home/project
  // from the current view; the timeline media-tools tour is launched from a
  // custom event so the contextual button on the timeline bar (and the Help
  // menu) can both boot it without prop-drilling through the workspace.
  const [tourSurface, setTourSurface] = useState<TutorialSurface | null>(null);
  const handleStartTour = () =>
    setTourSurface(currentView === 'project' ? 'project' : 'home');
  const handleTourFinish = () => setTourSurface(null);

  useEffect(() => {
    // Only boot the timeline tour when the workspace (and its timeline
    // anchors) is actually mounted — otherwise Joyride can't find its
    // [data-tour="timeline-*"] targets and the overlay can stick.
    const onStartTimelineTour = () => {
      if (currentView === 'project') setTourSurface('timeline');
    };
    window.addEventListener('morpheus:start-timeline-tour', onStartTimelineTour);
    return () =>
      window.removeEventListener('morpheus:start-timeline-tour', onStartTimelineTour);
  }, [currentView]);

  return (
    <div className="app">
      <GrainOverlay />
      {showNavigation ? (
        <Navigation
          viewer={viewer}
          profile={profile}
          onOpenAdminConsole={onOpenAdminConsole}
          onOpenLanding={onOpenLanding}
          onOpenNewsMore={onOpenNewsMore}
          onOpenProfile={onOpenProfile}
          onStartTour={handleStartTour}
          onSignOut={onSignOut}
        />
      ) : null}
      {/* Mount-gated: rendering these unconditionally fetched their lazy
          chunks (tour vendor + billing + export wizard, ~90 KB) on every
          studio load for UI that was closed. The dynamic import now fires
          only when each surface is actually opened. */}
      {tourSurface !== null && (
        <Suspense fallback={null}>
          <TutorialOverlay
            surface={tourSurface}
            run
            onFinish={handleTourFinish}
          />
        </Suspense>
      )}

      <main className={`main-content ${showNavigation ? '' : 'without-navigation'}`.trim()}>
        {currentView === 'home' && <HomeScreen />}
        {currentView === 'onboarding' && (
          <Suspense fallback={<LoadingScreen message="Loading onboarding…" />}>
            <OnboardingWizard viewerRole={viewer.role} />
          </Suspense>
        )}
        {currentView === 'project' && (
          <Suspense fallback={<LoadingScreen message="Loading workspace…" />}>
            <ProjectWorkspace />
          </Suspense>
        )}
      </main>
      {isExportWizardOpen && (
        <Suspense fallback={null}>
          <VideoExportWizard />
        </Suspense>
      )}
      {isBillingOpen && (
        <Suspense fallback={null}>
          <BillingModal />
        </Suspense>
      )}
      {/* CONCURRENCY_ROADMAP E3 — minimal build-version footer.
          Reads the commit sha vite stamped at build time so "what's
          live?" is a one-glance check during incident triage.
          Hidden from view via tiny + low-contrast styles; kept in
          the DOM with data-app-commit so QA / Chrome MCP scripts can
          read it programmatically. */}
      <div
        data-app-commit={__APP_COMMIT__}
        aria-hidden="true"
        style={{
          position: 'fixed',
          right: 6,
          bottom: 4,
          fontSize: 9,
          fontFamily: 'ui-monospace, monospace',
          color: 'rgba(255,255,255,0.18)',
          pointerEvents: 'none',
          letterSpacing: '0.04em',
          zIndex: 1,
        }}
      >
        v {__APP_COMMIT__}
      </div>
    </div>
  );
}

function App() {
  const isElectron = typeof window !== 'undefined' && window.electronAPI?.isElectron === true;
  if (isElectron) return <LocalDesktopWorkspace />;
  return <AuthenticatedApp />;
}

function AuthenticatedApp() {
  // Observer share link (/?share=<token>): a whole separate, auth-free
  // surface. Captured once on boot — an observer session stays an observer
  // session for the lifetime of the tab.
  const [observerShareToken] = useState<string | null>(() => readShareTokenFromLocation());
  const [surface, setSurface] = useState<AppSurface>(() => readSurfaceFromLocation());
  const [authConfig, setAuthConfig] = useState<AuthRuntimeConfig | null>(null);
  const [supabaseClient, setSupabaseClient] = useState<SupabaseClient | null>(null);
  const [session, setSession] = useState<Session | null>(null);

  // Forward every Supabase session change to both bridge and runtime clients so
  // the gateway can authenticate /bridge/* and /runtime/* requests consistently.
  // Depend on the access token only — a TOKEN_REFRESHED event yields a fresh
  // Session object each time, but if the token string is identical React skips
  // the redundant forwarding (setBridgeAccessToken is idempotent either way).
  useEffect(() => {
    const accessToken = session?.access_token ?? null;
    setBridgeAccessToken(accessToken);
    setApiAccessToken(accessToken);
  }, [session?.access_token]);

  // Error reports carry the user id so an admin-console entry can be tied
  // to the session that produced it (WP-12 Part J).
  useEffect(() => {
    setClientUserId(session?.user?.id ?? null);
  }, [session?.user?.id]);

  // Wire profile + economy API clients to the live session token so
  // bearer-authenticated /api/profile and /api/economy/* requests work
  // outside the bridge transport.
  useEffect(() => {
    configureProfileApi(() => session?.access_token ?? null);
    configureEconomyApi(() => session?.access_token ?? null);
  }, [session?.access_token]);

  // Profile updates broadcast a morpheus:profile-updated event so any
  // surface that renders the avatar (navigation, profile page) picks
  // up the new value without prop drilling or refetching.
  useEffect(() => {
    const handler = (event: Event) => {
      const detail = (event as CustomEvent<UserProfile>).detail;
      if (profileBelongsToUser(detail, sessionRef.current?.user?.id)) {
        setProfileOverride(detail);
      }
    };
    window.addEventListener('morpheus:profile-updated', handler);
    return () => window.removeEventListener('morpheus:profile-updated', handler);
  }, []);

  // Install a token-refresh bridge for the HTTP clients. When fetchApi /
  // bridgeFetch see a 401 they invoke this to pull a fresh session from
  // Supabase and retry the request once — without it, a tab that races
  // past token expiry polls /bridge/* forever returning 401 (the 95%
  // failure rate observed on 2026‑04‑23). refreshSession() also reseeds
  // the cached session in the Supabase client, which in turn fires
  // onAuthStateChange → setSession → setApiAccessToken propagation.
  useEffect(() => {
    if (!supabaseClient) {
      setAuthRefreshHandler(null);
      return;
    }
    setAuthRefreshHandler(async () => {
      try {
        const { data, error } = await supabaseClient.auth.refreshSession();
        if (error) {
          return null;
        }
        return data.session?.access_token ?? null;
      } catch {
        return null;
      }
    });
    return () => {
      setAuthRefreshHandler(null);
    };
  }, [supabaseClient]);
  const [bootstrap, setBootstrap] = useState<AuthBootstrapPayload | null>(null);
  const [profileOverride, setProfileOverride] = useState<UserProfile | null>(null);

  // Session-loss and boot-failure states that get an explicit screen instead
  // of falling through to the marketing landing page. On 2026-09-04 a
  // SIGNED_OUT emitted mid-session dropped a signed-in owner onto the landing
  // page with no message (docs/05-reports/2026-09-04 Production Audit.md,
  // A-1 / S-5 / S-6).
  const [sessionLoss, setSessionLoss] = useState<SessionLossReason | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [bootstrapError, setBootstrapError] = useState<{ message: string; correlationId: string | null } | null>(null);
  // True only while this tab's own Sign out is running, so the auth listener
  // can tell "the user clicked Sign out" from "the session was taken away".
  const localSignOutRef = useRef(false);
  const surfaceRef = useRef(surface);
  const sessionRef = useRef<Session | null>(null);
  useEffect(() => {
    surfaceRef.current = surface;
  }, [surface]);
  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  // Drop any stale override the moment the bootstrap viewer changes
  // identity. Without this, in a shared-browser flow user A's
  // most-recent override would survive sign-out and leak into the next
  // bootstrap until user B saves their own profile.
  useEffect(() => {
    setProfileOverride((current) => {
      if (!current) return current;
      if (!bootstrap?.authenticated) return null;
      const viewerUserId = bootstrap.userId ?? bootstrap.profile?.user_id ?? null;
      if (!viewerUserId || current.user_id !== viewerUserId) return null;
      return current;
    });
  }, [bootstrap?.authenticated, bootstrap?.userId, bootstrap?.profile?.user_id, bootstrap?.viewer?.email]);

  const [email, setEmail] = useState('');
  const [lookup, setLookup] = useState<AuthEmailLookup | null>(null);
  const [accessMode, setAccessMode] = useState<AccessMode>('credentials');
  const [loadingConfig, setLoadingConfig] = useState(true);
  const [loadingBootstrap, setLoadingBootstrap] = useState(false);
  // True after a bootstrap fetch rejected. Distinguishes "bootstrap not
  // fetched yet" (keep the loader up) from "bootstrap failed" (show the
  // landing gate with the error) — without it, the render between session
  // resolution and the bootstrap effect flashes the unauthenticated
  // "Request access" page at every signed-in cold boot.
  const [bootstrapFailed, setBootstrapFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  // Boot recovery: `bootAttempt` re-runs the two boot effects when the user
  // hits Retry on a stalled loader; `bootSlow` surfaces that retry after the
  // boot has been running longer than expected.
  const [bootAttempt, setBootAttempt] = useState(0);
  const [bootSlow, setBootSlow] = useState(false);
  // Identity already hydrated by the bootstrap payload. Declared before both
  // boot effects so local-dev auth can mark its inline bootstrap complete and
  // avoid immediately issuing the same request a second time.
  const bootstrappedUserIdRef = useRef<string | null>(null);

  useEffect(() => {
    const handleSurfaceChange = () => {
      setSurface(readSurfaceFromLocation());
    };

    window.addEventListener('popstate', handleSurfaceChange);
    return () => {
      window.removeEventListener('popstate', handleSurfaceChange);
    };
  }, []);

  // Cross-tab coordination. If the user signs out in another tab (via
  // resetAccessFlow), we mirror that here without re-broadcasting so the
  // session clears instantly in every open tab instead of waiting for
  // the next token-refresh or bootstrap refetch to notice.
  // An API client saw a 401 that a token refresh could not cure: end this
  // browser's session once and show the signed-out state instead of letting
  // every poller keep failing with the dead token (audit F-5).
  useEffect(() => {
    return onSessionLost((reason) => {
      if (!sessionRef.current?.access_token) return;
      setSessionLoss(reason);
      reportAuthTelemetry({
        event: 'session_lost',
        context: { reason, surface: surfaceRef.current },
      });
      localSignOutRef.current = true;
      void signOutThisBrowser(supabaseClient).finally(() => {
        localSignOutRef.current = false;
      });
      setSession(null);
      setBootstrap(null);
      setLookup(null);
    });
  }, [supabaseClient]);

  useEffect(() => {
    const off = onTabEvent((event) => {
      if (event.type === 'auth:signed_out') {
        // The user signed out in a sibling tab: end this tab's session too
        // (local scope; the sibling already ended its own).
        localSignOutRef.current = true;
        void signOutThisBrowser(supabaseClient).finally(() => {
          localSignOutRef.current = false;
        });
        setSessionLoss(null);
        setSession(null);
        setBootstrap(null);
        setLookup(null);
        setEmail('');
        setStatusMessage(null);
        setAccessMode('lookup');
        clearRecoveryLocation();
        setSurface('landing');
        writeSurfaceToLocation('landing', true);
      }
    });
    return off;
  }, [supabaseClient]);

  useEffect(() => {
    let cancelled = false;
    let subscription: { unsubscribe(): void } | null = null;
    // A retry (bootAttempt bump) re-enters this effect after the previous
    // run cleared the gate — flip it back on so the loader shows again.
    setLoadingConfig(true);

    async function initializeAuth() {
      try {
        const config = await fetchAuthConfig();
        if (cancelled) {
          return;
        }
        setAuthConfig(config);

        if (config.localDevAuth) {
          const accessToken = 'morpheuswire-local-dev';
          const payload = await fetchAuthBootstrap(accessToken);
          if (cancelled) {
            return;
          }
          const now = Math.floor(Date.now() / 1000);
          const devEmail = payload.viewer.email || 'local-dev@localhost';
          bootstrappedUserIdRef.current = 'morpheuswire-local-dev';
          setBootstrap(payload);
          setSession({
            access_token: accessToken,
            token_type: 'bearer',
            expires_in: 86400,
            expires_at: now + 86400,
            refresh_token: 'morpheuswire-local-dev',
            user: {
              id: 'morpheuswire-local-dev',
              aud: 'authenticated',
              role: 'authenticated',
              email: devEmail,
              app_metadata: { provider: 'local-dev' },
              user_metadata: { local_dev: true },
              identities: [],
              created_at: new Date(now * 1000).toISOString(),
            },
          } as Session);
          setEmail(devEmail);
          return;
        }

        if (!config.authEnabled) {
          setAccessMode('lookup');
          setStatusMessage(`Authentication is not configured. Please contact ${config.supportEmail}.`);
          return;
        }

        const client = createBrowserSupabaseClient(config);
        setSupabaseClient(client);

        let trialInviteStatusMessage: string | null = null;
        const trialInvite = readTrialInviteFromLocation();
        if (trialInvite) {
          try {
            const redeemed = await redeemTrialInvite(trialInvite);
            if (cancelled) {
              return;
            }
            setLookup({
              email: redeemed.email,
              hasGrant: true,
              hasAccount: redeemed.hasAccount,
              role: 'trial',
              grantExpiresAt: redeemed.grantExpiresAt,
              recommendedFlow: redeemed.hasAccount ? 'sign_in' : 'sign_up',
            });
            setEmail(redeemed.email);
            setAccessMode('credentials');
            trialInviteStatusMessage = redeemed.hasAccount
              ? 'Your invite is active. Sign in to continue.'
              : 'Your invite is active. Pick a password to finish setting up.';
          } catch (error) {
            trialInviteStatusMessage = error instanceof Error ? error.message : 'Unable to redeem this trial invite.';
          } finally {
            clearTrialInviteFromLocation();
          }
        }

        const location = readAuthLocationState();
        let resolvedStatusMessage = formatAuthRedirectError() || trialInviteStatusMessage;
        const { data } = await client.auth.getSession();
        let resolvedSession = data.session;

        // Attempt verification whenever the confirm link carries token
        // material — even with an existing session. Skipping it when a
        // DIFFERENT account is signed in on this browser silently dropped
        // the confirmation (user B's token stayed unconsumed while the app
        // carried on as user A).
        const confirmHasToken = Boolean((location.tokenHash && location.type) || location.code);
        if (!resolvedStatusMessage && location.isConfirmPath && (confirmHasToken || !resolvedSession)) {
          if (location.tokenHash && location.type) {
            const { data: verificationData, error } = await client.auth.verifyOtp({
              token_hash: location.tokenHash,
              type: location.type as EmailOtpType,
            });
            if (error) {
              resolvedStatusMessage = error.message;
              reportAuthTelemetry({
                event: 'verify_otp_failed',
                errorMessage: error.message,
                context: { type: location.type },
              });
            } else {
              resolvedSession = verificationData.session;
            }
          } else if (location.code) {
            const { data: exchangeData, error } = await client.auth.exchangeCodeForSession(location.code);
            if (error) {
              resolvedStatusMessage = error.message;
              reportAuthTelemetry({
                event: 'exchange_code_failed',
                errorMessage: error.message,
              });
            } else {
              resolvedSession = exchangeData.session;
            }
          } else {
            resolvedStatusMessage = 'This authentication link is missing verification data. Request a fresh email.';
            reportAuthTelemetry({
              event: 'confirm_missing_params',
              context: { hasType: !!location.type, hasTokenHash: !!location.tokenHash, hasCode: !!location.code },
            });
          }
        }

        if (cancelled) {
          return;
        }

        const recoveryFlow = location.type === 'recovery' || location.isResetPath;
        setSession(resolvedSession);
        if (resolvedSession?.user?.email) {
          setEmail(resolvedSession.user.email.trim().toLowerCase());
        }

        if (recoveryFlow && resolvedSession) {
          replaceBrowserPath(AUTH_RESET_PATH);
          setAccessMode('reset_password');
        } else if (location.isConfirmPath && resolvedSession) {
          replaceBrowserPath(location.nextPath);
        } else if (location.isResetPath && !resolvedSession) {
          resolvedStatusMessage = resolvedStatusMessage || 'This password reset session is no longer active. Request a fresh reset email.';
          replaceBrowserPath('/');
          setAccessMode('lookup');
        } else if (location.isConfirmPath && resolvedStatusMessage) {
          replaceBrowserPath('/');
          setAccessMode('lookup');
        } else if (isPasswordRecoveryLocation()) {
          setAccessMode('reset_password');
        }

        if (resolvedStatusMessage) {
          setStatusMessage(
            resolvedStatusMessage.toLowerCase().includes('expired') ||
              resolvedStatusMessage.toLowerCase().includes('invalid')
              ? 'This authentication link is invalid or has expired. Request a fresh email and use the newest link only.'
              : resolvedStatusMessage,
          );
        }

        const listener = client.auth.onAuthStateChange((event, nextSession) => {
          const loss = classifySessionLoss({
            event,
            hadSession: Boolean(sessionRef.current?.access_token),
            localSignOutInProgress: localSignOutRef.current,
            surface: surfaceRef.current,
          });
          if (loss) {
            setSessionLoss(loss);
            reportAuthTelemetry({
              event: 'session_lost',
              context: { reason: loss, surface: surfaceRef.current },
            });
          } else if (nextSession?.access_token) {
            setSessionLoss(null);
          }
          setSession(nextSession);
          if (nextSession?.user?.email) {
            setEmail(nextSession.user.email.trim().toLowerCase());
          }
          if (event === 'SIGNED_OUT') {
            setBootstrap(null);
            setLookup(null);
            setAccessMode('lookup');
            return;
          }
          if (isPasswordRecoveryEvent(event)) {
            replaceBrowserPath(AUTH_RESET_PATH);
            setAccessMode('reset_password');
          }
        });
        subscription = listener.data.subscription;
      } catch (error) {
        if (!cancelled) {
          const message = error instanceof Error ? error.message : 'Unable to initialize access control.';
          // Before this, a failed /auth/config rendered the sign-in form with
          // a Continue button that silently did nothing (S-5). Now the shell
          // shows an unreachable state with Retry, and the server hears about it.
          setConfigError(message);
          setStatusMessage(message);
          setAccessMode('lookup');
          reportAuthTelemetry({
            event: 'config_failed',
            errorMessage: message,
            status: error instanceof AuthRequestError ? error.status : null,
          });
        }
      } finally {
        if (!cancelled) {
          setLoadingConfig(false);
        }
      }
    }

    void initializeAuth();
    return () => {
      cancelled = true;
      subscription?.unsubscribe();
    };
  }, [bootAttempt]);

  // Track which user we've already hydrated the bootstrap payload for.
  // Supabase emits a fresh Session object on TOKEN_REFRESHED and (in newer
  // versions) on tab visibility change — every one of those used to cascade
  // through here, flip loadingBootstrap on, and re-fetch /bridge/auth/bootstrap.
  // The result: AccessLoadingScreen flashed every time the user switched
  // tabs, and a transient network blip during that refetch kicked them to
  // the invite page. Guard against it by only re-hydrating when the signed-in
  // user identity actually changes.
  useEffect(() => {
    if (!authConfig?.authEnabled) {
      return;
    }

    const userId = session?.user?.id ?? null;
    const accessToken = session?.access_token;

    if (!userId || typeof accessToken !== 'string' || accessToken.length === 0) {
      bootstrappedUserIdRef.current = null;
      setBootstrap(null);
      setBootstrapFailed(false);
      return;
    }

    if (bootstrappedUserIdRef.current === userId) {
      // Same user, token was just rotated — nothing to re-fetch.
      return;
    }

    const resolvedAccessToken: string = accessToken;
    const resolvedUserId: string = userId;

    let cancelled = false;
    setLoadingBootstrap(true);
    setBootstrapFailed(false);

    async function hydrateViewer() {
      try {
        const payload = await fetchAuthBootstrap(resolvedAccessToken, session?.user?.email, resolvedUserId);
        if (cancelled) {
          return;
        }
        bootstrappedUserIdRef.current = resolvedUserId;
        setBootstrap(payload);
        setBootstrapError(null);
        if (!payload.viewer.allowed) {
          // Signup is open, so this is now rare: an account an admin has
          // suspended. Say what to do about it rather than naming the
          // internal state it is in.
          setAccessMode('lookup');
          setStatusMessage(
            `This account is on hold. Email ${payload.supportEmail || DEFAULT_SUPPORT_EMAIL} and we'll sort it out.`,
          );
        }
      } catch (error) {
        if (!cancelled) {
          const message = error instanceof Error ? error.message : 'Could not load your account. Try again.';
          const status = error instanceof AuthRequestError ? error.status : null;
          const correlationId = error instanceof AuthRequestError ? error.correlationId : null;
          // The session is still valid; only the account bootstrap failed.
          // Keep the session and show a retryable state with the gateway's
          // support code instead of routing to the landing page (S-6).
          setBootstrapFailed(true);
          setBootstrapError({ message, correlationId });
          setStatusMessage(message);
          setAccessMode('lookup');
          reportAuthTelemetry({
            event: 'bootstrap_failed',
            errorMessage: message,
            status,
            context: { correlationId },
          });
        }
      } finally {
        if (!cancelled) {
          setLoadingBootstrap(false);
        }
      }
    }

    void hydrateViewer();
    return () => {
      cancelled = true;
    };
  }, [authConfig?.authEnabled, session?.user?.id, session?.access_token, bootAttempt]);

  // Boot-stall recovery. While a boot gate is up, arm an 8s timer; if the
  // boot hasn't cleared by then, reveal a Retry affordance so a slow or
  // hung step is recoverable instead of a dead end.
  const bootActive = loadingConfig || (Boolean(session?.access_token) && loadingBootstrap);

  useEffect(() => {
    if (!bootActive) {
      setBootSlow(false);
      return;
    }
    const timer = window.setTimeout(() => setBootSlow(true), 8000);
    return () => window.clearTimeout(timer);
  }, [bootActive, bootAttempt]);

  const retryBoot = () => {
    setBootSlow(false);
    setStatusMessage(null);
    setConfigError(null);
    setBootstrapError(null);
    setBootstrapFailed(false);
    // Clear the identity guard so the bootstrap effect actually re-fetches
    // for the current user instead of short-circuiting on "same user".
    bootstrappedUserIdRef.current = null;
    setBootAttempt((n) => n + 1);
  };

  // Real boot progress — advances only at genuine milestones (config →
  // session → bootstrap) so the bar never implies motion that isn't
  // happening.
  const bootProgress = !authConfig
    ? 0.2
    : loadingConfig
      ? 0.55
      : loadingBootstrap
        ? 0.85
        : 1;

  const supportEmail = bootstrap?.supportEmail || authConfig?.supportEmail || DEFAULT_SUPPORT_EMAIL;
  const authLocation = readAuthLocationState();
  const protectionMessage = getAuthProtectionState(email).message;

  const moveToSurface = (nextSurface: AppSurface, replace = false) => {
    setSurface(nextSurface);
    writeSurfaceToLocation(nextSurface, replace);
    if ((nextSurface === 'landing' || nextSurface === 'news_more') && typeof window !== 'undefined') {
      window.requestAnimationFrame(() => {
        window.scrollTo({ top: 0, behavior: 'smooth' });
      });
    }
  };

  // Signed-in users who land on a bare URL (no surface=) open the studio shell
  // instead of the marketing page. Explicit ?surface=landing keeps marketing.
  useEffect(() => {
    if (!session?.access_token || !bootstrap?.viewer.allowed) {
      return;
    }
    if (surface !== 'landing') {
      return;
    }
    if (typeof window === 'undefined') {
      return;
    }
    const explicit = new URL(window.location.href).searchParams.get('surface');
    if (explicit === 'landing') {
      return;
    }
    moveToSurface('studio', true);
  }, [session?.access_token, bootstrap?.viewer.allowed, surface]);

  // A non-admin landing on ?surface=admin-console (or /admin-console) gets
  // the studio render, but nothing corrected the URL — every reload and
  // history round-trip re-derived the admin surface while showing the
  // studio. Normalize the URL to match what actually renders.
  const canSeeAdminPanel = bootstrap?.viewer.canSeeAdminPanel ?? null;
  useEffect(() => {
    if (surface === 'admin_console' && canSeeAdminPanel === false) {
      setSurface('studio');
      writeSurfaceToLocation('studio', true);
    }
  }, [surface, canSeeAdminPanel]);

  // Internal reset — does not broadcast to other tabs. Used both when
  // the user triggers sign-out here and when we receive a sign-out
  // broadcast from a peer tab. Keeping `broadcast` behind a flag avoids
  // the echo loop where tab A broadcasts, tab B signs out locally, and
  // then B broadcasts back to A.
  const resetAccessFlowLocal = async (broadcast: boolean) => {
    // Local scope only: supabase-js defaults to `global`, which revokes the
    // user's sessions on every device. A smoke test signing out as the owner
    // used to log the owner out everywhere (2026-09-04 audit, S-1).
    localSignOutRef.current = true;
    try {
      await signOutThisBrowser(supabaseClient);
    } finally {
      localSignOutRef.current = false;
    }
    setSessionLoss(null);
    setSession(null);
    setBootstrap(null);
    setProfileOverride(null);
    setLookup(null);
    setEmail('');
    setStatusMessage(null);
    setAccessMode('credentials');
    clearRecoveryLocation();
    moveToSurface('landing', true);
    if (broadcast) {
      emitTabEvent({ type: 'auth:signed_out' });
    }
  };

  const resetAccessFlow = () => resetAccessFlowLocal(true);

  const validatePasswordPayload = (password: string, confirmPassword?: string) => {
    if (confirmPassword !== undefined && password !== confirmPassword) {
      return 'Passwords do not match.';
    }
    const issues = getPasswordPolicyIssues(password, email);
    return issues[0] ?? null;
  };

  const handleLookupSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const normalized = email.trim().toLowerCase();
    if (!normalized) {
      // A silent return here looks like a dead button.
      setStatusMessage('Enter your email address to continue.');
      return;
    }
    if (!authConfig?.authEnabled) {
      return;
    }

    setBusy(true);
    setStatusMessage(null);
    try {
      // Signup is open, so this only picks which form to show: the
      // password field for a returning account, or the create-account
      // fields for a new one.
      const payload = await lookupAccountStatus(normalized);
      setLookup(payload);
      setEmail(payload.email);
      setAccessMode('credentials');
    } catch (error) {
      setStatusMessage(error instanceof Error ? error.message : 'Could not reach the sign-in service. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const handleSignIn = async (password: string) => {
    const normalized = email.trim().toLowerCase();
    if (!supabaseClient || !authConfig?.authEnabled || !normalized) {
      setStatusMessage(`Authentication is not configured. Please contact ${supportEmail}.`);
      return;
    }

    if (!password) {
      // Don't send an empty password to Supabase: it fails as "invalid
      // credentials" and burns a lockout attempt on a fumbled Enter press.
      setStatusMessage('Enter your password to sign in.');
      return;
    }

    const protection = getAuthProtectionState(normalized);
    if (protection.isLocked) {
      setStatusMessage(protection.message);
      return;
    }

    setBusy(true);
    setStatusMessage(null);
    try {
      const { error } = await supabaseClient.auth.signInWithPassword({
        email: normalized,
        password,
      });
      if (error) {
        throw error;
      }
      clearAuthFailures(normalized);
      // Always open the product shell after a successful sign-in — do not leave
      // the user on the marketing landing with an "Open studio" second click.
      moveToSurface('studio', true);
    } catch (error) {
      const raw = error instanceof Error ? error.message : '';
      const lowerMessage = raw.toLowerCase();
      // Browser TypeError / offline / blocked third-party: do not burn
      // lockout attempts or masquerade as a bad password.
      const looksLikeNetworkFailure =
        error instanceof TypeError
        || lowerMessage === 'failed to fetch'
        || lowerMessage.includes('networkerror')
        || lowerMessage.includes('load failed')
        || lowerMessage.includes('network request failed');
      if (looksLikeNetworkFailure) {
        setStatusMessage(
          "We couldn't reach the sign-in service. Check your connection, turn off any ad or tracker blocker for this site, and try again.",
        );
        reportAuthTelemetry({
          event: 'signin_failed',
          email: normalized,
          errorMessage: raw || 'Failed to fetch',
          context: { reason: 'network' },
        });
        return;
      }

      const looksLikeCredentialMismatch =
        lowerMessage.includes('invalid login credentials')
        || lowerMessage.includes('invalid credentials')
        || lowerMessage.includes('bad request');

      // If Supabase rejects the credentials AND this email has no account
      // yet, route the user to sign-up instead of burning lockout
      // attempts. Same dead end handleForgotPassword covers: with no
      // account there is nothing to match a password against and nothing
      // to recover, so the only useful next step is creating one.
      if (looksLikeCredentialMismatch) {
        try {
          const fresh = await lookupAccountStatus(normalized);
          setLookup(fresh);
          if (!fresh.hasAccount) {
            setAccessMode('credentials');
            setStatusMessage(
              "There's no account for this email yet. Pick a password below to create one.",
            );
            reportAuthTelemetry({
              event: 'signin_redirected_to_signup',
              email: normalized,
              context: { reason: 'no_auth_user_row' },
            });
            clearAuthFailures(normalized);
            return;
          }
        } catch {
          // Lookup failure is non-fatal — fall through to the normal
          // credential-failure path below so lockout logic still runs.
        }
      }

      const updatedProtection = registerAuthFailure(normalized);
      setStatusMessage(updatedProtection.message || "That email and password don't match. Try again.");
      reportAuthTelemetry({
        event: 'signin_failed',
        email: normalized,
        errorMessage: raw,
        context: { failedAttempts: updatedProtection.failedAttempts, locked: updatedProtection.isLocked },
      });
    } finally {
      setBusy(false);
    }
  };

  const handleSignUp = async (password: string, confirmPassword: string) => {
    const normalized = email.trim().toLowerCase();
    if (!supabaseClient || !authConfig?.authEnabled || !normalized) {
      setStatusMessage(`Authentication is not configured. Please contact ${supportEmail}.`);
      return;
    }

    const validationError = validatePasswordPayload(password, confirmPassword);
    if (validationError) {
      setStatusMessage(validationError);
      return;
    }

    setBusy(true);
    setStatusMessage(null);
    try {
      const { data, error } = await supabaseClient.auth.signUp({
        email: normalized,
        password,
        options: {
          emailRedirectTo: buildAppRedirect(AUTH_ACTION_PATH, {
            next: '/?surface=studio',
          }),
        },
      });
      if (error) {
        throw error;
      }
      clearAuthFailures(normalized);
      if (data.session) {
        setStatusMessage('Account created. Opening your studio.');
        moveToSurface('studio', true);
      } else {
        setStatusMessage(
          `Account created. Check ${normalized} for a confirmation link, then sign in.`,
        );
      }
    } catch (error) {
      const raw = error instanceof Error ? error.message : '';
      const message = raw.toLowerCase();
      if (message.includes('already') || message.includes('registered')) {
        setStatusMessage('That email already has an account. Sign in, or reset your password.');
      } else {
        setStatusMessage("We couldn't create an account for that email. Try again.");
      }
      reportAuthTelemetry({
        event: 'signup_failed',
        email: normalized,
        errorMessage: raw,
      });
    } finally {
      setBusy(false);
    }
  };

  const handleForgotPassword = async () => {
    const normalized = email.trim().toLowerCase();
    if (!supabaseClient || !authConfig?.authEnabled || !normalized) {
      setStatusMessage(`Authentication is not configured. Please contact ${supportEmail}.`);
      return;
    }

    setBusy(true);
    setStatusMessage(null);
    try {
      // Re-check whether an account exists before firing the reset.
      // Supabase's resetPasswordForEmail is a silent no-op for an email
      // with no account (anti-enumeration) — that path used to look like
      // "email sent" but never actually delivered. Route those users to
      // sign-up instead.
      let currentLookup = lookup;
      try {
        currentLookup = await lookupAccountStatus(normalized);
        setLookup(currentLookup);
      } catch {
        // Lookup failure is non-fatal — fall through to the reset call
        // so behavior degrades to the old flow instead of blocking.
      }
      if (currentLookup && !currentLookup.hasAccount) {
        setAccessMode('credentials');
        setStatusMessage(
          "There's no account for this email yet. Pick a password below to create one.",
        );
        reportAuthTelemetry({
          event: 'reset_redirected_to_signup',
          email: normalized,
          context: { reason: 'no_auth_user_row' },
        });
        return;
      }

      const { error } = await supabaseClient.auth.resetPasswordForEmail(normalized, {
        redirectTo: buildAppRedirect(AUTH_ACTION_PATH, {
          next: AUTH_RESET_PATH,
        }),
      });
      if (error) {
        throw error;
      }
      setStatusMessage(`Reset link sent to ${normalized}. Check your inbox.`);
    } catch (error) {
      const raw = error instanceof Error ? error.message : '';
      setStatusMessage("We couldn't send the reset link right now. Try again in a moment.");
      reportAuthTelemetry({
        event: 'reset_email_failed',
        email: normalized,
        errorMessage: raw,
      });
    } finally {
      setBusy(false);
    }
  };

  const handleResetPassword = async (password: string, confirmPassword: string) => {
    const normalized = email.trim().toLowerCase();
    if (!supabaseClient || !authConfig?.authEnabled) {
      setStatusMessage(`Authentication is not configured. Please contact ${supportEmail}.`);
      return;
    }

    const validationError = validatePasswordPayload(password, confirmPassword);
    if (validationError) {
      setStatusMessage(validationError);
      return;
    }

    setBusy(true);
    setStatusMessage(null);
    try {
      const { error } = await supabaseClient.auth.updateUser({ password });
      if (error) {
        throw error;
      }
      clearRecoveryLocation();
      clearAuthFailures(normalized);
      setAccessMode('credentials');
      setStatusMessage('Password updated. Returning to the studio.');
    } catch (error) {
      const raw = error instanceof Error ? error.message : '';
      const lower = raw.toLowerCase();
      const errorCode =
        typeof error === 'object' && error !== null && 'code' in error
          ? String((error as { code?: unknown }).code ?? '')
          : null;
      const status =
        typeof error === 'object' && error !== null && 'status' in error
          ? Number((error as { status?: unknown }).status) || null
          : null;
      let friendly = 'Unable to update the password for this recovery session.';
      if (lower.includes('different from the old') || lower.includes('same_password')) {
        friendly = 'New password must be different from your previous password.';
      } else if (lower.includes('weak') || lower.includes('should be at least') || lower.includes('password should')) {
        friendly = raw || 'That password does not meet the strength requirements.';
      } else if (lower.includes('auth session missing') || lower.includes('invalid') || lower.includes('expired')) {
        friendly = 'This recovery session is no longer active. Request a fresh reset email.';
      } else if (raw) {
        friendly = raw;
      }
      reportAuthTelemetry({
        event: 'password_update_failed',
        email: normalized,
        errorMessage: raw,
        errorCode,
        status,
      });
      setStatusMessage(friendly);
    } finally {
      setBusy(false);
    }
  };

  const legalDocSlug = readLegalDoc();
  if (legalDocSlug) {
    return (
      <Suspense fallback={<LoadingScreen message="Loading…" />}>
        <LegalPage doc={legalDocSlug} />
      </Suspense>
    );
  }

  if (observerShareToken) {
    // View-only share link — no session, access grant, or bootstrap required.
    // The token itself is the credential; the gateway scopes it to a single
    // project and rejects every mutating request.
    return (
      <Suspense fallback={<LoadingScreen message="Opening shared project…" />}>
        <ObserverView shareToken={observerShareToken} />
      </Suspense>
    );
  }

  if (loadingConfig) {
    return (
      <AccessLoadingScreen
        message="Starting up."
        progress={bootProgress}
        showSlowNotice={bootSlow}
        onRetry={retryBoot}
      />
    );
  }

  // /auth/config never answered: say so and offer Retry. The alternative —
  // the sign-in form with a Continue that silently returns because
  // authEnabled is false — is what users saw on every gateway stall.
  if (configError && !authConfig) {
    return (
      <PageLoader
        variant="error"
        kicker="Morpheus"
        title="Sign-in service unreachable"
        message={`We couldn't reach the sign-in service (${configError}). Check your connection and try again.`}
        onRetry={retryBoot}
        retryLabel="Try again"
      />
    );
  }

  // The session was taken away while the user was inside the product (a
  // sign-out from another device or tab, or a revoked session). Name it and
  // offer Sign in; keep the surface so sign-in returns them where they were.
  if (sessionLoss && !session?.access_token) {
    return (
      <PageLoader
        variant="error"
        kicker={SESSION_LOST_COPY.kicker}
        title={SESSION_LOST_COPY.title}
        message={SESSION_LOST_COPY.message}
        onRetry={() => {
          setSessionLoss(null);
          setStatusMessage(null);
          setAccessMode('lookup');
          if (typeof window !== 'undefined') {
            window.requestAnimationFrame(() => {
              document.getElementById('access-form')?.scrollIntoView({ behavior: 'smooth' });
            });
          }
        }}
        retryLabel={SESSION_LOST_COPY.action}
      />
    );
  }

  // Signed in, but the account bootstrap failed (a gateway or Supabase
  // error, not an auth problem). Keep the session; show the support code.
  if (session?.access_token && authConfig?.authEnabled && bootstrapFailed && bootstrapError) {
    const supportCode = bootstrapError.correlationId ? ` Support code: ${bootstrapError.correlationId}.` : '';
    return (
      <PageLoader
        variant="error"
        kicker="Morpheus"
        title="Couldn't load your account"
        message={`${bootstrapError.message}${supportCode}`}
        onRetry={retryBoot}
        retryLabel="Try again"
        onBack={() => {
          void resetAccessFlow();
        }}
        backLabel="Sign out"
      />
    );
  }

  // Keep the loader up until the bootstrap has either arrived or failed —
  // there is a render gap between session resolution and the bootstrap
  // effect's first run where loadingBootstrap is still false. Falling
  // through there flashed the unauthenticated landing page on every
  // signed-in cold boot (and right after each sign-in).
  if (
    session?.access_token &&
    authConfig?.authEnabled &&
    (loadingBootstrap || (!bootstrap && !bootstrapFailed))
  ) {
    return (
      <AccessLoadingScreen
        message="Opening your studio."
        progress={bootProgress}
        showSlowNotice={bootSlow}
        onRetry={retryBoot}
      />
    );
  }

  const authActionContinueUrl = authLocation.isActionPath
    ? buildAuthActionContinueUrl(authLocation, authConfig?.supabaseUrl || null)
    : null;

  if (authLocation.isActionPath) {
    return (
      <Suspense fallback={<LoadingScreen message="Loading…" />}>
        <AuthActionPage
          action={mapEmailActionType(authLocation.type)}
          continueUrl={authActionContinueUrl}
          supportEmail={supportEmail}
        />
      </Suspense>
    );
  }

  if (session?.access_token && bootstrap?.viewer.allowed && accessMode !== 'reset_password') {
    const accountProfile = resolveAccountProfile(bootstrap, session.user.id, profileOverride);
    if (bootstrap.consent?.enforced && !bootstrap.consent.satisfied) {
      return (
        <Suspense fallback={<LoadingScreen message="Loading…" />}>
          <ConsentGate
            accessToken={session.access_token}
            supportEmail={supportEmail}
            improvementOptInAvailable={bootstrap.viewer.role === 'beta_user'}
            onAccepted={(consent, privacyPreferences) => setBootstrap((prev) => (
              prev ? { ...prev, consent, privacyPreferences: privacyPreferences ?? prev.privacyPreferences } : prev
            ))}
            onSignOut={() => {
              void resetAccessFlow();
            }}
          />
        </Suspense>
      );
    }

    if (surface === 'landing') {
      return (
        <Suspense fallback={<LoadingScreen message="Loading…" />}>
          <LandingPage
            mode="lookup"
            email={email}
            busy={false}
            authEnabled={Boolean(authConfig?.authEnabled)}
            supportEmail={supportEmail}
            statusMessage={null}
            protectionMessage={null}
            authenticatedEmail={bootstrap.viewer.email || session.user.email || email}
            onEnterStudio={() => moveToSurface('studio')}
            onEmailChange={setEmail}
            onLookupSubmit={handleLookupSubmit}
            onCredentialModeChange={(mode) => setAccessMode(mode)}
            onReset={() => {
              setLookup(null);
              setStatusMessage(null);
              setAccessMode('credentials');
              // Leaving the reset flow must also leave /update-password —
              // otherwise a reload re-derives reset mode forever.
              if (isPasswordRecoveryLocation()) {
                clearRecoveryLocation();
              }
            }}
            onSignIn={(password) => {
              void handleSignIn(password);
            }}
            onSignUp={(password, confirmPassword) => {
              void handleSignUp(password, confirmPassword);
            }}
            onForgotPassword={() => {
              void handleForgotPassword();
            }}
            onResetPassword={(password, confirmPassword) => {
              void handleResetPassword(password, confirmPassword);
            }}
          />
        </Suspense>
      );
    }

    if (surface === 'news_more') {
      return (
        <Suspense fallback={<LoadingScreen message="Loading…" />}>
          <NewsMorePage
            viewer={bootstrap.viewer}
            supportEmail={supportEmail}
            // replace: the in-page Back arrow substitutes the current
            // history entry instead of pushing "studio" on top of it, so
            // the browser Back button afterwards leaves the loop instead
            // of returning to the page the user just backed out of.
            onBack={() => moveToSurface('studio', true)}
            onOpenLanding={() => moveToSurface('landing')}
          />
        </Suspense>
      );
    }

    if (surface === 'profile') {
      return (
        <Suspense fallback={<LoadingScreen message="Loading profile…" />}>
          <ProfilePage
            key={session.user.id}
            viewer={bootstrap.viewer}
            supportEmail={supportEmail}
            initialProfile={accountProfile}
            initialPrivacyPreferences={bootstrap.privacyPreferences ?? null}
            onBack={() => moveToSurface('studio', true)}
          />
        </Suspense>
      );
    }

    if (surface === 'admin_console' && bootstrap.viewer.canSeeAdminPanel) {
      return (
        <Suspense fallback={<LoadingScreen message="Loading Admin Console…" />}>
          <AdminConsoleWorkspace
            viewer={bootstrap.viewer}
            supportEmail={supportEmail}
            accessToken={session.access_token}
            supabaseClient={supabaseClient}
            onBack={() => moveToSurface('studio', true)}
            onOpenLanding={() => moveToSurface('landing')}
            onSignOut={() => {
              void resetAccessFlow();
            }}
          />
        </Suspense>
      );
    }

    return (
      <StudioRuntime
        viewer={bootstrap.viewer}
        profile={accountProfile}
        onOpenAdminConsole={() => moveToSurface('admin_console')}
        onOpenLanding={() => moveToSurface('landing')}
        onOpenNewsMore={() => moveToSurface('news_more')}
        onOpenProfile={() => moveToSurface('profile')}
        onSignOut={() => {
          void resetAccessFlow();
        }}
      />
    );
  }

  return (
    <Suspense fallback={<LoadingScreen message="Loading…" />}>
      <LandingPage
        mode={accessMode}
        email={email}
        busy={busy}
        authEnabled={Boolean(authConfig?.authEnabled)}
        supportEmail={supportEmail}
        statusMessage={statusMessage}
        protectionMessage={protectionMessage}
        recommendedCredentialTab={lookup?.recommendedFlow === 'sign_up' ? 'sign_up' : 'sign_in'}
        onEmailChange={setEmail}
        onLookupSubmit={handleLookupSubmit}
        onCredentialModeChange={(mode) => setAccessMode(mode)}
        onReset={() => {
          setLookup(null);
          setStatusMessage(null);
          setAccessMode('credentials');
          // Leaving the reset flow must also leave /update-password —
          // otherwise a reload re-derives reset mode forever.
          if (isPasswordRecoveryLocation()) {
            clearRecoveryLocation();
          }
        }}
        onSignIn={(password) => {
          void handleSignIn(password);
        }}
        onSignUp={(password, confirmPassword) => {
          void handleSignUp(password, confirmPassword);
        }}
        onForgotPassword={() => {
          void handleForgotPassword();
        }}
        onResetPassword={(password, confirmPassword) => {
          void handleResetPassword(password, confirmPassword);
        }}
      />
    </Suspense>
  );
}

export default App;
