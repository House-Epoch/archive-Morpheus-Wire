import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BriefcaseBusiness,
  Edit3,
  Info,
  RefreshCw,
  Save,
  X,
} from 'lucide-react';
import {
  fetchAdminProjects,
  listTeams,
  updateAdminProject,
  type AdminProject,
} from '../../lib/teamConsoleApi';

interface ProjectsHubProps {
  accessToken: string | null;
  isSuperAdmin: boolean;
}

function statusBadge(status: string) {
  const colors: Record<string, { bg: string; fg: string }> = {
    active: { bg: 'rgba(34,197,94,0.12)', fg: '#15803d' },
    draft: { bg: 'rgba(100,116,139,0.12)', fg: '#475569' },
    archived: { bg: 'rgba(239,68,68,0.12)', fg: '#b91c1c' },
  };
  const c = colors[status] ?? colors.draft;
  return (
    <span className="team-console-badge" style={{ background: c.bg, color: c.fg }}>
      {status}
    </span>
  );
}

export function ProjectsHub({ accessToken, isSuperAdmin }: ProjectsHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [projects, setProjects] = useState<AdminProject[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
      const result = await fetchAdminProjects(teamId, { accessToken, limit: 100 });
      setProjects(result.projects);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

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

  if (!accessToken) {
    return (
      <div className="team-console-usage-empty">
        <Info size={20} />
        <p>Sign in to manage projects.</p>
      </div>
    );
  }

  return (
    <div className="team-console-usage-hub">
      <div className="team-console-usage-header">
        <div>
          <p className="team-console-eyebrow">Platform directory</p>
          <h3>Project Management</h3>
          <p>Every project on morpheuswire.io — metadata, ordering, and publishing status across all users.</p>
        </div>
        <div className="team-console-usage-header-controls">
          <button
            className="team-console-usage-refresh"
            onClick={loadProjects}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="team-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      )}

      <section className="team-console-card">
        <div className="team-console-section-heading">
          <div>
            <p className="team-console-eyebrow">All projects</p>
            <h3>{projects.length} project{projects.length !== 1 ? 's' : ''}</h3>
          </div>
        </div>
        {projects.length === 0 && !loading ? (
          <div className="team-console-usage-empty">
            <BriefcaseBusiness size={20} />
            <p>No projects found.</p>
          </div>
        ) : (
          <div className="team-console-permission-table">
            {projects.map((project) => (
              <div className="team-console-permission-row" key={project.id}>
                {editingId === project.id ? (
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      <input
                        type="text"
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        placeholder="Title"
                        style={{ padding: '6px 10px', borderRadius: 4, border: '1px solid rgba(15,23,42,0.15)', fontSize: 13 }}
                      />
                      <input
                        type="text"
                        value={editTagline}
                        onChange={(e) => setEditTagline(e.target.value)}
                        placeholder="Tagline"
                        style={{ padding: '6px 10px', borderRadius: 4, border: '1px solid rgba(15,23,42,0.15)', fontSize: 13 }}
                      />
                      <textarea
                        value={editSummary}
                        onChange={(e) => setEditSummary(e.target.value)}
                        placeholder="Summary"
                        rows={2}
                        style={{ padding: '6px 10px', borderRadius: 4, border: '1px solid rgba(15,23,42,0.15)', fontSize: 13, resize: 'vertical' }}
                      />
                      <div style={{ display: 'flex', gap: 8 }}>
                        <label style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 4 }}>
                          Rank:
                          <input
                            type="number"
                            value={editRank}
                            onChange={(e) => setEditRank(Number(e.target.value))}
                            style={{ width: 60, padding: '4px 6px', borderRadius: 4, border: '1px solid rgba(15,23,42,0.15)', fontSize: 12 }}
                          />
                        </label>
                        <label style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 4 }}>
                          Status:
                          <select
                            value={editStatus}
                            onChange={(e) => setEditStatus(e.target.value)}
                            style={{ padding: '4px 6px', borderRadius: 4, border: '1px solid rgba(15,23,42,0.15)', fontSize: 12 }}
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
                            background: '#0f62fe', color: '#fff', fontSize: 12, cursor: 'pointer',
                          }}
                        >
                          <Save size={12} />
                          {saving ? 'Saving…' : 'Save'}
                        </button>
                        <button
                          onClick={() => setEditingId(null)}
                          style={{
                            padding: '6px 12px', borderRadius: 6, border: '1px solid rgba(15,23,42,0.12)',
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
                            padding: '4px 8px', borderRadius: 4, border: '1px solid rgba(15,23,42,0.12)',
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
