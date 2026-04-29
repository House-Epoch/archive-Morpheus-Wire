import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Activity,
  CheckCircle,
  Clock,
  FileText,
  Inbox,
  Info,
  LayoutGrid,
  List,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import { fetchOperationsSnapshot, type OperationsSnapshot } from '../../lib/teamConsoleApi';
import { useAdaptivePolling } from '../../hooks/useAdaptivePolling';
import { ReportsHub } from './ReportsHub';

interface OperationsHubProps {
  accessToken: string | null;
}

type OpsTabId = 'projects' | 'jobs' | 'events' | 'errors' | 'reports';

const TABS: { id: OpsTabId; label: string; icon: typeof LayoutGrid }[] = [
  { id: 'projects', label: 'Projects', icon: LayoutGrid },
  { id: 'jobs', label: 'Jobs', icon: Activity },
  { id: 'events', label: 'Events', icon: List },
  { id: 'errors', label: 'Errors', icon: ShieldAlert },
  { id: 'reports', label: 'Reports', icon: FileText },
];

function statusClass(status: string): string {
  switch (status) {
    case 'complete':
    case 'succeeded':
      return 'team-console-status-succeeded';
    case 'running':
      return 'team-console-status-running';
    case 'queued':
      return 'team-console-status-queued';
    case 'error':
    case 'failed':
      return 'team-console-status-failed';
    case 'canceled':
      return 'team-console-status-canceled';
    default:
      return 'team-console-status-queued';
  }
}

function levelColor(level: string): string {
  switch (level) {
    case 'error':
      return '#ef4444';
    case 'warning':
      return '#f59e0b';
    case 'critical':
      return '#dc2626';
    case 'info':
    default:
      return '#64748b';
  }
}

function formatDuration(start: string | null, end: string | null): string {
  if (!start) return '—';
  const s = new Date(start).getTime();
  const e = end ? new Date(end).getTime() : Date.now();
  const diff = Math.max(0, e - s);
  const mins = Math.floor(diff / 60000);
  const secs = Math.floor((diff % 60000) / 1000);
  if (mins > 0) return `${mins}m ${secs}s`;
  return `${secs}s`;
}

function formatTimeAgo(iso: string | null): string {
  if (!iso) return '—';
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  const hours = Math.floor(diff / 3600000);
  const days = Math.floor(diff / 86400000);
  if (days > 0) return `${days}d ago`;
  if (hours > 0) return `${hours}h ago`;
  if (mins > 0) return `${mins}m ago`;
  return 'just now';
}

export function OperationsHub({ accessToken }: OperationsHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<OpsTabId>('projects');
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [errorsOnly, setErrorsOnly] = useState(false);

  // Fetch teams on mount (same pattern as ReportsHub)
  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    async function load() {
      try {
        const res = await fetch('/api/team/teams', {
          headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
        });
        if (!res.ok) return;
        const payload = await res.json();
        const teams = payload.teams || [];
        if (teams.length && !cancelled) setTeamId(teams[0].id);
      } catch {
        // ignore
      }
    }
    load();
    return () => { cancelled = true; };
  }, [accessToken]);

  const isActive = useMemo(() => {
    // Consider "active" if we're on the Jobs/Events/Errors tabs or if any job is running
    if (activeTab === 'jobs' || activeTab === 'events' || activeTab === 'errors') return true;
    return false;
  }, [activeTab]);

  const fetcher = async (): Promise<{ snapshot: OperationsSnapshot; cached: boolean }> => {
    if (!teamId || !accessToken) throw new Error('Not ready');
    return fetchOperationsSnapshot(teamId, {
      accessToken,
      since: undefined,
      limitJobs: 50,
      limitEvents: 100,
    });
  };

  const { data, loading, error, lastFetchedAt, refresh } = useAdaptivePolling(fetcher, {
    idleIntervalMs: 15000,
    activeIntervalMs: 5000,
    isActive,
    enabled: !!teamId && !!accessToken,
  });

  const snapshot = data?.snapshot;

  const filteredJobs = useMemo(() => {
    if (!snapshot) return [];
    if (!selectedProjectId) return snapshot.recent_jobs;
    return snapshot.recent_jobs.filter((j) => j.project_id === selectedProjectId);
  }, [snapshot, selectedProjectId]);

  const filteredEvents = useMemo(() => {
    if (!snapshot) return [];
    let evts = snapshot.recent_events;
    if (selectedProjectId) {
      evts = evts.filter((e) => e.project_id === selectedProjectId);
    }
    if (errorsOnly) {
      evts = evts.filter((e) => e.level === 'error' || e.level === 'critical');
    }
    return evts;
  }, [snapshot, selectedProjectId, errorsOnly]);

  const errorEvents = useMemo(() => {
    if (!snapshot) return [];
    return snapshot.recent_events.filter(
      (e) => (e.level === 'error' || e.level === 'critical') &&
        (!selectedProjectId || e.project_id === selectedProjectId),
    );
  }, [snapshot, selectedProjectId]);

  if (!accessToken) {
    return (
      <div className="team-console-usage-empty">
        <Info size={20} />
        <p>Sign in to view operations.</p>
      </div>
    );
  }

  if (!teamId) {
    return (
      <div className="team-console-usage-empty">
        <Inbox size={20} />
        <p>No team found for this session.</p>
      </div>
    );
  }

  const summary = snapshot?.summary;

  return (
    <div className="team-console-usage-hub">
      {/* Header */}
      <div className="team-console-usage-header">
        <div>
          <p className="team-console-eyebrow">Live operations</p>
          <h3>Pipeline Operations Center</h3>
          <p>Projects, jobs, events, and errors as they happen.</p>
        </div>
        <div className="team-console-usage-header-controls">
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            {summary && (
              <>
                <span className="team-console-pill" style={{ background: 'rgba(14,165,233,0.12)', color: '#0369a1' }}>
                  <Activity size={12} /> Active: {summary.active_jobs}
                </span>
                <span className="team-console-pill" style={{ background: 'rgba(100,116,139,0.12)', color: '#334155' }}>
                  <Clock size={12} /> Queued: {summary.queued_jobs}
                </span>
                <span className="team-console-pill" style={{ background: 'rgba(239,68,68,0.12)', color: '#b91c1c' }}>
                  <XCircle size={12} /> Errors: {summary.error_jobs}
                </span>
                <span className="team-console-pill">
                  <LayoutGrid size={12} /> Projects: {summary.total_projects}
                </span>
              </>
            )}
            <button
              className="team-console-usage-refresh"
              onClick={refresh}
              disabled={loading}
              title="Refresh now"
            >
              <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            </button>
          </div>
          {lastFetchedAt && (
            <span style={{ fontSize: 11, color: '#64748b' }}>
              Updated {formatTimeAgo(lastFetchedAt)}
            </span>
          )}
        </div>
      </div>

      {/* Tabs */}
      <div style={{ display: 'flex', gap: 4, marginBottom: 16, borderBottom: '1px solid rgba(15,23,42,0.08)', paddingBottom: 4 }}>
        {TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 14px',
              borderRadius: 6,
              fontSize: 13,
              fontWeight: 600,
              border: 'none',
              background: activeTab === tab.id ? 'rgba(15,98,254,0.10)' : 'transparent',
              color: activeTab === tab.id ? '#0f62fe' : '#475569',
              cursor: 'pointer',
            }}
          >
            <tab.icon size={14} />
            {tab.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="team-console-usage-error">
          <AlertTriangle size={18} />
          <p>{error}</p>
        </div>
      )}

      {/* Projects Tab */}
      {activeTab === 'projects' && (
        <section className="team-console-card">
          <div className="team-console-section-heading">
            <div>
              <p className="team-console-eyebrow">All projects</p>
              <h3>{snapshot?.projects.length ?? 0} project{snapshot && snapshot.projects.length !== 1 ? 's' : ''}</h3>
            </div>
          </div>
          <div className="team-console-permission-table">
            {snapshot?.projects.map((project) => (
              <div className="team-console-permission-row" key={project.id}>
                <div>
                  <strong>{project.name}</strong>
                  <span className="block text-sm text-gray-500">
                    {project.status} · Updated {formatTimeAgo(project.updated_at)}
                    {project.last_error_at && (
                      <span style={{ color: '#b91c1c', marginLeft: 8 }}>
                        <AlertTriangle size={10} style={{ display: 'inline', verticalAlign: 'middle' }} /> Last error {formatTimeAgo(project.last_error_at)}
                      </span>
                    )}
                  </span>
                  <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                    <StatPill label="Total" value={project.job_stats.total} />
                    <StatPill label="Running" value={project.job_stats.running} color="#0369a1" />
                    <StatPill label="Queued" value={project.job_stats.queued} color="#334155" />
                    <StatPill label="Done" value={project.job_stats.complete} color="#15803d" />
                    <StatPill label="Error" value={project.job_stats.error} color="#b91c1c" />
                  </div>
                </div>
                <button
                  className="team-console-badge is-enabled"
                  onClick={() => { setSelectedProjectId(project.id); setActiveTab('jobs'); }}
                >
                  View jobs
                </button>
              </div>
            ))}
            {!snapshot?.projects.length && (
              <div className="team-console-usage-empty">
                <Inbox size={20} />
                <p>No projects found for this team.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Jobs Tab */}
      {activeTab === 'jobs' && (
        <section className="team-console-card">
          <div className="team-console-section-heading">
            <div>
              <p className="team-console-eyebrow">Recent jobs</p>
              <h3>
                {filteredJobs.length} job{filteredJobs.length !== 1 ? 's' : ''}
                {selectedProjectId && ' (filtered)'}
              </h3>
            </div>
            {selectedProjectId && (
              <button className="team-console-badge" onClick={() => setSelectedProjectId(null)}>
                Clear filter
              </button>
            )}
          </div>
          <div className="team-console-permission-table">
            {filteredJobs.map((job) => (
              <div className="team-console-permission-row" key={job.id}>
                <div>
                  <strong>{job.job_key}</strong>
                  <span className="block text-sm text-gray-500">
                    Phase {job.active_phase ?? job.target_phase ?? '—'} · {job.worker_name ?? '—'} · {formatDuration(job.created_at, job.completed_at)}
                  </span>
                  {job.message && (
                    <span className="block text-sm text-gray-500">{job.message}</span>
                  )}
                  <div style={{ marginTop: 6 }}>
                    <ProgressBar progress={job.progress} />
                  </div>
                </div>
                <span className={`team-console-status ${statusClass(job.status)}`}>{job.status}</span>
              </div>
            ))}
            {!filteredJobs.length && (
              <div className="team-console-usage-empty">
                <Inbox size={20} />
                <p>No jobs found.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Events Tab */}
      {activeTab === 'events' && (
        <section className="team-console-card">
          <div className="team-console-section-heading">
            <div>
              <p className="team-console-eyebrow">Event log</p>
              <h3>{filteredEvents.length} events</h3>
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, color: '#475569', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={errorsOnly}
                  onChange={(e) => setErrorsOnly(e.target.checked)}
                />
                Errors only
              </label>
              {selectedProjectId && (
                <button className="team-console-badge" onClick={() => setSelectedProjectId(null)}>
                  Clear filter
                </button>
              )}
            </div>
          </div>
          <div className="team-console-permission-table">
            {filteredEvents.map((evt) => (
              <div className="team-console-permission-row" key={evt.id}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span
                      style={{
                        width: 8,
                        height: 8,
                        borderRadius: '50%',
                        background: levelColor(evt.level),
                        display: 'inline-block',
                      }}
                    />
                    <strong>{evt.event}</strong>
                    <span className="team-console-pill" style={{ fontSize: 10, padding: '2px 8px' }}>
                      {evt.level}
                    </span>
                  </div>
                  <span className="block text-sm text-gray-500">
                    {evt.phase && `Phase ${evt.phase} · `}
                    {evt.message ?? '—'}
                  </span>
                  <span className="block text-xs text-gray-400">
                    {evt.error_type && `Error: ${evt.error_type} · `}
                    {formatTimeAgo(evt.created_at)}
                  </span>
                </div>
              </div>
            ))}
            {!filteredEvents.length && (
              <div className="team-console-usage-empty">
                <Inbox size={20} />
                <p>No events found.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Errors Tab */}
      {activeTab === 'errors' && (
        <section className="team-console-card">
          <div className="team-console-section-heading">
            <div>
              <p className="team-console-eyebrow">Errors</p>
              <h3>{errorEvents.length} error{errorEvents.length !== 1 ? 's' : ''}</h3>
            </div>
            {selectedProjectId && (
              <button className="team-console-badge" onClick={() => setSelectedProjectId(null)}>
                Clear filter
              </button>
            )}
          </div>
          <div className="team-console-permission-table">
            {errorEvents.map((evt) => (
              <div className="team-console-permission-row" key={evt.id}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <XCircle size={14} color="#ef4444" />
                    <strong>{evt.event}</strong>
                    {evt.error_type && (
                      <span className="team-console-pill" style={{ background: 'rgba(239,68,68,0.12)', color: '#b91c1c', fontSize: 10, padding: '2px 8px' }}>
                        {evt.error_type}
                      </span>
                    )}
                  </div>
                  <span className="block text-sm text-gray-500">
                    {evt.phase && `Phase ${evt.phase} · `}
                    {evt.message ?? '—'}
                  </span>
                  <span className="block text-xs text-gray-400">{formatTimeAgo(evt.created_at)}</span>
                  {Object.keys(evt.details).length > 0 && (
                    <pre
                      style={{
                        marginTop: 6,
                        padding: 8,
                        background: 'rgba(15,23,42,0.04)',
                        borderRadius: 6,
                        fontSize: 11,
                        overflow: 'auto',
                        maxHeight: 120,
                      }}
                    >
                      {JSON.stringify(evt.details, null, 2)}
                    </pre>
                  )}
                </div>
              </div>
            ))}
            {!errorEvents.length && (
              <div className="team-console-usage-empty">
                <CheckCircle size={20} className="text-emerald-500" />
                <p>No errors found. Everything looks healthy.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Reports Tab */}
      {activeTab === 'reports' && <ReportsHub accessToken={accessToken} />}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Sub-components                                                      */
/* ------------------------------------------------------------------ */

function StatPill({ label, value, color }: { label: string; value: number; color?: string }) {
  return (
    <span
      style={{
        fontSize: 11,
        fontWeight: 600,
        padding: '2px 8px',
        borderRadius: 999,
        background: color ? `${color}14` : 'rgba(100,116,139,0.12)',
        color: color ?? '#475569',
      }}
    >
      {label}: {value}
    </span>
  );
}

function ProgressBar({ progress }: { progress: number }) {
  const pct = Math.max(0, Math.min(100, progress));
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%' }}>
      <div
        style={{
          flex: 1,
          height: 6,
          background: 'rgba(100,116,139,0.12)',
          borderRadius: 999,
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            width: `${pct}%`,
            height: '100%',
            background: '#0f62fe',
            borderRadius: 999,
            transition: 'width 0.3s ease',
          }}
        />
      </div>
      <span style={{ fontSize: 11, fontWeight: 600, color: '#475569', minWidth: 32, textAlign: 'right' }}>
        {pct}%
      </span>
    </div>
  );
}
