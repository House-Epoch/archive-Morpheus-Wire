import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle,
  Clock,
  Heart,
  Info,
  Inbox,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import {
  fetchSystemHealth,
  fetchTrafficMetrics,
  fetchErrorReport,
  listTeams,
  type SystemHealthResponse,
  type TrafficResponse,
  type ErrorReportResponse,
  type ServiceHealth,
  type WindowStats,
  type WorkerHealthSignal,
} from '../../lib/adminConsoleApi';

interface SystemHealthHubProps {
  accessToken: string | null;
}

type HealthTabId = 'overview' | 'traffic' | 'errors' | 'workers';

const TABS: { id: HealthTabId; label: string; icon: typeof Heart }[] = [
  { id: 'overview', label: 'System Health', icon: Heart },
  { id: 'traffic', label: 'Traffic', icon: Activity },
  { id: 'errors', label: 'Error Report', icon: ShieldAlert },
  { id: 'workers', label: 'Workers', icon: Server },
];

function statusColor(status: string): string {
  switch (status) {
    case 'healthy':
      return '#4ade80';
    case 'warning':
      return '#fbbf24';
    case 'degraded':
      return '#f87171';
    default:
      return 'var(--text-secondary, #a4b5c8)';
  }
}

function statusBg(status: string): string {
  switch (status) {
    case 'healthy':
      return 'rgba(74,222,128,0.10)';
    case 'warning':
      return 'rgba(251,191,36,0.10)';
    case 'degraded':
      return 'rgba(248,113,113,0.10)';
    default:
      return 'rgba(255,255,255,0.05)';
  }
}

function breakerColor(state: string): string {
  switch (state) {
    case 'closed':
      return '#4ade80';
    case 'half_open':
      return '#fbbf24';
    case 'open':
      return '#f87171';
    default:
      return 'var(--text-secondary, #a4b5c8)';
  }
}

function formatUptime(seconds: number): string {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h ${mins}m`;
  if (hours > 0) return `${hours}h ${mins}m`;
  return `${mins}m`;
}

function formatMs(ms: number): string {
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)}s`;
  return `${ms.toFixed(1)}ms`;
}

function formatRate(rate: number): string {
  return `${(rate * 100).toFixed(2)}%`;
}

function formatOptionalRate(rate: number | null | undefined): string {
  if (rate == null) return '—';
  return formatRate(rate);
}

function structuralStatusLabel(status: string): string {
  switch (status) {
    case 'rigid_frame':
      return 'Rigid frame';
    case 'minor_drift':
      return 'Minor drift';
    case 'missing_brace':
      return 'Missing brace';
    case 'no_certificates':
      return 'No certificates';
    default:
      return status ? status.replace(/_/g, ' ') : 'Unknown';
  }
}

export function SystemHealthHub({ accessToken }: SystemHealthHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<HealthTabId>('overview');
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [traffic, setTraffic] = useState<TrafficResponse | null>(null);
  const [errorReport, setErrorReport] = useState<ErrorReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [errorWindow, setErrorWindow] = useState<24 | 48 | 168>(24);

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    async function loadTeam() {
      try {
        const teams = await listTeams({ accessToken: accessToken! });
        if (!cancelled && teams.length) setTeamId(teams[0].id);
      } catch {
        // ignore
      }
    }
    loadTeam();
    return () => { cancelled = true; };
  }, [accessToken]);

  const loadData = useCallback(async () => {
    if (!accessToken || !teamId) return;
    setLoading(true);
    setError(null);
    try {
      const [healthRes, trafficRes, errorRes] = await Promise.all([
        fetchSystemHealth(teamId, { accessToken }),
        fetchTrafficMetrics(teamId, { accessToken }),
        fetchErrorReport(teamId, { accessToken, hours: errorWindow }),
      ]);
      setHealth(healthRes);
      setTraffic(trafficRes);
      setErrorReport(errorRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId, errorWindow]);

  useEffect(() => {
    if (teamId) loadData();
  }, [teamId, loadData]);

  if (!accessToken) {
    return (
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Sign in to view system health.</p>
      </div>
    );
  }

  if (!teamId && !loading) {
    return (
      <div className="admin-console-usage-empty">
        <Inbox size={20} />
        <p>No team found.</p>
      </div>
    );
  }

  const windows = traffic?.traffic?.windows;

  return (
    <div className="admin-console-usage-hub">
      {/* Header */}
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Platform observability</p>
          <h3>System Health & Traffic</h3>
          <p>morpheuswire.io services, circuit breakers, traffic, and worker telemetry. Visible to super_admin and admin.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            {health && (
              <span
                className="admin-console-pill"
                style={{ background: statusBg(health.overall_status), color: statusColor(health.overall_status) }}
              >
                <Heart size={12} />
                {health.overall_status.charAt(0).toUpperCase() + health.overall_status.slice(1)}
              </span>
            )}
            {traffic?.traffic?.windows?.['1m'] && (
              <span className="admin-console-pill" style={{ background: 'rgba(14,165,233,0.12)', color: '#38bdf8' }}>
                <Activity size={12} />
                {traffic.traffic.windows['1m'].requests_per_minute.toFixed(1)} req/min
              </span>
            )}
            <button
              className="admin-console-usage-refresh"
              onClick={loadData}
              disabled={loading}
              title="Refresh"
            >
              <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            </button>
          </div>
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

      {loading && !health && (
        <div className="admin-console-usage-empty">
          <p>Loading system health data...</p>
        </div>
      )}

      {/* Overview Tab */}
      {activeTab === 'overview' && health && (
        <>
          {/* Overall Status */}
          <div className="admin-console-card-grid">
            <article className="admin-console-card">
              <p className="admin-console-eyebrow">Overall status</p>
              <h3 style={{ color: statusColor(health.overall_status) }}>
                {health.overall_status.charAt(0).toUpperCase() + health.overall_status.slice(1)}
              </h3>
              <p>
                Supabase: {health.supabase_status} · Gateway mode: {health.gateway.serviceRole} ·
                Execution: {health.gateway.executionMode}
              </p>
            </article>
            <article className="admin-console-card">
              <p className="admin-console-eyebrow">Gateway configuration</p>
              <h3>{health.gateway.runningProjectCount} active runtime{health.gateway.runningProjectCount !== 1 ? 's' : ''}</h3>
              <ul className="admin-console-list">
                <li>Supabase: {health.gateway.supabaseConfigured ? 'Configured' : 'Missing'}</li>
                <li>Replicate: {health.gateway.replicateConfigured ? 'Configured' : 'Missing'}</li>
                <li>xAI: {health.gateway.xaiConfigured ? 'Configured' : 'Missing'}</li>
                <li>Inline worker: {health.gateway.inlineWorkerEnabled ? 'Enabled' : 'Disabled'}</li>
              </ul>
            </article>
            <article className="admin-console-card">
              <p className="admin-console-eyebrow">Service health</p>
              <h3>{health.services.length} downstream service{health.services.length !== 1 ? 's' : ''}</h3>
              {health.services.length === 0 ? (
                <p>No worker health signals received yet.</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 8 }}>
                  {health.services.map((svc) => (
                    <ServiceHealthBadge key={svc.service_name} service={svc} />
                  ))}
                </div>
              )}
            </article>
            {health.structural_health && (
              <article className="admin-console-card">
                <p className="admin-console-eyebrow">Cross-Bracing</p>
                <h3 style={{ color: statusColor(health.structural_health.status) }}>
                  {structuralStatusLabel(health.structural_health.building_status)}
                </h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 8 }}>
                  <MetricRow
                    label="Pass rate"
                    value={formatOptionalRate(health.structural_health.metrics.cross_brace_pass_rate)}
                    warn={(health.structural_health.metrics.cross_brace_pass_rate ?? 1) < 0.98}
                  />
                  <MetricRow
                    label="Ledger drift"
                    value={String(health.structural_health.metrics.ledger_drift_count)}
                    warn={health.structural_health.metrics.ledger_drift_count > 0}
                  />
                  <MetricRow
                    label="Silent failures"
                    value={formatRate(health.structural_health.metrics.silent_failure_rate)}
                    warn={health.structural_health.metrics.silent_failure_events > 0}
                  />
                  <MetricRow
                    label="Claim to spawn"
                    value={
                      health.structural_health.metrics.avg_claim_to_spawn_latency_ms == null
                        ? '—'
                        : formatMs(health.structural_health.metrics.avg_claim_to_spawn_latency_ms)
                    }
                    warn={(health.structural_health.metrics.avg_claim_to_spawn_latency_ms ?? 0) > 30000}
                  />
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 10 }}>
                  <span
                    className="admin-console-pill"
                    style={{
                      background: statusBg(health.structural_health.status),
                      color: statusColor(health.structural_health.status),
                    }}
                  >
                    <ShieldCheck size={10} />
                    {health.structural_health.metrics.validation_report_count} certificate{health.structural_health.metrics.validation_report_count === 1 ? '' : 's'}
                  </span>
                  {health.structural_health.metrics.blocking_issue_count > 0 && (
                    <span className="admin-console-pill" style={{ background: 'rgba(239,68,68,0.12)', color: '#f87171' }}>
                      {health.structural_health.metrics.blocking_issue_count} blocking
                    </span>
                  )}
                </div>
              </article>
            )}
          </div>

          {/* Service detail table */}
          {health.services.length > 0 && (
            <section className="admin-console-card" style={{ marginTop: 16 }}>
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">Circuit breaker status</p>
                  <h3>Worker health signals</h3>
                </div>
              </div>
              <div className="admin-console-permission-table">
                {health.services.flatMap((svc) =>
                  svc.workers.map((w) => (
                    <WorkerRow key={`${svc.service_name}-${w.worker_name}`} service={svc.service_name} worker={w} />
                  )),
                )}
              </div>
            </section>
          )}
        </>
      )}

      {/* Traffic Tab */}
      {activeTab === 'traffic' && traffic && (
        <>
          {/* Window stats */}
          <div className="admin-console-card-grid">
            {windows && (['1m', '5m', '15m'] as const).map((key) => {
              const w = windows[key];
              return (
                <article className="admin-console-card" key={key}>
                  <p className="admin-console-eyebrow">{key} window</p>
                  <h3>{w.request_count.toLocaleString()} requests</h3>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 8 }}>
                    <MetricRow label="Throughput" value={`${w.requests_per_minute.toFixed(1)} req/min`} />
                    <MetricRow label="Error rate" value={formatRate(w.error_rate)} warn={w.error_rate > 0.05} />
                    <MetricRow label="4xx errors" value={String(w.error_4xx)} />
                    <MetricRow label="5xx errors" value={String(w.error_5xx)} warn={w.error_5xx > 0} />
                    <MetricRow label="p50 latency" value={formatMs(w.latency_p50_ms)} />
                    <MetricRow label="p95 latency" value={formatMs(w.latency_p95_ms)} warn={w.latency_p95_ms > 2000} />
                    <MetricRow label="p99 latency" value={formatMs(w.latency_p99_ms)} warn={w.latency_p99_ms > 5000} />
                    <MetricRow label="Avg latency" value={formatMs(w.latency_avg_ms)} />
                  </div>
                </article>
              );
            })}
          </div>

          {/* Category breakdown */}
          {traffic.traffic.by_category_5m && Object.keys(traffic.traffic.by_category_5m).length > 0 && (
            <section className="admin-console-card" style={{ marginTop: 16 }}>
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">5-minute breakdown</p>
                  <h3>Traffic by category</h3>
                </div>
              </div>
              <div className="admin-console-permission-table">
                {Object.entries(traffic.traffic.by_category_5m).map(([cat, stats]) => (
                  <CategoryRow key={cat} category={cat} stats={stats} />
                ))}
              </div>
            </section>
          )}

          {/* Method + Status breakdown */}
          <div className="admin-console-card-grid" style={{ marginTop: 16 }}>
            {traffic.traffic.by_method_5m && Object.keys(traffic.traffic.by_method_5m).length > 0 && (
              <article className="admin-console-card">
                <p className="admin-console-eyebrow">By HTTP method (5m)</p>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 8 }}>
                  {Object.entries(traffic.traffic.by_method_5m).map(([method, count]) => (
                    <MetricRow key={method} label={method} value={String(count)} />
                  ))}
                </div>
              </article>
            )}
            {traffic.traffic.by_status_5m && Object.keys(traffic.traffic.by_status_5m).length > 0 && (
              <article className="admin-console-card">
                <p className="admin-console-eyebrow">By status class (5m)</p>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 8 }}>
                  {Object.entries(traffic.traffic.by_status_5m).map(([cls, count]) => (
                    <MetricRow
                      key={cls}
                      label={cls}
                      value={String(count)}
                      warn={cls === '4xx' || cls === '5xx'}
                    />
                  ))}
                </div>
              </article>
            )}
            <article className="admin-console-card">
              <p className="admin-console-eyebrow">Gateway</p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 8 }}>
                <MetricRow label="Uptime" value={formatUptime(traffic.traffic.uptime_seconds)} />
                <MetricRow label="Buffered records" value={traffic.traffic.total_records_buffered.toLocaleString()} />
              </div>
            </article>
          </div>
        </>
      )}

      {/* Errors Tab */}
      {activeTab === 'errors' && (
        <>
          {/* Window selector */}
          <div style={{ display: 'flex', gap: 8, marginBottom: 16, alignItems: 'center' }}>
            <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary, #a4b5c8)' }}>Window:</span>
            {([24, 48, 168] as const).map((h) => (
              <button
                key={h}
                onClick={() => setErrorWindow(h)}
                style={{
                  padding: '4px 12px',
                  borderRadius: 6,
                  fontSize: 12,
                  fontWeight: 600,
                  border: 'none',
                  background: errorWindow === h ? 'var(--accent-dim, rgba(101, 211, 255, 0.14))' : 'rgba(255,255,255,0.05)',
                  color: errorWindow === h ? 'var(--accent, #65d3ff)' : 'var(--text-secondary, #a4b5c8)',
                  cursor: 'pointer',
                }}
              >
                {h}h
              </button>
            ))}
          </div>

          {errorReport ? (
            <>
              {/* Summary cards */}
              <div className="admin-console-card-grid">
                <article className="admin-console-card">
                  <p className="admin-console-eyebrow">Error rate ({errorReport.window_hours}h)</p>
                  <h3 style={{ color: errorReport.error_rate > 0.1 ? '#f87171' : errorReport.error_rate > 0.02 ? '#fbbf24' : '#4ade80' }}>
                    {formatRate(errorReport.error_rate)}
                  </h3>
                  <p>{errorReport.total_errors} errors / {errorReport.total_events} total events</p>
                </article>
                <article className="admin-console-card">
                  <p className="admin-console-eyebrow">Top error types</p>
                  {errorReport.top_error_types.length === 0 ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 8 }}>
                      <CheckCircle size={16} color="#4ade80" />
                      <span style={{ color: '#4ade80', fontWeight: 600 }}>No errors</span>
                    </div>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 8 }}>
                      {errorReport.top_error_types.slice(0, 5).map((e) => (
                        <MetricRow key={e.error_type} label={e.error_type} value={String(e.count)} warn />
                      ))}
                    </div>
                  )}
                </article>
                <article className="admin-console-card">
                  <p className="admin-console-eyebrow">Errors by project</p>
                  {errorReport.errors_by_project.length === 0 ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 8 }}>
                      <CheckCircle size={16} color="#4ade80" />
                      <span style={{ color: '#4ade80', fontWeight: 600 }}>No project errors</span>
                    </div>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 8 }}>
                      {errorReport.errors_by_project.slice(0, 5).map((e) => (
                        <MetricRow key={e.project_id} label={e.project_id.slice(0, 12) + '...'} value={String(e.error_count)} warn />
                      ))}
                    </div>
                  )}
                </article>
              </div>

              {/* Hourly trend */}
              {errorReport.hourly_trend.length > 0 && (
                <section className="admin-console-card" style={{ marginTop: 16 }}>
                  <div className="admin-console-section-heading">
                    <div>
                      <p className="admin-console-eyebrow">Hourly error trend</p>
                      <h3>Error frequency over the last {errorReport.window_hours}h</h3>
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 2, alignItems: 'flex-end', height: 80, padding: '8px 0' }}>
                    {errorReport.hourly_trend.map((h) => {
                      const maxErrors = Math.max(...errorReport.hourly_trend.map((t) => t.error_count), 1);
                      const pct = (h.error_count / maxErrors) * 100;
                      return (
                        <div
                          key={h.hour}
                          title={`${h.hour}: ${h.error_count} errors / ${h.total_events} events`}
                          style={{
                            flex: 1,
                            minWidth: 3,
                            maxWidth: 16,
                            height: `${Math.max(pct, 4)}%`,
                            background: h.error_count > 0 ? '#ef4444' : 'rgba(255,255,255,0.05)',
                            borderRadius: 2,
                          }}
                        />
                      );
                    })}
                  </div>
                </section>
              )}

              {/* Top error events */}
              {errorReport.top_error_events.length > 0 && (
                <section className="admin-console-card" style={{ marginTop: 16 }}>
                  <div className="admin-console-section-heading">
                    <div>
                      <p className="admin-console-eyebrow">Top error events</p>
                      <h3>{errorReport.top_error_events.length} distinct error event{errorReport.top_error_events.length !== 1 ? 's' : ''}</h3>
                    </div>
                  </div>
                  <div className="admin-console-permission-table">
                    {errorReport.top_error_events.map((e) => (
                      <div className="admin-console-permission-row" key={e.event}>
                        <div>
                          <strong>{e.event}</strong>
                        </div>
                        <span className="admin-console-pill" style={{ background: 'rgba(239,68,68,0.12)', color: '#f87171' }}>
                          {e.count}x
                        </span>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* Recent errors */}
              {errorReport.recent_errors.length > 0 && (
                <section className="admin-console-card" style={{ marginTop: 16 }}>
                  <div className="admin-console-section-heading">
                    <div>
                      <p className="admin-console-eyebrow">Recent errors</p>
                      <h3>{errorReport.recent_errors.length} most recent</h3>
                    </div>
                  </div>
                  <div className="admin-console-permission-table">
                    {errorReport.recent_errors.map((evt) => (
                      <div className="admin-console-permission-row" key={evt.id}>
                        <div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                            <XCircle size={14} color="#ef4444" />
                            <strong>{evt.event}</strong>
                            {evt.error_type && (
                              <span className="admin-console-pill" style={{ background: 'rgba(239,68,68,0.12)', color: '#f87171', fontSize: 10, padding: '2px 8px' }}>
                                {evt.error_type}
                              </span>
                            )}
                          </div>
                          <span className="block text-sm text-gray-500">
                            {evt.phase && `Phase ${evt.phase} · `}
                            {evt.message ?? '—'}
                          </span>
                          <span className="block text-xs text-gray-400">
                            {new Date(evt.created_at).toLocaleString()}
                          </span>
                          {Object.keys(evt.details).length > 0 && (
                            <pre
                              style={{
                                marginTop: 6,
                                padding: 8,
                                background: 'rgba(255,255,255,0.05)',
                                borderRadius: 6,
                                fontSize: 11,
                                overflow: 'auto',
                                maxHeight: 100,
                              }}
                            >
                              {JSON.stringify(evt.details, null, 2)}
                            </pre>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </>
          ) : loading ? (
            <div className="admin-console-usage-empty"><p>Loading error report...</p></div>
          ) : null}
        </>
      )}

      {/* Workers Tab */}
      {activeTab === 'workers' && health && (
        <>
          {health.services.length === 0 ? (
            <div className="admin-console-usage-empty">
              <Server size={20} />
              <p>No worker health signals have been received yet. Workers publish signals when processing jobs.</p>
            </div>
          ) : (
            health.services.map((svc) => (
              <section className="admin-console-card" key={svc.service_name} style={{ marginBottom: 16 }}>
                <div className="admin-console-section-heading">
                  <div>
                    <p className="admin-console-eyebrow">Downstream service</p>
                    <h3>{svc.service_name}</h3>
                  </div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <span className="admin-console-pill" style={{ background: 'rgba(74,222,128,0.12)', color: '#4ade80' }}>
                      <CheckCircle size={10} /> {svc.healthy_count}
                    </span>
                    {svc.degraded_count > 0 && (
                      <span className="admin-console-pill" style={{ background: 'rgba(251,191,36,0.12)', color: '#fbbf24' }}>
                        <AlertTriangle size={10} /> {svc.degraded_count}
                      </span>
                    )}
                    {svc.open_count > 0 && (
                      <span className="admin-console-pill" style={{ background: 'rgba(248,113,113,0.12)', color: '#f87171' }}>
                        <XCircle size={10} /> {svc.open_count}
                      </span>
                    )}
                    {svc.stale_count > 0 && (
                      <span className="admin-console-pill" style={{ background: 'rgba(255,255,255,0.05)', color: 'var(--text-secondary, #a4b5c8)' }}>
                        <Clock size={10} /> {svc.stale_count} stale
                      </span>
                    )}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 12, marginBottom: 12 }}>
                  <MetricRow label="Workers" value={String(svc.worker_count)} />
                  <MetricRow label="Avg error rate" value={formatRate(svc.avg_error_rate)} warn={svc.avg_error_rate > 0.1} />
                  <MetricRow label="Max p99" value={formatMs(svc.max_p99_latency_ms)} warn={svc.max_p99_latency_ms > 5000} />
                </div>
                <div className="admin-console-permission-table">
                  {svc.workers.map((w) => (
                    <WorkerRow key={w.worker_name} service={svc.service_name} worker={w} />
                  ))}
                </div>
              </section>
            ))
          )}
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Sub-components                                                      */
/* ------------------------------------------------------------------ */

function ServiceHealthBadge({ service }: { service: ServiceHealth }) {
  const hasIssues = service.open_count > 0 || service.degraded_count > 0;
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      {hasIssues ? (
        <AlertTriangle size={14} color={service.open_count > 0 ? '#f87171' : '#fbbf24'} />
      ) : (
        <CheckCircle size={14} color="#4ade80" />
      )}
      <span style={{ fontWeight: 600, fontSize: 13 }}>{service.service_name}</span>
      <span style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)' }}>
        {service.worker_count} worker{service.worker_count !== 1 ? 's' : ''} ·
        err {formatRate(service.avg_error_rate)} ·
        p99 {formatMs(service.max_p99_latency_ms)}
      </span>
    </div>
  );
}

function WorkerRow({ service, worker }: { service: string; worker: WorkerHealthSignal }) {
  return (
    <div className="admin-console-permission-row">
      <div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span
            style={{
              width: 8,
              height: 8,
              borderRadius: '50%',
              background: worker.is_stale ? 'var(--text-secondary, #a4b5c8)' : breakerColor(worker.breaker_state),
              display: 'inline-block',
            }}
          />
          <strong>{worker.worker_name}</strong>
          <span className="admin-console-pill" style={{
            fontSize: 10,
            padding: '2px 8px',
            background: worker.is_stale ? 'rgba(255,255,255,0.05)' : `${breakerColor(worker.breaker_state)}1a`,
            color: worker.is_stale ? 'var(--text-secondary, #a4b5c8)' : breakerColor(worker.breaker_state),
          }}>
            {worker.is_stale ? 'stale' : worker.breaker_state}
          </span>
        </div>
        <span className="block text-sm text-gray-500">
          {service} · err {formatRate(worker.error_rate_60s)} · avg {formatMs(worker.avg_latency_ms)} · p99 {formatMs(worker.p99_latency_ms)} · concurrency {worker.concurrency_level}
        </span>
        {worker.sensitivity_text && (
          <span className="block text-xs text-gray-400">{worker.sensitivity_text}</span>
        )}
      </div>
    </div>
  );
}

function MetricRow({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 13 }}>
      <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{label}</span>
      <span style={{ fontWeight: 600, color: warn ? '#f87171' : 'var(--text-primary, #eff6ff)' }}>{value}</span>
    </div>
  );
}

function CategoryRow({ category, stats }: { category: string; stats: WindowStats }) {
  return (
    <div className="admin-console-permission-row">
      <div>
        <strong>{category}</strong>
        <span className="block text-sm text-gray-500">
          {stats.request_count} req · {stats.requests_per_minute.toFixed(1)}/min ·
          p50 {formatMs(stats.latency_p50_ms)} · p99 {formatMs(stats.latency_p99_ms)} ·
          err {formatRate(stats.error_rate)}
        </span>
      </div>
      <div style={{ display: 'flex', gap: 6 }}>
        {stats.error_5xx > 0 && (
          <span className="admin-console-pill" style={{ background: 'rgba(239,68,68,0.12)', color: '#f87171', fontSize: 10 }}>
            {stats.error_5xx} 5xx
          </span>
        )}
        {stats.error_4xx > 0 && (
          <span className="admin-console-pill" style={{ background: 'rgba(251,191,36,0.12)', color: '#fbbf24', fontSize: 10 }}>
            {stats.error_4xx} 4xx
          </span>
        )}
      </div>
    </div>
  );
}
