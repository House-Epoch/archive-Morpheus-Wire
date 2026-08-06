import { useEffect, useMemo, useState } from 'react';
import type { SupabaseClient } from '@supabase/supabase-js';
import {
  AlertTriangle,
  Activity,
  Bot,
  CheckCircle,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  FileText,
  Inbox,
  Info,
  LayoutGrid,
  Link2,
  List,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import {
  fetchOperationsSnapshot,
  fetchOpsOverview,
  formatPercent,
  formatUsd,
  generateDiagnosticLink,
  resolvePipelineEvent,
  reopenPipelineEvent,
  type OperationsSnapshot,
  type OpsOverviewResponse,
  type OpsHealthStatus,
} from '../../lib/adminConsoleApi';
import { useAdaptivePolling } from '../../hooks/useAdaptivePolling';
import { useStaffPipelineStream } from '../../hooks/useStaffPipelineStream';
import { ReportsHub } from './ReportsHub';

type OperationsEvent = OperationsSnapshot['recent_events'][number];
type DiagnosticCopyState = 'idle' | 'copying' | 'copied' | 'error';

interface OperationsHubProps {
  accessToken: string | null;
  supabaseClient: SupabaseClient | null;
}

type OpsTabId = 'agent_feed' | 'projects' | 'jobs' | 'events' | 'errors' | 'reports';

const TABS: { id: OpsTabId; label: string; icon: typeof LayoutGrid }[] = [
  { id: 'agent_feed', label: 'Agent Feed', icon: Bot },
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
      return 'admin-console-status-succeeded';
    case 'running':
      return 'admin-console-status-running';
    case 'queued':
      return 'admin-console-status-queued';
    case 'error':
    case 'failed':
      return 'admin-console-status-failed';
    case 'paused':
    case 'canceled':
    case 'cancelled':
    case 'cancel_requested':
      return 'admin-console-status-paused';
    default:
      return 'admin-console-status-queued';
  }
}

function levelColor(level: string): string {
  switch (level) {
    case 'error':
      return '#ef4444';
    case 'warning':
      return '#f59e0b';
    case 'critical':
      return '#f87171';
    case 'info':
    default:
      return 'var(--text-secondary, #a4b5c8)';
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

function opsStatusColor(status: OpsHealthStatus): string {
  switch (status) {
    case 'healthy':
      return '#4ade80';
    case 'warning':
      return '#fbbf24';
    case 'degraded':
    case 'critical':
      return '#f87171';
    case 'stale':
      return '#a78bfa';
    default:
      return 'var(--text-secondary, #a4b5c8)';
  }
}

function opsStatusBg(status: OpsHealthStatus): string {
  switch (status) {
    case 'healthy':
      return 'rgba(34,197,94,0.12)';
    case 'warning':
      return 'rgba(245,158,11,0.14)';
    case 'degraded':
    case 'critical':
      return 'rgba(239,68,68,0.12)';
    case 'stale':
      return 'rgba(124,58,237,0.12)';
    default:
      return 'rgba(255,255,255,0.05)';
  }
}

function summaryValue(value: unknown): string {
  if (value == null) return '—';
  if (typeof value === 'number') return Number.isInteger(value) ? value.toLocaleString() : value.toFixed(2);
  if (typeof value === 'string') return value;
  return JSON.stringify(value) ?? '—';
}

function canGenerateDiagnosticLink(evt: OperationsEvent): boolean {
  const level = String(evt.level || '').toLowerCase();
  return level === 'warning' || level === 'error' || level === 'critical';
}

async function copyTextToClipboard(text: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.setAttribute('readonly', 'true');
  textarea.style.position = 'fixed';
  textarea.style.left = '-9999px';
  document.body.appendChild(textarea);
  textarea.select();
  try {
    const ok = document.execCommand('copy');
    if (!ok) throw new Error('copy_failed');
  } finally {
    document.body.removeChild(textarea);
  }
}

export function OperationsHub({ accessToken, supabaseClient }: OperationsHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<OpsTabId>('agent_feed');
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [errorsOnly, setErrorsOnly] = useState(false);
  const [unresolvedOnly, setUnresolvedOnly] = useState(true);
  const [opsOverview, setOpsOverview] = useState<OpsOverviewResponse | null>(null);
  const [opsLoading, setOpsLoading] = useState(false);
  const [opsError, setOpsError] = useState<string | null>(null);
  const [resolutionOverrides, setResolutionOverrides] = useState<
    Record<string, { resolved_at: string | null; resolved_by: string | null; resolution_note: string | null }>
  >({});
  const [diagnosticCopyState, setDiagnosticCopyState] = useState<Record<string, DiagnosticCopyState>>({});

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
    if (activeTab === 'agent_feed' || activeTab === 'jobs' || activeTab === 'events' || activeTab === 'errors') return true;
    return false;
  }, [activeTab]);

  const loadOpsOverview = async () => {
    if (!teamId || !accessToken) return;
    setOpsLoading(true);
    setOpsError(null);
    try {
      const overview = await fetchOpsOverview(teamId, { accessToken });
      setOpsOverview(overview);
    } catch (err) {
      setOpsError(err instanceof Error ? err.message : String(err));
    } finally {
      setOpsLoading(false);
    }
  };

  useEffect(() => {
    if (teamId && accessToken) void loadOpsOverview();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teamId, accessToken]);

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
    idleIntervalMs: 60000,
    activeIntervalMs: 30000,
    isActive,
    enabled: !!teamId && !!accessToken,
  });
  const streamStatus = useStaffPipelineStream(
    supabaseClient,
    Boolean(accessToken && teamId),
    refresh,
  );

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

  const applyOverride = (evt: OperationsEvent): OperationsEvent => {
    const ov = resolutionOverrides[evt.id];
    if (!ov) return evt;
    return { ...evt, ...ov };
  };

  const errorEvents = useMemo(() => {
    if (!snapshot) return [];
    return snapshot.recent_events
      .filter(
        (e) => (e.level === 'error' || e.level === 'critical') &&
          (!selectedProjectId || e.project_id === selectedProjectId),
      )
      .map(applyOverride)
      .filter((e) => (unresolvedOnly ? !e.resolved_at : true));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snapshot, selectedProjectId, unresolvedOnly, resolutionOverrides]);

  const refreshAll = () => {
    refresh();
    void loadOpsOverview();
  };

  const handleResolve = async (evt: OperationsEvent, note: string) => {
    if (!teamId || !accessToken) return;
    const nowIso = new Date().toISOString();
    setResolutionOverrides((prev) => ({
      ...prev,
      [evt.id]: { resolved_at: nowIso, resolved_by: 'you', resolution_note: note || null },
    }));
    try {
      await resolvePipelineEvent(teamId, evt.id, { accessToken, note });
    } catch (err) {
      setResolutionOverrides((prev) => {
        const next = { ...prev };
        delete next[evt.id];
        return next;
      });
      throw err;
    }
  };

  const handleReopen = async (evt: OperationsEvent) => {
    if (!teamId || !accessToken) return;
    setResolutionOverrides((prev) => ({
      ...prev,
      [evt.id]: { resolved_at: null, resolved_by: null, resolution_note: null },
    }));
    try {
      await reopenPipelineEvent(teamId, evt.id, { accessToken });
    } catch (err) {
      setResolutionOverrides((prev) => {
        const next = { ...prev };
        delete next[evt.id];
        return next;
      });
      throw err;
    }
  };

  const handleCopyDiagnosticLink = async (evt: OperationsEvent) => {
    if (!teamId || !accessToken) return;
    setDiagnosticCopyState((prev) => ({ ...prev, [evt.id]: 'copying' }));
    try {
      const result = await generateDiagnosticLink(teamId, evt.id, { accessToken });
      await copyTextToClipboard(result.link_url);
      setDiagnosticCopyState((prev) => ({ ...prev, [evt.id]: 'copied' }));
      window.setTimeout(() => {
        setDiagnosticCopyState((prev) => {
          if (prev[evt.id] !== 'copied') return prev;
          const next = { ...prev };
          delete next[evt.id];
          return next;
        });
      }, 1800);
    } catch (err) {
      setDiagnosticCopyState((prev) => ({ ...prev, [evt.id]: 'error' }));
      setOpsError(err instanceof Error ? err.message : String(err));
    }
  };

  if (!accessToken) {
    return (
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Sign in to view operations.</p>
      </div>
    );
  }

  if (!teamId) {
    return (
      <div className="admin-console-usage-empty">
        <Inbox size={20} />
        <p>No team found for this session.</p>
      </div>
    );
  }

  const summary = snapshot?.summary;
  const serviceCards = opsOverview?.service_health_cards ?? [];
  const errorTickets = opsOverview?.global_error_tickets.top_tickets ?? [];
  const agentBudget = opsOverview?.ai_agent_shared_budget ?? null;
  const agentFeedErrors = errorEvents.slice(0, 8);

  return (
    <div className="admin-console-usage-hub">
      {/* Header */}
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Platform operations</p>
          <h3>Pipeline Operations Center</h3>
          <p>Every project on morpheuswire.io — jobs, events, and errors as they happen across the platform.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            {summary && (
              <>
                <span className="admin-console-pill" style={{ background: 'rgba(14,165,233,0.12)', color: '#38bdf8' }}>
                  <Activity size={12} /> Active: {summary.active_jobs}
                </span>
                <span className="admin-console-pill" style={{ background: 'rgba(255,255,255,0.05)', color: 'var(--text-secondary, #a4b5c8)' }}>
                  <Clock size={12} /> Queued: {summary.queued_jobs}
                </span>
                <span className="admin-console-pill" style={{ background: 'rgba(239,68,68,0.12)', color: '#f87171' }}>
                  <XCircle size={12} /> Errors: {summary.error_jobs}
                </span>
                <span className="admin-console-pill">
                  <LayoutGrid size={12} /> Projects: {summary.total_projects}
                </span>
              </>
            )}
            <span
              className="admin-console-pill"
              title={streamStatus === 'live' ? 'Private Supabase Broadcast is connected.' : 'Polling remains active while streaming reconnects.'}
              style={{
                background: streamStatus === 'live' ? 'rgba(34,197,94,0.12)' : 'rgba(245,158,11,0.12)',
                color: streamStatus === 'live' ? '#4ade80' : '#fbbf24',
              }}
            >
              <Activity size={12} /> {streamStatus === 'live' ? 'Live stream' : 'Polling fallback'}
            </span>
            <button
              className="admin-console-usage-refresh"
              onClick={refreshAll}
              disabled={loading}
              title="Refresh now"
            >
              <RefreshCw size={14} className={loading || opsLoading ? 'is-spinning' : ''} />
            </button>
          </div>
          {lastFetchedAt && (
            <span style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)' }}>
              Updated {formatTimeAgo(lastFetchedAt)}
            </span>
          )}
        </div>
      </div>

      {/* Tabs */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 4,
          marginBottom: 16,
          borderBottom: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))',
          paddingBottom: 4,
        }}
      >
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
              background: activeTab === tab.id ? 'var(--accent-dim, rgba(101, 211, 255, 0.14))' : 'transparent',
              color: activeTab === tab.id ? 'var(--accent, #65d3ff)' : 'var(--text-secondary, #a4b5c8)',
              cursor: 'pointer',
            }}
          >
            <tab.icon size={14} />
            {tab.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="admin-console-usage-error">
          <AlertTriangle size={18} />
          <p>{error}</p>
        </div>
      )}

      {/* Agent Feed Tab */}
      {activeTab === 'agent_feed' && (
        <>
          <section className="admin-console-card" style={{ marginBottom: 16 }}>
            <div className="admin-console-section-heading">
              <div>
                <p className="admin-console-eyebrow">AI-agent diagnostics</p>
                <h3>Agent diagnostic feed</h3>
                <p>Signed Markdown/JSON reports for debugging agents, backed by the global error ticket queue.</p>
              </div>
              <span
                className="admin-console-pill"
                style={{ background: 'rgba(14,165,233,0.12)', color: '#38bdf8' }}
              >
                <Link2 size={12} />
                /diagnostics/errors/:token
              </span>
            </div>
          </section>

          <section className="admin-console-card-grid" style={{ marginBottom: 16 }}>
            <article className="admin-console-card" style={{ marginBottom: 0 }}>
              <p className="admin-console-eyebrow">Open tickets</p>
              <h3>{opsOverview?.global_error_tickets.open_ticket_count ?? '—'}</h3>
              <p>{opsOverview?.global_error_tickets.total_occurrences ?? 0} occurrence(s) in the 24h ticket window.</p>
            </article>
            <article className="admin-console-card" style={{ marginBottom: 0 }}>
              <p className="admin-console-eyebrow">Agent reports ready</p>
              <h3>{errorEvents.length}</h3>
              <p>Open pipeline errors with one-click agent feed links.</p>
            </article>
            <article className="admin-console-card" style={{ marginBottom: 0 }}>
              <p className="admin-console-eyebrow">Shared agent spend</p>
              <h3>{agentBudget ? formatUsd(agentBudget.estimated_spend_usd) : '—'}</h3>
              <p>
                {agentBudget?.monthly_cap_usd
                  ? `${formatPercent(agentBudget.percent_used)} of ${formatUsd(agentBudget.monthly_cap_usd)}`
                  : 'Monthly cap not configured'}
              </p>
            </article>
          </section>

          {opsError && (
            <div className="admin-console-usage-error" style={{ marginBottom: 16 }}>
              <AlertTriangle size={18} />
              <p>{opsError}</p>
            </div>
          )}

          {opsLoading && !opsOverview && (
            <div className="admin-console-usage-empty" style={{ marginBottom: 16 }}>
              <p>Loading agent feed…</p>
            </div>
          )}

          {serviceCards.length > 0 && (
            <section className="admin-console-card-grid" style={{ marginBottom: 16 }}>
              {serviceCards.map((card) => (
                <article className="admin-console-card" key={card.id} style={{ marginBottom: 0 }}>
                  <div className="admin-console-section-heading">
                    <div>
                      <p className="admin-console-eyebrow">{card.id.replaceAll('_', ' ')}</p>
                      <h3>{card.label}</h3>
                    </div>
                    <span
                      className="admin-console-pill"
                      style={{ background: opsStatusBg(card.status), color: opsStatusColor(card.status) }}
                    >
                      {card.status}
                    </span>
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {Object.entries(card.summary || {}).slice(0, 4).map(([key, value]) => (
                      <span className="admin-console-pill" key={key} style={{ fontSize: 10, padding: '2px 8px' }}>
                        {key.replaceAll('_', ' ')}: {summaryValue(value)}
                      </span>
                    ))}
                  </div>
                </article>
              ))}
            </section>
          )}

          <section className="admin-console-card" style={{ marginBottom: 16 }}>
            <div className="admin-console-section-heading">
              <div>
                <p className="admin-console-eyebrow">Open agent feed links</p>
                <h3>{agentFeedErrors.length} recent error{agentFeedErrors.length !== 1 ? 's' : ''}</h3>
              </div>
              <button
                type="button"
                className="admin-console-badge is-enabled"
                onClick={() => setActiveTab('errors')}
              >
                View all errors
              </button>
            </div>
            <div className="admin-console-permission-table">
              {agentFeedErrors.map((evt) => (
                <EventRow
                  key={evt.id}
                  evt={evt}
                  variant="error"
                  onResolve={(note) => handleResolve(evt, note)}
                  onReopen={() => handleReopen(evt)}
                  onDiagnose={() => handleCopyDiagnosticLink(evt)}
                  diagnoseState={diagnosticCopyState[evt.id] ?? 'idle'}
                />
              ))}
              {!agentFeedErrors.length && (
                <div className="admin-console-usage-empty">
                  <CheckCircle size={20} className="text-emerald-500" />
                  <p>No open errors need an agent report.</p>
                </div>
              )}
            </div>
          </section>

          <section className="admin-console-card-grid">
            <article className="admin-console-card" style={{ marginBottom: 0 }}>
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">Global error tickets</p>
                  <h3>{errorTickets.length} signature{errorTickets.length !== 1 ? 's' : ''}</h3>
                </div>
                <span
                  className="admin-console-pill"
                  style={{
                    background: opsStatusBg(opsOverview?.global_error_tickets.status ?? 'unknown'),
                    color: opsStatusColor(opsOverview?.global_error_tickets.status ?? 'unknown'),
                  }}
                >
                  {opsOverview?.global_error_tickets.status ?? 'unknown'}
                </span>
              </div>
              <div className="admin-console-permission-table">
                {errorTickets.slice(0, 5).map((ticket) => (
                  <div className="admin-console-permission-row" key={ticket.signature}>
                    <div>
                      <strong>{ticket.error_type || ticket.event || 'Error signature'}</strong>
                      <span className="block text-sm text-gray-500">
                        {ticket.occurrences} occurrence{ticket.occurrences === 1 ? '' : 's'}
                        {' · '}
                        {ticket.affected_project_count} project{ticket.affected_project_count === 1 ? '' : 's'}
                        {ticket.phase ? ` · ${ticket.phase}` : ''}
                      </span>
                      {ticket.sample_message && (
                        <span className="block text-sm text-gray-500">{ticket.sample_message}</span>
                      )}
                    </div>
                    <span className="admin-console-pill">{formatTimeAgo(ticket.last_seen_at)}</span>
                  </div>
                ))}
                {!errorTickets.length && (
                  <div className="admin-console-usage-empty">
                    <CheckCircle size={20} className="text-emerald-500" />
                    <p>No global error tickets in the current window.</p>
                  </div>
                )}
              </div>
            </article>

            <article className="admin-console-card" style={{ marginBottom: 0 }}>
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">Shared agent budget</p>
                  <h3>{agentBudget ? formatUsd(agentBudget.estimated_spend_usd) : '—'}</h3>
                </div>
                <span
                  className="admin-console-pill"
                  style={{
                    background: opsStatusBg(agentBudget?.status ?? 'unknown'),
                    color: opsStatusColor(agentBudget?.status ?? 'unknown'),
                  }}
                >
                  {agentBudget?.status ?? 'unknown'}
                </span>
              </div>
              <div className="admin-console-permission-table">
                {(agentBudget?.agents ?? []).slice(0, 5).map((agent) => (
                  <div className="admin-console-permission-row" key={agent.agent_identity}>
                    <div>
                      <strong>{agent.agent_identity}</strong>
                      <span className="block text-sm text-gray-500">
                        {agent.calls} call{agent.calls === 1 ? '' : 's'} · {Object.keys(agent.models).length} model
                        {Object.keys(agent.models).length === 1 ? '' : 's'}
                      </span>
                    </div>
                    <span className="admin-console-pill">{formatUsd(agent.estimated_cost_usd, 4)}</span>
                  </div>
                ))}
                {!(agentBudget?.agents ?? []).length && (
                  <div className="admin-console-usage-empty">
                    <Bot size={20} />
                    <p>No attributed agent spend recorded this month.</p>
                  </div>
                )}
              </div>
            </article>
          </section>
        </>
      )}

      {/* Projects Tab */}
      {activeTab === 'projects' && (
        <section className="admin-console-card">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">All projects</p>
              <h3>{snapshot?.projects.length ?? 0} project{snapshot && snapshot.projects.length !== 1 ? 's' : ''}</h3>
            </div>
          </div>
          <div className="admin-console-permission-table">
            {snapshot?.projects.map((project) => (
              <div className="admin-console-permission-row" key={project.id}>
                <div>
                  <strong>{project.name}</strong>
                  <span className="block text-sm text-gray-500">
                    {project.status} · Updated {formatTimeAgo(project.updated_at)}
                    {project.last_error_at && (
                      <span style={{ color: '#f87171', marginLeft: 8 }}>
                        <AlertTriangle size={10} style={{ display: 'inline', verticalAlign: 'middle' }} /> Last error {formatTimeAgo(project.last_error_at)}
                      </span>
                    )}
                  </span>
                  <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                    <StatPill label="Total" value={project.job_stats.total} />
                    <StatPill label="Running" value={project.job_stats.running} color="#38bdf8" />
                    <StatPill label="Queued" value={project.job_stats.queued} color="#a4b5c8" />
                    <StatPill label="Done" value={project.job_stats.complete} color="#4ade80" />
                    <StatPill label="Error" value={project.job_stats.error} color="#f87171" />
                  </div>
                </div>
                <button
                  className="admin-console-badge is-enabled"
                  onClick={() => { setSelectedProjectId(project.id); setActiveTab('jobs'); }}
                >
                  View jobs
                </button>
              </div>
            ))}
            {!snapshot?.projects.length && (
              <div className="admin-console-usage-empty">
                <Inbox size={20} />
                <p>No projects found for this team.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Jobs Tab */}
      {activeTab === 'jobs' && (
        <section className="admin-console-card">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Recent jobs</p>
              <h3>
                {filteredJobs.length} job{filteredJobs.length !== 1 ? 's' : ''}
                {selectedProjectId && ' (filtered)'}
              </h3>
            </div>
            {selectedProjectId && (
              <button className="admin-console-badge" onClick={() => setSelectedProjectId(null)}>
                Clear filter
              </button>
            )}
          </div>
          <div className="admin-console-permission-table">
            {filteredJobs.map((job) => (
              <div className="admin-console-permission-row" key={job.id}>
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
                <span className={`admin-console-status ${statusClass(job.status)}`}>{job.status}</span>
              </div>
            ))}
            {!filteredJobs.length && (
              <div className="admin-console-usage-empty">
                <Inbox size={20} />
                <p>No jobs found.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Events Tab */}
      {activeTab === 'events' && (
        <section className="admin-console-card">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Event log</p>
              <h3>{filteredEvents.length} events</h3>
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, color: 'var(--text-secondary, #a4b5c8)', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={errorsOnly}
                  onChange={(e) => setErrorsOnly(e.target.checked)}
                />
                Errors only
              </label>
              {selectedProjectId && (
                <button className="admin-console-badge" onClick={() => setSelectedProjectId(null)}>
                  Clear filter
                </button>
              )}
            </div>
          </div>
          <div className="admin-console-permission-table">
            {filteredEvents.map((evt) => (
              <EventRow
                key={evt.id}
                evt={evt}
                variant="event"
                onDiagnose={canGenerateDiagnosticLink(evt) ? () => handleCopyDiagnosticLink(evt) : undefined}
                diagnoseState={diagnosticCopyState[evt.id] ?? 'idle'}
              />
            ))}
            {!filteredEvents.length && (
              <div className="admin-console-usage-empty">
                <Inbox size={20} />
                <p>No events found.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Errors Tab */}
      {activeTab === 'errors' && (
        <section className="admin-console-card">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Errors</p>
              <h3>
                {errorEvents.length} {unresolvedOnly ? 'open' : ''} error{errorEvents.length !== 1 ? 's' : ''}
              </h3>
            </div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, color: 'var(--text-secondary, #a4b5c8)', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={unresolvedOnly}
                  onChange={(e) => setUnresolvedOnly(e.target.checked)}
                />
                Unresolved only
              </label>
              {selectedProjectId && (
                <button className="admin-console-badge" onClick={() => setSelectedProjectId(null)}>
                  Clear filter
                </button>
              )}
            </div>
          </div>
          <div className="admin-console-permission-table">
            {errorEvents.map((evt) => (
              <EventRow
                key={evt.id}
                evt={evt}
                variant="error"
                onResolve={(note) => handleResolve(evt, note)}
                onReopen={() => handleReopen(evt)}
                onDiagnose={() => handleCopyDiagnosticLink(evt)}
                diagnoseState={diagnosticCopyState[evt.id] ?? 'idle'}
              />
            ))}
            {!errorEvents.length && (
              <div className="admin-console-usage-empty">
                <CheckCircle size={20} className="text-emerald-500" />
                <p>{unresolvedOnly ? 'No open errors. Everything looks healthy.' : 'No errors found.'}</p>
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
        background: color ? `${color}14` : 'rgba(255,255,255,0.05)',
        color: color ?? 'var(--text-secondary, #a4b5c8)',
      }}
    >
      {label}: {value}
    </span>
  );
}

function formatEventForCopy(evt: OperationsEvent): string {
  const lines: string[] = [];
  lines.push(`[${evt.level.toUpperCase()}] ${evt.event}`);
  lines.push(`time: ${evt.created_at}`);
  if (evt.phase) lines.push(`phase: ${evt.phase}`);
  if (evt.error_type) lines.push(`error_type: ${evt.error_type}`);
  if (evt.project_id) lines.push(`project_id: ${evt.project_id}`);
  if (evt.message) lines.push('', evt.message);
  if (evt.details && Object.keys(evt.details).length > 0) {
    lines.push('', 'details:', JSON.stringify(evt.details, null, 2));
  }
  return lines.join('\n');
}

function CopyButton({ getText, label = 'Copy' }: { getText: () => string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async (e) => {
        e.stopPropagation();
        try {
          await navigator.clipboard.writeText(getText());
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1500);
        } catch {
          setCopied(false);
        }
      }}
      title="Copy full message to clipboard"
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 4,
        padding: '3px 8px',
        fontSize: 11,
        fontWeight: 600,
        border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
        borderRadius: 6,
        background: copied ? 'rgba(16,185,129,0.12)' : 'var(--bg-elevated, rgba(15, 23, 35, 0.82))',
        color: copied ? '#34d399' : 'var(--text-secondary, #a4b5c8)',
        cursor: 'pointer',
      }}
    >
      {copied ? <CheckCircle size={11} /> : <Copy size={11} />}
      {copied ? 'Copied' : label}
    </button>
  );
}

function EventRow({
  evt,
  variant,
  onResolve,
  onReopen,
  onDiagnose,
  diagnoseState = 'idle',
}: {
  evt: OperationsEvent;
  variant: 'event' | 'error';
  onResolve?: (note: string) => Promise<void>;
  onReopen?: () => Promise<void>;
  onDiagnose?: () => void | Promise<void>;
  diagnoseState?: DiagnosticCopyState;
}) {
  const [expanded, setExpanded] = useState(false);
  const [pending, setPending] = useState<'resolve' | 'reopen' | null>(null);
  const [resolveNote, setResolveNote] = useState('');
  const [showNoteInput, setShowNoteInput] = useState(false);
  const [resolveError, setResolveError] = useState<string | null>(null);
  const hasDetails = evt.details && Object.keys(evt.details).length > 0;
  const message = evt.message ?? '';
  const isLongMessage = message.length > 140 || message.includes('\n');
  const canExpand = hasDetails || isLongMessage;
  const isResolved = !!evt.resolved_at;
  const showDiagnosticLink = Boolean(onDiagnose) && canGenerateDiagnosticLink(evt);

  return (
    <div className="admin-console-permission-row">
      <div style={{ width: '100%' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {variant === 'error' ? (
            <XCircle size={14} color="#ef4444" />
          ) : (
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                background: levelColor(evt.level),
                display: 'inline-block',
              }}
            />
          )}
          <strong>{evt.event}</strong>
          {variant === 'event' && (
            <span className="admin-console-pill" style={{ fontSize: 10, padding: '2px 8px' }}>
              {evt.level}
            </span>
          )}
          {evt.error_type && (
            <span
              className="admin-console-pill"
              style={{
                background: 'rgba(239,68,68,0.12)',
                color: '#f87171',
                fontSize: 10,
                padding: '2px 8px',
              }}
            >
              {evt.error_type}
            </span>
          )}
          {evt.repeat_count > 1 && (
            <span
              className="admin-console-pill"
              style={{
                background: 'rgba(245,158,11,0.14)',
                color: '#fbbf24',
                fontSize: 10,
                padding: '2px 8px',
              }}
              title={`Compressed: ${evt.repeat_count} identical emissions`}
            >
              ×{evt.repeat_count}
            </span>
          )}
          {isResolved && (
            <span
              className="admin-console-pill"
              style={{
                background: 'rgba(34,197,94,0.14)',
                color: '#4ade80',
                fontSize: 10,
                padding: '2px 8px',
              }}
              title={`Resolved by ${evt.resolved_by ?? 'staff'} at ${evt.resolved_at}`}
            >
              <CheckCircle size={10} style={{ display: 'inline', verticalAlign: 'middle', marginRight: 3 }} />
              Resolved
            </span>
          )}
          <div style={{ marginLeft: 'auto', display: 'flex', gap: 6, alignItems: 'center' }}>
            {showDiagnosticLink && (
              <button
                type="button"
                onClick={onDiagnose}
                disabled={diagnoseState === 'copying'}
                title={
                  diagnoseState === 'copied'
                    ? 'Agent feed link copied'
                    : diagnoseState === 'error'
                      ? 'Agent feed link copy failed'
                      : 'Generate and copy an agent feed link'
                }
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  padding: '3px 8px',
                  fontSize: 11,
                  fontWeight: 600,
                  border: diagnoseState === 'error' ? '1px solid rgba(239,68,68,0.4)' : '1px solid rgba(14,165,233,0.4)',
                  borderRadius: 6,
                  background:
                    diagnoseState === 'copied'
                      ? 'rgba(16,185,129,0.12)'
                      : diagnoseState === 'error'
                        ? 'rgba(239,68,68,0.10)'
                        : 'rgba(14,165,233,0.08)',
                  color:
                    diagnoseState === 'copied'
                      ? '#34d399'
                      : diagnoseState === 'error'
                        ? '#f87171'
                        : '#38bdf8',
                  cursor: diagnoseState === 'copying' ? 'wait' : 'pointer',
                }}
              >
                {diagnoseState === 'copied' ? <CheckCircle size={11} /> : <Link2 size={11} />}
                {diagnoseState === 'copying'
                  ? 'Copying…'
                  : diagnoseState === 'copied'
                    ? 'Copied'
                    : diagnoseState === 'error'
                      ? 'Copy failed'
                      : 'Copy Agent Link'}
              </button>
            )}
            {variant === 'error' && onResolve && !isResolved && (
              <button
                type="button"
                onClick={() => setShowNoteInput((v) => !v)}
                disabled={pending !== null}
                title="Mark this error resolved"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  padding: '3px 8px',
                  fontSize: 11,
                  fontWeight: 600,
                  border: '1px solid rgba(34,197,94,0.4)',
                  borderRadius: 6,
                  background: 'rgba(34,197,94,0.08)',
                  color: '#4ade80',
                  cursor: pending !== null ? 'not-allowed' : 'pointer',
                }}
              >
                <CheckCircle size={11} />
                Resolve
              </button>
            )}
            {variant === 'error' && onReopen && isResolved && (
              <button
                type="button"
                onClick={async () => {
                  setPending('reopen');
                  try {
                    await onReopen();
                  } finally {
                    setPending(null);
                  }
                }}
                disabled={pending !== null}
                title="Reopen this resolved error"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  padding: '3px 8px',
                  fontSize: 11,
                  fontWeight: 600,
                  border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                  borderRadius: 6,
                  background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))',
                  color: 'var(--text-secondary, #a4b5c8)',
                  cursor: pending !== null ? 'not-allowed' : 'pointer',
                }}
              >
                Reopen
              </button>
            )}
            {canExpand && (
              <button
                type="button"
                onClick={() => setExpanded((v) => !v)}
                title={expanded ? 'Collapse details' : 'Expand full message'}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  padding: '3px 8px',
                  fontSize: 11,
                  fontWeight: 600,
                  border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                  borderRadius: 6,
                  background: 'var(--bg-elevated, rgba(15, 23, 35, 0.82))',
                  color: 'var(--text-secondary, #a4b5c8)',
                  cursor: 'pointer',
                }}
              >
                {expanded ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
                {expanded ? 'Collapse' : 'Expand'}
              </button>
            )}
            <CopyButton getText={() => formatEventForCopy(evt)} />
          </div>
        </div>
        {!expanded && (
          <span
            className="block text-sm text-gray-500"
            style={{
              display: '-webkit-box',
              WebkitLineClamp: 2,
              WebkitBoxOrient: 'vertical',
              overflow: 'hidden',
              wordBreak: 'break-word',
            }}
          >
            {evt.phase && `Phase ${evt.phase} · `}
            {message || '—'}
          </span>
        )}
        {isResolved && evt.resolution_note && (
          <div
            style={{
              marginTop: 6,
              padding: '6px 8px',
              background: 'rgba(34,197,94,0.08)',
              borderLeft: '2px solid #4ade80',
              borderRadius: 4,
              fontSize: 12,
              color: '#4ade80',
            }}
          >
            <strong style={{ marginRight: 6 }}>Note:</strong>
            {evt.resolution_note}
          </div>
        )}
        {showNoteInput && !isResolved && onResolve && (
          <div
            style={{
              marginTop: 8,
              display: 'flex',
              gap: 6,
              alignItems: 'center',
              flexWrap: 'wrap',
            }}
          >
            <input
              type="text"
              placeholder="Resolution note (optional — what fixed this?)"
              value={resolveNote}
              onChange={(e) => setResolveNote(e.target.value)}
              disabled={pending !== null}
              style={{
                flex: 1,
                minWidth: 220,
                padding: '5px 8px',
                fontSize: 12,
                border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                borderRadius: 6,
              }}
            />
            <button
              type="button"
              onClick={async () => {
                if (!onResolve) return;
                setPending('resolve');
                setResolveError(null);
                try {
                  await onResolve(resolveNote.trim());
                  setShowNoteInput(false);
                  setResolveNote('');
                } catch (err) {
                  // Without this, a failed resolve was an unhandled
                  // rejection and the operator believed it succeeded.
                  setResolveError(err instanceof Error ? err.message : 'Could not resolve the incident.');
                } finally {
                  setPending(null);
                }
              }}
              disabled={pending !== null}
              style={{
                padding: '5px 10px',
                fontSize: 11,
                fontWeight: 600,
                border: '1px solid rgba(34,197,94,0.4)',
                borderRadius: 6,
                background: '#4ade80',
                color: 'white',
                cursor: pending !== null ? 'not-allowed' : 'pointer',
              }}
            >
              {pending === 'resolve' ? 'Saving…' : 'Confirm resolve'}
            </button>
            <button
              type="button"
              onClick={() => {
                setShowNoteInput(false);
                setResolveNote('');
              }}
              disabled={pending !== null}
              style={{
                padding: '5px 10px',
                fontSize: 11,
                fontWeight: 600,
                border: '1px solid var(--border-hover, rgba(215, 234, 255, 0.18))',
                borderRadius: 6,
                background: 'transparent',
                color: 'var(--text-secondary, #a4b5c8)',
                cursor: pending !== null ? 'not-allowed' : 'pointer',
              }}
            >
              Cancel
            </button>
            {resolveError && (
              <span role="alert" style={{ fontSize: 12, color: '#f87171', flexBasis: '100%' }}>
                {resolveError}
              </span>
            )}
          </div>
        )}
        {expanded && (
          <div style={{ marginTop: 6 }}>
            {evt.phase && (
              <div style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)', marginBottom: 4 }}>
                Phase: <strong style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{evt.phase}</strong>
              </div>
            )}
            {message && (
              <pre
                style={{
                  margin: 0,
                  padding: 8,
                  background: 'rgba(255,255,255,0.05)',
                  borderRadius: 6,
                  fontSize: 12,
                  lineHeight: 1.45,
                  whiteSpace: 'pre-wrap',
                  wordBreak: 'break-word',
                  color: 'var(--text-primary, #eff6ff)',
                }}
              >
                {message}
              </pre>
            )}
            {hasDetails && (
              <pre
                style={{
                  marginTop: 6,
                  padding: 8,
                  background: 'rgba(255,255,255,0.05)',
                  borderRadius: 6,
                  fontSize: 11,
                  lineHeight: 1.45,
                  whiteSpace: 'pre-wrap',
                  wordBreak: 'break-word',
                  color: 'var(--text-primary, #eff6ff)',
                  maxHeight: 360,
                  overflow: 'auto',
                }}
              >
                {JSON.stringify(evt.details, null, 2)}
              </pre>
            )}
          </div>
        )}
        <span className="block text-xs text-gray-400" style={{ marginTop: 4 }}>
          {variant === 'event' && evt.error_type && `Error: ${evt.error_type} · `}
          {formatTimeAgo(evt.created_at)}
          {evt.job_key && ` · job ${evt.job_key}`}
        </span>
      </div>
    </div>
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
          background: 'rgba(255,255,255,0.05)',
          borderRadius: 999,
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            width: `${pct}%`,
            height: '100%',
            background: 'var(--accent, #65d3ff)',
            borderRadius: 999,
            transition: 'width 0.3s ease',
          }}
        />
      </div>
      <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary, #a4b5c8)', minWidth: 32, textAlign: 'right' }}>
        {pct}%
      </span>
    </div>
  );
}
