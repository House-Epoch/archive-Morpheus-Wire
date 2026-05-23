import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Search } from 'lucide-react';
import {
  fetchAllPlatformProjects,
  fetchProjectMechanicalBreakdown,
  fetchOperationsSnapshot,
  type MechanicalProjectEntry,
  type PlatformProject,
  type OperationsSnapshot,
} from '../../lib/teamConsoleApi';

export function ProjectsTab({ teamId, accessToken }: { teamId: string; accessToken: string; isSuperAdmin?: boolean }) {
  const [projects, setProjects] = useState<PlatformProject[]>([]);
  const [snapshot, setSnapshot] = useState<OperationsSnapshot | null>(null);
  const [mechanics, setMechanics] = useState<Record<string, MechanicalProjectEntry>>({});
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [selectedProject, setSelectedProject] = useState<PlatformProject | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [p, s, m] = await Promise.all([
        fetchAllPlatformProjects(teamId, { accessToken, limit: 500 }).catch(() => ({ projects: [] })),
        fetchOperationsSnapshot(teamId, { accessToken, limitJobs: 100, limitEvents: 200 }).catch(() => ({ snapshot: null })),
        fetchProjectMechanicalBreakdown(teamId, { accessToken }).catch(() => ({ projects: [] as MechanicalProjectEntry[] })),
      ]);
      setProjects(p.projects);
      setSnapshot(s.snapshot);
      setMechanics(Object.fromEntries(m.projects.map((project) => [project.project_id, project])));
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

  useEffect(() => {
    load();
  }, [load]);

  const filtered = projects.filter((p) => {
    const matchesSearch = !search || p.name?.toLowerCase().includes(search.toLowerCase()) || p.id?.toLowerCase().includes(search.toLowerCase());
    const matchesStatus = !statusFilter || p.status === statusFilter;
    return matchesSearch && matchesStatus;
  });

  const projectJobs = (projectId: string) => snapshot?.recent_jobs.filter((j) => j.project_id === projectId) ?? [];
  const projectEvents = (projectId: string) => snapshot?.recent_events.filter((e) => e.project_id === projectId) ?? [];
  const formatUsd = (v: number) => `$${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const formatBytes = (v: number) => {
    if (v >= 1024 * 1024) return `${(v / (1024 * 1024)).toFixed(1)} MB`;
    if (v >= 1024) return `${(v / 1024).toFixed(1)} KB`;
    return `${v.toLocaleString()} B`;
  };

  if (selectedProject) {
    const jobs = projectJobs(selectedProject.id);
    const events = projectEvents(selectedProject.id);
    const mechanical = mechanics[selectedProject.id];
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
        <div className="team-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <button className="team-console-back" type="button" onClick={() => setSelectedProject(null)}>
            <ArrowLeft size={14} />
            Back to projects
          </button>
          <span className="team-console-badge" style={{ background: 'rgba(15,98,254,0.1)', color: '#0f62fe' }}>
            {selectedProject.status}
          </span>
        </div>

        <div className="team-console-card">
          <p className="team-console-eyebrow">Project detail</p>
          <h3>{selectedProject.name}</h3>
          <p style={{ color: '#5f6b7a', fontSize: 13 }}>{selectedProject.id}</p>
          <div style={{ display: 'flex', gap: 16, marginTop: 8, flexWrap: 'wrap' }}>
            <div><strong style={{ fontSize: 13 }}>Owner</strong><div style={{ color: '#5f6b7a', fontSize: 13 }}>{selectedProject.owner_email || '—'}</div></div>
            <div><strong style={{ fontSize: 13 }}>Progress</strong><div style={{ color: '#5f6b7a', fontSize: 13 }}>{(selectedProject.progress ?? 0)}%</div></div>
            <div><strong style={{ fontSize: 13 }}>Gate</strong><div style={{ color: '#5f6b7a', fontSize: 13 }}>{selectedProject.current_gate || '—'}</div></div>
            <div><strong style={{ fontSize: 13 }}>Updated</strong><div style={{ color: '#5f6b7a', fontSize: 13 }}>{new Date(selectedProject.updated_at).toLocaleString()}</div></div>
          </div>
        </div>

        {mechanical && (
          <div className="team-console-card">
            <p className="team-console-eyebrow">Mechanical footprint</p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12, marginTop: 10 }}>
              <ProjectMetric label="Cost" value={formatUsd(mechanical.cost.total)} />
              <ProjectMetric label="Media" value={`${mechanical.usage.image_generations} images / ${mechanical.usage.video_generations} videos`} />
              <ProjectMetric label="LLM input" value={`${mechanical.usage.input_tokens.toLocaleString()} tokens`} />
              <ProjectMetric label="Onboarding" value={formatBytes(mechanical.mechanics.onboarding_bytes)} />
              <ProjectMetric label="Source text" value={formatBytes(mechanical.mechanics.source_text_bytes)} />
              <ProjectMetric label="Frames" value={`${mechanical.mechanics.composed_frame_count}/${mechanical.mechanics.graph_frame_count}`} />
              <ProjectMetric label="Signals" value={`${mechanical.observability.error_events} errors / ${mechanical.observability.warning_events} warnings`} />
            </div>
            <div style={{ display: 'grid', gap: 7, marginTop: 14 }}>
              <ProjectBar label="Cost" percent={mechanical.bars.cost_percent} color="#0f62fe" />
              <ProjectBar label="Input" percent={mechanical.bars.input_percent} color="#059669" />
              <ProjectBar label="Signals" percent={mechanical.bars.observability_percent} color="#dc2626" />
            </div>
          </div>
        )}

        {/* Phase strip placeholder */}
        <div className="team-console-card">
          <p className="team-console-eyebrow">Pipeline phases</p>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            {[1, 2, 3, 4, 5, 6, 7].map((phase) => (
              <div
                key={phase}
                style={{
                  width: 36,
                  height: 36,
                  borderRadius: 10,
                  display: 'grid',
                  placeItems: 'center',
                  fontWeight: 800,
                  fontSize: 13,
                  background: phase <= (selectedProject.progress ?? 0) / 14 ? '#0f62fe' : '#e2e8f0',
                  color: phase <= (selectedProject.progress ?? 0) / 14 ? '#fff' : '#64748b',
                }}
              >
                {phase}
              </div>
            ))}
          </div>
        </div>

        {/* Job log */}
        <div className="team-console-card">
          <p className="team-console-eyebrow">Recent jobs</p>
          {jobs.length > 0 ? (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ color: '#5f6b7a', textAlign: 'left', borderBottom: '1px solid rgba(15,23,42,0.08)' }}>
                    <th style={{ padding: '6px 10px' }}>Time</th>
                    <th style={{ padding: '6px 10px' }}>Job</th>
                    <th style={{ padding: '6px 10px' }}>Status</th>
                    <th style={{ padding: '6px 10px' }}>Phase</th>
                    <th style={{ padding: '6px 10px' }}>Progress</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.slice(0, 20).map((j) => (
                    <tr key={j.id} style={{ borderBottom: '1px solid rgba(15,23,42,0.04)' }}>
                      <td style={{ padding: '6px 10px', whiteSpace: 'nowrap', color: '#5f6b7a' }}>{new Date(j.updated_at).toLocaleTimeString()}</td>
                      <td style={{ padding: '6px 10px', fontWeight: 500 }}>{j.job_key}</td>
                      <td style={{ padding: '6px 10px' }}>
                        <StatusBadge status={j.status} />
                      </td>
                      <td style={{ padding: '6px 10px', color: '#5f6b7a' }}>{j.active_phase ?? j.target_phase ?? '—'}</td>
                      <td style={{ padding: '6px 10px', color: '#5f6b7a' }}>{j.progress ?? 0}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p style={{ color: '#94a3b8', fontSize: 13 }}>No recent jobs.</p>
          )}
        </div>

        {/* Event log */}
        <div className="team-console-card">
          <p className="team-console-eyebrow">Recent events</p>
          {events.length > 0 ? (
            <div style={{ display: 'grid', gap: 6 }}>
              {events.slice(0, 20).map((e) => (
                <div key={e.id} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '6px 0', borderBottom: '1px solid rgba(15,23,42,0.04)' }}>
                  <span style={{ color: '#1f2937' }}>{e.message || e.event}</span>
                  <span style={{ color: '#5f6b7a', whiteSpace: 'nowrap' }}>{new Date(e.created_at).toLocaleTimeString()}</span>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: '#94a3b8', fontSize: 13 }}>No recent events.</p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="team-console-card" style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center' }}>
        <div style={{ position: 'relative', flex: '1 1 240px' }}>
          <Search size={14} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: '#94a3b8' }} />
          <input
            type="text"
            placeholder="Search projects…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ padding: '8px 12px 8px 32px', borderRadius: 10, border: '1px solid rgba(15,23,42,0.1)', width: '100%', fontSize: 13 }}
          />
        </div>
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} style={{ padding: '8px 12px', borderRadius: 10, border: '1px solid rgba(15,23,42,0.1)', fontSize: 13 }}>
          <option value="">All statuses</option>
          <option value="running">Running</option>
          <option value="error">Error</option>
          <option value="complete">Complete</option>
          <option value="draft">Draft</option>
        </select>
        <span style={{ fontSize: 12, color: '#5f6b7a' }}>{filtered.length} projects</span>
      </div>

      <div className="team-console-card" style={{ padding: 0, overflow: 'hidden' }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ color: '#5f6b7a', textAlign: 'left', borderBottom: '1px solid rgba(15,23,42,0.08)', background: '#f7f9fc' }}>
                <th style={{ padding: '10px 14px' }}>Project</th>
                <th style={{ padding: '10px 14px' }}>Creator</th>
                <th style={{ padding: '10px 14px' }}>Status</th>
                <th style={{ padding: '10px 14px' }}>Progress</th>
                <th style={{ padding: '10px 14px' }}>Cost</th>
                <th style={{ padding: '10px 14px' }}>Input</th>
                <th style={{ padding: '10px 14px' }}>Last active</th>
                <th style={{ padding: '10px 14px' }}></th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((p) => {
                const mechanical = mechanics[p.id];
                
                return (
                  <tr key={p.id} style={{ borderBottom: '1px solid rgba(15,23,42,0.04)' }}>
                    <td style={{ padding: '8px 14px' }}>
                      <div style={{ fontWeight: 600 }}>{p.name}</div>
                      <div style={{ fontSize: 11, color: '#94a3b8', fontFamily: 'monospace' }}>{p.id.slice(0, 20)}…</div>
                    </td>
                    <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12 }}>{p.owner_email || '—'}</td>
                    <td style={{ padding: '8px 14px' }}><StatusBadge status={p.status} /></td>
                    <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12 }}>{p.progress ?? 0}%</td>
                    <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12 }}>{mechanical ? formatUsd(mechanical.cost.total) : '—'}</td>
                    <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12 }}>
                      {mechanical ? formatBytes(mechanical.mechanics.total_input_text_bytes) : '—'}
                    </td>
                    <td style={{ padding: '8px 14px', color: '#5f6b7a', fontSize: 12, whiteSpace: 'nowrap' }}>
                      {new Date(p.updated_at).toLocaleDateString()}
                    </td>
                    <td style={{ padding: '8px 14px' }}>
                      <button className="team-console-back" type="button" style={{ minHeight: 32, padding: '0 12px', fontSize: 12 }} onClick={() => setSelectedProject(p)}>
                        View
                      </button>
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && !loading && (
                <tr><td colSpan={8} style={{ padding: 24, textAlign: 'center', color: '#94a3b8' }}>No projects match.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function ProjectMetric({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ border: '1px solid rgba(15,23,42,0.08)', borderRadius: 8, padding: 12 }}>
      <div style={{ fontSize: 11, color: '#64748b', fontWeight: 800, textTransform: 'uppercase' }}>{label}</div>
      <div style={{ marginTop: 4, fontSize: 14, fontWeight: 800, color: '#0f172a' }}>{value}</div>
    </div>
  );
}

function ProjectBar({ label, percent, color }: { label: string; percent: number; color: string }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '64px 1fr 44px', gap: 10, alignItems: 'center', fontSize: 12 }}>
      <span style={{ color: '#64748b', fontWeight: 700 }}>{label}</span>
      <div style={{ height: 8, borderRadius: 999, background: '#e5e7eb', overflow: 'hidden' }}>
        <div style={{ height: '100%', width: `${Math.max(0, Math.min(100, percent))}%`, background: color }} />
      </div>
      <span style={{ textAlign: 'right', color: '#334155', fontWeight: 700 }}>{Math.round(percent)}%</span>
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const s = String(status || 'unknown').toLowerCase();
  const color = s === 'error' || s === 'failed' ? '#dc2626' : s === 'running' ? '#0f62fe' : s === 'complete' || s === 'succeeded' ? '#059669' : '#64748b';
  const bg = color + '14';
  return (
    <span style={{ fontSize: 11, fontWeight: 800, color, background: bg, padding: '2px 10px', borderRadius: 999, textTransform: 'capitalize' }}>
      {status}
    </span>
  );
}
