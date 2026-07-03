import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle,
  Database,
  Eye,
  FileText,
  GitBranch,
  Info,
  Inbox,
  KeyRound,
  Lightbulb,
  Network,
  RadioTower,
  RefreshCw,
  Search,
  ShieldCheck,
  XCircle,
  Zap,
} from 'lucide-react';
import {
  fetchLogExplorer,
  fetchHealthScore,
  fetchAnomalies,
  fetchCostRecommendations,
  fetchDiagnostics,
  fetchClientErrors,
  fetchAgentRuns,
  fetchApiCallLogs,
  fetchBetaObservabilityProjects,
  grantBetaObservability,
  revokeBetaObservability,
  listTeams,
  type LogExplorerResponse,
  type HealthScoreResponse,
  type AnomaliesResponse,
  type CostRecommendationsResponse,
  type DiagnosticsResponse,
  type ClientErrorsResponse,
  type AgentRunsResponse,
  type ApiCallLogsResponse,
  type BetaObservabilityProject,
} from '../../lib/adminConsoleApi';

interface ObservabilityHubProps {
  accessToken: string | null;
  onNavigate?: (tabId: AdminConsoleDestination) => void;
}

type ObsTabId = 'command_center' | 'log_explorer' | 'agent_runs' | 'api_calls' | 'beta_observability' | 'anomalies' | 'cost_insights' | 'client_errors';
type AdminConsoleDestination = 'operations' | 'system_health' | 'usage' | 'projects' | 'reports' | 'members';
type StationStatus = 'live' | 'partial' | 'planned';

const TABS: { id: ObsTabId; label: string; icon: typeof Eye }[] = [
  { id: 'command_center', label: 'Control Tower', icon: RadioTower },
  { id: 'log_explorer', label: 'Pipeline Flow', icon: GitBranch },
  { id: 'agent_runs', label: 'Agent Runs', icon: Zap },
  { id: 'api_calls', label: 'API Calls', icon: Database },
  { id: 'beta_observability', label: 'Beta Opt-In', icon: KeyRound },
  { id: 'anomalies', label: 'RCA', icon: AlertTriangle },
  { id: 'cost_insights', label: 'Cost Signals', icon: BarChart3 },
  { id: 'client_errors', label: 'Client Errors', icon: XCircle },
];

function gradeColor(grade: string): string {
  switch (grade) {
    case 'A': return '#4ade80';
    case 'B': return '#22c55e';
    case 'C': return '#fbbf24';
    case 'D': return '#f97316';
    case 'F': return '#f87171';
    default: return 'var(--text-secondary, #a4b5c8)';
  }
}

function severityColor(severity: string): string {
  switch (severity) {
    case 'critical': return '#f87171';
    case 'warning': return '#fbbf24';
    case 'info': return '#3b82f6';
    default: return 'var(--text-secondary, #a4b5c8)';
  }
}

function stationStatusLabel(status: StationStatus): string {
  switch (status) {
    case 'live':
      return 'Live';
    case 'partial':
      return 'Partial';
    case 'planned':
      return 'Planned';
  }
}

function stationStatusColor(status: StationStatus): string {
  switch (status) {
    case 'live':
      return '#4ade80';
    case 'partial':
      return '#fbbf24';
    case 'planned':
      return 'var(--text-secondary, #a4b5c8)';
  }
}

function levelColor(level: string): string {
  switch (level) {
    case 'critical': return '#f87171';
    case 'error': return '#ef4444';
    case 'warning': return '#fbbf24';
    case 'info': return '#3b82f6';
    default: return 'var(--text-secondary, #a4b5c8)';
  }
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function ObservabilityHub({ accessToken, onNavigate }: ObservabilityHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<ObsTabId>('command_center');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Command Center state
  const [healthScore, setHealthScore] = useState<HealthScoreResponse | null>(null);
  const [diagnostics, setDiagnostics] = useState<DiagnosticsResponse | null>(null);

  // Log Explorer state
  const [logs, setLogs] = useState<LogExplorerResponse | null>(null);
  const [logSearch, setLogSearch] = useState('');
  const [logLevel, setLogLevel] = useState('');
  const [logHours, setLogHours] = useState(24);

  // Anomalies state
  const [anomalies, setAnomalies] = useState<AnomaliesResponse | null>(null);

  // Cost Insights state
  const [costRecs, setCostRecs] = useState<CostRecommendationsResponse | null>(null);

  // Client Errors state
  const [clientErrors, setClientErrors] = useState<ClientErrorsResponse | null>(null);
  const [agentRuns, setAgentRuns] = useState<AgentRunsResponse | null>(null);
  const [apiCallLogs, setApiCallLogs] = useState<ApiCallLogsResponse | null>(null);
  const [betaProjects, setBetaProjects] = useState<{ projects: BetaObservabilityProject[]; enabled_count: number } | null>(null);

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

  const loadCommandCenter = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      const [hs, diag] = await Promise.all([
        fetchHealthScore(teamId, { accessToken }),
        fetchDiagnostics(teamId, { accessToken }),
      ]);
      setHealthScore(hs);
      setDiagnostics(diag);
      const [agents, calls, beta] = await Promise.all([
        fetchAgentRuns(teamId, { accessToken, hours: 24, limit: 25 }),
        fetchApiCallLogs(teamId, { accessToken, hours: 24, limit: 25 }),
        fetchBetaObservabilityProjects(teamId, { accessToken, limit: 100 }),
      ]);
      setAgentRuns(agents);
      setApiCallLogs(calls);
      setBetaProjects(beta);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const loadLogExplorer = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      const res = await fetchLogExplorer(teamId, {
        accessToken,
        hours: logHours,
        level: logLevel || undefined,
        search: logSearch || undefined,
        limit: 100,
      });
      setLogs(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId, logHours, logLevel, logSearch]);

  const loadAnomalies = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      const res = await fetchAnomalies(teamId, { accessToken });
      setAnomalies(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const loadCostInsights = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      const res = await fetchCostRecommendations(teamId, { accessToken });
      setCostRecs(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const loadClientErrors = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      const res = await fetchClientErrors(teamId, { accessToken, hours: 24 });
      setClientErrors(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const loadAgentRuns = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      setAgentRuns(await fetchAgentRuns(teamId, { accessToken, hours: 24, limit: 100 }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const loadApiCalls = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      setApiCallLogs(await fetchApiCallLogs(teamId, { accessToken, hours: 24, limit: 100 }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const loadBetaProjects = useCallback(async () => {
    if (!accessToken || !teamId) return;
    try {
      setBetaProjects(await fetchBetaObservabilityProjects(teamId, { accessToken, limit: 200 }));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [accessToken, teamId]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      switch (activeTab) {
        case 'command_center':
          await loadCommandCenter();
          break;
        case 'log_explorer':
          await loadLogExplorer();
          break;
        case 'anomalies':
          await loadAnomalies();
          break;
        case 'cost_insights':
          await loadCostInsights();
          break;
        case 'client_errors':
          await loadClientErrors();
          break;
        case 'agent_runs':
          await loadAgentRuns();
          break;
        case 'api_calls':
          await loadApiCalls();
          break;
        case 'beta_observability':
          await loadBetaProjects();
          break;
      }
    } finally {
      setLoading(false);
    }
  }, [activeTab, loadCommandCenter, loadLogExplorer, loadAnomalies, loadCostInsights, loadClientErrors, loadAgentRuns, loadApiCalls, loadBetaProjects]);

  useEffect(() => {
    if (teamId) loadData();
  }, [teamId, loadData]);

  if (!accessToken) {
    return (
      <div className="admin-console-usage-empty">
        <Info size={20} />
        <p>Sign in to view observability data.</p>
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

  return (
    <div className="admin-console-usage-hub">
      {/* Header */}
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Observability control tower</p>
          <h3>Pipeline, agent, API, and report visibility</h3>
          <p>Full-site operational visibility for pipeline flow, worker health, agent telemetry, beta logging, and report access.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <button onClick={loadData} disabled={loading} className="admin-console-refresh-btn">
            <RefreshCw size={14} className={loading ? 'spinning' : ''} />
            {loading ? 'Loading...' : 'Refresh'}
          </button>
        </div>
      </div>

      {error && (
        <div style={{ padding: '8px 12px', background: 'rgba(248,113,113,0.08)', borderRadius: 6, color: '#f87171', fontSize: 13, margin: '8px 0' }}>
          {error}
        </div>
      )}

      {/* Tabs */}
      <div className="admin-console-tab-bar" style={{ display: 'flex', gap: 4, marginBottom: 16, flexWrap: 'wrap' }}>
        {TABS.map((tab) => {
          const Icon = tab.icon;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`admin-console-tab-btn${activeTab === tab.id ? ' active' : ''}`}
              style={{
                display: 'flex', alignItems: 'center', gap: 6, padding: '6px 12px',
                borderRadius: 6, border: '1px solid', fontSize: 13, cursor: 'pointer',
                borderColor: activeTab === tab.id ? '#6366f1' : 'rgba(255,255,255,0.12)',
                background: activeTab === tab.id ? 'rgba(99,102,241,0.12)' : 'transparent',
                color: activeTab === tab.id ? '#a5b4fc' : 'var(--text-secondary, #a4b5c8)',
              }}
            >
              <Icon size={14} />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Command Center */}
      {activeTab === 'command_center' && (
        <CommandCenterView
          healthScore={healthScore}
          diagnostics={diagnostics}
          loading={loading}
          agentRuns={agentRuns}
          apiCallLogs={apiCallLogs}
          betaProjects={betaProjects}
          endpointError={error}
          onNavigate={onNavigate}
          onSelectTab={setActiveTab}
        />
      )}

      {/* Log Explorer */}
      {activeTab === 'log_explorer' && (
        <LogExplorerView
          logs={logs}
          loading={loading}
          logSearch={logSearch}
          logLevel={logLevel}
          logHours={logHours}
          onSearchChange={setLogSearch}
          onLevelChange={setLogLevel}
          onHoursChange={setLogHours}
          onSearch={loadLogExplorer}
        />
      )}

      {/* Anomalies */}
      {activeTab === 'anomalies' && (
        <AnomaliesView anomalies={anomalies} loading={loading} />
      )}

      {activeTab === 'agent_runs' && (
        <AgentRunsView agentRuns={agentRuns} loading={loading} endpointError={error} />
      )}

      {activeTab === 'api_calls' && (
        <ApiCallsView apiCallLogs={apiCallLogs} loading={loading} endpointError={error} />
      )}

      {activeTab === 'beta_observability' && (
        <BetaObservabilityView
          betaProjects={betaProjects}
          loading={loading}
          endpointError={error}
          onGrant={async (projectId) => {
            if (!accessToken || !teamId) return;
            await grantBetaObservability(teamId, projectId, { accessToken, days: 30 });
            await loadBetaProjects();
          }}
          onRevoke={async (projectId) => {
            if (!accessToken || !teamId) return;
            await revokeBetaObservability(teamId, projectId, { accessToken });
            await loadBetaProjects();
          }}
        />
      )}

      {/* Cost Insights */}
      {activeTab === 'cost_insights' && (
        <CostInsightsView costRecs={costRecs} loading={loading} />
      )}

      {/* Client Errors */}
      {activeTab === 'client_errors' && (
        <ClientErrorsView clientErrors={clientErrors} loading={loading} />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Command Center — health score gauge + diagnostic summary
// ---------------------------------------------------------------------------

function CommandCenterView({
  healthScore,
  diagnostics,
  loading,
  agentRuns,
  apiCallLogs,
  betaProjects,
  endpointError,
  onNavigate,
  onSelectTab,
}: {
  healthScore: HealthScoreResponse | null;
  diagnostics: DiagnosticsResponse | null;
  loading: boolean;
  agentRuns: AgentRunsResponse | null;
  apiCallLogs: ApiCallLogsResponse | null;
  betaProjects: { projects: BetaObservabilityProject[]; enabled_count: number } | null;
  endpointError: string | null;
  onNavigate?: (tabId: AdminConsoleDestination) => void;
  onSelectTab: (tabId: ObsTabId) => void;
}) {
  if (loading && !healthScore) {
    return <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)' }}>Loading control tower...</div>;
  }

  const score = healthScore?.health?.score ?? 0;
  const grade = healthScore?.health?.grade ?? '?';
  const breakdown = healthScore?.health?.breakdown ?? {};
  const workerCount = diagnostics?.workers?.length ?? 0;
  const activeAlertCount = diagnostics?.active_alerts?.length ?? 0;
  const recentErrorCount = diagnostics?.recent_errors?.length ?? 0;
  const agentRunCount = agentRuns?.summary?.total ?? 0;
  const apiCallCount = apiCallLogs?.summary?.total ?? 0;
  const betaEnabledCount = betaProjects?.enabled_count ?? 0;
  const agentRunsDisconnected = Boolean(endpointError && !agentRuns);
  const apiCallsDisconnected = Boolean(endpointError && !apiCallLogs);
  const betaDisconnected = Boolean(endpointError && !betaProjects);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div className="admin-console-control-station-grid">
        <StationCard
          icon={Activity}
          title="System Health & Breakers"
          status="live"
          metric={`${score || '—'} / ${grade}`}
          detail={`${workerCount} worker signals, ${activeAlertCount} active alerts`}
          source="Operations and System Health"
          actionLabel="Open Operations"
          onAction={() => onNavigate?.('operations')}
        />
        <StationCard
          icon={Network}
          title="Pipeline Flow Trace Explorer"
          status="live"
          metric={`${recentErrorCount} recent errors`}
          detail="Timeline from pipeline events with job, phase, project, and trace fields."
          source="morpheuswire_pipeline_events"
          actionLabel="Open Flow"
          onAction={() => onSelectTab('log_explorer')}
        />
        <StationCard
          icon={Zap}
          title="AI Agent Performance"
          status={agentRunsDisconnected ? 'partial' : 'live'}
          metric={agentRunsDisconnected ? 'Disconnected' : `${agentRunCount} runs / 24h`}
          detail={
            agentRunsDisconnected
              ? 'The agent-run endpoint did not return JSON. Restart or redeploy the gateway before trusting this station.'
              : 'Agent runs, prompt hashes, parse success, self-check scores, and token attribution.'
          }
          source="morpheuswire_agent_runs"
          actionLabel="Open Agents"
          onAction={() => onSelectTab('agent_runs')}
        />
        <StationCard
          icon={Database}
          title="API Call Log"
          status={apiCallsDisconnected ? 'partial' : 'live'}
          metric={apiCallsDisconnected ? 'Disconnected' : `${apiCallCount} calls / 24h`}
          detail={
            apiCallsDisconnected
              ? 'The API-call endpoint did not return JSON. Empty rows are hidden until the connection is real.'
              : 'Sanitized request and response payloads with TTL, visible to admins only.'
          }
          source="morpheuswire_api_call_logs"
          actionLabel="Open API Calls"
          onAction={() => onSelectTab('api_calls')}
        />
        <StationCard
          icon={KeyRound}
          title="Beta Observability"
          status={betaDisconnected ? 'partial' : 'live'}
          metric={betaDisconnected ? 'Disconnected' : `${betaEnabledCount} active grants`}
          detail={
            betaDisconnected
              ? 'The beta observability endpoint did not return JSON. Grant controls are withheld until it reconnects.'
              : 'Project opt-in, full pipeline observability permission, and revocation controls.'
          }
          source="Members and Projects"
          actionLabel="Open Beta"
          onAction={() => onSelectTab('beta_observability')}
        />
        <StationCard
          icon={FileText}
          title="Full Pipeline Reports"
          status="live"
          metric="phase + full-log PDFs"
          detail="Report hub includes phase audits and beta text-only full pipeline output logs."
          source="Reports"
          actionLabel="Open Reports"
          onAction={() => onNavigate?.('reports')}
        />
        <StationCard
          icon={ShieldCheck}
          title="Error RCA Station"
          status="partial"
          metric={`${recentErrorCount} signals`}
          detail="Diagnostic links, anomaly scan, error Pareto, and future agent-context RCA."
          source="Diagnostics and Anomalies"
          actionLabel="Open RCA"
          onAction={() => onSelectTab('anomalies')}
        />
        <StationCard
          icon={BarChart3}
          title="Cost & Token Attribution"
          status="live"
          metric="usage live"
          detail="Full-site cost, token usage, and agent-context attribution from instrumented calls."
          source="Usage & Costs"
          actionLabel="Open Usage"
          onAction={() => onNavigate?.('usage')}
        />
      </div>

      {/* Health Score Gauge */}
      <div className="admin-console-control-health">
        <div style={{
          width: 80, height: 80, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center',
          border: `4px solid ${gradeColor(grade)}`, flexShrink: 0,
        }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontSize: 28, fontWeight: 700, color: gradeColor(grade), lineHeight: 1 }}>{score}</div>
            <div style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)', marginTop: 2 }}>Grade {grade}</div>
          </div>
        </div>
        <div style={{ flex: 1 }}>
          <h4 style={{ margin: 0, color: 'var(--text-primary, #eff6ff)', fontSize: 15 }}>System Health Score</h4>
          <p style={{ margin: '4px 0 0', color: 'var(--text-secondary, #a4b5c8)', fontSize: 13 }}>
            Weighted composite of latency, error rate, database, workers, alerts, and circuit breakers.
          </p>
        </div>
      </div>

      {/* Breakdown Grid */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 10 }}>
        {Object.entries(breakdown).map(([key, val]) => (
          <div key={key} className="admin-console-control-breakdown">
            <div style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)', textTransform: 'uppercase', letterSpacing: 0.5 }}>
              {key.replace(/_/g, ' ')}
            </div>
            <div style={{ fontSize: 20, fontWeight: 600, color: val.score >= 80 ? '#22c55e' : val.score >= 50 ? '#fbbf24' : '#f87171' }}>
              {val.score}
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)' }}>
              weight {(val.weight * 100).toFixed(0)}% &middot; contrib {val.weighted.toFixed(1)}
            </div>
          </div>
        ))}
      </div>

      {/* Diagnostics Summary */}
      {diagnostics && (
        <div className="admin-console-control-diagnostic">
          <h4 style={{ margin: '0 0 12px', color: 'var(--text-primary, #eff6ff)', fontSize: 14, display: 'flex', alignItems: 'center', gap: 6 }}>
            <Activity size={14} /> Diagnostic Snapshot
          </h4>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 10 }}>
            <StatCard label="Errors (1h)" value={String(diagnostics.error_count_1h ?? 0)} color={diagnostics.error_count_1h > 0 ? '#f87171' : '#22c55e'} />
            <StatCard label="Active Alerts" value={String(diagnostics.active_alerts?.length ?? 0)} color={diagnostics.active_alerts?.length > 0 ? '#fbbf24' : '#22c55e'} />
            <StatCard label="Workers" value={String(diagnostics.workers?.length ?? 0)} color="#3b82f6" />
          </div>

          {diagnostics.recent_errors?.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <div style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)', marginBottom: 6 }}>Recent errors (1h)</div>
              {diagnostics.recent_errors.slice(0, 5).map((e: Record<string, unknown>, i: number) => (
                <div key={i} style={{
                  padding: '6px 10px', fontSize: 12, color: '#f87171', background: 'rgba(248,113,113,0.06)',
                  borderRadius: 4, marginBottom: 4, fontFamily: 'monospace',
                }}>
                  [{String(e.level)}] {String(e.event)} — {String(e.message || e.error_type || '')}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function StationCard({
  icon: Icon,
  title,
  status,
  metric,
  detail,
  source,
  actionLabel,
  onAction,
}: {
  icon: typeof Eye;
  title: string;
  status: StationStatus;
  metric: string;
  detail: string;
  source: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <article className="admin-console-control-station">
      <div className="admin-console-control-station-head">
        <span className="admin-console-control-station-icon">
          <Icon size={17} />
        </span>
        <span
          className="admin-console-control-status"
          style={{ background: `${stationStatusColor(status)}18`, color: stationStatusColor(status) }}
        >
          {stationStatusLabel(status)}
        </span>
      </div>
      <div>
        <h4>{title}</h4>
        <strong>{metric}</strong>
      </div>
      <p>{detail}</p>
      <div className="admin-console-control-station-foot">
        <span>{source}</span>
        {actionLabel && onAction ? (
          <button type="button" onClick={onAction}>
            {actionLabel}
          </button>
        ) : null}
      </div>
    </article>
  );
}

function StatCard({ label, value, color }: { label: string; value: string; color: string }) {
  return (
    <div style={{ padding: '8px 12px', background: 'rgba(255,255,255,0.05)', borderRadius: 6 }}>
      <div style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)' }}>{label}</div>
      <div style={{ fontSize: 18, fontWeight: 600, color }}>{value}</div>
    </div>
  );
}

function DisconnectedState({ label, error }: { label: string; error: string }) {
  return (
    <div style={{ padding: 32, textAlign: 'center', color: '#f87171' }}>
      <AlertTriangle size={24} style={{ marginBottom: 8 }} />
      <p style={{ margin: 0, fontWeight: 700 }}>{label} is disconnected.</p>
      <p style={{ margin: '6px auto 0', maxWidth: 680, color: '#fca5a5', fontSize: 13 }}>
        {error}
      </p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Log Explorer — structured search with filters
// ---------------------------------------------------------------------------

function LogExplorerView({
  logs,
  loading,
  logSearch,
  logLevel,
  logHours,
  onSearchChange,
  onLevelChange,
  onHoursChange,
  onSearch,
}: {
  logs: LogExplorerResponse | null;
  loading: boolean;
  logSearch: string;
  logLevel: string;
  logHours: number;
  onSearchChange: (v: string) => void;
  onLevelChange: (v: string) => void;
  onHoursChange: (v: number) => void;
  onSearch: () => void;
}) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {/* Search bar */}
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <div style={{
          display: 'flex', alignItems: 'center', gap: 6, flex: 1, minWidth: 200,
          background: 'rgba(255,255,255,0.05)', borderRadius: 6, padding: '6px 10px',
          border: '1px solid rgba(255,255,255,0.1)',
        }}>
          <Search size={14} style={{ color: 'var(--text-secondary, #a4b5c8)' }} />
          <input
            type="text"
            value={logSearch}
            onChange={(e) => onSearchChange(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && onSearch()}
            placeholder="Search logs..."
            style={{
              flex: 1, background: 'transparent', border: 'none', outline: 'none',
              color: '#e2e8f0', fontSize: 13,
            }}
          />
        </div>
        <select
          value={logLevel}
          onChange={(e) => onLevelChange(e.target.value)}
          style={{
            padding: '6px 10px', borderRadius: 6, fontSize: 13,
            background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.1)',
            color: '#e2e8f0',
          }}
        >
          <option value="">All levels</option>
          {(logs?.facets?.levels ?? ['critical', 'error', 'warning', 'info']).map((l) => (
            <option key={l} value={l}>{l}</option>
          ))}
        </select>
        <select
          value={logHours}
          onChange={(e) => onHoursChange(Number(e.target.value))}
          style={{
            padding: '6px 10px', borderRadius: 6, fontSize: 13,
            background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.1)',
            color: '#e2e8f0',
          }}
        >
          <option value={1}>1h</option>
          <option value={6}>6h</option>
          <option value={24}>24h</option>
          <option value={48}>48h</option>
          <option value={168}>7d</option>
        </select>
        <button
          onClick={onSearch}
          disabled={loading}
          style={{
            padding: '6px 14px', borderRadius: 6, fontSize: 13, cursor: 'pointer',
            background: '#6366f1', border: 'none', color: '#fff',
          }}
        >
          Search
        </button>
      </div>

      {/* Results */}
      {loading && !logs ? (
        <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)' }}>Searching...</div>
      ) : (
        <div style={{ maxHeight: 600, overflowY: 'auto' }}>
          {(logs?.logs ?? []).length === 0 ? (
            <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)', textAlign: 'center' }}>
              No logs found for the selected filters.
            </div>
          ) : (
            (logs?.logs ?? []).map((log) => (
              <div key={log.id} style={{
                padding: '8px 12px', borderBottom: '1px solid rgba(255,255,255,0.04)',
                fontSize: 12, fontFamily: 'monospace',
              }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 3 }}>
                  <span style={{
                    padding: '1px 6px', borderRadius: 3, fontSize: 10, fontWeight: 600,
                    background: `${levelColor(log.level)}20`, color: levelColor(log.level),
                    textTransform: 'uppercase',
                  }}>
                    {log.level}
                  </span>
                  <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{formatTime(log.created_at)}</span>
                  <span style={{ color: '#a5b4fc' }}>{log.event}</span>
                  {log.phase && <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>phase:{log.phase}</span>}
                  {log.repeat_count > 1 && (
                    <span style={{ color: '#fbbf24', fontSize: 10 }}>x{log.repeat_count}</span>
                  )}
                  {log.resolved_at && (
                    <span style={{ color: '#22c55e', fontSize: 10 }}>resolved</span>
                  )}
                </div>
                <div style={{ color: '#cbd5e1' }}>
                  {log.message || log.error_type || '(no message)'}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Agent Runs — LLM/agent ledger
// ---------------------------------------------------------------------------

function AgentRunsView({
  agentRuns,
  loading,
  endpointError,
}: {
  agentRuns: AgentRunsResponse | null;
  loading: boolean;
  endpointError: string | null;
}) {
  if (loading && !agentRuns) {
    return <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)' }}>Loading agent runs...</div>;
  }
  if (endpointError && !agentRuns) {
    return <DisconnectedState label="Agent Runs" error={endpointError} />;
  }
  const rows = agentRuns?.agent_runs ?? [];
  const summary = agentRuns?.summary;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 10 }}>
        <StatCard label="Runs" value={String(summary?.total ?? 0)} color="#3b82f6" />
        <StatCard label="Failures" value={String(summary?.failed ?? 0)} color={(summary?.failed ?? 0) > 0 ? '#f87171' : '#22c55e'} />
        <StatCard label="Parsed" value={String(summary?.parse_success ?? 0)} color="#22c55e" />
      </div>
      {rows.length === 0 ? (
        <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>
          <Inbox size={24} style={{ marginBottom: 8 }} />
          <p>No agent runs captured in the current window.</p>
        </div>
      ) : (
        <div style={{ maxHeight: 560, overflowY: 'auto', border: '1px solid rgba(255,255,255,0.06)', borderRadius: 8 }}>
          {rows.map((row) => (
            <div key={row.id} style={{ padding: '10px 12px', borderBottom: '1px solid rgba(255,255,255,0.04)', fontSize: 12 }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 4 }}>
                <span style={{ color: '#e2e8f0', fontWeight: 600 }}>{row.agent_name}</span>
                <span style={{ color: row.status === 'failed' ? '#f87171' : '#22c55e' }}>{row.status}</span>
                {row.phase && <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{row.phase}</span>}
                {row.model && <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{row.model}</span>}
                <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{formatTime(row.created_at)}</span>
              </div>
              <div style={{ color: 'var(--text-secondary, #a4b5c8)' }}>
                prompt {row.prompt_chars ?? 0} chars &middot; response {row.response_chars ?? 0} chars
                {row.latency_ms != null ? ` · ${row.latency_ms}ms` : ''}
                {row.prompt_version_hash ? ` · ${row.prompt_version_hash}` : ''}
              </div>
              {row.error_message && <div style={{ color: '#f87171', marginTop: 4 }}>{row.error_type}: {row.error_message}</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// API Calls — sanitized provider call ledger
// ---------------------------------------------------------------------------

function ApiCallsView({
  apiCallLogs,
  loading,
  endpointError,
}: {
  apiCallLogs: ApiCallLogsResponse | null;
  loading: boolean;
  endpointError: string | null;
}) {
  if (loading && !apiCallLogs) {
    return <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)' }}>Loading API calls...</div>;
  }
  if (endpointError && !apiCallLogs) {
    return <DisconnectedState label="API Calls" error={endpointError} />;
  }
  const rows = apiCallLogs?.api_call_logs ?? [];
  const summary = apiCallLogs?.summary;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 10 }}>
        <StatCard label="Calls" value={String(summary?.total ?? 0)} color="#3b82f6" />
        <StatCard label="Failures" value={String(summary?.failed ?? 0)} color={(summary?.failed ?? 0) > 0 ? '#f87171' : '#22c55e'} />
        <StatCard label="Raw captures" value={String(summary?.raw_payloads ?? 0)} color="#a855f7" />
      </div>
      {rows.length === 0 ? (
        <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>
          <Inbox size={24} style={{ marginBottom: 8 }} />
          <p>No API calls captured in the current window.</p>
        </div>
      ) : (
        <div style={{ maxHeight: 560, overflowY: 'auto', border: '1px solid rgba(255,255,255,0.06)', borderRadius: 8 }}>
          {rows.map((row) => (
            <div key={row.id} style={{ padding: '10px 12px', borderBottom: '1px solid rgba(255,255,255,0.04)', fontSize: 12 }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 4 }}>
                <span style={{ color: '#e2e8f0', fontWeight: 600 }}>{row.provider}</span>
                <span style={{ color: '#a5b4fc' }}>{row.api_name || row.endpoint || 'api call'}</span>
                <span style={{ color: row.success ? '#22c55e' : '#f87171' }}>{row.status_code ?? 'n/a'}</span>
                <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{formatTime(row.created_at)}</span>
              </div>
              <div style={{ color: 'var(--text-secondary, #a4b5c8)' }}>
                {row.method} {row.endpoint} {row.latency_ms != null ? ` · ${row.latency_ms}ms` : ''}
                {row.raw_payload_captured ? ' · raw captured' : ''}
              </div>
              {row.error_message && <div style={{ color: '#f87171', marginTop: 4 }}>{row.error_type}: {row.error_message}</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Beta Observability — project grants
// ---------------------------------------------------------------------------

function BetaObservabilityView({
  betaProjects,
  loading,
  endpointError,
  onGrant,
  onRevoke,
}: {
  betaProjects: { projects: BetaObservabilityProject[]; enabled_count: number } | null;
  loading: boolean;
  endpointError: string | null;
  onGrant: (projectId: string) => Promise<void>;
  onRevoke: (projectId: string) => Promise<void>;
}) {
  const [busyProject, setBusyProject] = useState<string | null>(null);
  if (loading && !betaProjects) {
    return <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)' }}>Loading beta projects...</div>;
  }
  if (endpointError && !betaProjects) {
    return <DisconnectedState label="Beta Observability" error={endpointError} />;
  }
  const rows = betaProjects?.projects ?? [];
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 10 }}>
        <StatCard label="Projects" value={String(rows.length)} color="#3b82f6" />
        <StatCard label="Active grants" value={String(betaProjects?.enabled_count ?? 0)} color="#22c55e" />
      </div>
      {rows.length === 0 ? (
        <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>
          <Inbox size={24} style={{ marginBottom: 8 }} />
          <p>No projects found for beta observability management.</p>
        </div>
      ) : (
        <div style={{ maxHeight: 560, overflowY: 'auto', border: '1px solid rgba(255,255,255,0.06)', borderRadius: 8 }}>
          {rows.map((project) => (
            <div key={project.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '10px 12px', borderBottom: '1px solid rgba(255,255,255,0.04)', fontSize: 12 }}>
              <div>
                <div style={{ color: '#e2e8f0', fontWeight: 600 }}>{project.name || project.id}</div>
                <div style={{ color: 'var(--text-secondary, #a4b5c8)', marginTop: 3 }}>
                  {project.owner_email || project.owner_user_id || 'unassigned'} &middot; expires {project.beta_observability_expires_at ? formatTime(project.beta_observability_expires_at) : 'not set'}
                </div>
              </div>
              <button
                disabled={busyProject === project.id}
                onClick={async () => {
                  setBusyProject(project.id);
                  try {
                    if (project.beta_observability_active) {
                      await onRevoke(project.id);
                    } else {
                      await onGrant(project.id);
                    }
                  } finally {
                    setBusyProject(null);
                  }
                }}
                className="admin-console-refresh-btn"
                style={{ alignSelf: 'center' }}
              >
                {busyProject === project.id ? 'Saving...' : project.beta_observability_active ? 'Revoke' : 'Grant 30d'}
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Anomalies — z-score anomaly detection results
// ---------------------------------------------------------------------------

function AnomaliesView({
  anomalies,
  loading,
}: {
  anomalies: AnomaliesResponse | null;
  loading: boolean;
}) {
  if (loading && !anomalies) {
    return <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)' }}>Scanning for anomalies...</div>;
  }

  const items = anomalies?.anomalies ?? [];

  if (items.length === 0) {
    return (
      <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>
        <CheckCircle size={24} style={{ marginBottom: 8, color: '#22c55e' }} />
        <p>No anomalies detected. All metrics within normal ranges.</p>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {items.map((a, i) => (
        <div key={i} style={{
          padding: '12px 16px', borderRadius: 8,
          background: `${severityColor(a.severity)}08`,
          border: `1px solid ${severityColor(a.severity)}30`,
        }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 6 }}>
            <AlertTriangle size={14} style={{ color: severityColor(a.severity) }} />
            <span style={{
              padding: '1px 6px', borderRadius: 3, fontSize: 10, fontWeight: 600,
              background: `${severityColor(a.severity)}20`, color: severityColor(a.severity),
              textTransform: 'uppercase',
            }}>
              {a.severity}
            </span>
            <span style={{ color: '#e2e8f0', fontWeight: 500, fontSize: 13 }}>{a.title}</span>
          </div>
          <div style={{ color: 'var(--text-secondary, #a4b5c8)', fontSize: 13 }}>{a.description}</div>
          <div style={{ fontSize: 11, color: 'var(--text-secondary, #a4b5c8)', marginTop: 6 }}>
            {a.deviation_sigma.toFixed(1)} sigma deviation &middot; {a.anomaly_type} &middot; {formatTime(a.detected_at)}
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Cost Insights — recommendations for optimisation
// ---------------------------------------------------------------------------

function CostInsightsView({
  costRecs,
  loading,
}: {
  costRecs: CostRecommendationsResponse | null;
  loading: boolean;
}) {
  if (loading && !costRecs) {
    return <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)' }}>Analysing cost patterns...</div>;
  }

  const items = costRecs?.recommendations ?? [];

  if (items.length === 0) {
    return (
      <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>
        <CheckCircle size={24} style={{ marginBottom: 8, color: '#22c55e' }} />
        <p>No cost optimisation opportunities found at this time.</p>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {items.map((rec, i) => (
        <div key={i} style={{
          padding: '12px 16px', borderRadius: 8,
          background: 'rgba(255,255,255,0.03)',
          border: `1px solid ${severityColor(rec.severity)}30`,
        }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 6 }}>
            <Lightbulb size={14} style={{ color: '#eab308' }} />
            <span style={{ color: '#e2e8f0', fontWeight: 500, fontSize: 13 }}>{rec.title}</span>
            {rec.estimated_savings_usd > 0 && (
              <span style={{
                padding: '1px 6px', borderRadius: 3, fontSize: 10, fontWeight: 600,
                background: 'rgba(34,197,94,0.15)', color: '#22c55e',
              }}>
                save ~${rec.estimated_savings_usd.toFixed(2)}
              </span>
            )}
          </div>
          <div style={{ color: 'var(--text-secondary, #a4b5c8)', fontSize: 13 }}>{rec.description}</div>
          <div style={{ fontSize: 12, color: '#a5b4fc', marginTop: 6 }}>
            Action: {rec.action}
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Client Errors — frontend error capture
// ---------------------------------------------------------------------------

function ClientErrorsView({
  clientErrors,
  loading,
}: {
  clientErrors: ClientErrorsResponse | null;
  loading: boolean;
}) {
  if (loading && !clientErrors) {
    return <div style={{ padding: 24, color: 'var(--text-secondary, #a4b5c8)' }}>Loading client errors...</div>;
  }

  const items = clientErrors?.errors ?? [];
  const topMessages = clientErrors?.top_messages ?? [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {/* Top error messages */}
      {topMessages.length > 0 && (
        <div style={{
          padding: 14, background: 'rgba(255,255,255,0.03)', borderRadius: 8,
          border: '1px solid rgba(255,255,255,0.06)',
        }}>
          <div style={{ fontSize: 12, color: 'var(--text-secondary, #a4b5c8)', marginBottom: 8, fontWeight: 500 }}>
            Top error messages (24h)
          </div>
          {topMessages.map((m, i) => (
            <div key={i} style={{
              display: 'flex', justifyContent: 'space-between', padding: '4px 0',
              borderBottom: '1px solid rgba(255,255,255,0.04)', fontSize: 12,
            }}>
              <span style={{ color: '#e2e8f0', fontFamily: 'monospace' }}>{m.message}</span>
              <span style={{ color: '#f87171', fontWeight: 600 }}>{m.count}</span>
            </div>
          ))}
        </div>
      )}

      {/* Error list */}
      {items.length === 0 ? (
        <div style={{ padding: 32, textAlign: 'center', color: 'var(--text-secondary, #a4b5c8)' }}>
          <CheckCircle size={24} style={{ marginBottom: 8, color: '#22c55e' }} />
          <p>No client errors captured in the last 24 hours.</p>
        </div>
      ) : (
        <div style={{ maxHeight: 500, overflowY: 'auto' }}>
          {items.map((e) => (
            <div key={e.id} style={{
              padding: '8px 12px', borderBottom: '1px solid rgba(255,255,255,0.04)',
              fontSize: 12,
            }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 3 }}>
                <XCircle size={12} style={{ color: '#f87171' }} />
                <span style={{ color: 'var(--text-secondary, #a4b5c8)' }}>{formatTime(e.created_at)}</span>
                {e.url && <span style={{ color: 'var(--text-secondary, #a4b5c8)', fontSize: 11 }}>{e.url}</span>}
              </div>
              <div style={{ color: '#f87171', fontFamily: 'monospace' }}>{e.error_message}</div>
              {e.error_stack && (
                <details style={{ marginTop: 4 }}>
                  <summary style={{ color: 'var(--text-secondary, #a4b5c8)', cursor: 'pointer', fontSize: 11 }}>Stack trace</summary>
                  <pre style={{
                    color: 'var(--text-secondary, #a4b5c8)', fontSize: 10, whiteSpace: 'pre-wrap', marginTop: 4,
                    padding: 8, background: 'rgba(0,0,0,0.3)', borderRadius: 4,
                  }}>
                    {e.error_stack}
                  </pre>
                </details>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
