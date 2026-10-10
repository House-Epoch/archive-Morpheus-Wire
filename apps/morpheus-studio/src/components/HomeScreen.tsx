import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import { useMorpheusStore } from '../store';
import {
  ArrowRight,
  ArrowUpDown,
  Clock3,
  ImagePlus,
  Link as LinkIcon,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
  FolderOpen,
  Sparkles,
  Zap,
} from 'lucide-react';
import { ConversationalIntakeModal } from './ConversationalIntakeModal';
import { LocalAdaptersModal } from './LocalAdaptersModal';
import { HowItWorksModal } from './HowItWorksModal';
import { ProjectShareModal } from './ProjectShareModal';
import { HomeNewsStrip } from './HomeNewsStrip';
import { LoadingScreen } from './LoadingScreen';
import { MediaImage } from './MediaImage';
import { bridgeService } from '../services';
import { withBridgeAccessToken } from '../services/bridge';
import type { Project } from '../types';
import { statusLabelForScopes } from '../lib/pipelineDisplay';
import { projectDisplayName } from '../lib/projectDisplay';
import { projectPipelineAttention } from '../lib/projectPipelineState';
import { clearStudioProjectLinkFromLocation } from '../lib/studioProjectHistory';
import {
  enqueueProjectDeletes,
  pendingProjectDeleteIds,
  subscribeProjectDeletes,
  type ProjectDeleteOutcome,
} from '../lib/projectDeleteQueue';
import { useOverlayLock } from '../hooks/useOverlayLock';
import { isMetadataRevision, mergeProjectMetadata, mergeProjectListMetadata } from '../lib/projectMetadata';
import {
  pendingProjectRename, isProjectRenameRunning, renameProject, retryProjectRename, reconcileProjectRename, reviewProjectRename,
  subscribeProjectRenames, type ObservedProjectMetadata, type PendingProjectRename,
} from '../services/projectRename';

const HOME_SPLASH_MIN_DURATION_MS = 3500;
const HOME_SPLASH_SESSION_KEY = 'morpheus-home-splash-seen';
const HOME_ACTION_ERROR_SESSION_KEY = 'morpheus-home-action-error';
const LAST_OPENED_PROJECT_KEY = 'morpheus-last-opened-project-id';
const RECENT_PROJECT_LIMIT = 4;
const HOME_PROJECT_REFRESH_VISIBLE_MS = 20000;
const HOME_PROJECT_REFRESH_HIDDEN_MS = 60000;
const HOME_PROJECT_PAGE_LIMIT = 16;
export type ProjectSortOption = 'updated' | 'newest' | 'oldest' | 'alphabetical' | 'alphabetical_desc';

function getStoredProjectId(key: string): string | null {
  if (typeof window === 'undefined') {
    return null;
  }
  try {
    return window.localStorage.getItem(key);
  } catch {
    // Storage blocked — these run in useState initializers, so a throw
    // here would take down the whole home surface via the root boundary.
    return null;
  }
}

function consumeSessionValue(key: string): string | null {
  if (typeof window === 'undefined') {
    return null;
  }
  try {
    const value = window.sessionStorage.getItem(key);
    if (value) {
      window.sessionStorage.removeItem(key);
    }
    return value;
  } catch {
    return null;
  }
}

// Map ProjectStatus → broad pipeline stage (0..8) so the project-card
// glow ring can change color as a project progresses. Stages map to
// the six approval gates plus setup and generation transitions:
//   0  draft / onboarding
//   1  skeleton_review
//   2  generating_assets
//   3  entity_review
//   4  generating_references / reference_review
//   5  generating_script / script_review
//   6  generating_frames / timeline_review
//   7  generating_video / video_review / generating_export
//   8  complete
function projectPhaseStage(status: string): number {
  switch (status) {
    case 'draft':
    case 'onboarding':
      return 0;
    case 'skeleton_review':
      return 1;
    case 'generating_assets':
      return 2;
    case 'entity_review':
      return 3;
    case 'generating_references':
    case 'reference_review':
      return 4;
    case 'generating_script':
    case 'script_review':
      return 5;
    case 'generating_frames':
    case 'timeline_review':
      return 6;
    case 'generating_video':
    case 'video_review':
    case 'generating_export':
      return 7;
    case 'complete':
      return 8;
    default:
      return 0;
  }
}

function recoverableProjectCoverUrl(project: Project): string {
  const updatedAt = new Date(project.updatedAt).getTime();
  const cacheHint = Number.isFinite(updatedAt) && updatedAt > 0 ? String(updatedAt) : 'eligible';
  return `/bridge/projects/${encodeURIComponent(project.id)}/cover?v=${encodeURIComponent(cacheHint)}`;
}

function projectTime(value: Date | string | null | undefined): number {
  const time = value ? new Date(value).getTime() : 0;
  return Number.isFinite(time) ? time : 0;
}

function ProjectCoverPlaceholder({ projectName, className = '' }: { projectName: string; className?: string }) {
  return (
    <div
      className={['directory-project-cover-placeholder', className].filter(Boolean).join(' ')}
      role="img"
      aria-label={`${projectName} cover art coming soon`}
    >
      <div className="directory-project-cover-placeholder-inner">
        <span>Cover art</span>
        <strong>Coming soon</strong>
      </div>
    </div>
  );
}

export function HomeScreen({ localOnly = false }: { localOnly?: boolean } = {}) {
  const localMode = localOnly || bridgeService.isLocalMode();
  const { projects, selectProject, setCurrentView, currentProject } = useMorpheusStore();
  const [showNewProjectModal, setShowNewProjectModal] = useState(false);
  const [showIntakeModal, setShowIntakeModal] = useState(false);
  const [showHowItWorks, setShowHowItWorks] = useState(false);

  // Help-menu trigger lives in Navigation; it dispatches this custom
  // event to open the modal here without prop-drilling through App.
  useEffect(() => {
    const handler = () => setShowHowItWorks(true);
    window.addEventListener('morpheus:show-how-it-works', handler);
    return () => window.removeEventListener('morpheus:show-how-it-works', handler);
  }, []);
  const [newProjectName, setNewProjectName] = useState('');
  const [newProjectSource, setNewProjectSource] = useState('');
  const createRequestIdRef = useRef<string | null>(null);
  // Seeded from the persisted store list, which still holds anything the
  // background queue is currently deleting — a directory reopened mid-sweep
  // would otherwise paint the cards the operator just cleared.
  const [displayProjects, setDisplayProjects] = useState<Project[]>(() => {
    const deleting = pendingProjectDeleteIds();
    return deleting.length === 0
      ? projects
      : projects.filter((project) => !deleting.includes(project.id));
  });
  const [isInitialProjectListLoading, setIsInitialProjectListLoading] = useState(() =>
    bridgeService.isAvailable(),
  );
  const [projectListPage, setProjectListPage] = useState(0);
  const [projectListTotal, setProjectListTotal] = useState(projects.length);
  const [isProjectPageLoading, setIsProjectPageLoading] = useState(false);
  const [projectSort, setProjectSort] = useState<ProjectSortOption>('updated');
  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearchQuery, setDebouncedSearchQuery] = useState('');

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearchQuery(searchQuery.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  const [recentOpenedProjects, setRecentOpenedProjects] = useState<Project[]>([]);
  const [actionError, setActionError] = useState<string | null>(() =>
    consumeSessionValue(HOME_ACTION_ERROR_SESSION_KEY),
  );
  const [isLocalFileMode, setIsLocalFileMode] = useState<boolean>(() => Boolean(bridgeService.isLocalMode?.()));
  const [isCreatingProject, setIsCreatingProject] = useState(false);
  const [openingProjectId, setOpeningProjectId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null);
  // Deletes run behind the directory (lib/projectDeleteQueue), so this mirrors
  // the queue rather than owning it: the ids survive this component being
  // unmounted and remounted mid-sweep, which happens the moment the operator
  // opens a project instead of watching the cascade finish.
  const [deletingProjectIds, setDeletingProjectIds] = useState<string[]>(() =>
    pendingProjectDeleteIds(),
  );
  // Mirrored into a ref as well, because the refresh poll reads it from inside
  // a long-lived effect that must not restart every time the set changes.
  const deletingProjectIdsRef = useRef<string[]>(deletingProjectIds);
  // Ids the operator has confirmed. They stay hidden even after the
  // background DELETE settles, so a list refresh cannot put the card back
  // while the purge job is still wiping storage.
  const hiddenProjectIdsRef = useRef<Set<string>>(new Set());
  const hydrateProjectsRef = useRef<(surfaceErrors: boolean) => Promise<void>>(
    async () => undefined,
  );
  useEffect(() => {
    return subscribeProjectDeletes((ids) => {
      deletingProjectIdsRef.current = ids;
      setDeletingProjectIds(ids);
    });
  }, []);
  // Manage mode + per-card menu state. When manage mode is on, every
  // card gets an action menu overlay (edit / delete / share / upload
  // cover) instead of the bare click-to-open behaviour.
  const [isManageMode, setIsManageMode] = useState(false);
  // Multi-select in manage mode: checked project ids persist across
  // pagination pages so a sweep can collect cards from several pages
  // before one bulk delete.
  const [selectedProjectIds, setSelectedProjectIds] = useState<Set<string>>(new Set());
  const [showBulkDeleteConfirm, setShowBulkDeleteConfirm] = useState(false);
  // These three render straight into the page rather than through a shared
  // dialog component, so nothing was registering them and the nav's exit
  // controls stayed live behind them — the very thing the guard exists to
  // stop. Flagged by review after the first ten modals were wired up.
  useOverlayLock('new-project', showNewProjectModal);
  useOverlayLock('conversational-intake', showIntakeModal);
  useOverlayLock('delete-project', Boolean(deleteTarget));
  useOverlayLock('bulk-delete-projects', showBulkDeleteConfirm);
  const [showAdaptersModal, setShowAdaptersModal] = useState(false);
  useOverlayLock('local-adapters', showAdaptersModal);
  const [renamingProjectId, setRenamingProjectId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const [renameSupersedesCommandId, setRenameSupersedesCommandId] = useState<string | undefined>();
  const renameSubmitting = useRef(new Set<string>());
  const [, setRenameStateVersion] = useState(0);
  useEffect(() => subscribeProjectRenames(() => setRenameStateVersion(value => value + 1)), []);
  const [uploadingCoverId, setUploadingCoverId] = useState<string | null>(null);
  const [regeneratingCoverId, setRegeneratingCoverId] = useState<string | null>(null);
  const [coverDragOverId, setCoverDragOverId] = useState<string | null>(null);
  const [coverCacheBusters, setCoverCacheBusters] = useState<Record<string, number>>({});
  const [coverImageFailedIds, setCoverImageFailedIds] = useState<Record<string, boolean>>({});
  // Project whose share modal (observer view links) is open.
  const [shareTarget, setShareTarget] = useState<Project | null>(null);

  const patchListedProject = useCallback((projectId: string, patch: Partial<Project>) => {
    const apply = (list: Project[]) =>
      list.map((project) => (project.id === projectId && !project.localPath
        ? mergeProjectMetadata(project, { ...project, ...patch }) : project));
    setDisplayProjects(apply);
    setRecentOpenedProjects(apply);
    useMorpheusStore.setState((state) => ({
      projects: apply(state.projects),
      currentProject:
        state.currentProject?.id === projectId && !state.currentProject.localPath
          ? mergeProjectMetadata(state.currentProject, { ...state.currentProject, ...patch })
          : state.currentProject,
    }));
  }, []);

  const applyConfirmedRename = useCallback((metadata: ObservedProjectMetadata) => {
    patchListedProject(metadata.id, { name: metadata.name, metadataRevision: metadata.metadataRevision,
      updatedAt: metadata.updatedAt });
  }, [patchListedProject]);

  const handleRenameProject = useCallback((project: Project) => {
    if (project.localPath) { toast.error('Local project editing is not available in this build.'); return; }
    if (renameSubmitting.current.has(project.id)) return;
    const draft = renameDraft.replace(/^ +| +$/g, '');
    const supersedesCommandId = renameSupersedesCommandId;
    setRenameSupersedesCommandId(undefined);
    setRenamingProjectId(null);
    setRenameDraft('');
    if (!draft || project.name === draft) return;
    renameSubmitting.current.add(project.id);
    // Keep the observed name until a verified command result arrives. The
    // saved proposal remains separate and survives uncertain transport outcomes.
    void Promise.resolve().then(() => renameProject(project, draft, supersedesCommandId)).then(applyConfirmedRename)
      .catch(error => toast.error('Rename needs attention', {
        description: error instanceof Error ? error.message : 'Check the saved rename before trying again.',
      })).finally(() => renameSubmitting.current.delete(project.id));
  }, [applyConfirmedRename, renameDraft, renameSupersedesCommandId]);

  const handleRenameRecovery = useCallback(async (project: Project) => {
    if (project.localPath) return;
    try {
      const pending = pendingProjectRename(project.id);
      if (!pending) return;
      if (pending.phase === 'conflict' || pending.phase === 'rejected') {
        const reviewed = await reviewProjectRename(project.id);
        applyConfirmedRename({ id: reviewed.project.id, name: reviewed.project.name,
          metadataRevision: reviewed.project.metadataRevision!, updatedAt: reviewed.project.updatedAt });
        setRenameDraft(reviewed.draft);
        setRenameSupersedesCommandId(reviewed.supersedesCommandId);
        setRenamingProjectId(project.id);
        return; // Review never submits or silently rebases the old command.
      }
      const metadata = pending.phase === 'retry'
        ? await retryProjectRename(project.id)
        : await reconcileProjectRename(project.id);
      if (metadata) applyConfirmedRename(metadata);
      else toast.info('No accepted rename was found. Retry will use the saved command.');
    } catch (error) {
      toast.error('Rename needs attention', {
        description: error instanceof Error ? error.message : 'Keep the saved rename for recovery.',
      });
    }
  }, [applyConfirmedRename]);

  const applyCoverResult = useCallback(
    (projectId: string, result: { coverImageUrl?: string | null; coverSummary?: string | null }) => {
      const bustedAt = Date.now();
      setCoverCacheBusters((prev) => ({ ...prev, [projectId]: bustedAt }));
      setCoverImageFailedIds((prev) => ({ ...prev, [projectId]: false }));
      patchListedProject(projectId, {
        coverImageUrl: result.coverImageUrl || undefined,
        coverSummary: result.coverSummary ?? undefined,
      });
    },
    [patchListedProject],
  );

  const handleRegenerateCover = useCallback(async (project: Project) => {
    if (project.localPath) { toast.error('Local cover generation is not available in this build.'); return; }
    const projectId = project.id;
    if (regeneratingCoverId === projectId || uploadingCoverId === projectId) return;
    setActionError(null);
    setRegeneratingCoverId(projectId);
    const previous =
      displayProjects.find((project) => project.id === projectId) ??
      recentOpenedProjects.find((project) => project.id === projectId);
    const previousUrl = previous?.coverImageUrl ?? null;
    try {
      const result = await bridgeService.regenerateProjectCover(projectId);
      const queued = result.generationStatus === 'queued' || (result.accepted && !result.applied);
      if (!queued) {
        applyCoverResult(projectId, result);
        return;
      }
      const deadline = Date.now() + 180_000;
      while (Date.now() < deadline) {
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
        const latest = await bridgeService.getProject(projectId);
        if (!latest) continue;
        const status = String(latest.coverGenerationStatus || '');
        if (status === 'queued') continue;
        const urlChanged = Boolean(latest.coverImageUrl && latest.coverImageUrl !== previousUrl);
        if (
          urlChanged ||
          status === 'generated' ||
          status === 'generated_with_warning' ||
          status === 'regenerate_fallback' ||
          status === 'error'
        ) {
          applyCoverResult(projectId, latest);
          return;
        }
      }
      toast('Cover is still rendering', {
        description: 'It will refresh on the card when the job finishes.',
      });
    } catch (err) {
      console.error('cover regenerate failed:', err);
      // The gateway refuses cover generation until reference media exists and
      // explains why (409). Show that reason instead of a generic failure —
      // "progress the project further" is actionable, "could not regenerate"
      // just looks broken.
      const detail = err instanceof Error ? err.message.trim() : '';
      setActionError(detail || 'Could not make a new cover. Try again.');
    } finally {
      setRegeneratingCoverId((current) => (current === projectId ? null : current));
    }
  }, [
    applyCoverResult,
    displayProjects,
    recentOpenedProjects,
    regeneratingCoverId,
    uploadingCoverId,
  ]);

  const handleShareProject = useCallback((project: Project) => {
    if (project.localPath) { toast.error('Sharing a local project is not available in this build.'); return; }
    // Opens the share modal: mint/copy/revoke observer view links. The old
    // behaviour (copying a bare /?project=<id> deep link) is gone — that URL
    // only worked for the owner; view links work for anyone.
    setShareTarget(project);
  }, []);

  const handleCoverUpload = useCallback(
    async (project: Project, file: File) => {
      if (project.localPath) { toast.error('Local cover editing is not available in this build.'); return; }
      const projectId = project.id;
      if (!file.type.startsWith('image/')) {
        setActionError('Pick an image file for the cover.');
        return;
      }
      setActionError(null);
      setUploadingCoverId(projectId);
      try {
        const result = await bridgeService.uploadProjectCover(projectId, file);
        const bustedAt = Date.now();
        setCoverCacheBusters((prev) => ({ ...prev, [projectId]: bustedAt }));
        setCoverImageFailedIds((prev) => ({ ...prev, [projectId]: false }));
        // Bust the cover image cache for this project so the new one
        // shows up immediately.
        setDisplayProjects((prev) =>
          prev.map((p) =>
            p.id === projectId
              ? {
                  ...p,
                  coverImageUrl: result.coverImageUrl || p.coverImageUrl,
                  coverSummary: result.coverSummary ?? p.coverSummary,
                }
              : p,
          ),
        );
      } catch (err) {
        console.error('cover upload failed:', err);
        setActionError('Could not upload that cover. Try again.');
      } finally {
        setUploadingCoverId(null);
        setCoverDragOverId(null);
      }
    },
    [],
  );
  const [lastOpenedProjectId, setLastOpenedProjectId] = useState<string | null>(() =>
    getStoredProjectId(LAST_OPENED_PROJECT_KEY),
  );
  const [showSplash, setShowSplash] = useState(() => {
    if (typeof window === 'undefined') {
      return false;
    }
    try {
      return window.sessionStorage.getItem(HOME_SPLASH_SESSION_KEY) !== '1';
    } catch {
      return false;
    }
  });
  const [isSplashFading, setIsSplashFading] = useState(false);

  const rememberProject = (project: Project) => {
    const openedAt = new Date();
    const projectWithOpenedAt = { ...project, lastOpenedAt: openedAt };
    setRecentOpenedProjects((prev) => [
      projectWithOpenedAt,
      ...prev.filter((item) => item.id !== project.id),
    ].slice(0, RECENT_PROJECT_LIMIT + 2));
    setLastOpenedProjectId(project.id);
    if (typeof window !== 'undefined') {
      try {
        window.localStorage.setItem(LAST_OPENED_PROJECT_KEY, project.id);
      } catch {
        // Best-effort recency marker — storage may be blocked or full.
      }
    }
  };

  const openCreateProjectModal = () => {
    setActionError(null);
    setShowNewProjectModal(true);
  };

  const restoreHomeWithError = (message: string) => {
    if (typeof window !== 'undefined') {
      try {
        window.sessionStorage.setItem(HOME_ACTION_ERROR_SESSION_KEY, message);
      } catch {
        // setActionError below still surfaces the message this session.
      }
    }
    setActionError(message);
    selectProject(null);
    setCurrentView('home');
    clearStudioProjectLinkFromLocation();
  };

  // The store `projects` array gets a new identity on every setProjects
  // (bridge reconciliation, WS updates). Keeping it in the effect deps tore
  // the poll down and fired an immediate unscheduled refetch each time —
  // read it through a ref instead so only page changes restart the poll.
  const projectsRef = useRef(projects);
  useEffect(() => {
    projectsRef.current = projects;
  }, [projects]);

  useEffect(() => {
    let cancelled = false;
    let refreshTimer: number | undefined;

    // A delete that is still cascading is still listed by the server, so a
    // refresh landing mid-delete would put the card the operator just removed
    // straight back on screen. Hide the in-flight ids until the queue settles
    // — on failure the delete's own restore path re-lists them.
    const withoutPendingDeletes = (items: Project[]) => {
      const deleting = deletingProjectIdsRef.current;
      const hidden = hiddenProjectIdsRef.current;
      if (deleting.length === 0 && hidden.size === 0) {
        return items;
      }
      return items.filter(
        (project) => !deleting.includes(project.id) && !hidden.has(project.id),
      );
    };

    async function hydrateProjects(_surfaceErrors: boolean) {
      if (!bridgeService.isAvailable()) {
        if (!cancelled) {
          setDisplayProjects(withoutPendingDeletes(projectsRef.current));
          setProjectListTotal(projectsRef.current.length);
          setRecentOpenedProjects([]);
          setIsInitialProjectListLoading(false);
          setIsProjectPageLoading(false);
        }
        return;
      }
      try {
        const [page, recentPage] = await Promise.all([
          bridgeService.listProjects({
            limit: HOME_PROJECT_PAGE_LIMIT,
            offset: projectListPage * HOME_PROJECT_PAGE_LIMIT,
            sort: projectSort,
            q: debouncedSearchQuery || undefined,
          }),
          bridgeService.listProjects({
            limit: RECENT_PROJECT_LIMIT + 2,
            offset: 0,
            sort: 'last_opened',
          }),
        ]);
        if (!cancelled) {
          setIsLocalFileMode(Boolean(bridgeService.isLocalMode?.()));
          setDisplayProjects(previous => mergeProjectListMetadata(previous, withoutPendingDeletes(page.items)));
          setProjectListTotal(page.total);
          const recentCandidates = withoutPendingDeletes(recentPage.items);
          // Older projects predate the durable last_opened_at column. The
          // gateway has already ordered those rows by updatedAt as a stable
          // fallback; filtering them here made the entire Recent panel blank
          // until a user happened to reopen one through this exact client.
          const explicitlyOpened = recentCandidates.filter(
            (project) => project.lastOpenedAt,
          );
          const recents = explicitlyOpened.length > 0
            ? explicitlyOpened
            : recentCandidates.slice(0, RECENT_PROJECT_LIMIT);
          setRecentOpenedProjects(previous => mergeProjectListMetadata(previous, recents));
          // Take the headline card from the server's ordering too, not from
          // localStorage. `last_opened_at` is stamped by the select route
          // (mark_opened=True) on EVERY open, however the project was reached;
          // the localStorage copy is only written by `rememberProject`, which
          // runs on one path — a card click here. Open a project any other way
          // — a deep link, a recents entry, the resume that used to fire on
          // boot — and the two disagreed, which is how the header ended up
          // announcing a project the user had not touched in hours while they
          // had been working in another one all along.
          if (recents.length > 0) {
            setLastOpenedProjectId(recents[0].id);
          }
          setIsInitialProjectListLoading(false);
          setIsProjectPageLoading(false);
        }
      } catch (error) {
        console.warn('Operating in local file mode (remote Morpheus database/gateway not reachable):', error);
        if (!cancelled) {
          setIsLocalFileMode(true);
          const fallbackList = withoutPendingDeletes(projectsRef.current);
          setDisplayProjects(fallbackList);
          setProjectListTotal(fallbackList.length);
          setRecentOpenedProjects(fallbackList.slice(0, RECENT_PROJECT_LIMIT));
          if (fallbackList.length > 0) {
            setLastOpenedProjectId(fallbackList[0].id);
          }
          setIsInitialProjectListLoading(false);
          setIsProjectPageLoading(false);
        }
      }
    }

    const nextDelay = () =>
      typeof document !== 'undefined' && document.visibilityState !== 'visible'
        ? HOME_PROJECT_REFRESH_HIDDEN_MS
        : HOME_PROJECT_REFRESH_VISIBLE_MS;

    const scheduleRefresh = () => {
      refreshTimer = window.setTimeout(() => {
        void hydrateProjects(false).finally(() => {
          if (!cancelled && bridgeService.isAvailable()) {
            scheduleRefresh();
          }
        });
      }, nextDelay());
    };

    hydrateProjectsRef.current = (surfaceErrors: boolean) => hydrateProjects(surfaceErrors);
    void hydrateProjects(true);
    if (bridgeService.isAvailable()) {
      scheduleRefresh();
    }

    return () => {
      cancelled = true;
      if (refreshTimer !== undefined) {
        window.clearTimeout(refreshTimer);
      }
    };
  }, [projectListPage, projectSort, debouncedSearchQuery]);

  useEffect(() => {
    const handler = () => openCreateProjectModal();
    window.addEventListener('morpheus:new-project', handler);
    return () => window.removeEventListener('morpheus:new-project', handler);
  }, []);

  useEffect(() => {
    if (!showSplash || typeof window === 'undefined') {
      return;
    }
    const fadeTimer = window.setTimeout(() => {
      setIsSplashFading(true);
      window.sessionStorage.setItem(HOME_SPLASH_SESSION_KEY, '1');
    }, HOME_SPLASH_MIN_DURATION_MS);
    const hideTimer = window.setTimeout(() => {
      setShowSplash(false);
    }, HOME_SPLASH_MIN_DURATION_MS + 420);

    return () => {
      window.clearTimeout(fadeTimer);
      window.clearTimeout(hideTimer);
    };
  }, [showSplash]);

  const handleCreateProject = async () => {
    setActionError(null);
    if (!newProjectName.trim() || isCreatingProject) {
      return;
    }
    if (!bridgeService.isAvailable()) {
      setActionError('Morpheus is not responding right now. Try again in a moment.');
      return;
    }
    setIsCreatingProject(true);
    if (localMode) {
      try {
        const electron = window.electronAPI;
        if (!electron?.initProject || !electron.readProject || !electron.getWorkspaceSnapshot) {
          throw new Error('Local project creation is unavailable in this desktop build.');
        }
        let targetDir: string | null = null;
        const initResult = await electron.initProject({ name: newProjectName.trim(), scope: 'film', style: 'live_clear', prompt: newProjectSource.trim() });
        targetDir = initResult?.targetDir || initResult?.root || null;
        if (!targetDir && electron.selectDirectory) {
          targetDir = await electron.selectDirectory();
          if (targetDir) {
            await electron.initProject({ targetDir, name: newProjectName.trim(), scope: 'film', style: 'live_clear', prompt: newProjectSource.trim() });
          }
        }
        if (!targetDir) {
          throw new Error(initResult?.error || 'Failed to determine local project directory.');
        }
        const inspection = await electron.readProject(targetDir);
        if (inspection?.outcome !== 'ok') {
          throw new Error('The new local project identity could not be verified. Keep the folder intact for recovery.');
        }
        const snapshot = await electron.getWorkspaceSnapshot(inspection.path);
        if (!snapshot?.project || snapshot.project.id !== inspection.identity.projectId) {
          throw new Error('The local workspace identity does not match the created project.');
        }
        const project: Project = {
          ...snapshot.project,
          id: inspection.identity.projectId,
          name: inspection.display.name,
          createdAt: new Date(snapshot.project.createdAt),
          updatedAt: new Date(snapshot.project.updatedAt),
          lastOpenedAt: snapshot.project.lastOpenedAt ? new Date(snapshot.project.lastOpenedAt) : null,
          localPath: inspection.path,
        };
        rememberProject(project);
        setProjectListPage(0);
        setProjectListTotal((total) => Math.max(1, total + 1));
        setDisplayProjects((previous) => [project, ...previous.filter((item) => item.id !== project.id)]);
        useMorpheusStore.getState().selectProject(project);
        useMorpheusStore.getState().hydrateWorkspace({ ...snapshot, project });
        setCurrentView('project');
        setShowNewProjectModal(false);
        setNewProjectSource('');
        setNewProjectName('');
        toast.success(`Created local project: ${project.name}`);
        return;
      } catch (error) {
        console.error('Failed to create local Morpheus project:', error);
        setActionError(error instanceof Error ? error.message : 'Could not create the local project.');
        return;
      } finally {
        setIsCreatingProject(false);
      }
    }
    if (!createRequestIdRef.current) {
      createRequestIdRef.current = crypto.randomUUID();
    }
    try {
      const created = await bridgeService.createProject({
        name: newProjectName.trim(),
        // Description intentionally empty — the creative/graph pipeline
        // generates a coverSummary from the uploaded brief, which the
        // project selection card picks up automatically (see projectSummary
        // fallback below). Asking the user to type one at creation time was
        // redundant and often skipped.
        description: '',
        creativityLevel: 'balanced',
        // No scope here: the onboarding wizard's scope step is the authority
        // and submits the full projectScopes multi-select; the backend
        // defaults new projects to film until then.
        //
        // No mediaStyle either, for the same reason. Sending one meant every
        // project was created live-action regardless of what it turned out to
        // be; the wizard submits the style alongside the scope that picks it.
        beatBudget: 'auto',
        creationRequestId: createRequestIdRef.current,
      });
      if (!created) {
        setActionError('That project did not get created. Try again.');
        return;
      }
      // Project row exists — surface it immediately and close the modal so a
      // slow sidecar select cannot leave "Creating…" stuck while the card is
      // already visible in the list (live 2026-07-23 Railway validation).
      rememberProject(created);
      setProjectListPage(0);
      setProjectListTotal((total) => total + 1);
      setDisplayProjects((prev) => [created, ...prev.filter((project) => project.id !== created.id)]);
      setShowNewProjectModal(false);
      setNewProjectName('');
      createRequestIdRef.current = null;
      setIsCreatingProject(false);

      setOpeningProjectId(created.id);
      try {
        const selected = await bridgeService.selectProject(created.id);
        if (!selected) {
          setActionError(
            'Your project was created but did not open. Open it from the list below.',
          );
          return;
        }
        selectProject(created);
        setCurrentView('onboarding');
      } finally {
        setOpeningProjectId(null);
      }
    } catch (error) {
      console.error('Failed to create Morpheus project:', error);
      setActionError(error instanceof Error ? error.message : 'Could not create that project. Try again.');
    } finally {
      setIsCreatingProject(false);
    }
  };

  /**
   * Hand projects to the background delete queue and drop their cards now.
   *
   * The cascade (rows, both Storage buckets, the volume copy) is slow enough
   * that watching it was the whole cost of tidying a directory. Nothing about
   * the result needs the operator present: on success the card is already
   * gone, and on failure it comes back with the reason attached — through a
   * toast rather than the inline banner, because by then they are likely
   * somewhere else entirely.
   */
  const runBackgroundDeletes = (targets: Project[]) => {
    if (targets.some((project) => project.localPath)) {
      setActionError('Local project deletion is not available in this build.');
      return;
    }
    if (targets.length === 0) {
      return;
    }
    const removedIds = new Set(targets.map((project) => project.id));
    for (const id of removedIds) {
      hiddenProjectIdsRef.current.add(id);
    }
    setActionError(null);
    setDisplayProjects((prev) => prev.filter((project) => !removedIds.has(project.id)));
    setRecentOpenedProjects((prev) => prev.filter((project) => !removedIds.has(project.id)));
    setProjectListTotal((total) => Math.max(0, total - targets.length));
    setSelectedProjectIds((prev) => {
      const next = new Set(prev);
      for (const id of removedIds) next.delete(id);
      return next;
    });
    if (currentProject && removedIds.has(currentProject.id)) {
      selectProject(null);
    }
    // Emptying the last page would strand the operator on a page that no
    // longer exists; step back so the next hydrate lands on real rows.
    if (displayProjects.length <= targets.length && projectListPage > 0) {
      setProjectListPage((page) => Math.max(0, page - 1));
    } else {
      // Refill this page from the next offset so deleting one card does
      // not leave a hole until the 20s poll.
      void hydrateProjectsRef.current(false);
    }

    // Only cards that were actually on this page can be put back verbatim. A
    // sweep can also carry ids selected on pages that are no longer loaded;
    // those have no row to restore, and the next hydrate re-lists them anyway.
    const restorable = new Map(
      displayProjects
        .filter((project) => removedIds.has(project.id))
        .map((project) => [project.id, project] as const),
    );
    const restore = (outcome: ProjectDeleteOutcome) => {
      hiddenProjectIdsRef.current.delete(outcome.target.id);
      const failed = restorable.get(outcome.target.id);
      if (!failed) return;
      setDisplayProjects((prev) =>
        prev.some((project) => project.id === failed.id) ? prev : [failed, ...prev],
      );
      setProjectListTotal((total) => total + 1);
    };

    void enqueueProjectDeletes(
      // A project with no loaded card has no name to report, so it reports its
      // id — which at least identifies the row that failed.
      targets.map((project) => ({
        id: project.id,
        name: project.name ? projectDisplayName(project) : project.id,
      })),
      {
        deleteProject: (projectId) => bridgeService.deleteProject(projectId),
        onSettled: (outcome) => {
          if (outcome.ok) {
            void hydrateProjectsRef.current(false);
            return;
          }
          restore(outcome);
          toast.error(`Could not delete "${outcome.target.name}"`, {
            id: `project-delete:${outcome.target.id}`,
            description:
              outcome.error instanceof Error
                ? `${outcome.error.message} — the project is back in your directory.`
                : 'The project is back in your list. Try again.',
          });
        },
        onBatchSettled: (outcomes) => {
          const deleted = outcomes.filter((outcome) => outcome.ok).length;
          // One project reports itself by disappearing; a sweep is worth
          // confirming, since its cards left the screen a while ago.
          if (deleted > 1) {
            toast.success(`Deleted ${deleted} project${deleted === 1 ? '' : 's'}`);
          }
        },
      },
    );
  };

  const handleConfirmDelete = () => {
    if (!deleteTarget) {
      return;
    }
    const target = deleteTarget;
    // Close first: the answer has been given, and everything after it is
    // clean-up the operator has no part in.
    setDeleteTarget(null);
    runBackgroundDeletes([target]);
  };

  const toggleProjectSelected = (projectId: string) => {
    setSelectedProjectIds((prev) => {
      const next = new Set(prev);
      if (next.has(projectId)) {
        next.delete(projectId);
      } else {
        next.add(projectId);
      }
      return next;
    });
  };

  const handleConfirmBulkDelete = () => {
    if (selectedProjectIds.size === 0) {
      return;
    }
    // A sweep can select cards from pages that are no longer loaded, so the
    // selection ids — not the current page — are the source of truth. Ids
    // without a loaded card still get deleted; they just have no name to
    // report with, so fall back to the id.
    const targets = [...selectedProjectIds].map(
      (id) =>
        displayProjects.find((project) => project.id === id) ??
        recentOpenedProjects.find((project) => project.id === id) ??
        // No loaded card for this id. An empty name, not the id: passing the id
        // as the name makes projectDisplayName answer "Untitled project", and a
        // failed off-page delete then names nothing the operator can act on.
        ({ id, name: '' } as Project),
    );
    setShowBulkDeleteConfirm(false);
    setSelectedProjectIds(new Set());
    // The queue runs these one at a time — a parallel burst of cascading
    // deletes has produced 502s from the bridge before.
    runBackgroundDeletes(targets);
  };

  const handleProjectClick = async (project: Project) => {
    if (openingProjectId) {
      // Don't fire a second select while one is already in flight \u2014 the runtime
      // backend can only spawn one project at a time and a double-click would
      // otherwise race the response and surface a confusing 502.
      return;
    }
    setActionError(null);
    if (!project.localPath && !bridgeService.isAvailable()) {
      setActionError('Morpheus is not responding right now. Try again in a moment.');
      return;
    }
    // Navigate to ProjectWorkspace immediately so the user sees the
    // standard PageLoader instead of sitting on a small card spinner
    // for 20-60s while the runtime sidecar cold-spawns. PageLoader's
    // own retry loop polls /api/projects/:id/workspace until the
    // backend is ready. The handleProjectClick async work below
    // (bridgeService.selectProject) is advisory — it kicks the
    // backend to spawn, but the workspace fetch is what the user's
    // waiting on anyway.
    setOpeningProjectId(project.id);
    rememberProject(project);
    selectProject(project);
    // Decide the destination view from the project's status here at
    // click time — this is the user-driven intent path. The App.tsx
    // auto-resume effect intentionally skips drafts on fresh loads to
    // avoid ambushing operators back into stale wizards (commit
    // 359b961). Without this explicit setCurrentView, clicking a
    // draft card would silently no-op (live-reported regression on
    // Windows: "clicking on a project fails to open").
    const status = String(project.status || '').toLowerCase();
    if (!project.localPath && (status === 'onboarding' || status === 'draft')) {
      setCurrentView('onboarding');
    } else {
      setCurrentView('project');
    }
    try {
      if (project.localPath) {
        if (!window.electronAPI?.getWorkspaceSnapshot) throw new Error('Open this local project in Electron.');
        const snapshot = await window.electronAPI.getWorkspaceSnapshot(project.localPath);
        const selected = useMorpheusStore.getState().currentProject;
        if (selected?.id !== project.id || selected.localPath !== project.localPath) return;
        if (!snapshot?.project || snapshot.project.id !== project.id) {
          throw new Error('Workspace identity does not match the selected project.');
        }
        useMorpheusStore.getState().hydrateWorkspace({
          ...snapshot, project: { ...snapshot.project, localPath: project.localPath },
        });
        return;
      }
      const selected = await bridgeService.selectProject(project.id);
      if (!selected && !bridgeService.isLocalMode?.()) {
        restoreHomeWithError('That project would not open. Try again in a moment.');
        return;
      }
    } catch (error) {
      const selected = useMorpheusStore.getState().currentProject;
      if (selected?.id !== project.id || (selected.localPath ?? null) !== (project.localPath ?? null)) return;
      console.warn('Failed to open the selected Morpheus project:', error);
      if (project.localPath || !bridgeService.isLocalMode?.()) {
        restoreHomeWithError(error instanceof Error ? error.message : 'That project would not open. Try again.');
      }
    } finally {
      setOpeningProjectId(null);
    }
  };

  const handleOpenLocalProject = async () => {
    if (typeof window !== 'undefined' && window.electronAPI) {
      try {
        const selectedDir = await window.electronAPI.selectDirectory();
        if (!selectedDir) return;

        const inspected = await window.electronAPI.readProject(selectedDir);
        if (inspected.outcome !== 'ok') {
          const message = inspected.outcome === 'missing'
            ? 'That folder does not contain an existing Morpheus project.'
            : inspected.outcome === 'conflict'
              ? 'The project identity files disagree. Keep this folder intact for reconciliation.'
              : 'The project identity could not be read. Keep this folder intact for recovery.';
          throw new Error(message);
        }
        await openInspectedLocalProject(inspected);
        return;
      } catch (err: any) {
        console.error('Failed to open local project folder:', err);
        toast.error(`Could not open local project: ${err?.message || err}`);
        return;
      }
    }

    toast.error('Open local project folders in the Morpheus Electron app.');
  };

  const openInspectedLocalProject = async (inspected: Extract<LocalProjectInspection, { outcome: 'ok' }>) => {
    const electron = window.electronAPI;
    if (!electron?.getWorkspaceSnapshot) throw new Error('Local workspace access is unavailable.');
    const snapshot = await electron.getWorkspaceSnapshot(inspected.path);
    if (!snapshot?.project || snapshot.project.id !== inspected.identity.projectId) {
      throw new Error('Workspace identity does not match the selected project.');
    }
    const localProject: Project = {
      ...snapshot.project,
      id: inspected.identity.projectId,
      name: inspected.display.name,
      createdAt: new Date(snapshot.project.createdAt),
      updatedAt: new Date(snapshot.project.updatedAt),
      lastOpenedAt: snapshot.project.lastOpenedAt ? new Date(snapshot.project.lastOpenedAt) : null,
      localPath: inspected.path,
    };

    setDisplayProjects((prev) => [localProject, ...prev.filter((p) => p.id !== localProject.id)]);
    rememberProject(localProject);
    selectProject(localProject);
    useMorpheusStore.getState().hydrateWorkspace({ ...snapshot, project: localProject });
    setCurrentView('project');
    toast.success(`Opened local project: ${localProject.name}`);
  };

  const sortedProjects = useMemo(() => {
    const list = [...displayProjects];
    if (projectSort === 'alphabetical') {
      return list.sort((left, right) =>
        projectDisplayName(left).localeCompare(projectDisplayName(right), undefined, { sensitivity: 'base' }),
      );
    }
    if (projectSort === 'alphabetical_desc') {
      return list.sort((left, right) =>
        projectDisplayName(right).localeCompare(projectDisplayName(left), undefined, { sensitivity: 'base' }),
      );
    }
    if (projectSort === 'oldest') {
      return list.sort(
        (left, right) =>
          (projectTime(left.createdAt) || projectTime(left.updatedAt)) -
          (projectTime(right.createdAt) || projectTime(right.updatedAt)),
      );
    }
    if (projectSort === 'newest') {
      return list.sort(
        (left, right) =>
          (projectTime(right.createdAt) || projectTime(right.updatedAt)) -
          (projectTime(left.createdAt) || projectTime(left.updatedAt)),
      );
    }
    return list.sort(
      // The bridge's default is updated descending.
      (left, right) =>
        projectTime(right.updatedAt) - projectTime(left.updatedAt) ||
        projectTime(right.createdAt) - projectTime(left.createdAt),
    );
  }, [displayProjects, projectSort]);

  const visibleProjects = useMemo(() => {
    if (!searchQuery.trim()) {
      return sortedProjects;
    }
    const needle = searchQuery.trim().toLowerCase();
    return sortedProjects.filter(
      (project) =>
        projectDisplayName(project).toLowerCase().includes(needle) ||
        project.id.toLowerCase().includes(needle) ||
        (project.description && project.description.toLowerCase().includes(needle)),
    );
  }, [sortedProjects, searchQuery]);

  const featuredProject = useMemo(() => {
    if (!sortedProjects.length && !recentOpenedProjects.length) {
      return null;
    }
    return (
      recentOpenedProjects[0] ??
      sortedProjects.find((project) => project.id === lastOpenedProjectId) ?? sortedProjects[0] ?? null
    );
  }, [lastOpenedProjectId, recentOpenedProjects, sortedProjects]);

  const totalProjectPages = Math.max(1, Math.ceil(projectListTotal / HOME_PROJECT_PAGE_LIMIT));
  const visibleProjectCount = visibleProjects.length;
  const rangeStart = projectListTotal > 0 && visibleProjectCount > 0
    ? projectListPage * HOME_PROJECT_PAGE_LIMIT + 1
    : 0;
  const rangeEnd = projectListTotal > 0
    ? Math.min(projectListPage * HOME_PROJECT_PAGE_LIMIT + visibleProjectCount, projectListTotal)
    : 0;
  const projectRangeLabel = projectListTotal > 0 ? `${rangeStart}-${rangeEnd}/${projectListTotal}` : '0/0';
  const featuredIsLastOpened = Boolean(
    featuredProject &&
      (featuredProject.id === lastOpenedProjectId ||
        recentOpenedProjects.some((project) => project.id === featuredProject.id)),
  );
  const recentListProjects = recentOpenedProjects.slice(0, RECENT_PROJECT_LIMIT + 2);
  const featuredPipelineAttention = featuredProject
    ? projectPipelineAttention(featuredProject)
    : null;
  const shouldShowHomeLoading = showSplash || isInitialProjectListLoading;
  const shouldFadeHomeLoading = showSplash && isSplashFading && !isInitialProjectListLoading;
  const goToProjectPage = (page: number) => {
    const nextPage = Math.max(0, Math.min(page, totalProjectPages - 1));
    if (nextPage === projectListPage) {
      return;
    }
    setActionError(null);
    setIsProjectPageLoading(true);
    setProjectListPage(nextPage);
  };
  const projectPageTabs = useMemo(() => {
    if (totalProjectPages <= 7) {
      return Array.from({ length: totalProjectPages }, (_, index) => index);
    }
    const candidates = new Set([0, totalProjectPages - 1]);
    for (let index = projectListPage - 2; index <= projectListPage + 2; index += 1) {
      if (index >= 0 && index < totalProjectPages) {
        candidates.add(index);
      }
    }
    return [...candidates].sort((left, right) => left - right);
  }, [projectListPage, totalProjectPages]);

  const coverForProject = (project: Project) => {
    const primary = project.localPath
      ? (project.coverImageUrl && /^(file:|data:image\/|blob:)/i.test(project.coverImageUrl)
        ? project.coverImageUrl
        : null)
      : withBridgeAccessToken(project.coverImageUrl) ||
        withBridgeAccessToken(recoverableProjectCoverUrl(project));
    const bust = coverCacheBusters[project.id];
    if (!primary) return null;
    return bust ? `${primary}${primary.includes('?') ? '&' : '?'}coverUpload=${bust}` : primary;
  };

  const renderProjectCover = (
    project: Project,
    className: string,
    options: { eager?: boolean; placeholderClassName?: string } = {},
  ) => {
    const coverImageUrl = coverForProject(project);
    const shouldShowPlaceholder = !coverImageUrl || (coverImageFailedIds[project.id] && !project.coverImageUrl);
    if (shouldShowPlaceholder) {
      return (
        <ProjectCoverPlaceholder
          projectName={projectDisplayName(project)}
          className={[className, options.placeholderClassName].filter(Boolean).join(' ')}
        />
      );
    }
    return (
      <MediaImage
        src={coverImageUrl}
        alt={projectDisplayName(project)}
        className={className}
        eager={options.eager}
        onErrored={() => setCoverImageFailedIds((prev) => ({ ...prev, [project.id]: true }))}
      />
    );
  };

  const formatDate = (date: Date) =>
    new Intl.DateTimeFormat('en-US', {
      month: 'short',
      day: 'numeric',
    }).format(new Date(date));

  const projectSummary = (project: Project) =>
    project.description ||
    project.coverSummary ||
    'Open this project to keep building it out.';

  // Stat counts retired with the old "Creation pulse" panel — recompute
  // here only if a future surface re-introduces them.
  // const activeProjects = sortedProjects.filter((project) => project.status !== 'complete').length;
  // const completedProjects = sortedProjects.filter((project) => project.status === 'complete').length;

  const renderProjectCard = (project: Project) => {
    const isOpening = openingProjectId === project.id;
    // A confirmed delete pulls the card straight out of the list, so this is
    // the safety net for any path that puts a still-deleting project back on
    // screen (a restored failure racing its own settle, a stale list write):
    // the card reads as busy and cannot be opened or re-deleted.
    const isDeletingThis = deletingProjectIds.includes(project.id);
    // Phase-driven glow color matching the user's spec:
    //   0–3 (draft → entity_review)        → red
    //   4 (generating_references / review) → orange
    //   5 (generating_script / review)     → yellow
    //   6 (generating_frames / review)     → green
    //   7 (generating_video)               → muted green
    //   complete                           → bright neon green
    const phaseStage = projectPhaseStage(project.status);
    const isUploading = uploadingCoverId === project.id;
    const isRegeneratingCover = regeneratingCoverId === project.id;
    const isCoverBusy = isUploading || isRegeneratingCover;
    const isDragOver = coverDragOverId === project.id;
    const isRenaming = renamingProjectId === project.id;
    let pendingRename: PendingProjectRename | null = null;
    let renameRunning = false;
    if (!project.localPath) {
      try { pendingRename = pendingProjectRename(project.id); renameRunning = isProjectRenameRunning(project.id); } catch { /* no authenticated journal scope */ }
    }
    const isSelected = selectedProjectIds.has(project.id);
    const pipelineAttention = projectPipelineAttention(project);
    return (
      <div
        key={project.id}
        className={`directory-project-card-wrap stage-${phaseStage}${isManageMode ? ' is-managing' : ''}${isDragOver ? ' is-drag-over' : ''}`}
        onDragOver={(e) => {
          if (!isManageMode) return;
          e.preventDefault();
          setCoverDragOverId(project.id);
        }}
        onDragLeave={() => setCoverDragOverId((id) => (id === project.id ? null : id))}
        onDrop={(e) => {
          if (!isManageMode) return;
          e.preventDefault();
          const file = e.dataTransfer.files?.[0];
          if (file) void handleCoverUpload(project, file);
        }}
      >
        <button
          type="button"
          className={`directory-project-card stage-${phaseStage}${isOpening ? ' is-opening' : ''}`}
          data-testid={`project-card-${project.id}`}
          data-stage={phaseStage}
          data-pipeline-health={pipelineAttention?.tone ?? 'ok'}
          onClick={() => {
            if (isManageMode) return; // manage mode disables open-on-click
            void handleProjectClick(project);
          }}
          disabled={(Boolean(openingProjectId) && !isOpening) || isDeletingThis}
          aria-busy={isOpening || isDeletingThis}
          title={[
            `${statusLabelForScopes(project.status, project.projectScopes)} · ${project.progress}%`,
            pipelineAttention ? `${pipelineAttention.label}: ${pipelineAttention.detail}` : '',
          ].filter(Boolean).join(' · ')}
        >
          <div className="directory-project-card-cover">
            <span
              className={`directory-recent-list-dot directory-project-card-progress-light stage-${phaseStage}`}
              aria-hidden="true"
            />
            {pipelineAttention ? (
              <span
                className={`directory-project-card-health is-${pipelineAttention.tone}`}
                data-testid={`project-pipeline-health-${project.id}`}
              >
                {pipelineAttention.label}
              </span>
            ) : null}
            {renderProjectCover(project, 'directory-project-card-image')}
            {isOpening ? (
              <div className="directory-project-card-loading" aria-hidden>
                <Loader2 size={18} className="btn-spinner" />
                <span>Opening…</span>
              </div>
            ) : null}
            {isDeletingThis ? (
              <div className="directory-project-card-loading" aria-hidden>
                <Loader2 size={18} className="btn-spinner" />
                <span>Deleting…</span>
              </div>
            ) : null}
            {isCoverBusy ? (
              <div className="directory-project-card-loading" aria-hidden>
                <Loader2 size={18} className="btn-spinner" />
                <span>{isRegeneratingCover ? 'Regenerating cover…' : 'Uploading cover…'}</span>
              </div>
            ) : null}
          </div>
        </button>
        {/* Name strip sits outside the open-project button so the rename
            input is not a nested interactive inside a button — that pairing
            swallowed Enter/blur and made rename from the directory feel
            broken. Absolute positioning still overlays the cover. */}
        <div className="directory-project-card-namebar">
          {isRenaming ? (
            <input
              className="directory-project-card-rename-input"
              value={renameDraft}
              autoFocus
              onChange={(e) => setRenameDraft(e.target.value)}
              onClick={(e) => e.stopPropagation()}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  handleRenameProject(project);
                } else if (e.key === 'Escape') {
                  setRenamingProjectId(null);
                  setRenameDraft('');
                  setRenameSupersedesCommandId(undefined);
                }
              }}
              onBlur={() => handleRenameProject(project)}
            />
          ) : (
            <span className="directory-project-card-title">{projectDisplayName(project)}</span>
          )}
        </div>

        {pendingRename ? (
          <div role="status" data-testid={`project-rename-pending-${project.id}`}>
            <span>{pendingRename.phase === 'conflict' ? 'Name changed elsewhere.'
              : pendingRename.phase === 'rejected' ? 'Rename was not accepted.'
              : pendingRename.phase === 'retry' ? 'Saved rename is ready to retry.' : 'Rename result needs checking.'}</span>
            <button type="button" disabled={renameRunning} onClick={() => void handleRenameRecovery(project)}
              data-testid={`project-rename-recovery-${project.id}`}>
              {pendingRename.phase === 'conflict' || pendingRename.phase === 'rejected' ? 'Review name'
                : pendingRename.phase === 'retry' ? 'Retry rename' : 'Check rename'}
            </button>
          </div>
        ) : null}

        {/* Manage-mode overlay — appears over each card when manage
            projects is on. Edit, Delete, Share link, Upload/regenerate cover. */}
        {isManageMode && !project.localPath ? (
          <div className="directory-project-card-manage-overlay" data-testid={`project-card-manage-${project.id}`}>
            <label
              className={`directory-project-card-select${isSelected ? ' is-selected' : ''}`}
              title="Select to delete"
              onClick={(e) => e.stopPropagation()}
            >
              <input
                type="checkbox"
                checked={isSelected}
                onChange={() => toggleProjectSelected(project.id)}
                data-testid={`project-card-select-${project.id}`}
              />
              <span>{isSelected ? 'Selected' : 'Select'}</span>
            </label>

            <button
              type="button"
              className="directory-project-card-manage-action"
              onClick={(e) => {
                e.stopPropagation();
                setRenamingProjectId(project.id);
                // Don't seed the rename input with an id-as-name fallback —
                // the user should type a real name, not edit "proj_…".
                setRenameDraft(project.name === project.id ? '' : project.name);
                setRenameSupersedesCommandId(undefined);
              }}
              disabled={Boolean(pendingRename) || !isMetadataRevision(project.metadataRevision)}
              title={isMetadataRevision(project.metadataRevision) ? 'Rename project' : 'Refresh and review the project before renaming'}
            >
              <Pencil size={14} />
              <span>Edit name</span>
            </button>

            <label className="directory-project-card-manage-action" title="Upload a new cover image">
              <ImagePlus size={14} />
              <span>Upload cover</span>
              <input
                type="file"
                accept="image/*"
                style={{ display: 'none' }}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void handleCoverUpload(project, file);
                  e.target.value = '';
                }}
              />
            </label>

            <button
              type="button"
              className="directory-project-card-manage-action"
              onClick={(e) => {
                e.stopPropagation();
                void handleRegenerateCover(project);
              }}
              disabled={isCoverBusy}
              title="Regenerate project cover"
            >
              {isRegeneratingCover ? <Loader2 size={14} className="btn-spinner" /> : <RefreshCw size={14} />}
              <span>{isRegeneratingCover ? 'Regenerating' : 'Regenerate cover'}</span>
            </button>

            <button
              type="button"
              className="directory-project-card-manage-action"
              data-testid={`project-card-share-${project.id}`}
              onClick={(e) => {
                e.stopPropagation();
                handleShareProject(project);
              }}
              title="Share a view-only link"
            >
              <LinkIcon size={14} />
              <span>Share</span>
            </button>

            <button
              type="button"
              className="directory-project-card-manage-action is-danger"
              onClick={(e) => {
                e.stopPropagation();
                setDeleteTarget(project);
              }}
              disabled={isOpening || isDeletingThis}
              title="Delete project"
            >
              <Trash2 size={14} />
              <span>Delete</span>
            </button>

            {isDragOver ? (
              <div className="directory-project-card-drop-hint">Drop an image to use as the cover</div>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <div className="home-screen home-directory-screen">
      {shouldShowHomeLoading ? (
        <div
          className={`home-splash ${shouldFadeHomeLoading ? 'is-fading' : ''}`.trim()}
          aria-busy="true"
          data-testid="home-projects-loading"
        >
          <LoadingScreen
            message="Loading your projects."
            bottomNote="Morpheus Wire · Dream · Prompt · See"
            totalDurationSeconds={HOME_SPLASH_MIN_DURATION_MS / 1000}
          />
        </div>
      ) : null}

      <section className={`project-directory ${shouldShowHomeLoading ? 'is-obscured' : 'is-ready'}`.trim()}>
        {isLocalFileMode ? (
          <div className="local-mode-alert" data-testid="local-mode-indicator">
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <span className="status-dot status-active" aria-hidden="true" />
              <span>
                <strong>Local File Mode Active:</strong> Showing saved projects available on this device.
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <button
                type="button"
                onClick={() => setShowAdaptersModal(true)}
                style={{
                  background: 'rgba(56, 189, 248, 0.15)',
                  border: '1px solid rgba(56, 189, 248, 0.35)',
                  color: '#38bdf8',
                  padding: '4px 10px',
                  borderRadius: '6px',
                  fontSize: '11px',
                  fontWeight: 600,
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '5px',
                }}
                title="Configure local model and media adapters"
              >
                <Zap size={13} />
                <span>Local adapters</span>
              </button>
              <span style={{ fontFamily: 'monospace', fontSize: '11px', opacity: 0.8 }}>
                Local workspace
              </span>
            </div>
          </div>
        ) : null}

        {actionError ? (
          <div className="inline-alert" data-testid="home-action-error">
            {actionError}
          </div>
        ) : null}

        {!shouldShowHomeLoading ? (
          <>
            {featuredProject ? (
              <div className="project-directory-top three-col">
            {/* LEFT: portrait card showing the last/selected project. */}
            <button
              type="button"
              className={`directory-feature-card-portrait${openingProjectId === featuredProject.id ? ' is-opening' : ''}`}
              data-testid={`featured-project-${featuredProject.id}`}
              onClick={() => void handleProjectClick(featuredProject)}
              disabled={Boolean(openingProjectId) && openingProjectId !== featuredProject.id}
              aria-busy={openingProjectId === featuredProject.id}
            >
              <span className="directory-feature-portrait-kicker">
                {featuredIsLastOpened ? 'Last opened' : 'Latest created'}
              </span>
              {renderProjectCover(featuredProject, 'directory-feature-portrait-image', {
                eager: true,
                placeholderClassName: 'directory-feature-cover-placeholder',
              })}
              <div className="directory-feature-portrait-overlay">
                <h3 className="directory-feature-portrait-title">{projectDisplayName(featuredProject)}</h3>
              </div>
              {openingProjectId === featuredProject.id ? (
                <div className="directory-project-card-loading" aria-hidden>
                  <Loader2 size={18} className="btn-spinner" />
                  <span>Opening…</span>
                </div>
              ) : null}
            </button>

            {/* CENTER: project description + Open workspace CTA. */}
            <div className="directory-feature-description glass-panel">
              <span className="directory-feature-kicker">Pick up where you left off</span>
              <h2 className="directory-feature-title">{projectDisplayName(featuredProject)}</h2>
              <p className="directory-feature-summary">{projectSummary(featuredProject)}</p>
              <div className="directory-feature-meta">
                <span>
                  <Clock3 size={13} />
                  Updated {formatDate(featuredProject.updatedAt)}
                </span>
                <span>{featuredProject.localPath && ['draft', 'onboarding'].includes(String(featuredProject.status)) && featuredProject.progress <= 2 ? 'Outline not started' : `${featuredProject.progress}% ready`}</span>
                <span>{featuredProject.creativityLevel}</span>
                {featuredPipelineAttention ? (
                  <span className={`directory-feature-health is-${featuredPipelineAttention.tone}`}>
                    {featuredPipelineAttention.label}
                  </span>
                ) : null}
              </div>
              <button
                type="button"
                className="directory-feature-open-cta"
                onClick={() => void handleProjectClick(featuredProject)}
                disabled={Boolean(openingProjectId)}
              >
                {openingProjectId === featuredProject.id ? (
                  <>
                    <Loader2 size={14} className="btn-spinner" />
                    Opening…
                  </>
                ) : (
                  <>
                    Open project
                    <ArrowRight size={14} />
                  </>
                )}
              </button>
            </div>

            {/* RIGHT: quick recent-project list. */}
            <aside className="directory-recent-list glass-panel">
              <span className="section-kicker">Recent projects</span>
              <ul className="directory-recent-list-items">
                {recentListProjects.map((p) => {
                  const isActive = p.id === featuredProject.id;
                  const phase = projectPhaseStage(p.status);
                  const pipelineAttention = projectPipelineAttention(p);
                  return (
                    <li key={p.id} className={`directory-recent-list-row${isActive ? ' is-active' : ''}`}>
                      <button
                        type="button"
                        className="directory-recent-list-btn"
                        onClick={() => void handleProjectClick(p)}
                        disabled={Boolean(openingProjectId) && openingProjectId !== p.id}
                        title={[
                          p.localPath && ['draft', 'onboarding'].includes(String(p.status)) && p.progress <= 2 ? 'Outline not started' : `${statusLabelForScopes(p.status, p.projectScopes)} · ${p.progress}%`,
                          pipelineAttention ? `${pipelineAttention.label}: ${pipelineAttention.detail}` : '',
                        ].filter(Boolean).join(' · ')}
                      >
                        <span
                          className={`directory-recent-list-dot stage-${phase}`}
                          aria-hidden="true"
                        />
                        <span className="directory-recent-list-name">{projectDisplayName(p)}</span>
                        <span className={`directory-recent-list-meta${pipelineAttention ? ` is-${pipelineAttention.tone}` : ''}`}>
                          {pipelineAttention?.label ?? (p.localPath && ['draft', 'onboarding'].includes(String(p.status)) && p.progress <= 2 ? 'Outline not started' : `${p.progress}%`)}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
              {!recentListProjects.length ? (
                <div className="directory-recent-empty">
                  <p>Open a project to pin it here.</p>
                </div>
              ) : null}
            </aside>
              </div>
            ) : (
              <div className="directory-empty-state glass-panel">
            <span className="workspace-empty-kicker">Nothing here yet</span>
            <h2>{localMode ? 'Open a project from this computer.' : 'Start with an idea.'}</h2>
            <p>{localMode ? 'Your local project folders stay on this computer.' : 'Bring a prompt, a script, or a few reference images. Morpheus builds the rest around it.'}</p>
            <div className="directory-empty-actions">
              {!localOnly ? (
                <button type="button" className="btn-accent" onClick={() => setShowIntakeModal(true)}>
                  <Sparkles size={15} />
                  Start Story Discovery
                </button>
              ) : null}
              <button type="button" className="btn-secondary" onClick={openCreateProjectModal}>
                <Plus size={15} />
                New Project
              </button>
              <button type="button" className="btn-secondary" onClick={handleOpenLocalProject}>
                <FolderOpen size={15} />
                Open local folder
              </button>
            </div>
          </div>
            )}

            {!localMode ? <HomeNewsStrip /> : null}

            <section className={`directory-recent-section glass-panel${isManageMode ? ' is-managing' : ''}`}>
          <div className="directory-section-header">
            <div>
              <span className="section-kicker">All projects</span>
            </div>
            <div className="directory-header-controls">
              {localMode ? (
                <button
                  type="button"
                  className="btn-accent"
                  onClick={openCreateProjectModal}
                  data-testid="home-create-local-project-btn"
                >
                  <Plus size={14} />
                  Create Local Project
                </button>
              ) : null}
              <div className="directory-search-box">
                <Search size={14} className="directory-search-icon" aria-hidden="true" />
                <input
                  type="text"
                  className="directory-search-input"
                  placeholder="Search projects..."
                  value={searchQuery}
                  onChange={(e) => {
                    setSearchQuery(e.target.value);
                    setProjectListPage(0);
                  }}
                  data-testid="home-project-search-input"
                  aria-label="Search projects by name"
                />
                {searchQuery ? (
                  <button
                    type="button"
                    className="directory-search-clear"
                    onClick={() => {
                      setSearchQuery('');
                      setProjectListPage(0);
                    }}
                    aria-label="Clear search"
                    data-testid="home-project-search-clear"
                  >
                    <X size={13} />
                  </button>
                ) : null}
              </div>

              <div className="directory-sort-wrap">
                <ArrowUpDown size={14} className="directory-sort-icon" aria-hidden="true" />
                <select
                  className="directory-sort-select"
                  value={projectSort}
                  onChange={(e) => {
                    setProjectSort(e.target.value as ProjectSortOption);
                    setProjectListPage(0);
                  }}
                  data-testid="home-project-sort-select"
                  aria-label="Sort projects"
                >
                  <option value="updated">Recently Updated</option>
                  <option value="newest">Newest to Oldest</option>
                  <option value="oldest">Oldest to Newest</option>
                  <option value="alphabetical">Alphabetical (A–Z)</option>
                  <option value="alphabetical_desc">Alphabetical (Z–A)</option>
                </select>
              </div>

              {!localMode && isManageMode && selectedProjectIds.size > 0 ? (
                <button
                  type="button"
                  className="btn-danger directory-bulk-delete-btn"
                  onClick={() => setShowBulkDeleteConfirm(true)}
                  data-testid="home-bulk-delete-projects"
                >
                  <Trash2 size={14} />
                  Delete selected ({selectedProjectIds.size})
                </button>
              ) : null}
              {!localOnly ? (
                <button
                  type="button"
                  className="btn-accent directory-intake-btn"
                  onClick={() => setShowIntakeModal(true)}
                  title="Conversational AI story intake, character proofing, and project generator"
                  data-testid="home-start-intake-btn"
                >
                  <Sparkles size={14} />
                  Story Discovery
                </button>
              ) : null}
              <button
                type="button"
                className="btn-secondary"
                onClick={openCreateProjectModal}
                title="Create a new local project"
                data-testid="home-create-project-btn"
              >
                <Plus size={14} />
                New Project
              </button>
              {localOnly || (typeof window !== 'undefined' && window.electronAPI) ? (
                <button
                  type="button"
                  className="btn-secondary directory-open-local-btn"
                  onClick={handleOpenLocalProject}
                  title="Open a local project folder on your computer"
                  data-testid="home-open-local-folder-btn"
                >
                  <FolderOpen size={14} />
                  Open Local Folder
                </button>
              ) : null}
              <button
                type="button"
                className={`btn-secondary directory-manage-toggle${isManageMode ? ' is-active' : ''}`}
                onClick={() => {
                  if (isManageMode) {
                    setSelectedProjectIds(new Set());
                  }
                  setIsManageMode((v) => !v);
                }}
                data-testid="home-manage-projects-toggle"
                title={isManageMode ? 'Finish managing' : 'Manage your projects'}
              >
                {isManageMode ? 'Done' : 'Manage projects'}
              </button>
            </div>
          </div>

          {visibleProjects.length > 0 ? (
            <>
              <div
                className={`directory-project-grid${isProjectPageLoading ? ' is-loading' : ''}`}
                data-testid="home-project-page-grid"
                aria-busy={isProjectPageLoading}
              >
                {visibleProjects.map((project) => renderProjectCard(project))}
              </div>
              <div className="directory-project-page-footer">
                <span className="directory-project-page-summary">{projectRangeLabel}</span>
                <nav className="directory-project-pagination" aria-label="Project pages">
                  <button
                    type="button"
                    className="directory-project-page-btn"
                    onClick={() => goToProjectPage(projectListPage - 1)}
                    disabled={projectListPage === 0 || isProjectPageLoading}
                  >
                    Previous
                  </button>
                  <div className="directory-project-page-tabs">
                    {projectPageTabs.map((page, index) => {
                      const previousPage = projectPageTabs[index - 1];
                      const hasGap = previousPage !== undefined && page - previousPage > 1;
                      return (
                        <span key={page} className="directory-project-page-tab-wrap">
                          {hasGap ? <span className="directory-project-page-gap">…</span> : null}
                          <button
                            type="button"
                            className={`directory-project-page-tab${page === projectListPage ? ' is-active' : ''}`}
                            onClick={() => goToProjectPage(page)}
                            disabled={page === projectListPage || isProjectPageLoading}
                            aria-current={page === projectListPage ? 'page' : undefined}
                          >
                            {page + 1}
                          </button>
                        </span>
                      );
                    })}
                  </div>
                  <button
                    type="button"
                    className="directory-project-page-btn"
                    onClick={() => goToProjectPage(projectListPage + 1)}
                    disabled={projectListPage >= totalProjectPages - 1 || isProjectPageLoading}
                  >
                    Next
                  </button>
                </nav>
              </div>
            </>
          ) : searchQuery.trim() ? (
            <div className="directory-empty-search-state glass-panel">
              <p>No projects matching &ldquo;{searchQuery}&rdquo;</p>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setSearchQuery('');
                  setProjectListPage(0);
                }}
                data-testid="home-clear-project-search"
              >
                Clear search
              </button>
            </div>
          ) : featuredProject ? (
            <div className="directory-recent-empty">
              <p>This is your only project so far.</p>
            </div>
          ) : null}
            </section>
          </>
        ) : null}
      </section>

      {showNewProjectModal ? (
        <div
          className="modal-overlay"
          data-testid="create-project-modal"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              createRequestIdRef.current = null;
              setShowNewProjectModal(false);
            }
          }}
        >
          <form
            className="modal-content create-project-modal"
            data-testid="create-project-dialog"
            onSubmit={(event) => {
              // Enter key inside the project-name input submits the form
              // without reloading the page, matching user muscle memory
              // from every other create dialog on the web.
              event.preventDefault();
              if (newProjectName.trim() && !isCreatingProject) {
                void handleCreateProject();
              }
            }}
          >
            <div className="modal-header">
              <h3 className="modal-title">{localMode ? 'New local project' : 'New project'}</h3>
              <p className="modal-subtitle">
                {localMode
                  ? 'Create a project on this computer. The project and its workspace catalog stay local.'
                  : 'Name the dream first. You will add the idea, script, and reference images next.'}
              </p>
            </div>

            {actionError ? (
              <div className="inline-alert" data-testid="create-project-error">
                {actionError}
              </div>
            ) : null}

            <div className="modal-form-group">
              <label className="field-label">Project name *</label>
              <input
                type="text"
                className="input-field"
                data-testid="create-project-name"
                placeholder="e.g., The Lighthouse Dream"
                value={newProjectName}
                onChange={(event) => {
                  createRequestIdRef.current = null;
                  setNewProjectName(event.target.value);
                }}
                autoFocus
              />
              <p className="field-hint">
                {localMode
                  ? 'Morpheus creates a project folder and local Story Atom database.'
                  : 'Morpheus Wire will create the summary after it reads your prompt, script, or reference pack.'}
              </p>
            </div>

            {localMode ? <div className="modal-form-group">
              <label className="field-label" htmlFor="create-project-source">Story premise or script</label>
              <textarea id="create-project-source" className="input-field" data-testid="create-project-source"
                rows={5} value={newProjectSource} onChange={(event) => setNewProjectSource(event.target.value)}
                placeholder="Paste the source Story Atom should use for local authoring." />
              <p className="field-hint">Saved in the project folder. Add source before running the outline.</p>
            </div> : null}

            <div className="modal-actions">
              <button
                type="button"
                className="btn-secondary"
                data-testid="create-project-cancel"
                onClick={() => {
                  createRequestIdRef.current = null;
                  setShowNewProjectModal(false);
                }}
                disabled={isCreatingProject}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="btn-accent"
                data-testid="create-project-submit"
                disabled={!newProjectName.trim() || isCreatingProject}
              >
                {isCreatingProject ? (
                  <>
                    <Loader2 size={14} className="btn-spinner" />
                    <span>Creating…</span>
                  </>
                ) : (
                  'Create project'
                )}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      <HowItWorksModal isOpen={showHowItWorks} onClose={() => setShowHowItWorks(false)} />

      {shareTarget ? (
        <ProjectShareModal project={shareTarget} onClose={() => setShareTarget(null)} />
      ) : null}

      {deleteTarget ? (
        <div className="modal-overlay" role="dialog" aria-modal="true" aria-labelledby="delete-project-title">
          <div className="modal-dialog modal-dialog-danger">
            <h2 id="delete-project-title" className="modal-title">Delete "{projectDisplayName(deleteTarget)}"?</h2>
            <p className="modal-body-text">
              This removes the project from your directory, clears its generated frames,
              clips, and references from storage, and deletes its database rows. This
              cannot be undone. The card goes now; the clean-up finishes in the
              background, so you don't have to wait here.
            </p>
            <div className="modal-actions">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setDeleteTarget(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger"
                data-testid="confirm-delete-project"
                onClick={handleConfirmDelete}
              >
                Delete project
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {showBulkDeleteConfirm ? (
        <div className="modal-overlay" role="dialog" aria-modal="true" aria-labelledby="bulk-delete-projects-title">
          <div className="modal-dialog modal-dialog-danger">
            <h2 id="bulk-delete-projects-title" className="modal-title">
              Delete {selectedProjectIds.size} selected project{selectedProjectIds.size === 1 ? '' : 's'}?
            </h2>
            <p className="modal-body-text">
              This removes the checked projects from your directory, clears their
              generated frames, clips, and references from storage, and deletes
              their database rows. This cannot be undone. The cards go now; the
              clean-up runs one project at a time in the background, so you don't
              have to wait here.
            </p>
            <div className="modal-actions">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setShowBulkDeleteConfirm(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger"
                data-testid="confirm-bulk-delete-projects"
                onClick={handleConfirmBulkDelete}
              >
                {`Delete ${selectedProjectIds.size} project${selectedProjectIds.size === 1 ? '' : 's'}`}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {showIntakeModal ? (
        <ConversationalIntakeModal
          onClose={() => setShowIntakeModal(false)}
          onProjectReady={(project) => {
            setShowIntakeModal(false);
            void handleProjectClick(project);
          }}
        />
      ) : null}

      <LocalAdaptersModal
        isOpen={showAdaptersModal}
        onClose={() => setShowAdaptersModal(false)}
      />
    </div>
  );
}
