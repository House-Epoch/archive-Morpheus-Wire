import { useEffect, useMemo, useState } from 'react';
import { BriefcaseBusiness, Bug, RefreshCw } from 'lucide-react';
import {
  fetchAllPlatformProjects,
  type PlatformProject,
} from '../../lib/adminConsoleApi';
import { ProjectsHub } from './ProjectsHub';
import { ProjectDebugView } from './ProjectDebugView';

type SectionTab = 'registry' | 'directory';

function formatTimeAgo(value: string | null | undefined): string {
  if (!value) return '—';
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return '—';
  const seconds = Math.max(0, Math.floor((Date.now() - then) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

function statusPillClass(status: string): string {
  const normalized = status.toLowerCase();
  if (normalized.includes('fail') || normalized.includes('error')) return 'failed';
  if (normalized.includes('complete') || normalized.includes('done')) return 'succeeded';
  if (normalized.includes('run') || normalized.includes('generat') || normalized.includes('progress')) return 'running';
  return 'queued';
}

export function ProjectsSection({
  teamId,
  accessToken,
  isSuperAdmin,
}: {
  teamId: string;
  accessToken: string;
  isSuperAdmin: boolean;
}) {
  const [tab, setTab] = useState<SectionTab>('registry');
  const [projects, setProjects] = useState<PlatformProject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [debugProject, setDebugProject] = useState<PlatformProject | null>(null);

  const loadProjects = async () => {
    setLoading(true);
    try {
      const { projects: rows } = await fetchAllPlatformProjects(teamId, {
        accessToken,
        limit: 500,
      });
      setProjects(rows);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load projects');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadProjects();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teamId, accessToken]);

  const statuses = useMemo(
    () => [...new Set(projects.map((p) => p.status).filter(Boolean))].sort(),
    [projects],
  );

  const filtered = useMemo(() => {
    const query = search.trim().toLowerCase();
    return projects.filter((project) => {
      if (statusFilter && project.status !== statusFilter) return false;
      if (!query) return true;
      return (
        project.name.toLowerCase().includes(query)
        || (project.owner_email || '').toLowerCase().includes(query)
        || project.id.toLowerCase().includes(query)
      );
    });
  }, [projects, search, statusFilter]);

  if (debugProject) {
    return (
      <ProjectDebugView
        teamId={teamId}
        accessToken={accessToken}
        projectId={debugProject.id}
        projectName={debugProject.name}
        onBack={() => setDebugProject(null)}
      />
    );
  }

  return (
    <div className="admin-console-usage-hub">
      <header className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Projects</p>
          <h3><BriefcaseBusiness size={16} /> Project registry</h3>
          <p>Every project for every user — status, owner, activity. Open a row for its Debug View.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <button
            type="button"
            className="admin-console-usage-refresh"
            onClick={() => void loadProjects()}
            title="Refresh"
          >
            <RefreshCw size={14} />
          </button>
        </div>
      </header>

      <div className="admin-console-section-tabs">
        <button type="button" className={tab === 'registry' ? 'is-active' : ''} onClick={() => setTab('registry')}>
          Registry ({projects.length})
        </button>
        <button type="button" className={tab === 'directory' ? 'is-active' : ''} onClick={() => setTab('directory')}>
          Directory & demo
        </button>
      </div>

      {tab === 'directory' ? (
        <ProjectsHub accessToken={accessToken} isSuperAdmin={isSuperAdmin} />
      ) : (
        <>
          <div className="admin-console-usage-header-controls" style={{ marginBottom: 12 }}>
            <input
              className="admin-console-search"
              placeholder="Search project, owner, or id…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <select
              className="admin-console-search"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="">All statuses</option>
              {statuses.map((status) => (
                <option key={status} value={status}>{status}</option>
              ))}
            </select>
          </div>

          {error ? <div className="admin-console-usage-error">{error}</div> : null}
          {loading ? (
            <div className="admin-console-card">Loading projects…</div>
          ) : filtered.length ? (
            <div className="admin-console-jobs-table-wrapper">
              <table className="admin-console-jobs-table">
                <thead>
                  <tr>
                    <th>Project</th>
                    <th>Owner</th>
                    <th>Status</th>
                    <th>Progress</th>
                    <th>Gate</th>
                    <th>Last activity</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((project) => (
                    <tr
                      key={project.id}
                      className="admin-console-row-clickable"
                      onClick={() => setDebugProject(project)}
                    >
                      <td>
                        <strong>{project.name}</strong>
                        <div className="admin-console-ledger-meta">{project.id}</div>
                      </td>
                      <td>
                        {project.owner_email || '—'}
                        {project.staff_made ? <span className="admin-console-internal-badge">staff</span> : null}
                      </td>
                      <td>
                        <span className={`admin-console-status admin-console-status-${statusPillClass(project.status)}`}>
                          {project.status}
                        </span>
                      </td>
                      <td>{project.progress != null ? `${project.progress}%` : '—'}</td>
                      <td>{project.current_gate || '—'}</td>
                      <td>{formatTimeAgo(project.updated_at)}</td>
                      <td>
                        <button
                          type="button"
                          className="admin-console-back"
                          onClick={(event) => {
                            event.stopPropagation();
                            setDebugProject(project);
                          }}
                        >
                          <Bug size={13} /> Debug
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="admin-console-usage-empty">No projects match the current filters.</p>
          )}
        </>
      )}
    </div>
  );
}
