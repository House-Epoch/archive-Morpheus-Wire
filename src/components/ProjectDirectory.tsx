import { useMemo, useState } from 'react';
import { formatRoleLabel } from '../permissions';
import type { ProjectSummary, ViewerState } from '../types';

interface ProjectDirectoryProps {
  projects: ProjectSummary[];
  viewer: ViewerState;
  supportEmail: string;
  selectedProjectId: string | null;
  onSelectProject(projectId: string): void;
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

export function ProjectDirectory({
  projects,
  viewer,
  supportEmail,
  selectedProjectId,
  onSelectProject,
}: ProjectDirectoryProps) {
  const [showAll, setShowAll] = useState(false);

  const featuredProject = useMemo(() => {
    return (
      projects.find((project) => project.id === selectedProjectId) ??
      projects[0] ??
      null
    );
  }, [projects, selectedProjectId]);

  const recentProjects = useMemo(() => {
    return projects.filter((project) => project.id !== featuredProject?.id).slice(0, 3);
  }, [featuredProject?.id, projects]);

  const allProjects = useMemo(() => {
    return projects.filter((project) => project.id !== featuredProject?.id);
  }, [featuredProject?.id, projects]);

  return (
    <section className="directory-shell">
      <header className="directory-header">
        <div>
          <p className="eyebrow">Project directory</p>
          <h1>Welcome back, {viewer.email || 'operator'}.</h1>
          <p className="body-copy">
            Whitelist role: <strong>{formatRoleLabel(viewer.role)}</strong>. Support channel:{' '}
            <a href={`mailto:${supportEmail}`}>{supportEmail}</a>.
          </p>
        </div>
        <div className="directory-status">
          <span className="role-pill">
            {viewer.usagePolicy === 'unrestricted'
              ? 'Unlimited usage'
              : viewer.usagePolicy === 'heavy_rate_limited'
                ? 'Heavy rate limit'
                : viewer.usagePolicy === 'trial'
                  ? 'Trial usage'
                  : 'Standard usage'}
          </span>
          {viewer.demoProjectLimit !== null ? (
            <span className="role-pill muted">
              {viewer.demoProjectsRemaining} demo token
              {viewer.demoProjectsRemaining === 1 ? '' : 's'} left
            </span>
          ) : null}
        </div>
      </header>

      {featuredProject ? (
        <article className="featured-project glass-card" data-guide-id="featured-project">
          <div className="featured-media">
            <ProjectImage project={featuredProject} />
          </div>
          <div className="featured-copy">
            <p className="eyebrow">Last opened / featured</p>
            <h2>{featuredProject.title}</h2>
            <p className="featured-tagline">{featuredProject.tagline || 'Private project directory entry'}</p>
            <p className="body-copy">{featuredProject.summary || 'Add a summary from the admin console to flesh out the project brief.'}</p>
            <div className="status-row">
              <span className="role-pill">Updated {new Date(featuredProject.updatedAt).toLocaleDateString()}</span>
              <span className="role-pill muted">Slug: {featuredProject.slug}</span>
            </div>
          </div>
        </article>
      ) : (
        <div className="glass-card empty-card">
          <h2>No projects are published yet.</h2>
          <p className="body-copy">
            Admins can create the first project entry from the admin console below, then upload a cover into Supabase Storage.
          </p>
        </div>
      )}

      <section className="recent-section">
        <div className="section-heading">
          <h3>Recent projects</h3>
          <button
            className="secondary-button"
            data-guide-id="browse-all-projects"
            onClick={() => setShowAll((value) => !value)}
            type="button"
          >
            {showAll ? 'Collapse' : 'Browse all'}
          </button>
        </div>
        <div className="project-grid compact">
          {recentProjects.map((project) => (
            <button
              key={project.id}
              className={`project-card ${selectedProjectId === project.id ? 'is-selected' : ''}`}
              type="button"
              onClick={() => onSelectProject(project.id)}
            >
              <div className="project-card-media">
                <ProjectImage project={project} />
              </div>
              <div className="project-card-copy">
                <h4>{project.title}</h4>
                <p>{project.tagline || 'Private project entry'}</p>
              </div>
            </button>
          ))}
        </div>
      </section>

      {showAll ? (
        <section className="all-projects-section">
          <div className="section-heading">
            <h3>All projects</h3>
            <p className="meta-copy">{allProjects.length} additional entries</p>
          </div>
          <div className="project-grid">
            {allProjects.map((project) => (
              <button
                key={project.id}
                className={`project-card ${selectedProjectId === project.id ? 'is-selected' : ''}`}
                type="button"
                onClick={() => onSelectProject(project.id)}
              >
                <div className="project-card-media">
                  <ProjectImage project={project} />
                </div>
                <div className="project-card-copy">
                  <h4>{project.title}</h4>
                  <p>{project.summary || project.tagline || 'Open the directory entry to continue.'}</p>
                </div>
              </button>
            ))}
          </div>
        </section>
      ) : null}
    </section>
  );
}
