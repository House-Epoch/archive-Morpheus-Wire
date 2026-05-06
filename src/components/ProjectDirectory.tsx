import { useMemo, useState } from 'react';
import { formatRoleLabel } from '../permissions';
import type { ProjectSummary, ViewerState } from '../types';

interface ProjectDirectoryProps {
  projects: ProjectSummary[];
  viewer: ViewerState;
  supportEmail: string;
  selectedProjectId: string | null;
  onSelectProject(projectId: string): void;
  onOpenNewsMore(): void;
  onOpenAdminConsole?(): void;
}

function ProjectImage({ project }: { project: ProjectSummary }) {
  const [imageSrc, setImageSrc] = useState(project.coverUrl ?? project.fallbackCoverUrl);

  return (
    <img
      src={imageSrc}
      alt={project.title}
      onError={() => {
        if (imageSrc !== project.fallbackCoverUrl) {
          setImageSrc(project.fallbackCoverUrl);
        }
      }}
    />
  );
}

function formatShortDate(value: string) {
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
  }).format(new Date(value));
}

export function ProjectDirectory({
  projects,
  viewer,
  supportEmail,
  selectedProjectId,
  onSelectProject,
  onOpenNewsMore,
  onOpenAdminConsole,
}: ProjectDirectoryProps) {
  const [showAll, setShowAll] = useState(false);

  const featuredProject = useMemo(() => {
    return projects.find((project) => project.id === selectedProjectId) ?? projects[0] ?? null;
  }, [projects, selectedProjectId]);

  const recentProjects = useMemo(() => {
    return projects.filter((project) => project.id !== featuredProject?.id);
  }, [featuredProject?.id, projects]);

  const visibleProjects = showAll ? recentProjects : recentProjects.slice(0, 4);
  const hasHiddenProjects = recentProjects.length > 4;
  const recentlyUpdatedCount = useMemo(() => {
    const lastSevenDaysMs = 7 * 24 * 60 * 60 * 1000;
    const now = Date.now();
    return projects.filter((project) => now - new Date(project.updatedAt).getTime() <= lastSevenDaysMs)
      .length;
  }, [projects]);

  const latestUpdatedLabel = featuredProject ? formatShortDate(featuredProject.updatedAt) : 'N/A';

  return (
    <section className="project-directory is-ready">
      <div className="project-directory-header">
        <div className="project-directory-title-block">
          <span className="section-kicker">Project directory</span>
          <h1 className="project-directory-title">Projects first, team controls one click away.</h1>
          <p className="project-directory-description">
            The latest project stays on top, recent productions stay centered, and internal controls
            only appear when your grant includes them.
          </p>
        </div>
        <div className="project-directory-actions">
          <button
            className="secondary-button project-directory-action"
            data-guide-id="directory-news-more"
            type="button"
            onClick={onOpenNewsMore}
          >
            News &amp; More
          </button>
          {viewer.canSeeAdminPanel && onOpenAdminConsole ? (
            <button
              className="secondary-button project-directory-action"
              data-guide-id="directory-admin-console"
              type="button"
              onClick={onOpenAdminConsole}
            >
              Granted: Internal team console
            </button>
          ) : null}
          <button
            className="secondary-button project-directory-action directory-browse-toggle"
            data-guide-id="browse-all-projects"
            type="button"
            onClick={() => setShowAll((value) => !value)}
          >
            {showAll ? 'Show fewer' : 'Browse all'}
          </button>
        </div>
      </div>

      {featuredProject ? (
        <div className="project-directory-top">
          <button
            className="directory-feature-card glass-card"
            data-guide-id="featured-project"
            type="button"
            onClick={() => onSelectProject(featuredProject.id)}
          >
            <div className="directory-feature-visual">
              <ProjectImage project={featuredProject} />
              <div className="directory-feature-gradient" />
              <div className="directory-feature-badges">
                <span className="directory-feature-chip">Last opened / featured</span>
                <span className="directory-feature-chip is-muted">Rank {featuredProject.featuredRank}</span>
              </div>
            </div>
            <div className="directory-feature-body">
              <span className="directory-feature-kicker">Resume first</span>
              <h2 className="directory-feature-title">{featuredProject.title}</h2>
              <p className="directory-feature-summary">
                {featuredProject.summary ||
                  featuredProject.tagline ||
                  'Open the directory entry to continue the current production track.'}
              </p>
              <div className="directory-feature-meta">
                <span>Updated {formatShortDate(featuredProject.updatedAt)}</span>
                <span>{formatRoleLabel(viewer.role)}</span>
                <span>{featuredProject.slug}</span>
              </div>
              <span className="directory-feature-cta">Keep this project selected</span>
            </div>
          </button>

          <aside className="directory-stats-panel glass-card">
            <span className="section-kicker">Overview</span>
            <div className="directory-stats-grid">
              <div className="directory-stat">
                <strong>{projects.length}</strong>
                <span>projects tracked</span>
              </div>
              <div className="directory-stat">
                <strong>{recentlyUpdatedCount}</strong>
                <span>updated this week</span>
              </div>
              <div className="directory-stat">
                <strong>{viewer.demoProjectsRemaining}</strong>
                <span>demo tokens left</span>
              </div>
              <div className="directory-stat">
                <strong>{latestUpdatedLabel}</strong>
                <span>latest update</span>
              </div>
            </div>
            <div className="directory-folder-link">
              Support channel:
              <a href={`mailto:${supportEmail}`}>{supportEmail}</a>
            </div>
            <button className="directory-news-link" type="button" onClick={onOpenNewsMore}>
              <span>News &amp; More</span>
              <strong>Release notes, access updates, and project help</strong>
            </button>
          </aside>
        </div>
      ) : (
        <div className="directory-empty-state glass-card">
          <span className="section-kicker">Fresh directory</span>
          <h2>No projects yet.</h2>
          <p>
            Once a project is published, it will surface here first with recent work centered below it.
          </p>
        </div>
      )}

      <section className="directory-recent-section glass-card">
        <div className="directory-section-header">
          <div>
            <span className="section-kicker">Recent projects</span>
            <h2 className="directory-section-title">Recent projects stay centered.</h2>
            <p className="directory-section-description">
              Keep the current work visible without scrolling through duplicate layouts.
            </p>
          </div>
          <div className="directory-status">
            <span className="role-pill">{formatRoleLabel(viewer.role)}</span>
            <span className="role-pill muted">
              {viewer.usagePolicy === 'unrestricted'
                ? 'Unlimited usage'
                : viewer.usagePolicy === 'heavy_rate_limited'
                  ? 'Heavy rate limit'
                  : viewer.usagePolicy === 'trial'
                    ? 'Trial usage'
                    : 'Standard usage'}
            </span>
          </div>
        </div>

        {visibleProjects.length > 0 ? (
          <div className="directory-project-grid">
            {visibleProjects.map((project) => (
              <button
                key={project.id}
                className={`directory-project-card ${selectedProjectId === project.id ? 'is-selected' : ''}`}
                type="button"
                onClick={() => onSelectProject(project.id)}
              >
                <div className="directory-project-card-cover">
                  <ProjectImage project={project} />
                  <div className="directory-project-card-gradient" />
                </div>
                <div className="directory-project-card-body">
                  <div className="directory-project-card-header">
                    <div>
                      <h3 className="directory-project-card-title">{project.title}</h3>
                      <p className="directory-project-card-tagline">
                        {project.tagline || 'Private project entry'}
                      </p>
                    </div>
                    <span className="directory-project-card-rank">#{project.featuredRank}</span>
                  </div>
                  <p className="directory-project-card-summary">
                    {project.summary || 'Open the directory entry to continue.'}
                  </p>
                  <div className="directory-project-card-meta">
                    <span>{formatShortDate(project.updatedAt)}</span>
                    <span>{project.slug}</span>
                  </div>
                </div>
              </button>
            ))}
          </div>
        ) : featuredProject ? (
          <div className="directory-recent-empty">
            <p>The featured project is currently the only project in the directory.</p>
          </div>
        ) : null}

        {!hasHiddenProjects && recentProjects.length > 0 ? (
          <p className="directory-recent-footnote">The latest project is featured above, so the recent strip stays concise.</p>
        ) : null}
      </section>
    </section>
  );
}
