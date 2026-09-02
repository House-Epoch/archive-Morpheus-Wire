import { useCallback, useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from 'react';
import { useMorpheusStore } from '../store';
import { useWindowSize } from '../hooks/useWindowSize';
import { DetailPanel } from './DetailPanel';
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
import { projectDisplayName } from '../lib/projectDisplay';
import type { ProjectStatus, TimelineFrame, WorkspaceSnapshot, WorkerStatus } from '../types';
import type { WorkflowGate } from '../lib/pipelineDisplay';
import { DEFAULT_POLLING_STRATEGY, type PollingAction } from '../hooks/useAdaptivePolling';

type WorkspaceLoadState = 'initial' | 'loading' | 'ready' | 'error';

const ACTIVE_REFRESH_INTERVAL_MS = 5000;
const IDLE_REFRESH_INTERVAL_MS = 15000;
const HIDDEN_REFRESH_INTERVAL_MS = 60000;
const WORKSPACE_PROJECT_PAGE_LIMIT = 16;
const WORKSPACE_ATTEMPT_TIMEOUT_MS = 75_000;
const WORKSPACE_FALLBACK_TIMEOUT_MS = 8_000;

/**
 * Derive the current polling action from project status and worker state.
 * This drives action-dependent polling intervals instead of a flat
 * active/idle toggle.
 */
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
  const projectStatus = currentProject?.status ?? null;
  const projectScopes = currentProject?.projectScopes ?? null;
  const hasInFlightWorker = workers.some(
    (worker) => worker.status === 'queued' || worker.status === 'running' || worker.status === 'idle',
  );
  const hasErrorWorker = workers.some((worker) => worker.status === 'error');
  const isGeneratingStatus = ['generating_assets', 'generating_references', 'generating_script', 'generating_frames', 'generating_video', 'generating_export'].includes(
    projectStatus ?? '',
  );
  const isActiveGeneration =
    hasInFlightWorker || (isGeneratingStatus && !hasErrorWorker);
  // A worker has finished but the project is still parked on its generating
  // status: the gate has not opened yet. For script_generation that is the
  // window between the queue row completing and the pod's Story Atom copy
  // showing `stage4_packaged` (the "keep the script wave open until pictures
  // are packaged" rule re-evaluates on every workspace read, and nothing
  // else moves the status). Live 2026-09-01 the button sat on "Scripting in
  // progress" for two minutes after the job completed because the only reads
  // in this window were the 30 s websocket-era poll.
  const gateSettling = isGeneratingStatus && !hasInFlightWorker && !hasErrorWorker;
  const pollingAction = derivePollingAction(projectStatus, hasInFlightWorker, hasErrorWorker);
  const refreshIntervalMs = DEFAULT_POLLING_STRATEGY[pollingAction] ?? (
    isActiveGeneration ? ACTIVE_REFRESH_INTERVAL_MS : IDLE_REFRESH_INTERVAL_MS
  );

  // Track first-load state per project so we can render a standard
  // PageLoader while the cold-spawn finishes (20-60 s on Railway when
  // the runtime sidecar is spinning up). Subsequent polling refreshes
  // reuse the 'ready' cached UI without flashing back to the loader.
  const [loadState, setLoadState] = useState<WorkspaceLoadState>('initial');
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const lastLoadedProjectIdRef = useRef<string | null>(null);
  // Tracks every in-flight refresh so a project switch can abort them
  // all. Prior to audit A1 only the *initial* load registered its
  // controller here, so a polling / WS-triggered refresh for project A
  // could land after the user switched to B and hydrate A's snapshot
  // into B's store. Now every attempt self-registers and cleans up.
  const activeControllersRef = useRef<Set<AbortController>>(new Set());
  // Dedupe concurrent refreshes (B1 audit finding): each full workspace
  // fetch touches 4+ downstream Supabase calls, so a burst of
  // frame_generated events at 2 Hz polling can fan out to a 12×
  // concurrent GET storm with no benefit. When a refresh is in flight,
  // subsequent calls set this flag and the in-flight refresh fires a
  // trailing refresh when it completes.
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
        // The outline authors the world and stops -- the cut chooses shots in
        // stage 3, after the references -- so there is no scene flow to review
        // at this rung. Asking for one describes a pass that has not run.
        content:
          'Your world is ready. Check the story, cast, locations and props on the Outline tab — ask for changes here, or approve it and we will build your references.',
        actions: ['new_seed', 'edit', 'accept'],
      },
	      reference_review: {
	        gate: 'references',
	        content: 'Your reference images are ready. Look them over — ask for changes here, or approve them and we will write the script.',
	        actions: ['edit', 'accept'],
	      },
	      entity_review: {
	        gate: 'entity_review',
	        content: 'Open Cast, Locations or Props to see what your story needs. Drop in any images you already have, then approve and we will make the rest.',
	        actions: ['edit', 'accept'],
	      },
      // A comic runs a different ladder from here down: `pages` replaced beats
      // and frames for the scope, so phase 5 lays the issue out instead of
      // rendering frame images and phase 6 draws pages instead of clips. The
      // shared copy named passes it never runs -- a comic parked at Timeline
      // Approval was told to "review the frame pass" of frames that do not
      // exist. Same scope branch as skeleton_review above.
      script_review: {
        gate: 'script',
        content: showsComicPageStrip(projectScopes)
          ? 'Your script is ready. Read through the scenes and dialogue — ask for changes here, or approve it and we will lay out the pages.'
          : 'Your script is ready. Read through the scenes and dialogue — ask for changes here, or approve it and we will start on the frames.',
        actions: ['edit', 'accept'],
      },
      timeline_review: {
        gate: 'timeline',
        content: showsComicPageStrip(projectScopes)
          ? 'Your page layout is ready. Check the pages and panels — ask for changes here, or approve it and we will draw them.'
          : 'Your frames are ready. Look through them — ask for changes here, or approve them and we will render the video.',
        actions: ['edit', 'accept'],
      },
      video_review: {
        gate: 'video',
        content: showsComicPageStrip(projectScopes)
          ? 'Your pages are drawn. Take a look on the Pages tab — ask for changes here, or approve them and we will package everything up.'
          : 'Your video is rendered. Take a look on the Video tab — ask for changes here, or approve it and we will package everything up.',
        actions: ['edit', 'accept'],
      },
    };
    const checkpoint = checkpointByStatus[projectStatus];
    if (!checkpoint) {
      return;
    }
    const key = `${projectId}:${projectStatus}`;
    if (previous === projectStatus && injectedCheckpointKeysRef.current.has(key)) {
      return;
    }
    injectedCheckpointKeysRef.current.add(key);
    addMessage({
      role: 'system',
      content: checkpoint.content,
      checkpoint: {
        gate: checkpoint.gate,
        actions: checkpoint.actions,
        projectId,
      },
    });
  }, [projectId, projectStatus, projectScopes, addMessage]);

  const refreshWorkspace = useCallback(async () => {
    if (!projectId) {
      return;
    }
    if (refreshInFlightRef.current) {
      // Coalesce the concurrent call. The in-flight handler's finally
      // block will re-invoke after completion if anyone raised this flag.
      refreshPendingRef.current = true;
      return;
    }
    refreshInFlightRef.current = true;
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
    // Supabase Storage (graph JSONs, prompt JSONs, composites, etc.).
    // On a mid-pipeline project with dozens of assets this legitimately
    // takes 30-45s on a cold Railway replica. The earlier 25s cap was
    // firing before the real response, so every retry timed out and the
    // project would never finish opening.
    const maxAttempts = isInitialLoadForProject ? 4 : 1;
    const controller = new AbortController();
    // A1 fix: register every refresh controller, not just initial-load ones,
    // so a project switch aborts in-flight polling / WS-driven refreshes too.
    activeControllersRef.current.add(controller);
    // Guard: bail without committing if the store's currentProject changed
    // mid-flight. Without this, a late snapshot for project A can land after
    // the user switched to project B and hydrate A's data under B's id.
    const isStillTargetProject = () =>
      useMorpheusStore.getState().currentProject?.id === projectId;
    let lastError: unknown = null;

    try {
      for (let attempt = 0; attempt < maxAttempts; attempt++) {
        if (controller.signal.aborted) {
          return;
        }
        if (isInitialLoadForProject) {
          setLoadAttempt(attempt + 1);
        }
        // Hoist the timer ref so we can clear it in `finally` after the race
        // settles. Previously the timer was only cleared on abort — on the
        // happy path (fetch wins the race) the setTimeout kept running for
        // the full ATTEMPT_TIMEOUT_MS and eventually fired `reject()` into
        // the void on an already-settled promise, leaking the timer + its
        // closure scope for every successful workspace load.
        const requestController = new AbortController();
        const abortRequest = () => requestController.abort();
        controller.signal.addEventListener('abort', abortRequest, { once: true });
        let deadlineTimer: number | undefined;
        const attemptDeadline = new Promise<never>((_, reject) => {
          deadlineTimer = window.setTimeout(() => {
            reject(new Error(`Workspace fetch timed out after ${WORKSPACE_ATTEMPT_TIMEOUT_MS / 1000}s`));
            // Promise.race alone leaves the losing fetch alive. Abort both
            // requests so a timed-out hydrate cannot retain a connection or
            // settle into a later project after the error UI is visible.
            requestController.abort();
          }, WORKSPACE_ATTEMPT_TIMEOUT_MS);
        });
        try {
          const snapshot = await Promise.race([
            API.workspace.get(projectId, requestController.signal),
            attemptDeadline,
          ]);
          if (controller.signal.aborted || !isStillTargetProject()) {
            return;
          }
          // The workspace contract already carries the authoritative worker
          // payload. A second /workers request duplicated the same Supabase
          // reads and, worse, made the entire boot wait for a nonessential
          // status poll after the workspace itself was ready. WebSocket and
          // post-hydrate polling keep workers fresh from here.
          const workerState = snapshot.workers || [];
          hydrateWorkspace({ ...snapshot, workers: workerState });
          lastLoadedProjectIdRef.current = projectId;
          setLoadState('ready');
          setLoadError(null);
          return;
        } catch (error) {
          lastError = error;
          const message = error instanceof Error ? error.message : '';
          // Deliberately NOT retrying on our own ATTEMPT_TIMEOUT_MS timeout
          // (message is "...timed out after Ns"): that timeout is already
          // 75s, so retrying it up to maxAttempts (4) times compounds to a
          // 5-minute worst case before the user ever sees an error -- this
          // is the "opening the studio often fails, takes 1-4 minutes"
          // symptom. 502/503/"Failed to fetch" are genuinely cheap to
          // retry (the server responds fast either way). A gateway 504 is
          // not: it is emitted only after the proxy consumed its own full
          // server-side budget, so retrying it would recreate the same
          // multi-minute failure as retrying the client deadline.
          const isRetryable =
            isInitialLoadForProject &&
            attempt < maxAttempts - 1 &&
            (message.includes('runtime may not be selected')
              || message.includes('502')
              || message.includes('503')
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
        } finally {
          // Clear the deadline timer on every exit path (success, retry, or
          // hard error) so the setTimeout doesn't keep firing for the full
          // ATTEMPT_TIMEOUT_MS after the race already settled.
          if (deadlineTimer !== undefined) {
            window.clearTimeout(deadlineTimer);
            deadlineTimer = undefined;
          }
          controller.signal.removeEventListener('abort', abortRequest);
        }
      }

      if (controller.signal.aborted) {
        return;
      }
      console.error('Failed to hydrate workspace:', lastError);

      // A failed first hydrate must release the full-screen loader before any
      // best-effort reconciliation work. The bridge fallback is useful for
      // status and 404 ownership checks, but it is a separate network request
      // and must never hold the user's recoverable Retry surface hostage.
      let initialErrorSurfaced = false;
      if (
        isInitialLoadForProject
        && !isProjectNotFoundError(lastError)
        && isStillTargetProject()
      ) {
        const message = showFullErrorToast('Could not open workspace', lastError, {
          fallback: 'This project would not open. Refresh and try again.',
          id: `workspace-open:${projectId}`,
        });
        setLoadState('error');
        setLoadError(message);
        initialErrorSurfaced = true;
      }

      // Fallback: the runtime sidecar couldn't hydrate the full workspace
      // (commonly a cold-spawn or mid-phase Supabase hydrate stall), but
      // the bridge projects list is served straight from Supabase and still
      // reflects the live backend status/progress. Reconcile just those two
      // fields so the Continue gate and progress bar don't stay frozen on
      // the last successful snapshot.
      let liveProjectFound = false;
      const fallbackController = new AbortController();
      const abortFallback = () => fallbackController.abort();
      controller.signal.addEventListener('abort', abortFallback, { once: true });
      const fallbackTimer = window.setTimeout(
        () => fallbackController.abort(),
        WORKSPACE_FALLBACK_TIMEOUT_MS,
      );
      try {
        const bridgeList = await bridgeService.listProjects({
          limit: WORKSPACE_PROJECT_PAGE_LIMIT,
          signal: fallbackController.signal,
        });
        if (!controller.signal.aborted && isStillTargetProject()) {
          const liveProject = bridgeList.items.find((item) => item.id === projectId);
          liveProjectFound = Boolean(liveProject);
          if (liveProject) {
            if (liveProject.status) {
              updateProjectStatus(projectId, liveProject.status);
            }
            if (typeof liveProject.progress === 'number') {
              updateProjectProgress(projectId, liveProject.progress);
            }
          }
        }
      } catch (fallbackError) {
        console.warn('Bridge projects fallback failed:', fallbackError);
      } finally {
        window.clearTimeout(fallbackTimer);
        controller.signal.removeEventListener('abort', abortFallback);
      }

      if (
        isInitialLoadForProject &&
        isProjectNotFoundError(lastError) &&
        !liveProjectFound &&
        isStillTargetProject()
      ) {
        const message = showFullErrorToast(
          'Could not open workspace',
          'This project is not available on your account. Taking you back to your projects.',
          {
            id: `workspace-open:${projectId}`,
          },
        );
        setLoadState('error');
        setLoadError(message);
        // Stop the WebSocket service's own reconnect loop against this
        // now-confirmed-dead project id explicitly, rather than waiting for
        // the projectId-keyed effect below to unwind on next render. That
        // effect's cleanup does call API.ws.disconnect() (same call), but
        // only once React actually processes the projectId change -- in the
        // meantime the socket keeps retrying this id with its own escalating
        // backoff (807ms up to ~13s, then a 30s slow-retry loop with no
        // upper bound), which is the WebSocket noise/reconnect-storm half of
        // the "opening the studio often fails" symptom. Disconnect is
        // idempotent (WebSocketService.disconnect() checks its own state),
        // so calling it here and again from the effect cleanup is safe.
        API.ws.disconnect();
        selectProject(null);
        setCurrentView('home');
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
      // If this refresh was aborted (project switch cleanup), a *different*
      // refresh now owns `refreshInFlightRef` / `refreshPendingRef`, because
      // the effect cleanup resets them and the new project's initial load
      // sets `refreshInFlightRef.current = true`. Our underlying fetch is
      // not plumbed with this controller's signal, so we still hit this
      // block after the abort — clearing the shared flags here would stomp
      // on the new owner's dedup state and re-open exactly the fan-out
      // storm B1 closed (Devin Review BUG_...c06b8e1f...0001, PR #6).
      if (!controller.signal.aborted) {
        refreshInFlightRef.current = false;
        // Trailing-edge: if anyone requested a refresh while we were busy,
        // honour it now on a microtask so the store has committed first.
        if (
          refreshPendingRef.current
          && lastLoadedProjectIdRef.current === projectId
          && isStillTargetProject()
        ) {
          refreshPendingRef.current = false;
          queueMicrotask(() => {
            void refreshWorkspaceRef.current?.();
          });
        } else {
          refreshPendingRef.current = false;
        }
      }
    }
  }, [
    projectId,
    hydrateWorkspace,
    updateProjectStatus,
    updateProjectProgress,
    selectProject,
    setCurrentView,
  ]);

  // refreshWorkspaceRef lets the in-flight handler's trailing-edge branch
  // call through to the latest callback without taking a closure on the
  // one that started the call (avoids stale-closure replays after project
  // switch when the callback identity changes).
  const refreshWorkspaceRef = useRef<typeof refreshWorkspace | null>(null);
  useEffect(() => {
    refreshWorkspaceRef.current = refreshWorkspace;
  }, [refreshWorkspace]);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    // Capture the ref set identity so the cleanup function clears/aborts
    // the same collection that the in-flight refreshes registered against
    // (the ref won't change across renders, but satisfying the linter
    // also protects against accidental re-assignment in future edits).
    const controllers = activeControllersRef.current;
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
    // The websocket already sends `workspace_update` with the full
    // authoritative snapshot. Using these delta events to trigger a
    // second full GET was the main source of refresh storms in prod.
    const offConnected = API.ws.on('connected', () => {
      wsConnectedRef.current = true;
    });
    const offDisconnected = API.ws.on('disconnected', () => {
      wsConnectedRef.current = false;
    });
    const offProjectUpdate = API.ws.on<{ id?: string; status?: string; progress?: number }>('project_update', (project) => {
      if (cancelled || !project) {
        return;
      }
      const id = project.id || projectId;
      if (!id) return;
      if (
        typeof project.status === 'string' &&
        PROJECT_STATUSES.includes(project.status as ProjectStatus)
      ) {
        updateProjectStatus(id, project.status as ProjectStatus);
      }
      if (typeof project.progress === 'number') {
        updateProjectProgress(id, project.progress);
      }
    });
    const offWorkerUpdate = API.ws.on<WorkerStatus>('worker_update', (worker) => {
      if (cancelled || !worker?.id) {
        return;
      }
      updateWorkerStatus(worker.id, worker);
    });
    const offEntityImage = API.ws.on<{ entityId: string; imageUrl: string }>('entity_image_generated', (asset) => {
      if (!cancelled && asset?.entityId && asset.imageUrl) {
        uploadEntityImage(asset.entityId, asset.imageUrl);
      }
    });
    const offFrameImage = API.ws.on<{ frameId: string; imageUrl: string }>('frame_generated', (asset) => {
      if (!cancelled && asset?.frameId && asset.imageUrl) {
        updateFrameImage(asset.frameId, asset.imageUrl, asset.imageUrl);
      }
    });
    return () => {
      cancelled = true;
      wsConnectedRef.current = false;
      // A1 fix: abort every in-flight refresh (initial load AND polling /
      // WS-driven) so their snapshots cannot land after project switch.
      for (const controller of controllers) {
        controller.abort();
      }
      controllers.clear();
      // B1 fix: drop any pending trailing-edge refresh for the leaving project.
      refreshInFlightRef.current = false;
      refreshPendingRef.current = false;
      offWorkspaceUpdate();
      offWorkerSnapshot();
      offConnected();
      offDisconnected();
      offProjectUpdate();
      offWorkerUpdate();
      offEntityImage();
      offFrameImage();
      API.ws.disconnect();
    };
  }, [projectId, refreshWorkspace, hydrateWorkspace, setWorkers, updateFrameImage, updateProjectProgress, updateProjectStatus, updateWorkerStatus, uploadEntityImage]);

  // C3 audit finding: `refreshIntervalMs` is derived from `workers[].status`,
  // which mutates on every `worker_update` event (~multiple Hz during a
  // generation). Listing it as an effect dep tore down and rebuilt the
  // `setInterval` on every worker tick, so the 2 s poller never actually
  // reached its period. Read the interval from a ref inside the callback
  // so the polling cadence is stable regardless of worker churn.
  const refreshIntervalRef = useRef<number>(refreshIntervalMs);
  useEffect(() => {
    refreshIntervalRef.current = refreshIntervalMs;
  }, [refreshIntervalMs]);
  // A worker completion is the moment the gate can open, so read the gate
  // the moment it lands. The websocket delivers the completed row within
  // its 2 s worker cadence, but nothing turned that into a workspace read:
  // the status stayed on the wave until the next 30 s poll, or longer when
  // the sidecar's own snapshot had not caught up. One immediate read here;
  // the settle cadence below keeps reading until the status actually moves.
  const previousInFlightRef = useRef<boolean>(hasInFlightWorker);
  useEffect(() => {
    const previous = previousInFlightRef.current;
    previousInFlightRef.current = hasInFlightWorker;
    if (!projectId || loadState !== 'ready') return;
    if (previous && !hasInFlightWorker) {
      void refreshWorkspaceRef.current?.();
    }
  }, [projectId, loadState, hasInFlightWorker]);

  useEffect(() => {
    // Polling is refresh-only. Starting it during the first hydrate means its
    // ticks are coalesced as a pending refresh; after a timeout that pending
    // call used to reset the error surface straight back to the loader.
    // Initial load and explicit retry are owned by the effect above/button.
    if (!projectId || loadState !== 'ready') {
      return;
    }
    let cancelledPoll = false;
    let timer: number | undefined;
    const nextDelay = () => {
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') {
        return Math.max(refreshIntervalRef.current, HIDDEN_REFRESH_INTERVAL_MS);
      }
      // The socket only pushes the sidecar's snapshot, and the gate opens on
      // whichever pod first sees the packaged graph. While a finished worker
      // is waiting on its gate, keep the stage cadence instead of the 30 s
      // socket-era interval so the settle is seconds, not minutes.
      if (wsConnectedRef.current && !gateSettling) {
        return 30000;
      }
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
      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
    };
    // `gateSettling` flips once per worker completion and once per gate open,
    // not per worker tick, so re-arming the timer on it keeps the C3 cadence
    // guarantee while letting the settle interval apply at once.
  }, [projectId, loadState, gateSettling]);

  // Per-frame QC spinner: while workers are active, poll the structured
  // frame_qc_status events (emitted by the Phase 5 worker around each QC
  // pass) and mirror the latest state per frame onto the timeline cards.
  useEffect(() => {
    if (!projectId) {
      return;
    }
    let cancelledQc = false;
    let qcInFlight = false;
    const tick = async (finalPass: boolean) => {
      if (qcInFlight) return;
      qcInFlight = true;
      try {
        const response = await API.workers.getEvents(projectId, {
          event: 'frame_qc_status',
          limit: 60,
        });
        if (cancelledQc || !response.supported) return;
        const latest = new Map<string, string>();
        for (const item of response.items || []) {
          // items arrive newest-first; keep only the latest status per frame
          const frameId = item.item_id || '';
          if (frameId && !latest.has(frameId)) {
            latest.set(frameId, item.message || '');
          }
        }
        latest.forEach((status, frameId) => {
          // On the final pass (workers just went idle) a frame whose last
          // polled status is still 'running' can never receive its terminal
          // event — clear it so the spinner can't get stuck.
          const resolved = finalPass && status === 'running' ? undefined : status || undefined;
          updateFrameQcStatus(frameId, resolved as TimelineFrame['qcStatus']);
        });
      } catch {
        // Best-effort UI feedback — never surface polling errors.
      } finally {
        qcInFlight = false;
      }
    };
    if (!hasInFlightWorker) {
      // Workers just went idle: one last fetch picks up terminal events that
      // landed between polls, then any leftover 'running' is cleared above.
      void tick(true);
      return () => {
        cancelledQc = true;
      };
    }
    void tick(false);
    const qcTimer = window.setInterval(() => {
      // Same visibility gate as the workspace poller above — a
      // backgrounded tab during a long render was issuing a request
      // every 4s for QC badges nobody is looking at.
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') {
        return;
      }
      void tick(false);
    }, 4000);
    return () => {
      cancelledQc = true;
      window.clearInterval(qcTimer);
    };
  }, [projectId, hasInFlightWorker, updateFrameQcStatus]);

  const leaveToProjectDirectory = () => {
    // Cancel the open. Do not history.back() — that reopens whichever
    // project is sitting under this one on the stack.
    for (const controller of activeControllersRef.current) {
      controller.abort();
    }
    activeControllersRef.current.clear();
    refreshInFlightRef.current = false;
    refreshPendingRef.current = false;
    API.ws.disconnect();
    selectProject(null);
    setCurrentView('home');
    if (bridgeService.isAvailable()) {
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
          for (const controller of activeControllersRef.current) {
            controller.abort();
          }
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
  const workspaceHydrateMessage =
    loadAttempt > 1
      ? `Still opening ${displayName}.`
      : 'Getting your project ready.';
  const showLegacyTakeover = Boolean(currentProject?.legacyTakeoverAvailable);
  const startLegacyTakeover = async () => {
    if (!currentProject?.id) return;
    try {
      await API.skeleton.generate(currentProject.id);
      const snapshot = await API.workspace.get(currentProject.id);
      hydrateWorkspace(snapshot);
    } catch (error) {
      showFullErrorToast('Could not start Story Atom takeover.', error);
    }
  };
  const legacyTakeoverBanner = showLegacyTakeover ? (
    <div className="legacy-takeover-banner" data-testid="legacy-takeover-banner" role="status">
      <p>
        This project is a sealed v5 snapshot — readable, not writable. Start a free Story Atom
        outline to take it over. You will not be charged.
      </p>
      <button type="button" className="legacy-takeover-banner-action" onClick={() => void startLegacyTakeover()}>
        Start free takeover
      </button>
    </div>
  ) : null;

  // Hold the full-bleed brand splash until the first workspace snapshot
  // hydrates. Mounting DetailPanel/AgentChat/TimelineBar mid-hydrate showed
  // empty (or previous-project) panels behind a small "Opening…" banner —
  // the loader now owns the whole transition and carries that status text.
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

  // Mobile Layout.
  //
  // WorkerOverlay used to float here whenever anything was running. It is an
  // engineering panel — worker counts, artifact tallies, correlation ids,
  // trace ids, a JSON event log with Grafana deep links — and on a phone it
  // covered the work while repeating what the nav's progress button already
  // says. Progress lives in one place now; the overlay stays a desktop
  // diagnostic.
  if (isMobile) {
    return (
      <div className="project-workspace-mobile" data-testid="project-workspace-mobile">
        {legacyTakeoverBanner}
        {mobileView === 'chat' ? <MobileAgentChat /> : <MobileDetailView />}
        {isTimelineTrayOpen && (
          showsComicPageStrip(currentProject?.projectScopes)
            ? <ComicPageStrip />
            : <MobileTimelineTray />
        )}
      </div>
    );
  }

  // Desktop Layout
  return (
    <div className="project-workspace-shell" data-testid="project-workspace-shell">
      {legacyTakeoverBanner}
      <div className={`project-workspace ${isTimelineCollapsed ? 'timeline-collapsed' : ''}`.trim()} data-testid="project-workspace">
        <div
          className="workspace-main workspace-main-resizable"
          style={{ '--workspace-detail-pct': `${workspaceSplit}%` } as CSSProperties}
        >
          <DetailPanel />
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
        {/* A comic has no clips and no durations to lay out, so its timeline
            is the page strip rather than the video one. */}
        {showsComicPageStrip(currentProject?.projectScopes) ? <ComicPageStrip /> : <TimelineBar />}
      </div>
    </div>
  );
}
