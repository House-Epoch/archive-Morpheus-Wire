import { useCallback, useEffect, useRef, useState } from 'react';
import { useMorpheusStore } from '../store';
import { useWindowSize } from '../hooks/useWindowSize';
import { DetailPanel } from './DetailPanel';
import { AgentChat } from './AgentChat';
import { PageLoader } from './PageLoader';
import { TimelineBar } from './TimelineBar';
import { WorkerOverlay } from './WorkerOverlay';
import { MobileAgentChat } from './MobileAgentChat';
import { MobileTimelineTray } from './MobileTimelineTray';
import { MobileDetailView } from './MobileDetailView';
import API from '../services/api';
import { desktopService } from '../services/desktop';
import type { WorkspaceSnapshot, WorkerStatus } from '../types';

type WorkspaceLoadState = 'initial' | 'loading' | 'ready' | 'error';

export function ProjectWorkspace() {
  const {
    currentProject,
    mobileView,
    isTimelineTrayOpen,
    workers,
    hydrateWorkspace,
    setWorkers,
    updateProjectStatus,
    updateProjectProgress,
  } = useMorpheusStore();
  const { isMobile } = useWindowSize();
  const projectId = currentProject?.id ?? null;
  const projectStatus = currentProject?.status ?? null;
  const isActiveGeneration =
    workers.some((worker) => worker.status === 'running' || worker.status === 'idle') ||
    ['generating_assets', 'generating_frames', 'generating_video'].includes(projectStatus ?? '');
  const refreshIntervalMs = isActiveGeneration ? 2000 : 15000;

  // Track first-load state per project so we can render a standard
  // PageLoader while the cold-spawn finishes (20-60 s on Railway when
  // the runtime sidecar is spinning up). Subsequent polling refreshes
  // reuse the 'ready' cached UI without flashing back to the loader.
  const [loadState, setLoadState] = useState<WorkspaceLoadState>('initial');
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const lastLoadedProjectIdRef = useRef<string | null>(null);
  const loadAbortRef = useRef<AbortController | null>(null);

  const refreshWorkspace = useCallback(async () => {
    if (!projectId) {
      return;
    }
    const isInitialLoadForProject = lastLoadedProjectIdRef.current !== projectId;
    if (isInitialLoadForProject) {
      setLoadState('loading');
      setLoadError(null);
      setLoadAttempt(0);
    }

    // Retry-with-backoff specifically for the first fetch of a project.
    // The "active runtime may not be selected yet" error fires when the
    // per-project sidecar is still spawning; the backend is healthy but
    // the endpoint transiently returns an incomplete payload. Retrying
    // every 2-4 s for ~1 minute almost always resolves it without
    // surfacing an error to the user.
    //
    // Each attempt is bounded by ATTEMPT_TIMEOUT_MS. Without it, a
    // backend that accepts the request but never responds (Supabase
    // DatabaseConnectionLimit cascades on the sidecar) would leave the
    // PageLoader spinning forever — exactly the "projects never get past
    // opening screen" symptom we saw in prod.
    //
    // 75s ceiling: the sidecar's first workspace GET for a project runs
    // hydrate_project_tree which pulls every non-scaffold asset from
    // Supabase Storage (graph JSONs, shot packets, composites, etc.).
    // On a mid-pipeline project with dozens of assets this legitimately
    // takes 30-45s on a cold Railway replica. The earlier 25s cap was
    // firing before the real response, so every retry timed out and the
    // project would never finish opening.
    const ATTEMPT_TIMEOUT_MS = 75_000;
    const maxAttempts = isInitialLoadForProject ? 4 : 1;
    const controller = new AbortController();
    if (isInitialLoadForProject) {
      loadAbortRef.current?.abort();
      loadAbortRef.current = controller;
    }
    let lastError: unknown = null;

    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      if (controller.signal.aborted) {
        return;
      }
      if (isInitialLoadForProject) {
        setLoadAttempt(attempt + 1);
      }
      const attemptDeadline = new Promise<never>((_, reject) => {
        const timer = window.setTimeout(() => {
          reject(new Error(`Workspace fetch timed out after ${ATTEMPT_TIMEOUT_MS / 1000}s`));
        }, ATTEMPT_TIMEOUT_MS);
        controller.signal.addEventListener('abort', () => {
          window.clearTimeout(timer);
        }, { once: true });
      });
      try {
        const [snapshot, workerState] = await Promise.race([
          Promise.all([
            API.workspace.get(projectId),
            API.workers.getStatus(projectId).catch(() => []),
          ]),
          attemptDeadline,
        ]);
        if (controller.signal.aborted) {
          return;
        }
        hydrateWorkspace({ ...snapshot, workers: workerState });
        lastLoadedProjectIdRef.current = projectId;
        setLoadState('ready');
        setLoadError(null);
        return;
      } catch (error) {
        lastError = error;
        const message = error instanceof Error ? error.message : '';
        const isRetryable =
          isInitialLoadForProject &&
          attempt < maxAttempts - 1 &&
          (message.includes('runtime may not be selected')
            || message.includes('502')
            || message.includes('503')
            || message.includes('504')
            || message.includes('timed out')
            || message.includes('timeout')
            || message.includes('Failed to fetch'));
        if (!isRetryable) {
          break;
        }
        const delayMs = Math.min(2000 + attempt * 400, 5000);
        await new Promise<void>((resolve, reject) => {
          const timer = window.setTimeout(() => {
            controller.signal.removeEventListener('abort', onAbort);
            resolve();
          }, delayMs);
          const onAbort = () => {
            window.clearTimeout(timer);
            reject(new DOMException('aborted', 'AbortError'));
          };
          controller.signal.addEventListener('abort', onAbort, { once: true });
        }).catch(() => {
          // Swallow AbortError — controlled retry cancel, not a failure.
        });
      }
    }

    if (controller.signal.aborted) {
      return;
    }
    console.error('Failed to hydrate workspace:', lastError);

    // Fallback: the runtime sidecar couldn't hydrate the full workspace
    // (commonly a cold-spawn or mid-phase Supabase hydrate stall), but
    // the bridge projects list is served straight from Supabase and still
    // reflects the live backend status/progress. Reconcile just those two
    // fields so the Continue gate and progress bar don't stay frozen on
    // the last successful snapshot.
    try {
      const bridgeList = await desktopService.listProjects({ limit: 100 });
      // Non-initial (polling) refreshes don't register their controller in
      // loadAbortRef, so a project switch won't abort this in-flight call.
      // Re-check that the store's currentProject is still the same project
      // we started fetching for — otherwise the stale status/progress from
      // the bridge list would get written onto the newly-selected project.
      const storeProjectId = useMorpheusStore.getState().currentProject?.id ?? null;
      if (!controller.signal.aborted && storeProjectId === projectId) {
        const liveProject = bridgeList.items.find((item) => item.id === projectId);
        if (liveProject) {
          if (liveProject.status) {
            updateProjectStatus(liveProject.status);
          }
          if (typeof liveProject.progress === 'number') {
            updateProjectProgress(liveProject.progress);
          }
        }
      }
    } catch (fallbackError) {
      console.warn('Bridge projects fallback failed:', fallbackError);
    }

    if (isInitialLoadForProject) {
      setLoadState('error');
      setLoadError(lastError instanceof Error ? lastError.message : 'Unknown error');
    }
  }, [projectId, hydrateWorkspace, updateProjectStatus, updateProjectProgress]);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    API.ws.disconnect();

    void refreshWorkspace();
    API.ws.connect(projectId);
    const offWorkspaceUpdate = API.ws.on<WorkspaceSnapshot>('workspace_update', (snapshot) => {
      if (!cancelled) {
        hydrateWorkspace(snapshot);
      }
    });
    const offWorkerSnapshot = API.ws.on<WorkerStatus[]>('worker_snapshot', (workerState) => {
      if (!cancelled) {
        setWorkers(workerState);
      }
    });
    const offProjectUpdate = API.ws.on('project_update', () => {
      void refreshWorkspace();
    });
    const offWorkerUpdate = API.ws.on('worker_update', () => {
      void refreshWorkspace();
    });
    const offFrameGenerated = API.ws.on('frame_generated', () => {
      void refreshWorkspace();
    });
    const offStoryboardGenerated = API.ws.on('storyboard_generated', () => {
      void refreshWorkspace();
    });
    const offEntityImageGenerated = API.ws.on('entity_image_generated', () => {
      void refreshWorkspace();
    });
    return () => {
      cancelled = true;
      loadAbortRef.current?.abort();
      loadAbortRef.current = null;
      offWorkspaceUpdate();
      offWorkerSnapshot();
      offProjectUpdate();
      offWorkerUpdate();
      offFrameGenerated();
      offStoryboardGenerated();
      offEntityImageGenerated();
      API.ws.disconnect();
    };
  }, [projectId, refreshWorkspace, hydrateWorkspace, setWorkers]);

  useEffect(() => {
    if (!projectId) {
      return;
    }
    const interval = window.setInterval(() => {
      void refreshWorkspace();
    }, refreshIntervalMs);

    return () => {
      window.clearInterval(interval);
    };
  }, [projectId, refreshIntervalMs, refreshWorkspace]);

  if (!currentProject) {
    return (
      <div className="workspace-empty-state">
        <div className="workspace-empty-card glass-panel">
          <span className="workspace-empty-kicker">No project selected</span>
          <h2>Pick a production from the dashboard.</h2>
          <p>The workspace opens once a project is active in the local desktop pipeline.</p>
        </div>
      </div>
    );
  }

  // First load for this project: show the standard loader so the user
  // sees *something* during the cold spawn instead of empty DetailPanel
  // / AgentChat shells.
  if (loadState === 'loading' || loadState === 'initial') {
    const hintLines = [
      'Cold-start can take up to a minute.',
      'Frames and video clips stream from the CDN once ready.',
    ];
    if (loadAttempt > 1) {
      hintLines.unshift(`Retry ${loadAttempt} — runtime still waking up.`);
    }
    return (
      <PageLoader
        kicker="Morpheus"
        title={`Opening ${currentProject.name}`}
        message="Starting the project runtime and hydrating assets from Supabase."
        hintLines={hintLines}
      />
    );
  }

  if (loadState === 'error') {
    return (
      <PageLoader
        variant="error"
        kicker="Morpheus"
        title={`Couldn't open ${currentProject.name}`}
        message={loadError || 'The workspace failed to load. Check your session and try again.'}
        onRetry={() => {
          lastLoadedProjectIdRef.current = null;
          loadAbortRef.current?.abort();
          loadAbortRef.current = null;
          void refreshWorkspace();
        }}
      />
    );
  }

  const showWorkers =
    workers.some((worker) => worker.status === 'running' || worker.status === 'idle') ||
    ['generating_assets', 'generating_frames', 'generating_video'].includes(currentProject.status);

  // Mobile Layout
  if (isMobile) {
    return (
      <div className="project-workspace-mobile" data-testid="project-workspace-mobile">
        {mobileView === 'chat' ? <MobileAgentChat /> : <MobileDetailView />}
        {isTimelineTrayOpen && <MobileTimelineTray />}
        {showWorkers && <WorkerOverlay />}
      </div>
    );
  }

  // Desktop Layout
  return (
    <div className="project-workspace-shell" data-testid="project-workspace-shell">
      <div className="project-workspace" data-testid="project-workspace">
        <div className="workspace-main">
          <DetailPanel />
          <AgentChat />
        </div>
        <TimelineBar />
      </div>
    </div>
  );
}
