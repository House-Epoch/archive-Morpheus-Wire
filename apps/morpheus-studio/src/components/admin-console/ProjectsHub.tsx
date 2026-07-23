import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BriefcaseBusiness,
  CheckCircle2,
  Edit3,
  ExternalLink,
  Info,
  MonitorPlay,
  RefreshCw,
  Save,
  X,
} from 'lucide-react';
import {
  fetchAdminProjects,
  fetchAllPlatformProjects,
  fetchDemoProjectSetting,
  listTeams,
  setExternalDemoProject,
  setPlatformDemoProject,
  updateAdminProject,
  type AdminProject,
  type DemoProjectSetting,
  type PlatformProject,
} from '../../lib/adminConsoleApi';

interface ProjectsHubProps {
  accessToken: string | null;
  isSuperAdmin: boolean;
}

type ProjectSortMode = 'created_desc' | 'updated_desc' | 'name_asc' | 'progress_desc';

function statusBadge(status: string) {
  const colors: Record<string, { bg: string; fg: string }> = {
    active: { bg: 'rgba(34,197,94,0.12)', fg: '#4ade80' },
    complete: { bg: 'rgba(34,197,94,0.12)', fg: '#4ade80' },
    ready: { bg: 'rgba(14,165,233,0.12)', fg: '#38bdf8' },
    generating_assets: { bg: 'rgba(245,158,11,0.12)', fg: '#fbbf24' },
    generating_frames: { bg: 'rgba(245,158,11,0.12)', fg: '#fbbf24' },
    generating_references: { bg: 'rgba(245,158,11,0.12)', fg: '#fbbf24' },
    generating_script: { bg: 'rgba(245,158,11,0.12)', fg: '#fbbf24' },
    entity_review: { bg: 'rgba(99,102,241,0.12)', fg: '#a5b4fc' },
    reference_review: { bg: 'rgba(99,102,241,0.12)', fg: '#a5b4fc' },
    script_review: { bg: 'rgba(99,102,241,0.12)', fg: '#a5b4fc' },
    timeline_review: { bg: 'rgba(99,102,241,0.12)', fg: '#a5b4fc' },
    error: { bg: 'rgba(239,68,68,0.12)', fg: '#f87171' },
    failed: { bg: 'rgba(239,68,68,0.12)', fg: '#f87171' },
    paused: { bg: 'rgba(234,179,8,0.16)', fg: '#fcd34d' },
    canceled: { bg: 'rgba(234,179,8,0.16)', fg: '#fcd34d' },
    cancelled: { bg: 'rgba(234,179,8,0.16)', fg: '#fcd34d' },
    cancel_requested: { bg: 'rgba(234,179,8,0.16)', fg: '#fcd34d' },
    draft: { bg: 'rgba(100,116,139,0.12)', fg: '#a4b5c8' },
    archived: { bg: 'rgba(239,68,68,0.12)', fg: '#f87171' },
  };
  const c = colors[status] ?? colors.draft;
  return (
    <span className="admin-console-badge" style={{ background: c.bg, color: c.fg }}>
      {status}
    </span>
  );
}

function timeAgo(iso: string): string {
  if (!iso) return '';
  const then = new Date(iso).getTime();
  if (!Number.isFinite(then)) return '';
  const seconds = Math.floor((Date.now() - then) / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  const m = Math.floor(seconds / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h ago`;
  const d = Math.floor(h / 24);
  if (d < 30) return `${d}d ago`;
  const mo = Math.floor(d / 30);
  return `${mo}mo ago`;
}

function timestampValue(iso: string | null | undefined): number {
  const value = iso ? new Date(iso).getTime() : 0;
  return Number.isFinite(value) ? value : 0;
}

export function ProjectsHub({ accessToken, isSuperAdmin }: ProjectsHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [projects, setProjects] = useState<AdminProject[]>([]);
  const [platformProjects, setPlatformProjects] = useState<PlatformProject[]>([]);
  const [demoProject, setDemoProject] = useState<DemoProjectSetting | null>(null);
  const [ownerFilter, setOwnerFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [projectSort, setProjectSort] = useState<ProjectSortMode>('created_desc');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [settingDemoProjectId, setSettingDemoProjectId] = useState<string | null>(null);
  const [externalProjectPath, setExternalProjectPath] = useState('');
  const [externalProjectTitle, setExternalProjectTitle] = useState('');
  const [savingExternalDemo, setSavingExternalDemo] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editTagline, setEditTagline] = useState('');
  const [editSummary, setEditSummary] = useState('');
  const [editRank, setEditRank] = useState(100);
  const [editStatus, setEditStatus] = useState('active');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    (async () => {
      try {
        const list = await listTeams({ accessToken });
        if (cancelled) return;
        if (list.length > 0) setTeamId(list[0].id);
      } catch (err) {
        if (!cancelled) setError((err as Error).message);
      }
    })();
    return () => { cancelled = true; };
  }, [accessToken]);

  const loadProjects = useCallback(async () => {
    if (!accessToken || !teamId) return;
    setLoading(true);
    setError(null);
    try {
      // Curated marketing directory + every platform pipeline project
      // load in parallel. Platform projects come from user_projects so
      // we get owner_email + progress for every build a user has run.
      const [adminResult, platformResult, demoResult] = await Promise.all([
        fetchAdminProjects(teamId, { accessToken, limit: 100 }),
        fetchAllPlatformProjects(teamId, { accessToken, limit: 500 }).catch(() => ({
          projects: [] as PlatformProject[],
          limit: 0,
          offset: 0,
        })),
        fetchDemoProjectSetting(teamId, { accessToken }).catch(() => ({ demo_project: null })),
      ]);
      setProjects(adminResult.projects);
      setPlatformProjects(platformResult.projects);
      setDemoProject(demoResult.demo_project);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

  const filteredPlatformProjects = platformProjects
    .filter((p) => {
      if (statusFilter && p.status !== statusFilter) return false;
      if (ownerFilter && !(p.owner_email || '').toLowerCase().includes(ownerFilter.toLowerCase())) {
        return false;
      }
      return true;
    })
    .sort((a, b) => {
      switch (projectSort) {
        case 'updated_desc':
          return timestampValue(b.updated_at) - timestampValue(a.updated_at);
        case 'name_asc':
          return (a.name || a.id).localeCompare(b.name || b.id);
        case 'progress_desc':
          return (b.progress || 0) - (a.progress || 0);
        case 'created_desc':
        default:
          return timestampValue(b.created_at) - timestampValue(a.created_at);
      }
    });

  const distinctStatuses = Array.from(
    new Set(platformProjects.map((p) => p.status).filter(Boolean)),
  ).sort();
  const currentDemoProjectId =
    demoProject?.source_type === 'platform_project' ? demoProject.project_id : null;

  useEffect(() => {
    if (teamId) void loadProjects();
  }, [teamId, loadProjects]);

  const startEdit = (project: AdminProject) => {
    setEditingId(project.id);
    setEditTitle(project.title);
    setEditTagline(project.tagline || '');
    setEditSummary(project.summary || '');
    setEditRank(project.featured_rank);
    setEditStatus(project.status);
  };

  const handleSave = useCallback(async (projectId: string) => {
    if (!accessToken || !teamId) return;
    setSaving(true);
    try {
      await updateAdminProject(teamId, projectId, {
        title: editTitle,
        tagline: editTagline || undefined,
        summary: editSummary || undefined,
        featured_rank: editRank,
        status: editStatus,
      }, { accessToken });
      setEditingId(null);
      await loadProjects();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }, [accessToken, teamId, editTitle, editTagline, editSummary, editRank, editStatus, loadProjects]);

  const handleMakeDemoProject = useCallback(async (project: PlatformProject) => {
    if (!accessToken || !teamId) return;
    setSettingDemoProjectId(project.id);
    setError(null);
    try {
      const result = await setPlatformDemoProject(teamId, project.id, { accessToken });
      setDemoProject(result.demo_project);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSettingDemoProjectId(null);
    }
  }, [accessToken, teamId]);

  const handleSetExternalDemo = useCallback(async () => {
    if (!accessToken || !teamId) return;
    const projectPath = externalProjectPath.trim();
    if (!projectPath) {
      setError('External project path is required.');
      return;
    }
    setSavingExternalDemo(true);
    setError(null);
    try {
      const result = await setExternalDemoProject(teamId, {
        project_path: projectPath,
        title: externalProjectTitle.trim() || undefined,
      }, { accessToken });
      setDemoProject(result.demo_project);
      setExternalProjectPath('');
      setExternalProjectTitle('');
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSavingExternalDemo(false);
    }
  }, [accessToken, teamId, externalProjectPath, externalProjectTitle]);

  if (!accessToken) {
    return (
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Sign in to manage projects.</p>
      </div>
    );
  }

  return (
    <div className="admin-console-usage-hub">
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Platform directory</p>
          <h3>Project Management</h3>
          <p>Every project on morpheuswire.io — metadata, ordering, and publishing status across all users.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <button
            className="admin-console-usage-refresh"
            onClick={loadProjects}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="admin-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      )}

      <section className="admin-console-card" data-testid="admin-console-demo-project">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Landing demo</p>
            <h3>{demoProject?.title || demoProject?.project_id || 'No demo project selected'}</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              {demoProject
                ? `${demoProject.source_type.replace('_', ' ')} · ${demoProject.project_path}`
                : 'Select one staff project for the public featured demo.'}
            </p>
          </div>
          {demoProject ? (
            <span className="admin-console-badge" style={{ background: 'rgba(14,165,233,0.12)', color: '#38bdf8' }}>
              <CheckCircle2 size={13} />
              Current
            </span>
          ) : null}
        </div>
        <div className="admin-console-demo-external-form">
          <input
            type="text"
            value={externalProjectPath}
            onChange={(e) => setExternalProjectPath(e.target.value)}
            placeholder="External database project path"
            style={{ padding: '7px 10px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13, minWidth: 0 }}
          />
          <input
            type="text"
            value={externalProjectTitle}
            onChange={(e) => setExternalProjectTitle(e.target.value)}
            placeholder="Display title"
            style={{ padding: '7px 10px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13, minWidth: 0 }}
          />
          <button
            onClick={() => void handleSetExternalDemo()}
            disabled={savingExternalDemo}
            style={{
              display: 'flex', alignItems: 'center', gap: 6,
              padding: '7px 12px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
              background: '#111827', color: '#fff', fontSize: 12, cursor: savingExternalDemo ? 'default' : 'pointer',
              whiteSpace: 'nowrap',
            }}
          >
            <ExternalLink size={13} />
            {savingExternalDemo ? 'Saving…' : 'Add external'}
          </button>
        </div>
      </section>

      {/* ─────────── All platform pipeline projects ─────────── */}
      <section className="admin-console-card" data-testid="admin-console-all-projects">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">All platform projects</p>
            <h3>
              {filteredPlatformProjects.length} of {platformProjects.length} project
              {platformProjects.length !== 1 ? 's' : ''} on morpheuswire.io
            </h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              Every pipeline run any user has started — name, owner, progress, and status.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <input
              type="text"
              value={ownerFilter}
              onChange={(e) => setOwnerFilter(e.target.value)}
              placeholder="Filter by owner email"
              style={{ padding: '6px 10px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13, minWidth: 200 }}
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              style={{ padding: '6px 10px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
            >
              <option value="">All statuses</option>
              {distinctStatuses.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
            <select
              value={projectSort}
              onChange={(e) => setProjectSort(e.target.value as ProjectSortMode)}
              aria-label="Sort projects"
              style={{ padding: '6px 10px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
            >
              <option value="created_desc">Latest projects</option>
              <option value="updated_desc">Recently updated</option>
              <option value="name_asc">Name A-Z</option>
              <option value="progress_desc">Progress high-low</option>
            </select>
          </div>
        </div>
        {filteredPlatformProjects.length === 0 && !loading ? (
          <div className="admin-console-usage-empty">
            <BriefcaseBusiness size={20} />
            <p>{platformProjects.length === 0 ? 'No platform projects found yet.' : 'No projects match the current filters.'}</p>
          </div>
        ) : (
          <div className="admin-console-permission-table">
            {filteredPlatformProjects.map((project) => (
              <div
                className="admin-console-permission-row"
                key={project.id}
                data-testid={`admin-console-platform-project-${project.id}`}
              >
                <div style={{ flex: 1, minWidth: 0 }}>
                  <strong style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {project.name || project.id}
                  </strong>
                  <span className="block text-xs text-gray-500" style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                    {project.owner_email || project.owner_user_id || 'unowned'} · updated {timeAgo(project.updated_at)}
                    {project.current_gate ? ` · gate ${project.current_gate}` : ''}
                  </span>
                  <span className="block text-xs text-gray-500" style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                    {project.ulid ? `ULID ${project.ulid}` : 'Legacy project'}{project.owner_role ? ` · ${project.owner_role}` : ''}
                  </span>
                  {project.description && (
                    <span style={{ display: 'block', fontSize: 11, color: 'var(--text-muted)', marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {project.description}
                    </span>
                  )}
                  {/* Progress bar — visualises the % complete a user
                      sees in their own studio. Operators get one
                      glance at "where in the pipeline is this run". */}
                  <div
                    style={{
                      marginTop: 6,
                      height: 6,
                      borderRadius: 3,
                      background: 'rgba(255,255,255,0.05)',
                      overflow: 'hidden',
                      maxWidth: 320,
                    }}
                    title={`${project.progress}% complete`}
                  >
                    <div
                      style={{
                        height: '100%',
                        width: `${Math.max(0, Math.min(100, project.progress || 0))}%`,
                        background:
                          project.status === 'error' || project.status === 'failed'
                            ? '#ef4444'
                            : project.status === 'paused' ||
                                project.status === 'canceled' ||
                                project.status === 'cancelled' ||
                                project.status === 'cancel_requested'
                              ? '#facc15'
                              : '#10b981',
                        transition: 'width 0.3s',
                      }}
                    />
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexShrink: 0 }}>
                  <span style={{ fontSize: 12, fontVariantNumeric: 'tabular-nums', color: 'var(--text-muted)' }}>
                    {project.progress}%
                  </span>
                  {statusBadge(project.status)}
                  {project.staff_made ? (
                    <button
                      type="button"
                      onClick={() => void handleMakeDemoProject(project)}
                      disabled={settingDemoProjectId === project.id || currentDemoProjectId === project.id}
                      title={currentDemoProjectId === project.id ? 'Current demo project' : 'Make demo project'}
                      style={{
                        display: 'flex', alignItems: 'center', gap: 5,
                        padding: '5px 9px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                        background: currentDemoProjectId === project.id ? 'rgba(14,165,233,0.1)' : 'var(--bg-elevated, rgba(15, 23, 35, 0.82))',
                        color: currentDemoProjectId === project.id ? '#38bdf8' : 'var(--text-primary, #eff6ff)',
                        fontSize: 11,
                        cursor: currentDemoProjectId === project.id ? 'default' : 'pointer',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      <MonitorPlay size={13} />
                      {currentDemoProjectId === project.id
                        ? 'Current demo'
                        : settingDemoProjectId === project.id
                          ? 'Setting…'
                          : 'Make demo project'}
                    </button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* ─────────── Curated marketing directory ─────────── */}
      <section className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Featured directory</p>
            <h3>{projects.length} curated project{projects.length !== 1 ? 's' : ''}</h3>
            <p style={{ marginTop: 4, fontSize: 12, color: 'var(--text-muted)' }}>
              Marketing-page rotation. Edit titles, taglines, and rank for the public directory.
            </p>
          </div>
        </div>
        {projects.length === 0 && !loading ? (
          <div className="admin-console-usage-empty">
            <BriefcaseBusiness size={20} />
            <p>No projects found.</p>
          </div>
        ) : (
          <div className="admin-console-permission-table">
            {projects.map((project) => (
              <div className="admin-console-permission-row" key={project.id}>
                {editingId === project.id ? (
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      <input
                        type="text"
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        placeholder="Title"
                        style={{ padding: '6px 10px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
                      />
                      <input
                        type="text"
                        value={editTagline}
                        onChange={(e) => setEditTagline(e.target.value)}
                        placeholder="Tagline"
                        style={{ padding: '6px 10px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13 }}
                      />
                      <textarea
                        value={editSummary}
                        onChange={(e) => setEditSummary(e.target.value)}
                        placeholder="Summary"
                        rows={2}
                        style={{ padding: '6px 10px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 13, resize: 'vertical' }}
                      />
                      <div style={{ display: 'flex', gap: 8 }}>
                        <label style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 4 }}>
                          Rank:
                          <input
                            type="number"
                            value={editRank}
                            onChange={(e) => setEditRank(Number(e.target.value))}
                            style={{ width: 60, padding: '4px 6px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 12 }}
                          />
                        </label>
                        <label style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 4 }}>
                          Status:
                          <select
                            value={editStatus}
                            onChange={(e) => setEditStatus(e.target.value)}
                            style={{ padding: '4px 6px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))', fontSize: 12 }}
                          >
                            <option value="active">Active</option>
                            <option value="draft">Draft</option>
                            <option value="archived">Archived</option>
                          </select>
                        </label>
                      </div>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button
                          onClick={() => handleSave(project.id)}
                          disabled={saving}
                          style={{
                            display: 'flex', alignItems: 'center', gap: 4,
                            padding: '6px 12px', borderRadius: 6, border: 'none',
                            background: 'var(--accent-dim, rgba(101, 211, 255, 0.14))', color: '#fff', fontSize: 12, cursor: 'pointer',
                          }}
                        >
                          <Save size={12} />
                          {saving ? 'Saving…' : 'Save'}
                        </button>
                        <button
                          onClick={() => setEditingId(null)}
                          style={{
                            padding: '6px 12px', borderRadius: 6, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                            background: 'transparent', fontSize: 12, cursor: 'pointer',
                          }}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <>
                    <div>
                      <strong>{project.title}</strong>
                      <span className="block text-sm text-gray-500">
                        {project.slug} · {project.project_kind} · Rank {project.featured_rank}
                      </span>
                      {project.tagline && (
                        <span className="block text-xs text-gray-400" style={{ marginTop: 2 }}>{project.tagline}</span>
                      )}
                      {project.owner_email && (
                        <span className="block text-xs text-gray-400">Owner: {project.owner_email}</span>
                      )}
                    </div>
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                      {statusBadge(project.status)}
                      {isSuperAdmin && (
                        <button
                          onClick={() => startEdit(project)}
                          title="Edit"
                          style={{
                            display: 'flex', alignItems: 'center', gap: 4,
                            padding: '4px 8px', borderRadius: 4, border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                            background: 'transparent', fontSize: 11, cursor: 'pointer',
                          }}
                        >
                          <Edit3 size={12} />
                          Edit
                        </button>
                      )}
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
