// Team Console API client. One wrapper per endpoint in team_console_api.py.
// Every call threads the Supabase bearer token so PostgREST RLS can scope
// the response to the viewer's team membership.

export interface TeamSummary {
  id: string;
  slug: string;
  name: string;
  tier: 'free' | 'pro' | 'team' | 'enterprise' | string;
  owner_user_id: string | null;
  billing_email: string | null;
  created_at: string;
  updated_at: string;
}

export interface MonthToDateUsage {
  month_start: string | null;
  jobs_count: number;
  failed_count: number;
  total_tokens: number;
  total_cost_usd: number;
  projects_active: number;
}

export interface TeamQuota {
  tier?: string;
  jobs_limit_monthly: number | null;
  tokens_limit_monthly: number | null;
  cost_limit_monthly_usd: number | null;
  alert_threshold_percent: number | null;
  feature_flags: Record<string, unknown>;
}

export interface UtilizationPercent {
  jobs: number | null;
  tokens: number | null;
  cost: number | null;
}

export interface UsageAlert {
  id: string;
  project_id: string | null;
  alert_kind: string;
  severity: 'info' | 'warning' | 'critical' | string;
  percent_used: number | null;
  message: string;
  details?: Record<string, unknown>;
  acknowledged_at?: string | null;
  acknowledged_by?: string | null;
  created_at: string;
}

export interface TeamOverview {
  team: TeamSummary;
  tier: string;
  month_to_date: MonthToDateUsage;
  quota: TeamQuota;
  utilization_percent: UtilizationPercent;
  open_alerts: UsageAlert[];
}

export interface UsageJobRow {
  id: string;
  project_id: string | null;
  pipeline_job_id: string | null;
  job_type: string;
  phase: string | null;
  frame_id: string | null;
  asset_id: string | null;
  handler: string | null;
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'canceled' | string;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  estimated_cost_usd: number;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface TokenBreakdownItem {
  provider: string;
  model: string;
  request_count: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  estimated_cost_usd: number;
}

export interface TrendDaily {
  day: string;
  jobs_count: number;
  failed_jobs_count: number;
  total_tokens: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  total_cost_usd: number;
}

export interface TrendProject {
  project_id: string;
  jobs_count: number;
  total_tokens: number;
  total_cost_usd: number;
}

export interface PricingRow {
  provider: string;
  model: string;
  input_per_1m_usd: number;
  output_per_1m_usd: number;
  reasoning_per_1m_usd: number;
  cached_input_per_1m_usd: number;
  per_call_usd: number;
  unit: string;
  notes: string | null;
  effective_at: string;
}

export interface TeamConsoleApiOptions {
  accessToken: string;
  signal?: AbortSignal;
}

async function request<T>(
  path: string,
  { accessToken, signal }: TeamConsoleApiOptions,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(path, {
    ...init,
    signal,
    headers: {
      ...(init?.headers || {}),
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
  });
  if (!response.ok) {
    let detail: unknown = null;
    try {
      detail = await response.json();
    } catch {
      detail = null;
    }
    const rawDetail =
      detail != null && typeof detail === 'object' && 'detail' in detail
        ? (detail as Record<string, unknown>).detail
        : undefined;
    const detailMessage =
      typeof detail === 'string'
        ? detail
        : rawDetail != null
          ? String(rawDetail)
          : response.statusText;
    const error: Error & { status?: number; detail?: unknown } = Object.assign(
      new Error(`Team Console API ${response.status}: ${detailMessage}`),
      { status: response.status, detail },
    );
    throw error;
  }
  return (await response.json()) as T;
}

export async function listTeams(opts: TeamConsoleApiOptions): Promise<TeamSummary[]> {
  const payload = await request<{ teams: TeamSummary[] }>('/api/team/teams', opts);
  return payload.teams;
}

export async function fetchTeamOverview(
  teamId: string,
  opts: TeamConsoleApiOptions,
): Promise<TeamOverview> {
  return request<TeamOverview>(`/api/team/${encodeURIComponent(teamId)}/overview`, opts);
}

export async function fetchTeamJobs(
  teamId: string,
  opts: TeamConsoleApiOptions & {
    limit?: number;
    offset?: number;
    status?: string;
    projectId?: string;
    jobType?: string;
  },
): Promise<{ jobs: UsageJobRow[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  if (opts.status) params.set('status', opts.status);
  if (opts.projectId) params.set('project_id', opts.projectId);
  if (opts.jobType) params.set('job_type', opts.jobType);
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/jobs${query}`, opts);
}

export async function fetchTokenBreakdown(
  teamId: string,
  opts: TeamConsoleApiOptions & { days?: number },
): Promise<{ days: number; breakdown: TokenBreakdownItem[] }> {
  const params = new URLSearchParams();
  if (opts.days != null) params.set('days', String(opts.days));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/tokens${query}`, opts);
}

export async function fetchTrends(
  teamId: string,
  opts: TeamConsoleApiOptions & { days?: number },
): Promise<{ days: number; daily: TrendDaily[]; projects: TrendProject[] }> {
  const params = new URLSearchParams();
  if (opts.days != null) params.set('days', String(opts.days));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/trends${query}`, opts);
}

export async function fetchQuota(
  teamId: string,
  opts: TeamConsoleApiOptions,
): Promise<{ quota: TeamQuota }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/quota`, opts);
}

export async function fetchAlerts(
  teamId: string,
  opts: TeamConsoleApiOptions & { includeAcknowledged?: boolean; limit?: number },
): Promise<{ alerts: UsageAlert[] }> {
  const params = new URLSearchParams();
  if (opts.includeAcknowledged) params.set('include_acknowledged', 'true');
  if (opts.limit) params.set('limit', String(opts.limit));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/alerts${query}`, opts);
}

export async function acknowledgeAlert(
  teamId: string,
  alertId: string,
  opts: TeamConsoleApiOptions,
): Promise<{ alert: UsageAlert }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/alerts/${encodeURIComponent(alertId)}/ack`,
    opts,
    { method: 'POST' },
  );
}

export async function fetchPricing(
  teamId: string,
  opts: TeamConsoleApiOptions,
): Promise<{ pricing: PricingRow[] }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/pricing`, opts);
}

export interface PipelineReport {
  id: string;
  project_id: string;
  project_title: string;
  job_key: string;
  phase_completed: number | null;
  report_path: string;
  report_kind: string;
  findings_summary: Record<string, unknown>;
  created_at: string;
}

export async function fetchTeamReports(
  teamId: string,
  opts: TeamConsoleApiOptions & { limit?: number; offset?: number },
): Promise<{ reports: PipelineReport[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/reports${query}`, opts);
}

export function teamExportCsvUrl(teamId: string, days: number): string {
  return `/api/team/${encodeURIComponent(teamId)}/export.csv?days=${days}`;
}

export function formatUsd(value: number | null | undefined, digits = 2): string {
  if (value == null) return '—';
  if (value === 0) return '$0.00';
  return `$${value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

export function formatTokenCount(value: number | null | undefined): string {
  if (value == null) return '—';
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}K`;
  return value.toLocaleString();
}

export function formatPercent(value: number | null | undefined): string {
  if (value == null) return '—';
  return `${value.toFixed(1)}%`;
}

// ---------------------------------------------------------------------------
// Operations Center — batched snapshot types
// ---------------------------------------------------------------------------

export interface OperationsProject {
  id: string;
  name: string;
  status: string;
  created_at: string;
  updated_at: string;
  job_stats: { total: number; running: number; queued: number; complete: number; error: number };
  last_error_at: string | null;
}

export interface OperationsJob {
  id: string;
  project_id: string | null;
  job_key: string;
  status: string;
  target_phase: number | null;
  active_phase: number | null;
  progress: number;
  message: string;
  worker_name: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface OperationsEvent {
  id: string;
  project_id: string | null;
  job_key: string | null;
  event: string;
  level: string;
  phase: string | null;
  message: string | null;
  error_type: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface OperationsSummary {
  active_jobs: number;
  queued_jobs: number;
  error_jobs: number;
  total_projects: number;
}

export interface OperationsSnapshot {
  projects: OperationsProject[];
  recent_jobs: OperationsJob[];
  recent_events: OperationsEvent[];
  summary: OperationsSummary;
  generated_at: string;
}

export async function fetchOperationsSnapshot(
  teamId: string,
  opts: TeamConsoleApiOptions & { since?: string; limitJobs?: number; limitEvents?: number },
): Promise<{ snapshot: OperationsSnapshot; cached: boolean }> {
  const params = new URLSearchParams();
  if (opts.since) params.set('since', opts.since);
  if (opts.limitJobs != null) params.set('limit_jobs', String(opts.limitJobs));
  if (opts.limitEvents != null) params.set('limit_events', String(opts.limitEvents));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/operations/snapshot${query}`, opts);
}
