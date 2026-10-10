import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import './App.css';
import { useMorpheusStore } from './store';
import { useShallow } from 'zustand/react/shallow';
import { HomeScreen } from './components/HomeScreen';
import { GrainOverlay } from './components/GrainOverlay';
import { LoadingScreen } from './components/LoadingScreen';
import { LocalDesktopWorkspace } from './components/LocalDesktopWorkspace';
import { bridgeService } from './services';
import type { Project } from './types';
import type { AuthViewerState, UserProfile } from './types/auth';
import {
  clearStudioProjectLinkFromLocation,
  planStudioProjectHistoryEntry,
  useStudioProjectHistoryNavigationEpoch,
  useStudioProjectHistorySync,
} from './lib/studioProjectHistory';
import {
  deepLinkProjectView,
  openDeepLinkedProject,
} from './lib/deepLinkProject';
import {
  pendingStudioProjectLinkId,
  reconcileStudioProjectDestination,
  retainStudioProjectLinkAfterAttempt,
} from './lib/studioProjectReconciliation';

function isPlainHistoryState(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isStudioProjectHistoryState(value: unknown): boolean {
  return isPlainHistoryState(value) && value.morpheusStudioView === 'project';
}

function readProjectIdFromLocation(): string | null {
  if (typeof window === 'undefined') {
    return null;
  }
  const url = new URL(window.location.href);
  const projectId = url.searchParams.get('project')?.trim();
  return projectId || null;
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

const ProjectWorkspace = lazy(() =>
  import('./components/ProjectWorkspace').then((m) => ({ default: m.ProjectWorkspace })),
);
const OnboardingWizard = lazy(() =>
  import('./components/OnboardingWizard').then((m) => ({ default: m.OnboardingWizard })),
);

export function StudioRuntime({
  viewer = { allowed: true, email: '', role: 'user' } as unknown as AuthViewerState,
}: {
  viewer?: AuthViewerState;
  profile?: UserProfile | null;
  onOpenAdminConsole?(): void;
  onOpenLanding?(): void;
  onOpenNewsMore?(): void;
  onOpenProfile?(): void;
  onSignOut?(): void;
}) {
  const {
    currentView,
    setCurrentView,
    currentProject,
    selectProject,
    setProjects,
  } = useMorpheusStore(
    useShallow((s) => ({
      currentView: s.currentView,
      setCurrentView: s.setCurrentView,
      currentProject: s.currentProject,
      selectProject: s.selectProject,
      setProjects: s.setProjects,
    })),
  );
  const currentProjectId = currentProject?.id ?? null;
  const currentProjectLocalPath = currentProject?.localPath ?? null;
  const currentProjectStatus = currentProject?.status ?? null;
  const [initialDeepLinkProjectId] = useState(readProjectIdFromLocation);
  const deepLinkProjectIdRef = useRef<string | null>(initialDeepLinkProjectId);
  const deepLinkProjectPendingRef = useRef(Boolean(initialDeepLinkProjectId));
  const { begin: beginHistoryNav } = useStudioProjectHistoryNavigationEpoch();
  const isInitialStudioEntryRef = useRef(true);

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
      expectedProjectId = project?.id ?? null;
      selectProject(project);
    };

    async function reconcileBridgeState() {
      try {
        const [projectPage, backendState] = await Promise.all([
          bridgeService.listProjects({ limit: 16 }),
          bridgeService.getBackendState().catch(() => null),
        ]);
        if (isCancelled()) {
          return;
        }
        if (!projectPage) {
          return;
        }

        const bridgeProjects = projectPage.items;
        const liveProject = useMorpheusStore.getState().currentProject;
        const isTransientOnboardingProject =
          Boolean(currentProjectId && liveProject && currentView === 'onboarding') &&
          ['onboarding', 'draft'].includes(String(currentProjectStatus || '').toLowerCase());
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
          deepLinkProjectPendingRef.current = false;
          deepLinkProjectIdRef.current = null;
        }
        const destination = await reconcileStudioProjectDestination<Project>({
          explicitProjectId: deepLinkId,
          resolveExplicitProject: async (projectId) => {
            let target = reconciledProjects.find((project) => project.id === projectId) ?? null;
            if (!target) {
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
          isCancelled: () => isCancelled(),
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
  ]);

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
      beginHistoryNav();
      const startingRoute = useMorpheusStore.getState();
      const startingLocalPath = startingRoute.currentProject?.localPath ?? null;
      const returnToDirectory = () => {
        selectProject(null);
        setCurrentView('home');
        clearStudioProjectLinkFromLocation();
      };

      if (startingLocalPath) {
        returnToDirectory();
        return;
      }

      if (isStudioProjectHistoryState(event.state)) {
        const targetId =
          isPlainHistoryState(event.state) && typeof event.state.morpheusProjectId === 'string'
            ? event.state.morpheusProjectId
            : null;
        if (!targetId || readProjectIdFromLocation() !== targetId) {
          returnToDirectory();
          return;
        }
      }
    };

    window.addEventListener('popstate', handleProjectHistoryNav);
    return () => window.removeEventListener('popstate', handleProjectHistoryNav);
  }, [beginHistoryNav, selectProject, setCurrentView]);

  return (
    <div className="app">
      <GrainOverlay />
      <main className="main-content">
        {currentView === 'home' && <HomeScreen />}
        {currentView === 'onboarding' && (
          <Suspense fallback={<LoadingScreen message="Loading onboarding…" />}>
            <OnboardingWizard viewerRole={viewer?.role} />
          </Suspense>
        )}
        {currentView === 'project' && (
          <Suspense fallback={<LoadingScreen message="Loading workspace…" />}>
            <ProjectWorkspace />
          </Suspense>
        )}
      </main>
    </div>
  );
}

export default function App() {
  return <LocalDesktopWorkspace />;
}
