import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Coins,
  Download,
  FileSpreadsheet,
  Lock,
  RefreshCw,
  Sparkles,
  TrendingUp,
} from 'lucide-react';
import {
  acknowledgeAlert,
  fetchCostsOverview,
  fetchAlerts,
  fetchInfraCostsMtd,
  fetchTeamJobs,
  fetchTeamOverview,
  fetchTokenBreakdown,
  fetchTrends,
  formatPercent,
  formatTokenCount,
  formatUsd,
  listTeams,
  teamExportCsvUrl,
} from '../../lib/adminConsoleApi';
import type {
  InfraCostMtd,
  CostsOverviewResponse,
  TeamOverview,
  TokenBreakdownItem,
  TrendDaily,
  UsageAlert,
  UsageJobRow,
} from '../../lib/adminConsoleApi';

interface UsageHubProps {
  accessToken: string | null;
}

type TrendWindow = 7 | 14 | 30 | 90;

const TREND_WINDOWS: TrendWindow[] = [7, 14, 30, 90];

const TIER_COLORS: Record<string, string> = {
  free: 'var(--text-secondary, #a4b5c8)',
  trial: '#64748b',
  payg: '#94a3b8',
  starter: '#22c55e',
  creator: '#0ea5e9',
  pro: '#8b5cf6',
  team: '#6366f1',
  enterprise: '#f59e0b',
};

const PIE_COLORS = ['#6366f1', '#0ea5e9', '#14b8a6', '#f97316', '#ec4899', '#8b5cf6', '#22c55e', '#eab308'];

// Canonical models the Admin Console surfaces in the per-model breakdown.
// Each entry knows the friendly label, the provider/model bucket(s) the
// breakdown rows arrive under, and the unit (tokens vs per-call) so the
// usage column reads naturally for both LLM and image/video calls.
type CanonicalModel = {
  label: string;
  family: 'grok' | 'replicate';
  unit: 'tokens' | 'requests';
  // Match against `${provider}/${model}` lowercased. Multiple matchers
  // because Replicate slugs sometimes include version pins or aliases.
  matchers: RegExp[];
};

const CANONICAL_MODELS: CanonicalModel[] = [
  {
    label: 'Grok latest',
    family: 'grok',
    unit: 'tokens',
    matchers: [/grok-latest/],
  },
  {
    label: 'Grok 4.3 (specialists)',
    family: 'grok',
    unit: 'tokens',
    matchers: [/grok-4[._-]3/],
  },
  {
    label: 'Grok 4.1 Fast (reasoning)',
    family: 'grok',
    unit: 'tokens',
    matchers: [/grok-4[._-]1[._-]fast/, /grok-4-1-fast-reasoning/],
  },
  {
    label: 'Grok Imagine Image (xAI)',
    family: 'grok',
    unit: 'requests',
    matchers: [/grok-imagine-image/],
  },
  // Order matters: extension/transition matchers must precede the R2V
  // catch-all (/xai\/grok-imagine/) or they fold into the R2V card.
  {
    label: 'Video Extension (Replicate)',
    family: 'replicate',
    unit: 'requests',
    matchers: [/grok-imagine-video-extension/],
  },
  {
    label: 'Seedance Transitions (Replicate)',
    family: 'replicate',
    unit: 'requests',
    matchers: [/seedance/],
  },
  {
    label: 'Whisper Transcription',
    family: 'replicate',
    unit: 'requests',
    matchers: [/whisper/],
  },
  {
    label: 'Grok R2V (Replicate)',
    family: 'replicate',
    unit: 'requests',
    matchers: [/grok-imagine-r2v/, /\bgrok-r2v\b/, /xai\/grok-imagine/],
  },
  {
    label: 'Nano-Banana 2 (Replicate)',
    family: 'replicate',
    unit: 'requests',
    matchers: [/nano-banana-2(?!-pro)/, /google\/nano-banana-2(?!-pro)/],
  },
  {
    label: 'Nano-Banana Pro (Replicate)',
    family: 'replicate',
    unit: 'requests',
    matchers: [/nano-banana-pro/, /google\/nano-banana-pro/, /nano-banana-2-pro/],
  },
  {
    label: 'P-Image (Replicate)',
    family: 'replicate',
    unit: 'requests',
    matchers: [/\bp-image\b/, /prunaai\/p-image/],
  },
];

function _matchCanonical(provider: string, model: string): CanonicalModel | null {
  const key = `${provider || ''}/${model || ''}`.toLowerCase();
  for (const canonical of CANONICAL_MODELS) {
    if (canonical.matchers.some((re) => re.test(key))) {
      return canonical;
    }
  }
  return null;
}

interface CanonicalRollup {
  label: string;
  family: 'grok' | 'replicate';
  unit: 'tokens' | 'requests';
  request_count: number;
  total_tokens: number;
  estimated_cost_usd: number;
  // Per-resolution split for image-gen models (1K / 2K / 4K).
  // Empty {} for LLMs.
  by_resolution: Record<string, { requests: number; cost_usd: number }>;
}

function rollupByCanonicalModel(items: TokenBreakdownItem[]): CanonicalRollup[] {
  const seed: Record<string, CanonicalRollup> = {};
  for (const canonical of CANONICAL_MODELS) {
    seed[canonical.label] = {
      label: canonical.label,
      family: canonical.family,
      unit: canonical.unit,
      request_count: 0,
      total_tokens: 0,
      estimated_cost_usd: 0,
      by_resolution: {},
    };
  }
  for (const item of items) {
    const match = _matchCanonical(item.provider || '', item.model || '');
    if (!match) continue;
    const slot = seed[match.label];
    slot.request_count += item.request_count || 0;
    slot.total_tokens +=
      (item.input_tokens || 0) + (item.output_tokens || 0) + (item.reasoning_tokens || 0);
    slot.estimated_cost_usd += item.estimated_cost_usd || 0;
    // Merge resolution tiers from each underlying breakdown row into
    // the canonical-model bucket.
    const tiers = item.by_resolution || {};
    for (const [tier, tierSlot] of Object.entries(tiers)) {
      const target = slot.by_resolution[tier] || { requests: 0, cost_usd: 0 };
      target.requests += tierSlot.requests || 0;
      target.cost_usd += tierSlot.cost_usd || 0;
      slot.by_resolution[tier] = target;
    }
  }
  return CANONICAL_MODELS.map((canonical) => seed[canonical.label]);
}

export function UsageHub({ accessToken }: UsageHubProps) {
  const [selectedTeamId, setSelectedTeamId] = useState<string | null>(null);
  const [overview, setOverview] = useState<TeamOverview | null>(null);
  const [jobs, setJobs] = useState<UsageJobRow[]>([]);
  const [jobChargeTotals, setJobChargeTotals] = useState<{
    billable_usd: number;
    platform_loss_usd: number;
    api_cost_usd: number;
  } | null>(null);
  const [breakdown, setBreakdown] = useState<TokenBreakdownItem[]>([]);
  const [trendDaily, setTrendDaily] = useState<TrendDaily[]>([]);
  const [alerts, setAlerts] = useState<UsageAlert[]>([]);
  const [infraMtd, setInfraMtd] = useState<InfraCostMtd | null>(null);
  const [costOverview, setCostOverview] = useState<CostsOverviewResponse | null>(null);
  const [trendDays, setTrendDays] = useState<TrendWindow>(30);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [acknowledgingId, setAcknowledgingId] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    (async () => {
      try {
        const list = await listTeams({ accessToken });
        if (cancelled) return;
        if (list.length > 0) {
          setSelectedTeamId((current) => current ?? list[0].id);
        }
      } catch (err) {
        if (!cancelled) setError((err as Error).message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [accessToken]);

  const loadTeamData = useCallback(
    async (teamId: string) => {
      if (!accessToken) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setLoading(true);
      setError(null);
      try {
        const [
          overviewResult,
          jobsResult,
          tokensResult,
          trendsResult,
          alertsResult,
          infraResult,
          costOverviewResult,
        ] = await Promise.all([
          fetchTeamOverview(teamId, { accessToken, signal: controller.signal }),
          fetchTeamJobs(teamId, { accessToken, signal: controller.signal, limit: 100 }),
          fetchTokenBreakdown(teamId, { accessToken, signal: controller.signal, days: trendDays }),
          fetchTrends(teamId, { accessToken, signal: controller.signal, days: trendDays }),
          fetchAlerts(teamId, { accessToken, signal: controller.signal, limit: 50 }),
          // Infra cost is best-effort — when the operator's team doesn't
          // have any Railway sessions yet (early environments), the
          // endpoint returns zeros and we render a "no data" card.
          fetchInfraCostsMtd(teamId, { accessToken, signal: controller.signal }).catch(() => null),
          fetchCostsOverview(teamId, { accessToken, signal: controller.signal }).catch(() => null),
        ]);
        if (controller.signal.aborted) return;
        setOverview(overviewResult);
        setJobs(jobsResult.jobs);
        setJobChargeTotals(jobsResult.totals ?? null);
        setBreakdown(tokensResult.breakdown);
        setTrendDaily(trendsResult.daily);
        setAlerts(alertsResult.alerts);
        setInfraMtd(infraResult ?? null);
        setCostOverview(costOverviewResult ?? null);
      } catch (err) {
        if ((err as Error).name === 'AbortError') return;
        setError((err as Error).message);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    },
    [accessToken, trendDays],
  );

  useEffect(() => {
    if (!selectedTeamId) return;
    void loadTeamData(selectedTeamId);
  }, [selectedTeamId, loadTeamData]);

  const handleAcknowledge = useCallback(
    async (alertId: string) => {
      if (!accessToken || !selectedTeamId) return;
      setAcknowledgingId(alertId);
      try {
        await acknowledgeAlert(selectedTeamId, alertId, { accessToken });
        setAlerts((prev) => prev.filter((alert) => alert.id !== alertId));
        setOverview((prev) =>
          prev ? { ...prev, open_alerts: prev.open_alerts.filter((alert) => alert.id !== alertId) } : prev,
        );
      } catch (err) {
        setError((err as Error).message);
      } finally {
        setAcknowledgingId(null);
      }
    },
    [accessToken, selectedTeamId],
  );

  const tierAccent = overview ? TIER_COLORS[overview.tier] ?? '#6366f1' : '#6366f1';
  const canExport = Boolean(overview?.quota.feature_flags?.can_export_csv);

  const jobStats = useMemo(() => summarizeJobs(jobs), [jobs]);

  // Per-model rollup — Grok 4.2, Grok 4.1 Fast, Replicate r2v, Nano-Banana 2,
  // Nano-Banana Pro, P-Image. Each model gets its own card with requests +
  // usage (tokens for LLMs, request count for per-call image/video) + cost
  // so the operator can see the entire platform's per-model spend.
  const canonicalRollup = useMemo(() => rollupByCanonicalModel(breakdown), [breakdown]);

  // Total platform cost combines the selected AI window with Railway's
  // month-to-date infrastructure rollup. The reconciliation rows below make
  // the scope explicit so project-level and service-level totals do not look
  // like competing sources of truth.
  const aiTotalUsd = useMemo(
    () => canonicalRollup.reduce((sum, item) => sum + item.estimated_cost_usd, 0),
    [canonicalRollup],
  );
  const railwayTotalUsd = infraMtd?.total_cost_usd ?? 0;
  const platformTotalUsd = aiTotalUsd + railwayTotalUsd;
  const attributedInfraUsd = costOverview?.totals.project_attributed_infra ?? null;
  const unattributedInfraUsd = costOverview?.totals.unattributed_infra ?? null;
  const costReconciliationNote = costOverview?.cost_reconciliation?.note ?? null;
  // Prefer month-level charge split from costs/overview; fall back to the
  // recent-jobs window totals so the cards still render when overview is empty.
  const billableApiUsd =
    costOverview?.charge_split?.billable_usd ??
    costOverview?.totals.billable_api ??
    jobChargeTotals?.billable_usd ??
    jobStats.billableCost;
  const platformLossApiUsd =
    costOverview?.charge_split?.platform_loss_usd ??
    costOverview?.totals.platform_loss_api ??
    jobChargeTotals?.platform_loss_usd ??
    jobStats.lossCost;
  const chargeSplitNote = costOverview?.charge_split?.note ?? null;

  return (
    <div className="admin-console-usage-hub">
      <header className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">Platform operations</p>
          <h3>morpheuswire.io cost & budget</h3>
          <p>Per-model spend, Railway compute, and total platform cost for full-site control panel access.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <div className="admin-console-usage-window">
            {TREND_WINDOWS.map((window) => (
              <button
                key={window}
                type="button"
                className={`admin-console-usage-window-btn ${window === trendDays ? 'is-active' : ''}`.trim()}
                onClick={() => setTrendDays(window)}
                disabled={loading}
              >
                {window}d
              </button>
            ))}
          </div>
          <button
            type="button"
            className="admin-console-usage-refresh"
            onClick={() => selectedTeamId && void loadTeamData(selectedTeamId)}
            disabled={loading || !selectedTeamId}
          >
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
        </div>
      </header>

      {error && (
        <div className="admin-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
        </div>
      )}

      {!accessToken ? (
        <div className="admin-console-usage-empty">Sign in required to load admin console telemetry.</div>
      ) : !selectedTeamId ? (
        <div className="admin-console-usage-empty">
          Control panel context is still loading for this admin session.
        </div>
      ) : (
        <>
          <section className="admin-console-card-grid">
            <OverviewCard
              title="Jobs this month"
              value={overview?.month_to_date.jobs_count}
              limit={overview?.quota.jobs_limit_monthly}
              utilization={overview?.utilization_percent.jobs ?? null}
              accent={tierAccent}
              formatter={(value) => String(value ?? '—')}
              icon={<Clock size={18} />}
            />
            <OverviewCard
              title="Tokens used"
              value={overview?.month_to_date.total_tokens}
              limit={overview?.quota.tokens_limit_monthly}
              utilization={overview?.utilization_percent.tokens ?? null}
              accent={tierAccent}
              formatter={(value) => formatTokenCount(value)}
              icon={<Sparkles size={18} />}
            />
            <OverviewCard
              title="Estimated cost"
              value={overview?.month_to_date.total_cost_usd}
              limit={overview?.quota.cost_limit_monthly_usd}
              utilization={overview?.utilization_percent.cost ?? null}
              accent={tierAccent}
              formatter={(value) => formatUsd(value)}
              icon={<Coins size={18} />}
            />
            <OverviewCard
              title="Projects active"
              value={overview?.month_to_date.projects_active}
              limit={null}
              utilization={null}
              accent={tierAccent}
              formatter={(value) => String(value ?? '—')}
              icon={<TrendingUp size={18} />}
            />
          </section>

          {alerts.length > 0 && (
            <section className="admin-console-card admin-console-alerts">
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">Open alerts</p>
                  <h3>{alerts.length} quota or cost notice{alerts.length === 1 ? '' : 's'}</h3>
                </div>
              </div>
              <ul className="admin-console-alert-list">
                {alerts.map((alert) => (
                  <li key={alert.id} className={`admin-console-alert-item is-${alert.severity}`.trim()}>
                    <div>
                      <strong>{alert.alert_kind.replace(/_/g, ' ')}</strong>
                      <span>{alert.message}</span>
                      <span className="admin-console-alert-meta">
                        {new Date(alert.created_at).toLocaleString()} ·{' '}
                        {alert.percent_used != null ? formatPercent(alert.percent_used) : '—'}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleAcknowledge(alert.id)}
                      disabled={acknowledgingId === alert.id}
                    >
                      <CheckCircle2 size={14} />
                      {acknowledgingId === alert.id ? 'Acknowledging…' : 'Acknowledge'}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="admin-console-usage-grid">
            <article className="admin-console-card admin-console-card-wide">
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">Cost & jobs trend</p>
                  <h3>Last {trendDays} days</h3>
                </div>
              </div>
              {trendDaily.length === 0 ? (
                <div className="admin-console-usage-empty">No usage recorded in this window yet.</div>
              ) : (
                <div className="admin-console-chart-wrapper">
                  <ResponsiveContainer width="100%" height={260}>
                    <LineChart data={trendDaily} margin={{ top: 10, right: 16, bottom: 0, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis dataKey="day" tickFormatter={(value) => value.slice(5)} minTickGap={16} />
                      <YAxis
                        yAxisId="cost"
                        tickFormatter={(value) => formatUsd(Number(value), 0)}
                        width={72}
                      />
                      <YAxis
                        yAxisId="jobs"
                        orientation="right"
                        tickFormatter={(value) => formatTokenCount(Number(value))}
                        width={64}
                      />
                      <Tooltip
                        formatter={(value, name) =>
                          name === 'Cost (USD)' ? formatUsd(Number(value)) : formatTokenCount(Number(value))
                        }
                      />
                      <Legend verticalAlign="top" height={24} />
                      <Line
                        yAxisId="cost"
                        type="monotone"
                        dataKey="total_cost_usd"
                        name="Cost (USD)"
                        stroke={tierAccent}
                        strokeWidth={2}
                        dot={false}
                      />
                      <Line
                        yAxisId="jobs"
                        type="monotone"
                        dataKey="jobs_count"
                        name="Jobs"
                        stroke="#14b8a6"
                        strokeWidth={2}
                        dot={false}
                      />
                      <Line
                        yAxisId="jobs"
                        type="monotone"
                        dataKey="total_tokens"
                        name="Tokens"
                        stroke="#f97316"
                        strokeWidth={2}
                        dot={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </article>

            <article className="admin-console-card">
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">Model mix</p>
                  <h3>Cost by provider + model</h3>
                </div>
              </div>
              {breakdown.length === 0 ? (
                <div className="admin-console-usage-empty">No LLM calls recorded yet.</div>
              ) : (
                <>
                  <div className="admin-console-chart-wrapper">
                    <ResponsiveContainer width="100%" height={220}>
                      <PieChart>
                        <Pie
                          data={breakdown}
                          dataKey="estimated_cost_usd"
                          nameKey="model"
                          innerRadius={55}
                          outerRadius={80}
                          paddingAngle={2}
                        >
                          {breakdown.map((entry, index) => (
                            <Cell key={`${entry.provider}-${entry.model}`} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip formatter={(value) => formatUsd(Number(value))} />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                  <ul className="admin-console-mix-list">
                    {breakdown.slice(0, 6).map((item, index) => (
                      <li key={`${item.provider}-${item.model}`}>
                        <span className="dot" style={{ backgroundColor: PIE_COLORS[index % PIE_COLORS.length] }} />
                        <div>
                          <strong>{item.model}</strong>
                          <span>{item.provider} · {item.request_count} calls</span>
                        </div>
                        <span>{formatUsd(item.estimated_cost_usd)}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </article>

            {/* ─────────── Per-model cost cards (one card per model) ─────────── */}
            {/* Six AI model cards + Railway compute card + a platform-total
                card. Renders inside the existing usage grid so each card
                wraps responsively. The whole point is platform-level cost
                accounting: how much did the website spend on each model
                last 30 days? + Railway compute? + platform total. */}
            <article className="admin-console-card admin-console-card-wide" data-testid="admin-console-platform-total">
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">Platform spend</p>
                  <h3>AI window + Railway month-to-date</h3>
                  <p>AI model spend follows the selected {trendDays}d window; Railway compute uses the month-to-date infra rollup.</p>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <strong style={{ fontSize: '28px', display: 'block' }}>
                    {formatUsd(platformTotalUsd)}
                  </strong>
                  <span style={{ color: 'var(--text-muted)', fontSize: '12px' }}>
                    AI {formatUsd(aiTotalUsd)} · Railway MTD {formatUsd(railwayTotalUsd)}
                  </span>
                </div>
              </div>
              <ul className="admin-console-mix-list" style={{ marginTop: 12 }} data-testid="admin-console-charge-split">
                <li>
                  <span className="dot" style={{ backgroundColor: '#22c55e' }} />
                  <div>
                    <strong>Billable to users</strong>
                    <span>Succeeded job attempts — charged on settle</span>
                  </div>
                  <span style={{ fontWeight: 600 }}>{formatUsd(billableApiUsd)}</span>
                </li>
                <li>
                  <span className="dot" style={{ backgroundColor: '#ef4444' }} />
                  <div>
                    <strong>Platform loss</strong>
                    <span>Error-recovery redos, interrupts, failed attempts — not charged</span>
                  </div>
                  <span style={{ fontWeight: 600, color: platformLossApiUsd > 0 ? '#ef4444' : undefined }}>
                    {formatUsd(platformLossApiUsd)}
                  </span>
                </li>
                {chargeSplitNote ? (
                  <li style={{ borderTop: '1px solid var(--border-subtle)', marginTop: 6, paddingTop: 8 }}>
                    <span className="dot" style={{ backgroundColor: 'transparent' }} />
                    <div>
                      <strong>Charge policy</strong>
                      <span>{chargeSplitNote}</span>
                    </div>
                    <span />
                  </li>
                ) : null}
                {attributedInfraUsd !== null || unattributedInfraUsd !== null ? (
                  <>
                    <li>
                      <span className="dot" style={{ backgroundColor: '#a855f7' }} />
                      <div>
                        <strong>Project-attributed infra</strong>
                        <span>Month-to-date Railway cost matched to projects and jobs</span>
                      </div>
                      <span>{formatUsd(attributedInfraUsd ?? 0)}</span>
                    </li>
                    <li>
                      <span className="dot" style={{ backgroundColor: '#a855f7', opacity: 0.35 }} />
                      <div>
                        <strong>Unattributed infra</strong>
                        <span>Gateway, idle, shared, or untagged Railway sessions</span>
                      </div>
                      <span>{formatUsd(unattributedInfraUsd ?? 0)}</span>
                    </li>
                  </>
                ) : null}
                {costReconciliationNote ? (
                  <li style={{ borderTop: '1px solid var(--border-subtle)', marginTop: 6, paddingTop: 8 }}>
                    <span className="dot" style={{ backgroundColor: 'transparent' }} />
                    <div>
                      <strong>Cost reconciliation</strong>
                      <span>{costReconciliationNote}</span>
                    </div>
                    <span />
                  </li>
                ) : null}
              </ul>
            </article>

            {canonicalRollup.map((item, index) => {
              const accent = PIE_COLORS[index % PIE_COLORS.length];
              return (
                <article
                  className="admin-console-card"
                  key={`canonical-${item.label}`}
                  data-testid={`admin-console-model-card-${item.label}`}
                >
                  <div className="admin-console-section-heading">
                    <div>
                      <p className="admin-console-eyebrow" style={{ color: accent }}>
                        {item.family === 'grok' ? 'xAI · Grok' : 'Replicate'}
                      </p>
                      <h3>{item.label}</h3>
                    </div>
                  </div>
                  <ul className="admin-console-mix-list" style={{ marginTop: 12 }}>
                    <li>
                      <span className="dot" style={{ backgroundColor: accent }} />
                      <div>
                        <strong>Requests</strong>
                        <span>calls in last {trendDays} days</span>
                      </div>
                      <span>{item.request_count.toLocaleString()}</span>
                    </li>
                    <li>
                      <span className="dot" style={{ backgroundColor: accent, opacity: 0.6 }} />
                      <div>
                        <strong>Usage</strong>
                        <span>{item.unit === 'tokens' ? 'input + output + reasoning tokens' : 'per-call generations'}</span>
                      </div>
                      <span>
                        {item.unit === 'tokens'
                          ? formatTokenCount(item.total_tokens)
                          : item.request_count.toLocaleString()}
                      </span>
                    </li>
                    <li>
                      <span className="dot" style={{ backgroundColor: accent, opacity: 0.3 }} />
                      <div>
                        <strong>Cost</strong>
                        <span>estimated USD spend</span>
                      </div>
                      <span style={{ fontWeight: 600 }}>{formatUsd(item.estimated_cost_usd)}</span>
                    </li>
                    {/* Resolution-tier breakdown — only renders for
                        image-gen models that recorded a `metadata.resolution`
                        on at least one call. Lets operators see the 1K
                        vs 2K vs 4K spend mix per model now that we run
                        all nano-banana calls at 1K but historical 4K
                        rows still exist. */}
                    {item.family === 'replicate' && Object.keys(item.by_resolution).length > 0 ? (
                      <li
                        style={{
                          flexDirection: 'column',
                          alignItems: 'flex-start',
                          gap: 4,
                          paddingTop: 6,
                          borderTop: '1px dashed var(--border-subtle)',
                        }}
                      >
                        <strong style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                          Resolution mix
                        </strong>
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', fontSize: 11 }}>
                          {Object.entries(item.by_resolution)
                            .sort((a, b) => b[1].cost_usd - a[1].cost_usd)
                            .map(([tier, slot]) => (
                              <span
                                key={tier}
                                title={`${slot.requests.toLocaleString()} call${slot.requests === 1 ? '' : 's'} at ${tier}`}
                                style={{
                                  padding: '2px 6px',
                                  borderRadius: 4,
                                  background: 'rgba(255,255,255,0.05)',
                                  color: 'var(--text-primary)',
                                }}
                              >
                                {tier}: {slot.requests}× · {formatUsd(slot.cost_usd)}
                              </span>
                            ))}
                        </div>
                      </li>
                    ) : null}
                  </ul>
                </article>
              );
            })}

            <article
              className="admin-console-card"
              data-testid="admin-console-railway-card"
            >
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow" style={{ color: '#a855f7' }}>
                    Infrastructure
                  </p>
                  <h3>Railway (compute · network · storage)</h3>
                </div>
              </div>
              {!infraMtd || infraMtd.total_cost_usd === 0 ? (
                <div className="admin-console-usage-empty" style={{ marginTop: 12 }}>
                  No Railway sessions tracked this month yet.
                </div>
              ) : (
                <ul className="admin-console-mix-list" style={{ marginTop: 12 }}>
                  <li>
                    <span className="dot" style={{ backgroundColor: '#a855f7' }} />
                    <div>
                      <strong>Compute</strong>
                      <span>{infraMtd.session_count.toLocaleString()} sessions, {Math.round((infraMtd.total_duration_ms || 0) / 60000).toLocaleString()} min</span>
                    </div>
                    <span>{formatUsd(infraMtd.compute_cost_usd)}</span>
                  </li>
                  <li>
                    <span className="dot" style={{ backgroundColor: '#a855f7', opacity: 0.6 }} />
                    <div>
                      <strong>Network</strong>
                      <span>egress + asset traffic</span>
                    </div>
                    <span>{formatUsd(infraMtd.network_cost_usd)}</span>
                  </li>
                  <li>
                    <span className="dot" style={{ backgroundColor: '#a855f7', opacity: 0.3 }} />
                    <div>
                      <strong>Storage</strong>
                      <span>Supabase + Railway disk</span>
                    </div>
                    <span>{formatUsd(infraMtd.storage_cost_usd)}</span>
                  </li>
                  <li style={{ borderTop: '1px solid var(--border-subtle)', marginTop: 6, paddingTop: 8 }}>
                    <span className="dot" style={{ backgroundColor: 'transparent' }} />
                    <div>
                      <strong>Total</strong>
                      <span>month-to-date Railway bill</span>
                    </div>
                    <span style={{ fontWeight: 700 }}>{formatUsd(infraMtd.total_cost_usd)}</span>
                  </li>
                </ul>
              )}
            </article>

            <article className="admin-console-card admin-console-card-wide">
              <div className="admin-console-section-heading">
                <div>
                  <p className="admin-console-eyebrow">Recent jobs</p>
                  <h3>
                    {jobStats.total} jobs · {jobStats.succeeded} ok · {jobStats.failed} failed
                    {' · '}
                    billable {formatUsd(jobStats.billableCost)}
                    {' · '}
                    <span style={{ color: jobStats.lossCost > 0 ? '#ef4444' : undefined }}>
                      loss {formatUsd(jobStats.lossCost)}
                    </span>
                  </h3>
                </div>
                <div className="admin-console-usage-export">
                  {canExport ? (
                    <a
                      className="admin-console-usage-export-button"
                      href={teamExportCsvUrl(selectedTeamId, trendDays)}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <FileSpreadsheet size={14} />
                      Export CSV
                    </a>
                  ) : (
                    <span className="admin-console-usage-export-locked">
                      <Lock size={14} />
                      Export available on Team tier
                    </span>
                  )}
                </div>
              </div>
              <div className="admin-console-jobs-table-wrapper">
                <table className="admin-console-jobs-table">
                  <thead>
                    <tr>
                      <th>Started</th>
                      <th>Job</th>
                      <th>Phase</th>
                      <th>Status</th>
                      <th>Charge</th>
                      <th>Duration</th>
                      <th>Cost</th>
                    </tr>
                  </thead>
                  <tbody>
                    {jobs.length === 0 ? (
                      <tr>
                        <td colSpan={7} className="admin-console-jobs-empty">
                          No jobs recorded yet.
                        </td>
                      </tr>
                    ) : (
                      jobs.slice(0, 50).map((job) => {
                        const charge = resolveJobChargeClass(job);
                        return (
                        <tr key={job.id}>
                          <td>{job.started_at ? new Date(job.started_at).toLocaleString() : '—'}</td>
                          <td>
                            <div className="admin-console-job-cell">
                              <strong>{job.job_type}</strong>
                              <span>
                                {job.handler ? `${job.handler} · ` : ''}
                                {job.project_id ?? 'unassigned'}
                              </span>
                            </div>
                          </td>
                          <td>{job.phase ?? '—'}</td>
                          <td>
                            <span className={`admin-console-status admin-console-status-${job.status}`}>{job.status}</span>
                          </td>
                          <td>
                            <span
                              className={`admin-console-status admin-console-status-${charge === 'platform_loss' ? 'failed' : charge === 'billable' ? 'succeeded' : 'running'}`}
                              title={
                                charge === 'platform_loss'
                                  ? 'Error-recovery / failed attempt — platform loss, not charged to user'
                                  : charge === 'billable'
                                    ? 'Charged to user on successful settlement'
                                    : 'In-flight or unclassified'
                              }
                            >
                              {charge === 'platform_loss'
                                ? 'Loss'
                                : charge === 'billable'
                                  ? 'User'
                                  : charge === 'in_flight'
                                    ? 'Hold'
                                    : '—'}
                            </span>
                          </td>
                          <td>{formatDuration(job.duration_ms)}</td>
                          <td style={{ color: charge === 'platform_loss' && job.estimated_cost_usd > 0 ? '#ef4444' : undefined }}>
                            {formatUsd(job.estimated_cost_usd)}
                          </td>
                        </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </article>
          </section>

          <section className="admin-console-card admin-console-tier-card">
            <div className="admin-console-section-heading">
              <div>
                <p className="admin-console-eyebrow">Tier & plan</p>
                <h3>{overview ? `${overview.tier.toUpperCase()} plan` : '—'}</h3>
              </div>
              {/* Internal / enterprise accounts are operators, not customers —
                  showing them an upgrade nag is wrong. Same for any account
                  whose quotas are all unlimited (no caps to upgrade past).
                  Other tiers still see the upgrade mailto link. */}
              {(() => {
                const isEnterprise = overview?.tier === 'enterprise';
                const allUnlimited = overview
                  ? overview.quota.jobs_limit_monthly == null
                    && overview.quota.tokens_limit_monthly == null
                    && overview.quota.cost_limit_monthly_usd == null
                  : false;
                if (isEnterprise || allUnlimited) {
                  return (
                    <span className="admin-console-internal-badge" title="Internal Morpheus Wire account — no caps">
                      Internal account
                    </span>
                  );
                }
                return (
                  <a
                    className="admin-console-usage-export-button"
                    href="mailto:support@morpheuswire.io?subject=Morpheus%20Wire%20plan%20upgrade"
                  >
                    <Download size={14} />
                    Request upgrade
                  </a>
                );
              })()}
            </div>
            <ul className="admin-console-tier-features">
              <li>
                <strong>Jobs / month</strong>
                <span>{overview?.quota.jobs_limit_monthly ?? 'Unlimited'}</span>
              </li>
              <li>
                <strong>Tokens / month</strong>
                <span>
                  {overview?.quota.tokens_limit_monthly != null
                    ? formatTokenCount(overview.quota.tokens_limit_monthly)
                    : 'Unlimited'}
                </span>
              </li>
              <li>
                <strong>Cost ceiling</strong>
                <span>
                  {overview?.quota.cost_limit_monthly_usd != null
                    ? formatUsd(overview.quota.cost_limit_monthly_usd)
                    : 'Unlimited'}
                </span>
              </li>
              <li>
                <strong>History retention</strong>
                <span>{formatHistoryDays(overview)}</span>
              </li>
              <li>
                <strong>CSV export</strong>
                <span>{canExport ? 'Included' : 'Team tier and above'}</span>
              </li>
              <li>
                <strong>Cost forecasting</strong>
                <span>{overview?.quota.feature_flags?.can_forecast ? 'Included' : 'Enterprise only'}</span>
              </li>
            </ul>
          </section>
        </>
      )}
    </div>
  );
}

interface OverviewCardProps {
  title: string;
  value: number | null | undefined;
  limit: number | null | undefined;
  utilization: number | null;
  accent: string;
  formatter: (value: number | null | undefined) => string;
  icon: React.ReactNode;
}

function OverviewCard({ title, value, limit, utilization, accent, formatter, icon }: OverviewCardProps) {
  const percent = utilization ?? null;
  const barWidth = percent != null ? Math.min(100, Math.max(4, percent)) : 0;
  const overLimit = percent != null && percent >= 100;

  return (
    <article className="admin-console-overview-card">
      <div className="admin-console-overview-card-head">
        <span className="admin-console-overview-card-icon" style={{ backgroundColor: `${accent}1a`, color: accent }}>
          {icon}
        </span>
        <p>{title}</p>
      </div>
      <strong>{formatter(value ?? 0)}</strong>
      <div className="admin-console-overview-card-meta">
        <span>{limit != null ? `of ${formatter(limit)}` : 'Unlimited'}</span>
        <span>{percent != null ? formatPercent(percent) : '—'}</span>
      </div>
      <div className="admin-console-overview-card-bar">
        <span
          style={{
            width: `${barWidth}%`,
            backgroundColor: overLimit ? '#ef4444' : accent,
          }}
        />
      </div>
    </article>
  );
}

function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '—';
  if (ms < 1000) return `${ms} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  const remaining = Math.round(seconds - minutes * 60);
  return `${minutes}m ${remaining}s`;
}

function resolveJobChargeClass(job: UsageJobRow): string {
  if (job.cost_class) return job.cost_class;
  const metaClass = job.metadata && typeof job.metadata.cost_class === 'string'
    ? String(job.metadata.cost_class)
    : '';
  if (metaClass) return metaClass;
  const status = String(job.status || '').toLowerCase();
  if (status === 'succeeded') return 'billable';
  if (['failed', 'error', 'interrupted', 'canceled'].includes(status)) return 'platform_loss';
  if (['running', 'queued'].includes(status)) return 'in_flight';
  return 'unknown';
}

function summarizeJobs(jobs: UsageJobRow[]): {
  total: number;
  succeeded: number;
  failed: number;
  cost: number;
  billableCost: number;
  lossCost: number;
} {
  const total = jobs.length;
  const succeeded = jobs.filter((job) => job.status === 'succeeded').length;
  const failed = jobs.filter((job) =>
    ['failed', 'error', 'interrupted', 'canceled'].includes(String(job.status || '').toLowerCase()),
  ).length;
  let cost = 0;
  let billableCost = 0;
  let lossCost = 0;
  for (const job of jobs) {
    const amount = Number(job.estimated_cost_usd) || 0;
    cost += amount;
    const charge = resolveJobChargeClass(job);
    if (charge === 'billable' || charge === 'in_flight') billableCost += amount;
    else if (charge === 'platform_loss') lossCost += amount;
  }
  return { total, succeeded, failed, cost, billableCost, lossCost };
}

function formatHistoryDays(overview: TeamOverview | null): string {
  if (!overview) return '—';
  const flag = overview.quota.feature_flags?.history_days;
  if (typeof flag === 'number') return `${flag} days`;
  return '30 days';
}
