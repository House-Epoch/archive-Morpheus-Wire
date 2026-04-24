import { useEffect, useMemo, useState } from 'react';
import { useMorpheusStore } from '../store';
import {
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Clock3,
  FolderOpen,
  Loader2,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { HowItWorksModal } from './HowItWorksModal';
import { MediaImage } from './MediaImage';
import { desktopService } from '../services';
import { withBridgeAccessToken } from '../services/desktop';
import type { Project } from '../types';

const HOME_SPLASH_MIN_DURATION_MS = 3500;
const HOME_SPLASH_SESSION_KEY = 'morpheus-home-splash-seen';
const HOME_ACTION_ERROR_SESSION_KEY = 'morpheus-home-action-error';
const LAST_OPENED_PROJECT_KEY = 'morpheus-last-opened-project-id';
const RECENT_PROJECT_LIMIT = 4;
const HOME_PROJECT_REFRESH_VISIBLE_MS = 20000;
const HOME_PROJECT_REFRESH_HIDDEN_MS = 60000;

const PROJECT_COVERS = [
  '/storyboard-01.jpg',
  '/storyboard-02.jpg',
  '/storyboard-03.jpg',
  '/storyboard-04.jpg',
  '/storyboard-05.jpg',
  '/storyboard-06.jpg',
  '/timeline-01.jpg',
  '/timeline-02.jpg',
  '/timeline-03.jpg',
];

const PROJECT_STATUS_LABELS: Record<Project['status'], string> = {
  draft: 'Draft',
  onboarding: 'Setup',
  skeleton_review: 'Building Review Pack',
  generating_assets: 'Building Review Pack',
  reference_review: 'Reference Review',
  generating_frames: 'Generating Frames',
  timeline_review: 'Timeline Review',
  generating_video: 'Rendering Video',
  complete: 'Complete',
};

function getStoredProjectId(key: string): string | null {
  if (typeof window === 'undefined') {
    return null;
  }
  return window.localStorage.getItem(key);
}

function consumeSessionValue(key: string): string | null {
  if (typeof window === 'undefined') {
    return null;
  }
  const value = window.sessionStorage.getItem(key);
  if (value) {
    window.sessionStorage.removeItem(key);
  }
  return value;
}

export function HomeScreen() {
  const { projects, selectProject, setCurrentView, currentProject } = useMorpheusStore();
  const [showNewProjectModal, setShowNewProjectModal] = useState(false);
  const [showHowItWorks, setShowHowItWorks] = useState(false);
  const [newProjectName, setNewProjectName] = useState('');
  const [displayProjects, setDisplayProjects] = useState<Project[]>(projects);
  const [actionError, setActionError] = useState<string | null>(() =>
    consumeSessionValue(HOME_ACTION_ERROR_SESSION_KEY),
  );
  const [isCreatingProject, setIsCreatingProject] = useState(false);
  const [openingProjectId, setOpeningProjectId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null);
  const [deletingProjectId, setDeletingProjectId] = useState<string | null>(null);
  const [showAllProjects, setShowAllProjects] = useState(false);
  const [lastOpenedProjectId, setLastOpenedProjectId] = useState<string | null>(() =>
    getStoredProjectId(LAST_OPENED_PROJECT_KEY),
  );
  const [showSplash, setShowSplash] = useState(() => {
    if (typeof window === 'undefined') {
      return false;
    }
    return window.sessionStorage.getItem(HOME_SPLASH_SESSION_KEY) !== '1';
  });
  const [isSplashFading, setIsSplashFading] = useState(false);

  const rememberProject = (projectId: string) => {
    setLastOpenedProjectId(projectId);
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(LAST_OPENED_PROJECT_KEY, projectId);
    }
  };

  const openCreateProjectModal = () => {
    setActionError(null);
    setShowNewProjectModal(true);
  };

  const restoreHomeWithError = (message: string) => {
    if (typeof window !== 'undefined') {
      window.sessionStorage.setItem(HOME_ACTION_ERROR_SESSION_KEY, message);
    }
    setActionError(message);
    selectProject(null);
    setCurrentView('home');
  };

  useEffect(() => {
    let cancelled = false;
    let refreshTimer: number | undefined;

    async function hydrateProjects(surfaceErrors: boolean) {
      if (!desktopService.isAvailable()) {
        if (!cancelled) {
          setDisplayProjects(projects);
        }
        return;
      }
      try {
        const page = await desktopService.listProjects();
        if (!cancelled) {
          setDisplayProjects(page.items);
        }
      } catch (error) {
        console.error('Failed to load desktop projects:', error);
        if (!cancelled) {
          if (surfaceErrors) {
            setActionError('Failed to load projects.');
          }
          setDisplayProjects(projects);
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
          if (!cancelled && desktopService.isAvailable()) {
            scheduleRefresh();
          }
        });
      }, nextDelay());
    };

    void hydrateProjects(true);
    if (desktopService.isAvailable()) {
      scheduleRefresh();
    }

    return () => {
      cancelled = true;
      if (refreshTimer !== undefined) {
        window.clearTimeout(refreshTimer);
      }
    };
  }, [projects]);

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
    if (desktopService.isElectronHost() && !desktopService.isAvailable()) {
      setActionError('Desktop bridge unavailable. Fully restart Morpheus and try again.');
      return;
    }
    if (!desktopService.isAvailable()) {
      setActionError('Project service is unavailable. Start the local gateway or reconnect to the web workspace and try again.');
      return;
    }
    setIsCreatingProject(true);
    try {
      const created = await desktopService.createProject({
        name: newProjectName,
        // Description intentionally empty — the pipeline's enrichment phase
        // generates a coverSummary from the uploaded brief, which the
        // project selection card picks up automatically (see projectSummary
        // fallback below). Asking the user to type one at creation time was
        // redundant and often skipped.
        description: '',
        creativityLevel: 'balanced',
        frameBudget: 'auto',
        mediaStyle: 'live_clear',
      });
      if (!created) {
        setActionError('Project creation returned no project. Restart Morpheus and try again.');
        return;
      }
      const selected = await desktopService.selectProject(created.id);
      if (!selected) {
        setActionError('Project runtime failed to start. Check the gateway or runtime logs and try again.');
        return;
      }
      rememberProject(created.id);
      setDisplayProjects((prev) => [created, ...prev.filter((project) => project.id !== created.id)]);
      // Intentionally do NOT call selectProject(created) here. Setting
      // currentProject in the store triggers the App.tsx effect that
      // auto-navigates to onboarding/project view; we want the user to
      // stay on the project selection page so the fresh card shows up
      // in the grid and they can click it deliberately. Matches the
      // Figma / Notion pattern (create space → pick space → enter).
      setShowNewProjectModal(false);
      setNewProjectName('');
    } catch (error) {
      console.error('Failed to create project:', error);
      setActionError(error instanceof Error ? error.message : 'Failed to create project.');
    } finally {
      setIsCreatingProject(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || deletingProjectId) {
      return;
    }
    const targetId = deleteTarget.id;
    setDeletingProjectId(targetId);
    setActionError(null);
    try {
      await desktopService.deleteProject(targetId);
      // Optimistic + authoritative: drop the card immediately, then pull
      // the refreshed list on the next hydrate tick. Keeps the UI
      // responsive even if Storage-object deletion is slow.
      setDisplayProjects((prev) => prev.filter((project) => project.id !== targetId));
      if (currentProject?.id === targetId) {
        selectProject(null);
      }
      setDeleteTarget(null);
    } catch (error) {
      console.error('Failed to delete project:', error);
      setActionError(error instanceof Error ? error.message : 'Failed to delete project.');
    } finally {
      setDeletingProjectId(null);
    }
  };

  const handleProjectClick = async (project: Project) => {
    if (openingProjectId) {
      // Don't fire a second select while one is already in flight \u2014 the runtime
      // backend can only spawn one project at a time and a double-click would
      // otherwise race the response and surface a confusing 502.
      return;
    }
    setActionError(null);
    if (desktopService.isElectronHost() && !desktopService.isAvailable()) {
      setActionError('Desktop bridge unavailable. Fully restart Morpheus and try again.');
      return;
    }
    if (!desktopService.isAvailable()) {
      setActionError('Project service is unavailable. Start the local gateway or reconnect to the web workspace and try again.');
      return;
    }
    // Navigate to ProjectWorkspace immediately so the user sees the
    // standard PageLoader instead of sitting on a small card spinner
    // for 20-60s while the runtime sidecar cold-spawns. PageLoader's
    // own retry loop polls /api/projects/:id/workspace until the
    // backend is ready. The handleProjectClick async work below
    // (desktopService.selectProject) is advisory — it kicks the
    // backend to spawn, but the workspace fetch is what the user's
    // waiting on anyway.
    setOpeningProjectId(project.id);
    rememberProject(project.id);
    selectProject(project);
    try {
      const selected = await desktopService.selectProject(project.id);
      if (!selected) {
        restoreHomeWithError('Project runtime failed to start. Check the gateway or runtime logs and try again.');
        return;
      }
    } catch (error) {
      console.error('Failed to select project:', error);
      restoreHomeWithError(error instanceof Error ? error.message : 'Failed to open project.');
    } finally {
      setOpeningProjectId(null);
    }
  };

  const sortedProjects = useMemo(
    () =>
      [...displayProjects].sort(
        (left, right) => new Date(right.updatedAt).getTime() - new Date(left.updatedAt).getTime(),
      ),
    [displayProjects],
  );

  const featuredProject = useMemo(() => {
    if (!sortedProjects.length) {
      return null;
    }
    return (
      sortedProjects.find((project) => project.id === lastOpenedProjectId) ?? sortedProjects[0] ?? null
    );
  }, [lastOpenedProjectId, sortedProjects]);

  const recentProjects = useMemo(
    () => sortedProjects.filter((project) => project.id !== featuredProject?.id),
    [featuredProject?.id, sortedProjects],
  );
  const visibleProjects = showAllProjects
    ? recentProjects
    : recentProjects.slice(0, RECENT_PROJECT_LIMIT);
  const hasHiddenProjects = recentProjects.length > RECENT_PROJECT_LIMIT;

  const getProjectCover = (index: number) => PROJECT_COVERS[index % PROJECT_COVERS.length];
  const coverForProject = (project: Project, index: number) =>
    withBridgeAccessToken(project.coverImageUrl) || getProjectCover(index);

  const formatDate = (date: Date) =>
    new Intl.DateTimeFormat('en-US', {
      month: 'short',
      day: 'numeric',
    }).format(new Date(date));

  const projectSummary = (project: Project) =>
    project.coverSummary ||
    project.description ||
    'Open the workspace to continue shaping cast, scenes, and timeline output.';

  const activeProjects = sortedProjects.filter((project) => project.status !== 'complete').length;
  const completedProjects = sortedProjects.filter((project) => project.status === 'complete').length;
  const averageProgress = sortedProjects.length
    ? Math.round(
        sortedProjects.reduce((sum, project) => sum + project.progress, 0) / sortedProjects.length,
      )
    : 0;

  const renderProjectCard = (project: Project, index: number) => {
    const isOpening = openingProjectId === project.id;
    const isDeletingThis = deletingProjectId === project.id;
    return (
      <div key={project.id} className="directory-project-card-wrap">
        <button
          type="button"
          className={`directory-project-card${isOpening ? ' is-opening' : ''}`}
          data-testid={`project-card-${project.id}`}
          onClick={() => void handleProjectClick(project)}
          disabled={(Boolean(openingProjectId) && !isOpening) || isDeletingThis}
          aria-busy={isOpening || isDeletingThis}
        >
          <div className="directory-project-card-cover">
            <MediaImage
              src={coverForProject(project, index)}
              alt={project.name}
              className="directory-project-card-image"
            />
            <div className="directory-project-card-gradient" />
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
            <div className="directory-project-card-status">
              <span
                className="status-dot"
                style={{
                  background:
                    project.status === 'complete'
                      ? 'var(--success)'
                      : project.status.includes('generating')
                        ? 'var(--accent)'
                        : 'var(--warning)',
                }}
              />
              <span>{PROJECT_STATUS_LABELS[project.status]}</span>
            </div>
          </div>
          <div className="directory-project-card-body">
            <div className="directory-project-card-head">
              <span className="directory-project-card-title">{project.name}</span>
              <span className="directory-project-card-progress">{project.progress}%</span>
            </div>
            <p className="directory-project-card-summary">{projectSummary(project)}</p>
            <div className="directory-project-card-meta">
              <span>{formatDate(project.updatedAt)}</span>
              <span>{project.creativityLevel}</span>
            </div>
          </div>
        </button>
        {/* Delete lives outside the card <button> so clicking the trash
            doesn't also fire the open-project handler. stopPropagation is
            paranoia for event bubbling edge cases. */}
        <button
          type="button"
          className="directory-project-card-delete"
          data-testid={`project-card-delete-${project.id}`}
          onClick={(event) => {
            event.stopPropagation();
            event.preventDefault();
            setDeleteTarget(project);
          }}
          disabled={isOpening || isDeletingThis || Boolean(deletingProjectId)}
          aria-label={`Delete ${project.name}`}
          title={`Delete ${project.name}`}
        >
          <Trash2 size={14} />
        </button>
      </div>
    );
  };

  return (
    <div className="home-screen home-directory-screen">
      {showSplash ? (
        <section className={`home-splash ${isSplashFading ? 'is-fading' : ''}`.trim()}>
          <div className="home-splash-background">
            <img src="/hero-lighthouse.jpg" alt="Morpheus Studio splash" />
          </div>
          <div className="home-splash-vignette" />
          <div className="home-splash-copy">
            <span className="hero-eyebrow">Morpheus Studio</span>
            <h1 className="home-splash-title">Build the visual world before the first final render.</h1>
            <p className="home-splash-subtitle">
              Loading your project directory, recent work, and cover art.
            </p>
            <div className="home-splash-progress" aria-hidden="true">
              <span className="home-splash-progress-bar" />
            </div>
          </div>
        </section>
      ) : null}

      <section className={`project-directory ${showSplash ? 'is-obscured' : 'is-ready'}`.trim()}>
        <div className="project-directory-header">
          <div className="project-directory-title-block">
            <span className="section-kicker">Project Directory</span>
            <h1 className="project-directory-title">Projects first, workspace one click away.</h1>
            <p className="project-directory-description">
              The latest project stays on top, recent productions stay centered, and the full directory opens only when you want it.
            </p>
          </div>
          <div className="project-directory-actions">
            <button
              type="button"
              className="btn-secondary project-directory-action"
              data-testid="home-see-how-it-works"
              onClick={() => setShowHowItWorks(true)}
            >
              <Sparkles size={15} />
              How it works
            </button>
            <button
              type="button"
              className="btn-accent project-directory-action"
              data-testid="home-start-creating"
              onClick={openCreateProjectModal}
            >
              <Plus size={15} />
              New project
            </button>
          </div>
        </div>

        {actionError ? (
          <div className="inline-alert" data-testid="home-action-error">
            {actionError}
          </div>
        ) : null}

        {featuredProject ? (
          <div className="project-directory-top">
            <button
              type="button"
              className={`directory-feature-card glass-panel${openingProjectId === featuredProject.id ? ' is-opening' : ''}`}
              data-testid={`featured-project-${featuredProject.id}`}
              onClick={() => void handleProjectClick(featuredProject)}
              disabled={Boolean(openingProjectId) && openingProjectId !== featuredProject.id}
              aria-busy={openingProjectId === featuredProject.id}
            >
              <div className="directory-feature-visual">
                <MediaImage
                  src={coverForProject(featuredProject, 0)}
                  alt={featuredProject.name}
                  className="directory-feature-image"
                  eager
                />
                <div className="directory-feature-gradient" />
                {openingProjectId === featuredProject.id ? (
                  <div className="directory-project-card-loading" aria-hidden>
                    <Loader2 size={18} className="btn-spinner" />
                    <span>Opening…</span>
                  </div>
                ) : null}
                <div className="directory-feature-badges">
                  <span className="directory-feature-chip">
                    {featuredProject.id === lastOpenedProjectId ? 'Last opened' : 'Latest update'}
                  </span>
                  <span className="directory-feature-chip is-muted">
                    {PROJECT_STATUS_LABELS[featuredProject.status]}
                  </span>
                </div>
              </div>
              <div className="directory-feature-body">
                <span className="directory-feature-kicker">Resume first</span>
                <h2 className="directory-feature-title">{featuredProject.name}</h2>
                <p className="directory-feature-summary">{projectSummary(featuredProject)}</p>
                <div className="directory-feature-meta">
                  <span>
                    <Clock3 size={13} />
                    Updated {formatDate(featuredProject.updatedAt)}
                  </span>
                  <span>{featuredProject.progress}% ready</span>
                  <span>{featuredProject.creativityLevel}</span>
                </div>
                <span className="directory-feature-cta">
                  {openingProjectId === featuredProject.id ? (
                    <>
                      <Loader2 size={14} className="btn-spinner" />
                      Opening workspace…
                    </>
                  ) : (
                    <>
                      Open workspace
                      <ArrowRight size={14} />
                    </>
                  )}
                </span>
              </div>
            </button>

            <aside className="directory-stats-panel glass-panel">
              <span className="section-kicker">Overview</span>
              <div className="directory-stats-grid">
                <div className="directory-stat">
                  <strong>{sortedProjects.length}</strong>
                  <span>projects tracked</span>
                </div>
                <div className="directory-stat">
                  <strong>{activeProjects}</strong>
                  <span>in progress</span>
                </div>
                <div className="directory-stat">
                  <strong>{completedProjects}</strong>
                  <span>completed</span>
                </div>
                <div className="directory-stat">
                  <strong>{averageProgress}%</strong>
                  <span>average readiness</span>
                </div>
              </div>
              <button
                type="button"
                className="directory-folder-link"
                onClick={() => void handleProjectClick(featuredProject)}
              >
                <FolderOpen size={15} />
                Jump back into the last opened project
              </button>
            </aside>
          </div>
        ) : (
          <div className="directory-empty-state glass-panel">
            <span className="workspace-empty-kicker">Fresh directory</span>
            <h2>No projects yet.</h2>
            <p>Start a project and Morpheus will generate the workspace, directory cover art, and the first review pack from here.</p>
            <button type="button" className="btn-accent" onClick={openCreateProjectModal}>
              <Plus size={15} />
              Create the first project
            </button>
          </div>
        )}

        <section className="directory-recent-section glass-panel">
          <div className="directory-section-header">
            <div>
              <span className="section-kicker">Recent Projects</span>
              <h2 className="directory-section-title">Recent projects stay centered.</h2>
              <p className="directory-section-description">
                Keep the current work visible without scrolling through duplicate layouts.
              </p>
            </div>
            {hasHiddenProjects ? (
              <button
                type="button"
                className="btn-secondary directory-browse-toggle"
                onClick={() => setShowAllProjects((value) => !value)}
              >
                {showAllProjects ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                {showAllProjects ? 'Show fewer' : 'Browse all'}
              </button>
            ) : null}
          </div>

          {visibleProjects.length > 0 ? (
            <div className="directory-project-grid">
              {visibleProjects.map((project, index) => renderProjectCard(project, index + 1))}
            </div>
          ) : featuredProject ? (
            <div className="directory-recent-empty">
              <p>The featured project is currently the only project in the directory.</p>
            </div>
          ) : null}
        </section>
      </section>

      {showNewProjectModal ? (
        <div
          className="modal-overlay"
          data-testid="create-project-modal"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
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
              <h3 className="modal-title">Create New Project</h3>
              <p className="modal-subtitle">
                Start your creative journey. You can always change these details later.
              </p>
            </div>

            {actionError ? (
              <div className="inline-alert" data-testid="create-project-error">
                {actionError}
              </div>
            ) : null}

            <div className="modal-form-group">
              <label className="field-label">Project Name *</label>
              <input
                type="text"
                className="input-field"
                data-testid="create-project-name"
                placeholder="e.g., The Lighthouse"
                value={newProjectName}
                onChange={(event) => setNewProjectName(event.target.value)}
                autoFocus
              />
              <p className="field-hint">
                A short summary generates automatically once you upload your brief and the pipeline runs its first enrichment pass.
              </p>
            </div>

            <div className="modal-actions">
              <button
                type="button"
                className="btn-secondary"
                data-testid="create-project-cancel"
                onClick={() => setShowNewProjectModal(false)}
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
                  'Create Project'
                )}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      <HowItWorksModal isOpen={showHowItWorks} onClose={() => setShowHowItWorks(false)} />

      {deleteTarget ? (
        <div className="modal-overlay" role="dialog" aria-modal="true" aria-labelledby="delete-project-title">
          <div className="modal-dialog modal-dialog-danger">
            <h2 id="delete-project-title" className="modal-title">Delete "{deleteTarget.name}"?</h2>
            <p className="modal-body-text">
              This removes the project from your directory, clears its generated frames,
              clips, and references from storage, and deletes its database rows. This
              cannot be undone.
            </p>
            <div className="modal-actions">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setDeleteTarget(null)}
                disabled={Boolean(deletingProjectId)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger"
                data-testid="confirm-delete-project"
                onClick={() => void handleConfirmDelete()}
                disabled={Boolean(deletingProjectId)}
              >
                {deletingProjectId ? (
                  <>
                    <Loader2 size={14} className="btn-spinner" />
                    <span>Deleting…</span>
                  </>
                ) : (
                  'Delete project'
                )}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
