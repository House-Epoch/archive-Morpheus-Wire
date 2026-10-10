import { useCallback, useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from 'react';
import { useMorpheusStore } from '../store';
import { useWindowSize } from '../hooks/useWindowSize';
import { StudioJourneyPanel } from './StudioJourneyPanel';
import { AgentChat } from './AgentChat';
import { PageLoader } from './PageLoader';
import { TimelineBar } from './TimelineBar';
import { ComicPageStrip } from './ComicPageStrip';
import { MobileAgentChat } from './MobileAgentChat';
import { MobileTimelineTray } from './MobileTimelineTray';
import { MobileDetailView } from './MobileDetailView';
import API from '../services/api';
import { bridgeService } from '../services/bridge';
import { showFullErrorToast } from '../lib/errorToast';
import { showsComicPageStrip } from '../lib/projectScopes';
import { clearStudioProjectLinkFromLocation } from '../lib/studioProjectHistory';
import { projectDisplayName } from '../lib/projectDisplay';
import { applyProgressiveRunEvent, emptyProgressiveRun, normalizeProgressiveRunEvent, type ProgressiveRunProjection } from '../lib/progressiveRun';
import { ProgressiveCostSummary } from './ProgressiveCostSummary';
import { ProgressiveRunActivity } from './ProgressiveRunActivity';
import type { ProjectStatus, TimelineFrame, WorkspaceSnapshot, WorkerStatus } from '../types';
import type { WorkflowGate } from '../lib/pipelineDisplay';
import { DEFAULT_POLLING_STRATEGY, type PollingAction } from '../hooks/useAdaptivePolling';
import { LocalOutlinePanel } from './LocalOutlinePanel';
import { LocalAuthoringPanel } from './LocalAuthoringPanel';

type WorkspaceLoadState = 'initial' | 'loading' | 'ready' | 'error';

const ACTIVE_REFRESH_INTERVAL_MS = 5000;
const IDLE_REFRESH_INTERVAL_MS = 15000;
const HIDDEN_REFRESH_INTERVAL_MS = 60000;
const WORKSPACE_PROJECT_PAGE_LIMIT = 16;
const WORKSPACE_ATTEMPT_TIMEOUT_MS = 75_000;
const WORKSPACE_FALLBACK_TIMEOUT_MS = 8_000;

function derivePollingAction(
  projectStatus: ProjectStatus | null,
  hasInFlightWorker: boolean,
  hasErrorWorker: boolean,
): PollingAction {
  if (typeof document !== 'undefined' && document.hidden) return 'hidden';
  if (!projectStatus) return 'idle';

  const REVIEW_SET = new Set<string>([
    'skeleton_review', 'entity_review', 'reference_review', 'script_review', 'timeline_review',
    'video_review',
  ]);
  if (REVIEW_SET.has(projectStatus)) return 'review';

  if (hasInFlightWorker || !hasErrorWorker) {
    switch (projectStatus) {
      case 'generating_assets': return 'generating_assets';
      case 'generating_references': return 'generating_references';
      case 'generating_script': return 'generating_script';
      case 'generating_frames': return 'generating_frames';
      case 'generating_video': return 'generating_video';
      case 'generating_export': return 'generating_export';
    }
  }

  return 'idle';
}

const PROJECT_STATUSES: readonly ProjectStatus[] = [
  'draft',
  'onboarding',
  'skeleton_review',
  'generating_assets',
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
] as const;

const REVIEW_STATUSES = new Set<ProjectStatus>([
  'skeleton_review',
  'entity_review',
  'reference_review',
  'script_review',
  'timeline_review',
  'video_review',
]);

function isProjectNotFoundError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error || '');
  return /project not found|http 404/i.test(message);
}

export function ProjectWorkspace() {
  const {
    currentProject,
    mobileView,
    isTimelineTrayOpen,
    isTimelineCollapsed,
    workers,
    hydrateWorkspace,
    setWorkers,
    updateWorkerStatus,
    updateProjectStatus,
    updateProjectProgress,
    uploadEntityImage,
    updateFrameImage,
    addMessage,
    selectProject,
    setCurrentView,
    updateFrameQcStatus,
  } = useMorpheusStore();
  const { isMobile } = useWindowSize();
  const [workspaceSplit, setWorkspaceSplit] = useState(64);
  const [progressiveRun, setProgressiveRun] = useState<ProgressiveRunProjection>(emptyProgressiveRun);
  const [localOutlineActive, setLocalOutlineActive] = useState(false);
  const workspaceResizeActive = useRef(false);

  const resizeWorkspaceFromPointer = useCallback((event: ReactPointerEvent<HTMLDivElement>) => {
    if (!workspaceResizeActive.current) return;
    const host = event.currentTarget.parentElement;
    if (!host) return;
    const bounds = host.getBoundingClientRect();
    const requested = ((event.clientX - bounds.left) / bounds.width) * 100;
    const minLeft = Math.min(52, (420 / bounds.width) * 100);
    const maxLeft = Math.max(58, 100 - (300 / bounds.width) * 100);
    setWorkspaceSplit(Math.max(minLeft, Math.min(maxLeft, requested)));
  }, []);
  const projectId = currentProject?.id ?? null;
  const localPath = currentProject?.localPath ?? null;
  const projectLocationKey = JSON.stringify([projectId, localPath]);
  const projectStatus = currentProject?.status ?? null;
  const projectScopes = currentProject?.projectScopes ?? null;
  const hasInFlightWorker = workers.some(
    (worker) => worker.status === 'queued' || worker.status === 'running' || worker.status === 'idle',
  );
  const hasErrorWorker = workers.some((worker) => worker.status === 'error');
  const isGeneratingStatus = ['generating_assets', 'generating_references', 'generating_script', 'generating_frames', 'generating_video', 'generating_export'].includes(
    projectStatus ?? '',
  );
  const isActiveGeneration = hasInFlightWorker || (isGeneratingStatus && !hasErrorWorker);
  const gateSettling = isGeneratingStatus && !hasInFlightWorker && !hasErrorWorker;
  const pollingAction = derivePollingAction(projectStatus, hasInFlightWorker, hasErrorWorker);
  const refreshIntervalMs = localPath && localOutlineActive ? 900 : DEFAULT_POLLING_STRATEGY[pollingAction] ?? (
    isActiveGeneration ? ACTIVE_REFRESH_INTERVAL_MS : IDLE_REFRESH_INTERVAL_MS
  );

  const [loadState, setLoadState] = useState<WorkspaceLoadState>('initial');
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const lastLoadedProjectIdRef = useRef<string | null>(null);
  const activeControllersRef = useRef<Set<AbortController>>(new Set());
  const refreshInFlightRef = useRef<boolean>(false);
  const refreshPendingRef = useRef<boolean>(false);
  const wsConnectedRef = useRef<boolean>(false);
  const previousCheckpointStatusRef = useRef<ProjectStatus | null>(null);
  const injectedCheckpointKeysRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    if (!projectId || !projectStatus) {
      previousCheckpointStatusRef.current = projectStatus;
      return;
    }

    const previous = previousCheckpointStatusRef.current;
    previousCheckpointStatusRef.current = projectStatus;
    if (previous && previous !== projectStatus && REVIEW_STATUSES.has(previous)) {
      injectedCheckpointKeysRef.current.delete(`${projectId}:${previous}`);
    }
    const checkpointByStatus: Partial<Record<ProjectStatus, {
      gate: Extract<WorkflowGate, 'skeleton' | 'entity_review' | 'references' | 'script' | 'timeline' | 'video'>;
      content: string;
      actions: Array<'new_seed' | 'edit' | 'accept'>;
    }>> = {
      skeleton_review: {
        gate: 'skeleton',
        content: 'Your project is ready to review. Read the story in Project and explore Characters, Locations and Props in World. Ask for changes here, or continue when it looks right.',
        actions: ['new_seed', 'edit', 'accept'],
      },
      reference_review: {
        gate: 'references',
        content: 'Your World images are ready. Look them over, ask for changes here, or continue and we will refine the project script.',
        actions: ['edit', 'accept'],
      },
      entity_review: {
        gate: 'entity_review',
        content: 'Open World to see your Characters, Locations and Props. Add any images you already have, then continue and we will create the rest.',
        actions: ['edit', 'accept'],
      },
      script_review: {
        gate: 'script',
        content: showsComicPageStrip(projectScopes)
          ? 'Your project script is ready. Read through the dialogue, ask for changes here, or continue and we will lay out the pages.'
          : 'Your project script is ready. Read through the dialogue, ask for changes here, or continue and we will start the frames.',
        actions: ['edit', 'accept'],
      },
      timeline_review: {
        gate: 'timeline',
        content: showsComicPageStrip(projectScopes)
          ? 'Your page layout is ready. Check the pages and panels, ask for changes here, or continue and we will draw them.'
          : 'Your frames are ready. Look through them, ask for changes here, or continue and we will render the video.',
        actions: ['edit', 'accept'],
      },
      video_review: {
        gate: 'video',
        content: showsComicPageStrip(projectScopes)
          ? 'Your pages are drawn. Take a look on Pages, ask for changes here, or continue and we will package everything.'
          : 'Your video is rendered. Take a look on Video, ask for changes here, or continue and we will package everything.',
        actions: ['edit', 'accept'],
      },
    };
    const checkpoint = checkpointByStatus[projectStatus];
    if (!checkpoint) return;
    const key = `${projectId}:${projectStatus}`;
    if (previous === projectStatus && injectedCheckpointKeysRef.current.has(key)) return;
    injectedCheckpointKeysRef.current.add(key);
    addMessage({
      role: 'system',
      content: checkpoint.content,
      checkpoint: { gate: checkpoint.gate, actions: checkpoint.actions, projectId },
    });
  }, [projectId, projectStatus, projectScopes, addMessage]);

  const refreshWorkspace = useCallback(async () => {
    if (!projectId) return;
    if (refreshInFlightRef.current) {
      refreshPendingRef.current = true;
      return;
    }
    refreshInFlightRef.current = true;
    const isInitialLoadForProject = lastLoadedProjectIdRef.current !== projectLocationKey;
    if (isInitialLoadForProject) {
      setLoadState('loading');
      setLoadError(null);
      setLoadAttempt(0);
    }

    const maxAttempts = isInitialLoadForProject ? 4 : 1;
    const controller = new AbortController();
    activeControllersRef.current.add(controller);
    const isStillTargetProject = () => {
      const selected = useMorpheusStore.getState().currentProject;
      return selected?.id === projectId && (selected.localPath ?? null) === localPath;
    };
    let lastError: unknown = null;

    try {
      for (let attempt = 0; attempt < maxAttempts; attempt++) {
        if (controller.signal.aborted) return;
        if (isInitialLoadForProject) setLoadAttempt(attempt + 1);
        const requestController = new AbortController();
        const abortRequest = () => requestController.abort();
        controller.signal.addEventListener('abort', abortRequest, { once: true });
        let deadlineTimer: number | undefined;
        const attemptDeadline = new Promise<never>((_, reject) => {
          deadlineTimer = window.setTimeout(() => {
            reject(new Error(`Workspace fetch timed out after ${WORKSPACE_ATTEMPT_TIMEOUT_MS / 1000}s`));
            requestController.abort();
          }, WORKSPACE_ATTEMPT_TIMEOUT_MS);
        });
        try {
          const request: Promise<WorkspaceSnapshot> = localPath
            ? (window.electronAPI
                ? window.electronAPI.getWorkspaceSnapshot(localPath)
                : Promise.reject(new Error('Open this local project in Electron.')))
            : API.workspace.get(projectId, requestController.signal);
          const snapshot: WorkspaceSnapshot = await Promise.race([request, attemptDeadline]);
          if (controller.signal.aborted || !isStillTargetProject()) return;
          if (!snapshot?.project || snapshot.project.id !== projectId) {
            throw new Error('Workspace identity does not match the selected project.');
          }
          const workerState = snapshot.workers || [];
          hydrateWorkspace({ ...snapshot, project: localPath ? { ...snapshot.project, localPath } : snapshot.project, workers: workerState });
          lastLoadedProjectIdRef.current = projectLocationKey;
          setLoadState('ready');
          setLoadError(null);
          return;
        } catch (error) {
          lastError = error;
          const message = error instanceof Error ? error.message : '';
          const isRetryable = isInitialLoadForProject && attempt < maxAttempts - 1 && (
            message.includes('runtime may not be selected')
            || message.includes('502')
            || message.includes('503')
            || message.includes('Failed to fetch')
          );
          if (!isRetryable) break;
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
          }).catch(() => undefined);
        } finally {
          if (deadlineTimer !== undefined) window.clearTimeout(deadlineTimer);
          controller.signal.removeEventListener('abort', abortRequest);
        }
      }

      if (controller.signal.aborted) return;
      console.error('Failed to hydrate workspace:', lastError);

      let initialErrorSurfaced = false;
      if (isInitialLoadForProject && !isProjectNotFoundError(lastError) && isStillTargetProject()) {
        const message = showFullErrorToast('Could not open workspace', lastError, {
          fallback: 'This project would not open. Refresh and try again.',
          id: `workspace-open:${projectId}`,
        });
        setLoadState('error');
        setLoadError(message);
        initialErrorSurfaced = true;
      }

      // A failed local read never reconciles its state from a cloud listing.
      if (localPath) {
        if (isStillTargetProject() && !initialErrorSurfaced) {
          const message = showFullErrorToast('Could not read local workspace', lastError, {
            fallback: 'The local project could not be read. Its existing files were preserved.',
            id: 'workspace-local:' + projectId,
          });
          setLoadState('error');
          setLoadError(message);
        }
        return;
      }

      let liveProjectFound = false;
      const fallbackController = new AbortController();
      const abortFallback = () => fallbackController.abort();
      controller.signal.addEventListener('abort', abortFallback, { once: true });
      const fallbackTimer = window.setTimeout(() => fallbackController.abort(), WORKSPACE_FALLBACK_TIMEOUT_MS);
      try {
        const bridgeList = await bridgeService.listProjects({ limit: WORKSPACE_PROJECT_PAGE_LIMIT, signal: fallbackController.signal });
        if (!controller.signal.aborted && isStillTargetProject()) {
          const liveProject = bridgeList.items.find((item) => item.id === projectId);
          liveProjectFound = Boolean(liveProject);
          if (liveProject) {
            if (liveProject.status) updateProjectStatus(projectId, liveProject.status);
            if (typeof liveProject.progress === 'number') updateProjectProgress(projectId, liveProject.progress);
          }
        }
      } catch (fallbackError) {
        console.warn('Bridge projects fallback failed:', fallbackError);
      } finally {
        window.clearTimeout(fallbackTimer);
        controller.signal.removeEventListener('abort', abortFallback);
      }

      if (isInitialLoadForProject && isProjectNotFoundError(lastError) && !liveProjectFound && isStillTargetProject()) {
        const message = showFullErrorToast(
          'Could not open workspace',
          'This project is not available on your account. Taking you back to your projects.',
          { id: `workspace-open:${projectId}` },
        );
        setLoadState('error');
        setLoadError(message);
        API.ws.disconnect();
        selectProject(null);
        setCurrentView('home');
        clearStudioProjectLinkFromLocation();
        return;
      }

      if (isInitialLoadForProject && !initialErrorSurfaced && isStillTargetProject()) {
        const message = showFullErrorToast('Could not open workspace', lastError, {
          fallback: 'This project would not open. Refresh and try again.',
          id: `workspace-open:${projectId}`,
        });
        setLoadState('error');
        setLoadError(message);
      }
    } finally {
      activeControllersRef.current.delete(controller);
      if (!controller.signal.aborted) {
        refreshInFlightRef.current = false;
        if (refreshPendingRef.current && lastLoadedProjectIdRef.current === projectLocationKey && isStillTargetProject()) {
          refreshPendingRef.current = false;
          queueMicrotask(() => void refreshWorkspaceRef.current?.());
        } else {
          refreshPendingRef.current = false;
        }
      }
    }
  }, [projectId, localPath, projectLocationKey, hydrateWorkspace, updateProjectStatus, updateProjectProgress, selectProject, setCurrentView]);

  const refreshWorkspaceRef = useRef<typeof refreshWorkspace | null>(null);
  useEffect(() => {
    refreshWorkspaceRef.current = refreshWorkspace;
  }, [refreshWorkspace]);

  useEffect(() => {
    if (!localPath) {
      setLocalOutlineActive(false);
      return;
    }
    const onRunState = (event: Event) => {
      const detail = (event as CustomEvent<{ active?: boolean }>).detail;
      setLocalOutlineActive(Boolean(detail?.active));
      if (detail?.active) void refreshWorkspaceRef.current?.();
    };
    const onAcceptedChange = () => void refreshWorkspaceRef.current?.();
    window.addEventListener('morpheus:local-outline-run-state', onRunState);
    window.addEventListener('morpheus:local-outline-accepted-change', onAcceptedChange);
    return () => {
      window.removeEventListener('morpheus:local-outline-run-state', onRunState);
      window.removeEventListener('morpheus:local-outline-accepted-change', onAcceptedChange);
    };
  }, [localPath]);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    const controllers = activeControllersRef.current;
    API.ws.disconnect();
    setProgressiveRun(emptyProgressiveRun());

    void refreshWorkspace();
    if (localPath) {
      wsConnectedRef.current = false;
      return () => {
        cancelled = true;
        for (const controller of controllers) controller.abort();
        controllers.clear();
        refreshInFlightRef.current = false;
        refreshPendingRef.current = false;
        API.ws.disconnect();
      };
    }
    const isSocketTarget = () => {
      const selected = useMorpheusStore.getState().currentProject;
      return selected?.id === projectId && !selected.localPath;
    };
    API.ws.connect(projectId);
    const offWorkspaceUpdate = API.ws.on<WorkspaceSnapshot>('workspace_update', (snapshot) => {
      if (!cancelled && isSocketTarget() && snapshot?.project?.id === projectId) hydrateWorkspace(snapshot);
    });
    const offWorkerSnapshot = API.ws.on<WorkerStatus[]>('worker_snapshot', (workerState) => {
      if (!cancelled && isSocketTarget()) setWorkers(workerState);
    });
    const offConnected = API.ws.on('connected', () => { wsConnectedRef.current = true; });
    const offDisconnected = API.ws.on('disconnected', () => { wsConnectedRef.current = false; });
    const offProjectUpdate = API.ws.on<{ id?: string; status?: string; progress?: number }>('project_update', (project) => {
      if (cancelled || !isSocketTarget() || !project || (project.id && project.id !== projectId)) return;
      const id = project.id || projectId;
      if (!id) return;
      if (typeof project.status === 'string' && PROJECT_STATUSES.includes(project.status as ProjectStatus)) {
        updateProjectStatus(id, project.status as ProjectStatus);
      }
      if (typeof project.progress === 'number') updateProjectProgress(id, project.progress);
    });
    const offWorkerUpdate = API.ws.on<WorkerStatus>('worker_update', (worker) => {
      if (!cancelled && isSocketTarget() && worker?.id) updateWorkerStatus(worker.id, worker);
    });
    const offWorkerComplete = API.ws.on('worker_complete', () => {
      if (cancelled || !isSocketTarget()) return;
      // Settlement is authoritative only after the worker completion path.
      // This refresh is a prompt reconciliation hint, not a charge.
      window.dispatchEvent(new Event('morpheus:economy-refresh'));
      window.dispatchEvent(new Event('morpheus:pipeline-refresh'));
    });
    const offEntityImage = API.ws.on<{ entityId: string; imageUrl: string }>('entity_image_generated', (asset) => {
      if (!cancelled && isSocketTarget() && asset?.entityId && asset.imageUrl) uploadEntityImage(asset.entityId, asset.imageUrl);
      if (!cancelled && isSocketTarget()) window.dispatchEvent(new Event('morpheus:pipeline-refresh'));
    });
    const offFrameImage = API.ws.on<{ frameId: string; imageUrl: string }>('frame_generated', (asset) => {
      if (!cancelled && isSocketTarget() && asset?.frameId && asset.imageUrl) updateFrameImage(asset.frameId, asset.imageUrl, asset.imageUrl);
      if (!cancelled && isSocketTarget()) window.dispatchEvent(new Event('morpheus:pipeline-refresh'));
    });
    const offProgressiveEvent = API.ws.on<Record<string, unknown>>('progressive_run_event', (raw) => {
      const event = normalizeProgressiveRunEvent(raw || {});
      if (!cancelled && isSocketTarget() && event) {
        setProgressiveRun((current) => applyProgressiveRunEvent(current, event));
      }
    });
    return () => {
      cancelled = true;
      wsConnectedRef.current = false;
      for (const controller of controllers) controller.abort();
      controllers.clear();
      refreshInFlightRef.current = false;
      refreshPendingRef.current = false;
      offWorkspaceUpdate();
      offWorkerSnapshot();
      offConnected();
      offDisconnected();
      offProjectUpdate();
      offWorkerUpdate();
      offWorkerComplete();
      offEntityImage();
      offFrameImage();
      offProgressiveEvent();
      API.ws.disconnect();
    };
  }, [projectId, localPath, refreshWorkspace, hydrateWorkspace, setWorkers, updateFrameImage, updateProjectProgress, updateProjectStatus, updateWorkerStatus, uploadEntityImage]);

  const refreshIntervalRef = useRef<number>(refreshIntervalMs);
  useEffect(() => {
    refreshIntervalRef.current = refreshIntervalMs;
  }, [refreshIntervalMs]);

  const previousInFlightRef = useRef<boolean>(hasInFlightWorker);
  useEffect(() => {
    const previous = previousInFlightRef.current;
    previousInFlightRef.current = hasInFlightWorker;
    if (!projectId || loadState !== 'ready') return;
    if (previous && !hasInFlightWorker) void refreshWorkspaceRef.current?.();
  }, [projectId, loadState, hasInFlightWorker]);

  useEffect(() => {
    if (!projectId || loadState !== 'ready') return;
    let cancelledPoll = false;
    let timer: number | undefined;
    const nextDelay = () => {
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') {
        return Math.max(refreshIntervalRef.current, HIDDEN_REFRESH_INTERVAL_MS);
      }
      // WebSocket snapshots remain authoritative, but active Story Atom/media
      // work also gets the adaptive refresh cadence so completed wave output
      // becomes visible promptly even when no workspace_update is emitted for
      // that exact checkpoint. Idle connected workspaces can keep the old 30s
      // reconciliation cadence.
      if (wsConnectedRef.current && !gateSettling && !isActiveGeneration) return 30000;
      return refreshIntervalRef.current;
    };
    const tick = () => {
      if (cancelledPoll) return;
      void refreshWorkspaceRef.current?.();
      timer = window.setTimeout(tick, nextDelay());
    };
    timer = window.setTimeout(tick, nextDelay());
    return () => {
      cancelledPoll = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [projectId, loadState, gateSettling, isActiveGeneration, localOutlineActive, refreshIntervalMs]);

  useEffect(() => {
    if (!projectId || localPath) return;
    let cancelledQc = false;
    let qcInFlight = false;
    const tick = async (finalPass: boolean) => {
      if (qcInFlight) return;
      qcInFlight = true;
      try {
        const response = await API.workers.getEvents(projectId, { event: 'frame_qc_status', limit: 60 });
        if (cancelledQc || !response.supported) return;
        const latest = new Map<string, string>();
        for (const item of response.items || []) {
          const frameId = item.item_id || '';
          if (frameId && !latest.has(frameId)) latest.set(frameId, item.message || '');
        }
        latest.forEach((status, frameId) => {
          const resolved = finalPass && status === 'running' ? undefined : status || undefined;
          updateFrameQcStatus(frameId, resolved as TimelineFrame['qcStatus']);
        });
      } catch {
        // Best-effort UI feedback only.
      } finally {
        qcInFlight = false;
      }
    };
    if (!hasInFlightWorker) {
      void tick(true);
      return () => { cancelledQc = true; };
    }
    void tick(false);
    const qcTimer = window.setInterval(() => {
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return;
      void tick(false);
    }, 4000);
    return () => {
      cancelledQc = true;
      window.clearInterval(qcTimer);
    };
  }, [projectId, localPath, hasInFlightWorker, updateFrameQcStatus]);

  const leaveToProjectDirectory = () => {
    for (const controller of activeControllersRef.current) controller.abort();
    activeControllersRef.current.clear();
    refreshInFlightRef.current = false;
    refreshPendingRef.current = false;
    API.ws.disconnect();
    selectProject(null);
    setCurrentView('home');
    clearStudioProjectLinkFromLocation();
    if (!localPath && bridgeService.isAvailable()) {
      void bridgeService.returnToProjects().catch((error) => {
        console.warn('Background returnToProjects failed (non-fatal):', error);
      });
    }
  };

  if (!currentProject) {
    return (
      <div className="workspace-empty-state">
        <div className="workspace-empty-card glass-panel">
          <span className="workspace-empty-kicker">Nothing open</span>
          <h2>Pick a project to get started.</h2>
          <p>Choose one from your projects and it will open here.</p>
        </div>
      </div>
    );
  }

  if (loadState === 'error') {
    return (
      <PageLoader
        variant="error"
        kicker="Morpheus"
        title={`Couldn't open ${projectDisplayName(currentProject)}`}
        message={loadError || 'This project would not open. Refresh and try again.'}
        onRetry={() => {
          lastLoadedProjectIdRef.current = null;
          for (const controller of activeControllersRef.current) controller.abort();
          activeControllersRef.current.clear();
          refreshInFlightRef.current = false;
          refreshPendingRef.current = false;
          void refreshWorkspace();
        }}
        onBack={leaveToProjectDirectory}
      />
    );
  }

  const isWorkspaceHydrating = loadState === 'loading' || loadState === 'initial';
  const displayName = projectDisplayName(currentProject);
  const workspaceHydrateMessage = loadAttempt > 1 ? `Still opening ${displayName}.` : 'Getting your project ready.';

  if (isWorkspaceHydrating) {
    return (
      <PageLoader
        kicker="Morpheus"
        title={`Opening ${displayName}`}
        message={workspaceHydrateMessage}
        onBack={leaveToProjectDirectory}
      />
    );
  }

  if (isMobile) {
    if (localPath) return <div className="project-workspace-mobile local-project-workspace-mobile" data-testid="project-workspace-mobile">
      <LocalOutlinePanel projectDir={localPath} />
      <LocalAuthoringPanel key={localPath} projectDir={localPath} />
      <MobileDetailView />
    </div>;
    return (
      <div className="project-workspace-mobile" data-testid="project-workspace-mobile">
        {mobileView === 'chat' ? <MobileAgentChat /> : <MobileDetailView />}
        {isTimelineTrayOpen && (
          showsComicPageStrip(currentProject?.projectScopes)
            ? <ComicPageStrip />
            : <MobileTimelineTray />
        )}
      </div>
    );
  }

  return (
    <div className="project-workspace-shell" data-testid="project-workspace-shell">
      {localPath && <LocalOutlinePanel projectDir={localPath} />}
      {localPath && <LocalAuthoringPanel key={localPath} projectDir={localPath} />}
      <div className={`project-workspace ${isTimelineCollapsed ? 'timeline-collapsed' : ''}`.trim()} data-testid="project-workspace">
        <div className="workspace-progressive-status">
          <ProgressiveRunActivity projection={progressiveRun} />
          <ProgressiveCostSummary projection={progressiveRun} />
        </div>
        <div
          className="workspace-main workspace-main-resizable"
          style={{ '--workspace-detail-pct': `${workspaceSplit}%` } as CSSProperties}
        >
          <StudioJourneyPanel />
          <div
            className="workspace-splitter"
            role="separator"
            aria-label="Resize media and Morpheus panels"
            aria-orientation="vertical"
            aria-valuemin={38}
            aria-valuemax={76}
            aria-valuenow={Math.round(workspaceSplit)}
            tabIndex={0}
            onPointerDown={(event) => {
              workspaceResizeActive.current = true;
              event.currentTarget.setPointerCapture(event.pointerId);
            }}
            onPointerMove={resizeWorkspaceFromPointer}
            onPointerUp={(event) => {
              workspaceResizeActive.current = false;
              event.currentTarget.releasePointerCapture(event.pointerId);
            }}
            onPointerCancel={() => { workspaceResizeActive.current = false; }}
            onKeyDown={(event) => {
              if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
              event.preventDefault();
              setWorkspaceSplit((value) => Math.max(38, Math.min(76, value + (event.key === 'ArrowRight' ? 2 : -2))));
            }}
          >
            <span aria-hidden="true" />
          </div>
          <AgentChat />
        </div>
        {showsComicPageStrip(currentProject?.projectScopes) ? <ComicPageStrip /> : <TimelineBar />}
      </div>
    </div>
  );
}
