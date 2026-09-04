// Admin Console API client. One wrapper per endpoint in admin_console_api.py.
// Every call threads the Supabase bearer token so PostgREST RLS can scope
// the response to the viewer's team membership.

import { fetchWithTimeout } from './fetchWithTimeout';


export interface TeamSummary {
  id: string;
  slug: string;
  name: string;
  tier: 'free' | 'trial' | 'payg' | 'starter' | 'creator' | 'pro' | 'team' | 'enterprise' | string;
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

export type UsageJobCostClass = 'billable' | 'platform_loss' | 'in_flight' | 'unknown' | string;

export interface UsageJobRow {
  id: string;
  project_id: string | null;
  pipeline_job_id: string | null;
  job_type: string;
  phase: string | null;
  frame_id: string | null;
  asset_id: string | null;
  handler: string | null;
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'paused' | 'canceled' | 'interrupted' | string;
  /** Derived charge class: billable to user vs platform loss (error-recovery redos). */
  cost_class?: UsageJobCostClass;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  estimated_cost_usd: number;
  metadata: Record<string, unknown> | null;
  created_at: string;
  run_id?: string | null;
}

export interface TeamJobsResponse {
  jobs: UsageJobRow[];
  limit: number;
  offset: number;
  totals?: {
    billable_usd: number;
    platform_loss_usd: number;
    api_cost_usd: number;
  };
}

export interface TokenBreakdownResolutionSlot {
  requests: number;
  cost_usd: number;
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
  // Resolution-tier mix (1K / 2K / 4K) for image-gen models. Empty
  // for LLM models. Populated from the `metadata.resolution` field
  // stamped by handlers/base.py:_track_replicate_cost.
  by_resolution?: Record<string, TokenBreakdownResolutionSlot>;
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

export interface AdminConsoleApiOptions {
  accessToken: string;
  signal?: AbortSignal;
}

async function request<T>(
  path: string,
  { accessToken, signal }: AdminConsoleApiOptions,
  init?: RequestInit,
): Promise<T> {
  const response = await fetchWithTimeout(path, {
    ...init,
    signal,
    headers: {
      ...(init?.headers || {}),
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
  });
  const contentType = response.headers.get('content-type') || '';
  if (!response.ok) {
    let detail: unknown = null;
    try {
      detail = await response.json();
    } catch {
      try {
        detail = await response.text();
      } catch {
        detail = null;
      }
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
      new Error(`Admin Console API ${response.status}: ${detailMessage}`),
      { status: response.status, detail },
    );
    throw error;
  }
  if (!contentType.toLowerCase().includes('application/json')) {
    const body = await response.text().catch(() => '');
    const bodyHint = body.trim().slice(0, 80);
    throw new Error(
      `Admin Console API returned ${contentType || 'non-JSON'} for ${path}; expected JSON${
        bodyHint ? ` (${bodyHint})` : ''
      }`,
    );
  }
  try {
    return (await response.json()) as T;
  } catch (err) {
    throw new Error(
      `Admin Console API returned invalid JSON for ${path}: ${err instanceof Error ? err.message : String(err)}`,
    );
  }
}

export async function listTeams(opts: AdminConsoleApiOptions): Promise<TeamSummary[]> {
  const payload = await request<{ teams: TeamSummary[] }>('/api/team/teams', opts);
  return payload.teams;
}

export async function fetchTeamOverview(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<TeamOverview> {
  return request<TeamOverview>(`/api/team/${encodeURIComponent(teamId)}/overview`, opts);
}

export async function fetchTeamJobs(
  teamId: string,
  opts: AdminConsoleApiOptions & {
    limit?: number;
    offset?: number;
    status?: string;
    projectId?: string;
    jobType?: string;
  },
): Promise<TeamJobsResponse> {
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
  opts: AdminConsoleApiOptions & { days?: number },
): Promise<{ days: number; breakdown: TokenBreakdownItem[] }> {
  const params = new URLSearchParams();
  if (opts.days != null) params.set('days', String(opts.days));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/tokens${query}`, opts);
}

export async function fetchTrends(
  teamId: string,
  opts: AdminConsoleApiOptions & { days?: number },
): Promise<{ days: number; daily: TrendDaily[]; projects: TrendProject[] }> {
  const params = new URLSearchParams();
  if (opts.days != null) params.set('days', String(opts.days));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/trends${query}`, opts);
}

export async function fetchQuota(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ quota: TeamQuota }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/quota`, opts);
}

export async function fetchAlerts(
  teamId: string,
  opts: AdminConsoleApiOptions & { includeAcknowledged?: boolean; limit?: number },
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
  opts: AdminConsoleApiOptions,
): Promise<{ alert: UsageAlert }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/alerts/${encodeURIComponent(alertId)}/ack`,
    opts,
    { method: 'POST' },
  );
}

export async function fetchPricing(
  teamId: string,
  opts: AdminConsoleApiOptions,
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
  storage_bucket: string | null;
  storage_object_path: string | null;
  pdf_size_bytes: number | null;
  uploaded_at: string | null;
  artifact_content_type?: string;
  artifact_available?: boolean;
  local_artifact_available?: boolean;
  local_pdf_available?: boolean;
  pdf_available: boolean;
  created_at: string;
}

export async function fetchTeamReports(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number },
): Promise<{ reports: PipelineReport[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/reports${query}`, opts);
}

export async function downloadPipelineReportPdf(
  teamId: string,
  reportId: string,
  opts: AdminConsoleApiOptions,
): Promise<Blob> {
  const response = await fetch(
    `/api/team/${encodeURIComponent(teamId)}/reports/${encodeURIComponent(reportId)}/download`,
    {
      signal: opts.signal,
      headers: {
        Authorization: `Bearer ${opts.accessToken}`,
      },
    },
  );
  const contentType = response.headers.get('content-type') || '';
  if (!response.ok) {
    let detail: unknown = null;
    try {
      detail = await response.json();
    } catch {
      detail = await response.text().catch(() => null);
    }
    const detailMessage =
      detail && typeof detail === 'object' && 'detail' in detail
        ? String((detail as Record<string, unknown>).detail)
        : typeof detail === 'string' && detail.trim()
          ? detail.trim().slice(0, 200)
          : response.statusText;
    throw new Error(`Pipeline report PDF ${response.status}: ${detailMessage}`);
  }
  if (!contentType.toLowerCase().includes('application/pdf')) {
    const body = await response.text().catch(() => '');
    throw new Error(
      `Pipeline report download returned ${contentType || 'non-PDF'} instead of a PDF${
        body.trim() ? ` (${body.trim().slice(0, 80)})` : ''
      }`,
    );
  }
  return response.blob();
}

export async function downloadPipelineReportArtifact(
  teamId: string,
  reportId: string,
  opts: AdminConsoleApiOptions,
): Promise<Blob> {
  const response = await fetch(
    `/api/team/${encodeURIComponent(teamId)}/reports/${encodeURIComponent(reportId)}/download`,
    {
      signal: opts.signal,
      headers: {
        Authorization: `Bearer ${opts.accessToken}`,
      },
    },
  );
  if (!response.ok) {
    let detail: unknown = null;
    try {
      detail = await response.json();
    } catch {
      detail = await response.text().catch(() => null);
    }
    const detailMessage =
      detail && typeof detail === 'object' && 'detail' in detail
        ? String((detail as Record<string, unknown>).detail)
        : typeof detail === 'string' && detail.trim()
          ? detail.trim().slice(0, 200)
          : response.statusText;
    throw new Error(`Pipeline report artifact ${response.status}: ${detailMessage}`);
  }
  return response.blob();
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
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_note: string | null;
  repeat_count: number;
  last_seen_at: string | null;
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
  opts: AdminConsoleApiOptions & { since?: string; limitJobs?: number; limitEvents?: number },
): Promise<{ snapshot: OperationsSnapshot; cached: boolean }> {
  const params = new URLSearchParams();
  if (opts.since) params.set('since', opts.since);
  if (opts.limitJobs != null) params.set('limit_jobs', String(opts.limitJobs));
  if (opts.limitEvents != null) params.set('limit_events', String(opts.limitEvents));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/operations/snapshot${query}`, opts);
}

export type OpsHealthStatus = 'healthy' | 'warning' | 'degraded' | 'critical' | 'stale' | 'unknown' | string;

export interface OpsServiceHealthCard {
  id: string;
  label: string;
  status: OpsHealthStatus;
  summary: Record<string, unknown>;
}

export interface OpsErrorTicket {
  signature: string;
  event: string | null;
  phase: string | null;
  error_type: string | null;
  occurrences: number;
  affected_project_count: number;
  last_seen_at: string | null;
  sample_message: string | null;
}

export interface OpsErrorTicketSummary {
  status: OpsHealthStatus;
  open_ticket_count: number;
  total_occurrences: number;
  top_tickets: OpsErrorTicket[];
}

export interface OpsAgentBudgetEntry {
  agent_identity: string;
  estimated_cost_usd: number;
  calls: number;
  models: Record<string, number>;
}

export interface OpsAgentSharedBudget {
  status: OpsHealthStatus;
  monthly_cap_usd: number | null;
  estimated_spend_usd: number;
  percent_used: number | null;
  unattributed_cost_usd: number;
  agent_count: number;
  agents: OpsAgentBudgetEntry[];
}

export interface OpsOverviewResponse {
  enabled: boolean;
  scope: { team_id: string; mode: string };
  generated_at: string;
  service_health_cards: OpsServiceHealthCard[];
  global_error_tickets: OpsErrorTicketSummary;
  ai_agent_shared_budget: OpsAgentSharedBudget;
  data_sources: Record<string, string>;
  errors: { source: string; error: string }[];
}

export async function fetchOpsOverview(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<OpsOverviewResponse> {
  return request(`/api/admin/${encodeURIComponent(teamId)}/ops/overview`, opts);
}

// ---------------------------------------------------------------------------
// Member Management
// ---------------------------------------------------------------------------

export interface MemberGrant {
  id: string;
  email: string;
  role: string;
  permissions: string[];
  expires_at: string | null;
  granted_by_email: string;
  note: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
  last_activity_at: string | null;
  last_sign_in_at: string | null;
  total_spent_usd: number;
  total_cost_usd: number;
}

export async function fetchMembers(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number; role?: string },
): Promise<{ members: MemberGrant[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  if (opts.role) params.set('role', opts.role);
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/members${query}`, opts);
}

export async function addMember(
  teamId: string,
  payload: { email: string; role: string; permissions?: string[]; note?: string; expires_at?: string | null },
  opts: AdminConsoleApiOptions,
): Promise<{ member: MemberGrant }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/members`, opts, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateMember(
  teamId: string,
  grantId: string,
  payload: { role?: string; permissions?: string[]; note?: string; expires_at?: string | null },
  opts: AdminConsoleApiOptions,
): Promise<{ member: MemberGrant }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/members/${encodeURIComponent(grantId)}`, opts, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function revokeMember(
  teamId: string,
  grantId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ member: MemberGrant }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/members/${encodeURIComponent(grantId)}`, opts, {
    method: 'DELETE',
  });
}

// ---------------------------------------------------------------------------
// Project Admin
// ---------------------------------------------------------------------------

export interface AdminProject {
  id: string;
  slug: string;
  title: string;
  tagline: string | null;
  summary: string | null;
  cover_path: string | null;
  owner_email: string | null;
  project_kind: string;
  demo_token: string | null;
  featured_rank: number;
  status: string;
  created_at: string;
  updated_at: string;
}

export async function fetchAdminProjects(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number },
): Promise<{ projects: AdminProject[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/projects${query}`, opts);
}

// Every pipeline project on the platform (operator view) — comes from
// user_projects, not the curated `projects` directory the marketing
// page reads. Carries owner_email + progress + status so the Team
// Console can render a who-made-what table for super_admin / admin roles.
export interface PlatformProject {
  id: string;
  ulid: string | null;
  name: string;
  description: string | null;
  owner_user_id: string | null;
  owner_email: string | null;
  owner_role?: string | null;
  staff_made?: boolean;
  status: string;
  progress: number;
  current_gate: string | null;
  cover_image_url: string | null;
  storage_prefix: string | null;
  created_at: string;
  updated_at: string;
}

export async function fetchAllPlatformProjects(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number },
): Promise<{ projects: PlatformProject[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/all-projects${query}`, opts);
}

export interface DemoProjectSetting {
  singleton_key: 'featured' | string;
  source_type: 'platform_project' | 'external_project' | string;
  project_id: string | null;
  project_ulid: string | null;
  owner_user_id: string | null;
  owner_email: string | null;
  project_path: string;
  title: string | null;
  summary: string | null;
  set_by_user_id: string | null;
  set_by_email: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DemoWalkthroughConfig {
  timelineFrameIds: string[];
  clipFrameIds: string[];
  referenceCastIds: string[];
  referenceLocationIds: string[];
  referencePropIds: string[];
  // Filename (e.g. "cover_<ulid>.png") of an admin-uploaded cover stored
  // outside the project tree. Null/empty = use the project's own cover.
  coverImageOverride: string | null;
}

export interface DemoMediaPoolEntity {
  id: string;
  name: string;
  role?: string;
  description?: string;
  imageUrl?: string | null;
  thumbnailUrl?: string | null;
  imageKind?: string;
  // Cast variant rows carry the parent cast id and the state tag (e.g. shop_work)
  parentCastId?: string;
  stateTag?: string;
  // Sublocation rows carry parent location id + isSublocation flag
  parentLocationId?: string;
  isSublocation?: boolean;
}

export interface DemoMediaPoolFrame {
  id: string;
  sequence: number;
  label: string;
  beat?: string;
  imageUrl?: string | null;
  thumbnailUrl?: string | null;
  videoPath?: string | null;
  videoUrl?: string | null;
  duration?: number;
}

export interface DemoMediaPool {
  title: string;
  summary?: string;
  sourceProjectId?: string;
  projectPath?: string;
  counts?: { cast?: number; locations?: number; props?: number; frames?: number };
  entities: {
    cast: DemoMediaPoolEntity[];
    locations: DemoMediaPoolEntity[];
    props: DemoMediaPoolEntity[];
  };
  timeline: DemoMediaPoolFrame[];
  walkthrough_config: DemoWalkthroughConfig;
  // The project's own cover image URL — what the public landing would use if
  // no override is set. Surfaced so the Cover block can preview "Use project
  // cover" without re-fetching the project manifest.
  projectCoverImageUrl?: string | null;
  coverImageOverrideUrl?: string | null;
}

export async function fetchDemoProjectSetting(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ demo_project: DemoProjectSetting | null }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/demo-project`, opts);
}

export async function setPlatformDemoProject(
  teamId: string,
  projectId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ demo_project: DemoProjectSetting }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/demo-project/platform`, opts, {
    method: 'POST',
    body: JSON.stringify({ project_id: projectId }),
  });
}

export async function updateDemoProjectWalkthroughConfig(
  teamId: string,
  walkthroughConfig: DemoWalkthroughConfig,
  opts: AdminConsoleApiOptions,
): Promise<{ demo_project: DemoProjectSetting }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/demo-project/walkthrough`, opts, {
    method: 'PATCH',
    body: JSON.stringify({ walkthrough_config: walkthroughConfig }),
  });
}

export async function fetchDemoProjectMediaPool(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<DemoMediaPool> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/demo-project/media`, opts);
}

export async function uploadDemoProjectCoverOverride(
  teamId: string,
  file: File,
  opts: AdminConsoleApiOptions,
): Promise<{
  filename: string;
  url: string;
  bytes: number;
  storage_persisted?: boolean;
  storage_bucket?: string | null;
  storage_object_path?: string | null;
  local_persisted?: boolean;
}> {
  // Multipart upload — can't use request() because it pins Content-Type to
  // application/json. Browser sets the multipart boundary automatically when
  // we omit Content-Type.
  const body = new FormData();
  body.append('file', file);
  const response = await fetch(
    `/api/team/${encodeURIComponent(teamId)}/admin/demo-project/cover-upload`,
    {
      method: 'POST',
      signal: opts.signal,
      headers: { Authorization: `Bearer ${opts.accessToken}` },
      body,
    },
  );
  if (!response.ok) {
    let detail: unknown = null;
    try {
      detail = await response.json();
    } catch {
      detail = null;
    }
    const detailMessage =
      detail && typeof detail === 'object' && 'detail' in detail
        ? String((detail as Record<string, unknown>).detail)
        : response.statusText;
    throw new Error(`Cover upload failed (${response.status}): ${detailMessage}`);
  }
  return (await response.json()) as {
    filename: string;
    url: string;
    bytes: number;
    storage_persisted?: boolean;
    storage_bucket?: string | null;
    storage_object_path?: string | null;
    local_persisted?: boolean;
  };
}

export async function setExternalDemoProject(
  teamId: string,
  payload: { project_path: string; title?: string; summary?: string; owner_email?: string; project_id?: string; project_ulid?: string },
  opts: AdminConsoleApiOptions,
): Promise<{ demo_project: DemoProjectSetting }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/demo-project/external`, opts, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

// ---------------------------------------------------------------------------
// Monthly expense reports — auto-generated PDFs.
// ---------------------------------------------------------------------------

export interface ExpenseReportLineItem {
  kind: string;          // "ai_model" | "infra_compute" | "infra_network" | "infra_storage"
  label: string;
  requests: number;
  usage: number;
  cost_usd: number;
  detail?: string;
}

export interface ExpenseReport {
  id: string;
  team_id: string | null;
  period_start: string;
  period_end: string;
  period_label: string;
  total_usd: number;
  ai_cost_usd: number;
  infra_cost_usd: number;
  line_items: ExpenseReportLineItem[];
  pdf_storage_path: string | null;
  pdf_size_bytes: number | null;
  generated_at: string;
  generated_by: string | null;
}

export async function fetchExpenseReports(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number },
): Promise<{ reports: ExpenseReport[]; limit: number }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/expense-reports${query}`, opts);
}

export async function fetchExpenseReportDownloadUrl(
  teamId: string,
  reportId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ download_url: string; expires_in: number }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/expense-reports/${encodeURIComponent(reportId)}/download`,
    opts,
  );
}

export async function triggerExpenseReportGeneration(
  teamId: string,
  opts: AdminConsoleApiOptions & { period?: string },
): Promise<{ status: string; stdout: string; team_id: string; period: string | null }> {
  const params = new URLSearchParams();
  if (opts.period) params.set('period', opts.period);
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(
    `/api/team/${encodeURIComponent(teamId)}/expense-reports/generate${query}`,
    opts,
    { method: 'POST' },
  );
}

export async function updateAdminProject(
  teamId: string,
  projectId: string,
  payload: { title?: string; tagline?: string; summary?: string; featured_rank?: number; status?: string },
  opts: AdminConsoleApiOptions,
): Promise<{ project: AdminProject }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/projects/${encodeURIComponent(projectId)}`, opts, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

// ---------------------------------------------------------------------------
// Requests — contact + beta signup review queue
// ---------------------------------------------------------------------------

export type InboundRequestType = 'contact' | 'beta' | 'feedback';

export interface InboundRequest {
  id: string;
  requester_email: string | null;
  name: string | null;
  company: string | null;
  message: string;
  viewer_role?: string | null;
  source_role?: string | null;
  interest?: string | null;
  status: string;
  request_type: InboundRequestType;
  created_at: string;
  // alpha_feedback-only extras (request_type === 'feedback'). Surfaced
  // alongside contact_requests + beta_signups so internal staff can
  // triage all three queues from a single Requests hub view.
  severity?: 'info' | 'suggestion' | 'bug' | 'blocker' | null;
  surface?: string | null;
  project_id?: string | null;
  resolved_at?: string | null;
  resolved_by?: string | null;
  resolved_note?: string | null;
  metadata?: Record<string, unknown> | null;
}

export async function fetchRequests(
  teamId: string,
  opts: AdminConsoleApiOptions & { status?: string; limit?: number; offset?: number },
): Promise<{ requests: InboundRequest[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.status) params.set('status', opts.status);
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/requests${query}`, opts);
}

export async function resolveRequest(
  teamId: string,
  requestId: string,
  payload: { status: string; request_type: InboundRequestType; resolved_note?: string },
  opts: AdminConsoleApiOptions,
): Promise<{ request: InboundRequest }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/requests/${encodeURIComponent(requestId)}/resolve`, opts, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

// ---------------------------------------------------------------------------
// Trials
// ---------------------------------------------------------------------------

export interface TrialGrant {
  id: string;
  email: string;
  role: string;
  permissions: string[];
  expires_at: string | null;
  granted_by_email: string;
  note: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface TrialInviteToken {
  id: string;
  token: string;
  url: string;
  expires_at: string | null;
  redeemed_at: string | null;
}

export async function fetchTrials(
  teamId: string,
  opts: AdminConsoleApiOptions & { includeExpired?: boolean; limit?: number; offset?: number },
): Promise<{ trials: TrialGrant[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.includeExpired) params.set('include_expired', 'true');
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/trials${query}`, opts);
}

export async function grantTrial(
  teamId: string,
  payload: { email: string; hours?: number; note?: string },
  opts: AdminConsoleApiOptions,
): Promise<{ trial: TrialGrant; invite: TrialInviteToken }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/trials`, opts, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function revokeTrial(
  teamId: string,
  grantId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ trial: TrialGrant }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/trials/${encodeURIComponent(grantId)}`, opts, {
    method: 'DELETE',
  });
}

// ---------------------------------------------------------------------------
// Infrastructure Cost Tracking
// ---------------------------------------------------------------------------

export interface InfraCostDaily {
  service_kind: string;
  day: string;
  session_count: number;
  total_duration_ms: number;
  compute_cost_usd: number;
  network_cost_usd: number;
  storage_cost_usd: number;
  total_cost_usd: number;
}

export interface InfraCostMtd {
  month_start: string | null;
  session_count: number;
  total_duration_ms: number;
  compute_cost_usd: number;
  network_cost_usd: number;
  storage_cost_usd: number;
  total_cost_usd: number;
}

export interface InfraCostSession {
  id: string;
  project_id: string | null;
  service_kind: string;
  instance_id: string | null;
  region: string | null;
  started_at: string;
  ended_at: string | null;
  duration_ms: number | null;
  vcpu_count: number;
  memory_gb: number;
  compute_cost_usd: number;
  network_cost_usd: number;
  storage_cost_usd: number;
  total_cost_usd: number;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface InfraPricingRow {
  provider: string;
  resource_kind: string;
  rate_usd: number;
  region: string | null;
  notes: string | null;
  effective_at: string;
}

export async function fetchInfraCosts(
  teamId: string,
  opts: AdminConsoleApiOptions & { days?: number },
): Promise<{ days: number; daily: InfraCostDaily[] }> {
  const params = new URLSearchParams();
  if (opts.days != null) params.set('days', String(opts.days));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/infra-costs${query}`, opts);
}

export async function fetchInfraCostsMtd(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<InfraCostMtd> {
  return request(`/api/team/${encodeURIComponent(teamId)}/infra-costs/mtd`, opts);
}

export async function fetchInfraSessions(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number; serviceKind?: string },
): Promise<{ sessions: InfraCostSession[]; limit: number; offset: number }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  if (opts.serviceKind) params.set('service_kind', opts.serviceKind);
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/infra-costs/sessions${query}`, opts);
}

export async function fetchInfraPricing(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ pricing: InfraPricingRow[] }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/infra-pricing`, opts);
}

// ---------------------------------------------------------------------------
// System Health, Traffic Metrics, and Error Reporting (admin-only)
// ---------------------------------------------------------------------------

export interface WorkerHealthSignal {
  worker_name: string;
  breaker_state: 'closed' | 'open' | 'half_open' | string;
  error_rate_60s: number;
  avg_latency_ms: number;
  p99_latency_ms: number;
  concurrency_level: number;
  sensitivity_text: string | null;
  updated_at: string;
  is_stale: boolean;
}

export interface ServiceHealth {
  service_name: string;
  worker_count: number;
  healthy_count: number;
  degraded_count: number;
  open_count: number;
  stale_count: number;
  avg_error_rate: number;
  max_p99_latency_ms: number;
  workers: WorkerHealthSignal[];
}

export interface GatewayHealth {
  mode: string;
  serviceRole: string;
  executionMode: string;
  supabaseConfigured: boolean;
  replicateConfigured: boolean;
  xaiConfigured: boolean;
  inlineWorkerEnabled: boolean;
  activeProjectId: string | null;
  running: boolean;
  runningProjectCount: number;
  supabaseStatus: string;
}

export interface StructuralHealthMetrics {
  silent_failure_rate: number;
  silent_failure_events: number;
  ledger_drift_count: number;
  avg_claim_to_spawn_latency_ms: number | null;
  cross_brace_pass_rate: number | null;
  validation_report_count: number;
  validation_pass_count: number;
  validation_warning_count: number;
  validation_fail_count: number;
  validation_unknown_count: number;
  validation_failed_event_count: number;
  blocking_issue_count: number;
  missing_field_count: number;
  completed_job_count: number;
}

export interface StructuralHealthCertificate {
  id: string | null;
  project_id: string | null;
  job_key: string | null;
  phase: number | string | null;
  status: string;
  report_path: string | null;
  created_at: string | null;
  blocking_issues: number;
}

export interface StructuralHealth {
  window_days: number;
  status: 'healthy' | 'warning' | 'degraded' | 'unknown' | string;
  building_status: 'rigid_frame' | 'minor_drift' | 'missing_brace' | 'no_certificates' | string;
  generated_at: string;
  latest_certificate: StructuralHealthCertificate | null;
  recommendations: string[];
  metrics: StructuralHealthMetrics;
}

export interface SystemHealthResponse {
  overall_status: 'healthy' | 'warning' | 'degraded' | string;
  gateway: GatewayHealth;
  supabase_status: string;
  services: ServiceHealth[];
  structural_health?: StructuralHealth;
  generated_at: string;
}

export interface WindowStats {
  window_seconds: number;
  request_count: number;
  error_4xx: number;
  error_5xx: number;
  error_rate: number;
  requests_per_minute: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
  latency_p99_ms: number;
  latency_avg_ms: number;
}

export interface TrafficMetrics {
  uptime_seconds: number;
  total_records_buffered: number;
  windows: {
    '1m': WindowStats;
    '5m': WindowStats;
    '15m': WindowStats;
  };
  by_category_5m: Record<string, WindowStats>;
  by_method_5m: Record<string, number>;
  by_status_5m: Record<string, number>;
  generated_at: number;
}

export interface TrafficResponse {
  traffic: TrafficMetrics;
  generated_at: string;
}

export interface TopErrorEntry {
  error_type: string;
  count: number;
}

export interface TopEventEntry {
  event: string;
  count: number;
}

export interface HourlyTrendEntry {
  hour: string;
  total_events: number;
  error_count: number;
}

export interface ProjectErrorEntry {
  project_id: string;
  error_count: number;
}

export interface RecentError {
  id: string;
  project_id: string | null;
  event: string;
  level: string;
  phase: string | null;
  message: string | null;
  error_type: string | null;
  details: Record<string, unknown>;
  created_at: string;
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_note: string | null;
  repeat_count: number;
  last_seen_at: string | null;
}

export interface ErrorReportResponse {
  window_hours: number;
  total_events: number;
  total_errors: number;
  open_errors: number;
  error_rate: number;
  top_error_types: TopErrorEntry[];
  top_error_events: TopEventEntry[];
  errors_by_project: ProjectErrorEntry[];
  hourly_trend: HourlyTrendEntry[];
  recent_errors: RecentError[];
  unresolved_only: boolean;
  generated_at: string;
}

export async function fetchSystemHealth(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<SystemHealthResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/system-health`, opts);
}

export async function fetchTrafficMetrics(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<TrafficResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/traffic`, opts);
}

export async function fetchErrorReport(
  teamId: string,
  opts: AdminConsoleApiOptions & { hours?: number; limit?: number; unresolvedOnly?: boolean },
): Promise<ErrorReportResponse> {
  const params = new URLSearchParams();
  if (opts.hours != null) params.set('hours', String(opts.hours));
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.unresolvedOnly) params.set('unresolved_only', 'true');
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/error-report${query}`, opts);
}

export async function resolvePipelineEvent(
  teamId: string,
  eventId: string,
  opts: AdminConsoleApiOptions & { note?: string },
): Promise<{ ok: true; event: Record<string, unknown> | null }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/error-report/${encodeURIComponent(eventId)}/resolve`,
    opts,
    { method: 'PATCH', body: JSON.stringify({ note: opts.note ?? '' }) },
  );
}

export async function reopenPipelineEvent(
  teamId: string,
  eventId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ ok: true; event: Record<string, unknown> | null }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/error-report/${encodeURIComponent(eventId)}/reopen`,
    opts,
    { method: 'PATCH', body: JSON.stringify({}) },
  );
}

export async function annotatePipelineEvent(
  teamId: string,
  eventId: string,
  opts: AdminConsoleApiOptions & { note: string },
): Promise<{ ok: true; event: Record<string, unknown> | null }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/error-report/${encodeURIComponent(eventId)}/note`,
    opts,
    { method: 'PATCH', body: JSON.stringify({ note: opts.note }) },
  );
}

export interface DiagnosticLinkResponse {
  ok: true;
  report_id: string | null;
  token: string;
  link_url: string;
  expires_at: string;
  occurrence_count: number;
}

export async function generateDiagnosticLink(
  teamId: string,
  eventId: string,
  opts: AdminConsoleApiOptions & { expiresDays?: number },
): Promise<DiagnosticLinkResponse> {
  const body = opts.expiresDays != null ? { expires_days: opts.expiresDays } : {};
  return request(
    `/api/team/${encodeURIComponent(teamId)}/error-report/${encodeURIComponent(eventId)}/diagnostic-link`,
    opts,
    { method: 'POST', body: JSON.stringify(body) },
  );
}

export async function revokeDiagnosticLink(
  teamId: string,
  reportId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ ok: true; report_id: string; status: string }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/error-report/diagnostic-link/${encodeURIComponent(reportId)}/revoke`,
    opts,
    { method: 'PATCH', body: JSON.stringify({}) },
  );
}

// ---------------------------------------------------------------------------
// Observability Hub — log explorer, health score, anomalies, diagnostics,
// audit log, cost recommendations, client errors
// ---------------------------------------------------------------------------

export interface LogEntry {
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
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_note: string | null;
  repeat_count: number;
  last_seen_at: string | null;
  dedup_key: string | null;
}

export interface LogExplorerResponse {
  logs: LogEntry[];
  limit: number;
  offset: number;
  window_hours: number;
  facets: {
    events: string[];
    levels: string[];
  };
  generated_at: string;
}

export async function fetchLogExplorer(
  teamId: string,
  opts: AdminConsoleApiOptions & {
    hours?: number;
    level?: string;
    event?: string;
    projectId?: string;
    search?: string;
    limit?: number;
    offset?: number;
  },
): Promise<LogExplorerResponse> {
  const params = new URLSearchParams();
  if (opts.hours != null) params.set('hours', String(opts.hours));
  if (opts.level) params.set('level', opts.level);
  if (opts.event) params.set('event', opts.event);
  if (opts.projectId) params.set('project_id', opts.projectId);
  if (opts.search) params.set('search', opts.search);
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/log-explorer${query}`, opts);
}

export interface HealthScoreBreakdown {
  score: number;
  weight: number;
  weighted: number;
}

export interface HealthScoreResponse {
  health: {
    score: number;
    grade: string;
    breakdown: Record<string, HealthScoreBreakdown>;
  };
  generated_at: string;
}

export async function fetchHealthScore(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<HealthScoreResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/health-score`, opts);
}

export interface AnomalyEntry {
  anomaly_type: string;
  severity: string;
  title: string;
  description: string;
  metric_name: string;
  current_value: number;
  expected_value: number;
  deviation_sigma: number;
  detected_at: string;
  context: Record<string, unknown>;
}

export interface AnomaliesResponse {
  anomalies: AnomalyEntry[];
  scanned_at: string;
}

export async function fetchAnomalies(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<AnomaliesResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/anomalies`, opts);
}

export interface AuditLogEntry {
  id: string;
  actor_email: string;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  team_id: string | null;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface AuditLogResponse {
  audit_entries: AuditLogEntry[];
  limit: number;
  offset: number;
  window_hours: number;
  generated_at: string;
}

export async function fetchAuditLog(
  teamId: string,
  opts: AdminConsoleApiOptions & {
    hours?: number;
    actor?: string;
    action?: string;
    resourceType?: string;
    limit?: number;
    offset?: number;
  },
): Promise<AuditLogResponse> {
  const params = new URLSearchParams();
  if (opts.hours != null) params.set('hours', String(opts.hours));
  if (opts.actor) params.set('actor', opts.actor);
  if (opts.action) params.set('action', opts.action);
  if (opts.resourceType) params.set('resource_type', opts.resourceType);
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/audit-log${query}`, opts);
}

export interface CostRecommendation {
  id: string;
  category: string;
  severity: string;
  title: string;
  description: string;
  estimated_savings_usd: number;
  action: string;
}

export interface CostRecommendationsResponse {
  recommendations: CostRecommendation[];
  generated_at: string;
}

export async function fetchCostRecommendations(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<CostRecommendationsResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/cost-recommendations`, opts);
}

export interface DiagnosticsResponse {
  generated_at: string;
  team_id: string;
  health_score: Record<string, unknown>;
  recent_errors: Record<string, unknown>[];
  error_count_1h: number;
  traffic: Record<string, unknown>;
  workers: Record<string, unknown>[];
  active_alerts: Record<string, unknown>[];
}

export async function fetchDiagnostics(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<DiagnosticsResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/diagnostics`, opts);
}

export interface ClientError {
  id: string;
  error_message: string;
  error_stack: string | null;
  component_stack: string | null;
  url: string | null;
  user_agent: string | null;
  user_id: string | null;
  session_id: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ClientErrorsResponse {
  errors: ClientError[];
  top_messages: { message: string; count: number }[];
  limit: number;
  offset: number;
  window_hours: number;
  generated_at: string;
}

export async function fetchClientErrors(
  teamId: string,
  opts: AdminConsoleApiOptions & { hours?: number; limit?: number; offset?: number },
): Promise<ClientErrorsResponse> {
  const params = new URLSearchParams();
  if (opts.hours != null) params.set('hours', String(opts.hours));
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/client-errors${query}`, opts);
}

export interface AgentRunRow {
  id: string;
  project_id: string | null;
  job_key: string | null;
  run_id: string | null;
  correlation_id: string | null;
  agent_name: string;
  agent_role: string | null;
  provider: string | null;
  model: string | null;
  prompt_version_hash: string;
  prompt_chars: number;
  response_chars: number;
  beat_id: string | null;
  frame_id: string | null;
  phase: string | null;
  creative_freedom_tier: string | null;
  parse_success: boolean | null;
  parse_success_rate: number | null;
  self_check_score: number | null;
  status: string;
  error_type: string | null;
  error_message: string | null;
  latency_ms: number | null;
  token_usage: Record<string, unknown> | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
  completed_at: string | null;
}

export interface AgentRunsResponse {
  agent_runs: AgentRunRow[];
  summary: {
    total: number;
    failed: number;
    parse_success: number;
    agents: string[];
  };
  limit: number;
  offset: number;
  window_hours: number;
  generated_at: string;
}

export async function fetchAgentRuns(
  teamId: string,
  opts: AdminConsoleApiOptions & { hours?: number; projectId?: string; agentName?: string; status?: string; limit?: number; offset?: number },
): Promise<AgentRunsResponse> {
  const params = new URLSearchParams();
  if (opts.hours != null) params.set('hours', String(opts.hours));
  if (opts.projectId) params.set('project_id', opts.projectId);
  if (opts.agentName) params.set('agent_name', opts.agentName);
  if (opts.status) params.set('status', opts.status);
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/agent-runs${query}`, opts);
}

export interface ApiCallLogRow {
  id: string;
  project_id: string | null;
  job_key: string | null;
  run_id: string | null;
  correlation_id: string | null;
  provider: string;
  api_name: string | null;
  method: string | null;
  endpoint: string | null;
  status_code: number | null;
  success: boolean;
  latency_ms: number | null;
  request_id: string | null;
  error_type: string | null;
  error_message: string | null;
  raw_payload_captured: boolean;
  metadata: Record<string, unknown> | null;
  expires_at: string;
  created_at: string;
}

export interface ApiCallLogsResponse {
  api_call_logs: ApiCallLogRow[];
  summary: {
    total: number;
    failed: number;
    raw_payloads: number;
    providers: Record<string, number>;
  };
  limit: number;
  offset: number;
  window_hours: number;
  payloads_included: boolean;
  generated_at: string;
}

export async function fetchApiCallLogs(
  teamId: string,
  opts: AdminConsoleApiOptions & { hours?: number; projectId?: string; provider?: string; success?: boolean; includePayloads?: boolean; limit?: number; offset?: number },
): Promise<ApiCallLogsResponse> {
  const params = new URLSearchParams();
  if (opts.hours != null) params.set('hours', String(opts.hours));
  if (opts.projectId) params.set('project_id', opts.projectId);
  if (opts.provider) params.set('provider', opts.provider);
  if (opts.success != null) params.set('success', String(opts.success));
  if (opts.includePayloads) params.set('include_payloads', 'true');
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/api-call-logs${query}`, opts);
}

export interface BetaObservabilityProject {
  id: string;
  name: string | null;
  owner_user_id: string | null;
  owner_email?: string | null;
  status: string | null;
  updated_at: string | null;
  beta_observability_enabled: boolean;
  beta_observability_active: boolean;
  beta_observability_granted_at: string | null;
  beta_observability_expires_at: string | null;
  beta_observability_granted_by: string | null;
}

export async function fetchBetaObservabilityProjects(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number },
): Promise<{ projects: BetaObservabilityProject[]; enabled_count: number; generated_at: string }> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/observability/beta-projects${query}`, opts);
}

export async function grantBetaObservability(
  teamId: string,
  projectId: string,
  opts: AdminConsoleApiOptions & { days?: number },
): Promise<Record<string, unknown>> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/observability/beta-projects/${encodeURIComponent(projectId)}/grant`,
    opts,
    { method: 'POST', body: JSON.stringify({ days: opts.days ?? 30 }) },
  );
}

export async function revokeBetaObservability(
  teamId: string,
  projectId: string,
  opts: AdminConsoleApiOptions,
): Promise<Record<string, unknown>> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/observability/beta-projects/${encodeURIComponent(projectId)}/grant`,
    opts,
    { method: 'DELETE' },
  );
}

export async function reportClientError(error: {
  error_message: string;
  error_stack?: string;
  component_stack?: string;
  url?: string;
  user_id?: string;
  session_id?: string;
  metadata?: Record<string, unknown>;
}): Promise<void> {
  try {
    const baseUrl = import.meta.env.VITE_API_URL || '';
    await fetch(`${baseUrl}/api/client-errors`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(error),
    });
  } catch {
    // Fire-and-forget: never block the UI on error reporting.
  }
}


// ---------------------------------------------------------------------------
// Admin Console v2 — Operations Log, Agent API, Costs, Staff, Members,
// Worker Fleet, Deployments, News Posts v2
// ---------------------------------------------------------------------------

export interface OperationsLogEntry {
  id: string;
  timestamp: string;
  project_id: string | null;
  type: 'job' | 'event' | 'worker' | 'system' | 'deployment' | 'user';
  level: 'info' | 'warning' | 'error' | 'critical';
  worker: string | null;
  message: string;
  details: Record<string, unknown>;
}

export interface OperationsLogResponse {
  entries: OperationsLogEntry[];
  total: number;
  limit: number;
  offset: number;
  filters: Record<string, string | null>;
  generated_at: string;
}

export async function fetchOperationsLog(
  teamId: string,
  opts: AdminConsoleApiOptions & {
    projectId?: string;
    level?: string;
    type?: string;
    worker?: string;
    search?: string;
    since?: string;
    until?: string;
    limit?: number;
    offset?: number;
  },
): Promise<OperationsLogResponse> {
  const params = new URLSearchParams();
  if (opts.projectId) params.set('project_id', opts.projectId);
  if (opts.level) params.set('level', opts.level);
  if (opts.type) params.set('type', opts.type);
  if (opts.worker) params.set('worker', opts.worker);
  if (opts.search) params.set('search', opts.search);
  if (opts.since) params.set('since', opts.since);
  if (opts.until) params.set('until', opts.until);
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/operations/log${query}`, opts);
}

export interface AgentQueryResult {
  table: string;
  id: string;
  project_id: string | null;
  project_name: string | null;
  timestamp: string;
  title: string;
  status: string;
  level?: string;
  summary: string;
  data: Record<string, unknown>;
}

export interface AgentQueryResponse {
  results: AgentQueryResult[] | null;
  grouped: Record<string, AgentQueryResult[]> | null;
  count: number;
  query: string;
  tables: string[];
  filters: Record<string, unknown>;
  generated_at: string;
}

export async function agentQuery(
  teamId: string,
  opts: AdminConsoleApiOptions & {
    query?: string;
    tables?: string[];
    filters?: Record<string, unknown>;
    limit?: number;
    groupBy?: string;
  },
): Promise<AgentQueryResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/agent/query`, opts, {
    method: 'POST',
    body: JSON.stringify({
      query: opts.query || '',
      tables: opts.tables || ['jobs', 'events', 'workers', 'projects'],
      filters: opts.filters || {},
      limit: opts.limit || 50,
      group_by: opts.groupBy || null,
    }),
  });
}

export interface CostSourceBreakdown {
  source: string;
  calls: number;
  cost: number;
}

export interface CostModelBreakdown {
  provider: string;
  model: string;
  source: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  avg_cost: number;
  total: number;
}

export interface CostProjectEntry {
  project_id: string;
  project_name?: string | null;
  jobs: number;
  replicate: number;
  xai: number;
  elevenlabs: number;
  infra: number;
  total: number;
  input_tokens?: number;
  media_generation_calls?: number;
  image_generations?: number;
  video_generations?: number;
  onboarding_bytes?: number;
  source_text_bytes?: number;
  warning_events?: number;
  error_events?: number;
}

export interface MechanicalProjectEntry {
  project_id: string;
  project_name: string;
  status: string;
  owner_email: string | null;
  cost: {
    external_api: number;
    infra: number;
    total: number;
    replicate: number;
    xai: number;
    elevenlabs: number;
    openai: number;
    google: number;
    other: number;
  };
  usage: {
    api_calls: number;
    llm_calls: number;
    media_generation_calls: number;
    image_generations: number;
    video_generations: number;
    input_tokens: number;
    output_tokens: number;
    reasoning_tokens: number;
    cached_tokens: number;
    observed_input_chars: number;
    request_messages: number;
    media_prompt_chars: number;
    reference_images: number;
    video_duration_seconds: number;
  };
  mechanics: {
    local_project_available: boolean;
    onboarding_bytes: number;
    onboarding_config_chars: number;
    onboarding_text_chars: number;
    source_file_count: number;
    source_text_bytes: number;
    source_text_chars: number;
    source_binary_bytes: number;
    creative_output_bytes: number;
    manifest_bytes: number;
    graph_bytes: number;
    manifest_frame_count: number;
    graph_frame_count: number;
    frame_prompt_packet_count: number;
    graph_node_count: number;
    cast_count: number;
    location_count: number;
    prop_count: number;
    reference_asset_count: number;
    composed_frame_count: number;
    video_asset_count: number;
    total_input_text_bytes: number;
    total_input_text_chars: number;
    estimated_input_tokens: number;
  };
  observability: {
    usage_jobs: number;
    failed_usage_jobs: number;
    pipeline_events: number;
    warning_events: number;
    error_events: number;
  };
  bars: {
    cost_percent: number;
    input_percent: number;
    observability_percent: number;
  };
}

export interface MechanicalTotals {
  project_count: number;
  local_project_count: number;
  external_api_cost: number;
  infra_cost: number;
  total_cost: number;
  api_calls: number;
  llm_calls: number;
  media_generation_calls: number;
  image_generations: number;
  video_generations: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  observed_input_chars: number;
  request_messages: number;
  media_prompt_chars: number;
  reference_images: number;
  video_duration_seconds: number;
  onboarding_bytes: number;
  onboarding_config_chars: number;
  onboarding_text_chars: number;
  source_file_count: number;
  source_text_bytes: number;
  source_text_chars: number;
  source_binary_bytes: number;
  total_input_text_bytes: number;
  total_input_text_chars: number;
  estimated_input_tokens: number;
  manifest_frame_count: number;
  graph_frame_count: number;
  frame_prompt_packet_count: number;
  composed_frame_count: number;
  video_asset_count: number;
  usage_jobs: number;
  failed_usage_jobs: number;
  pipeline_events: number;
  warning_events: number;
  error_events: number;
}

export interface CostsOverviewResponse {
  period: string;
  month_start: string;
  month_end: string;
  source_breakdown: CostSourceBreakdown[];
  model_breakdown: CostModelBreakdown[];
  project_costs: CostProjectEntry[];
  mechanical_totals: MechanicalTotals;
  mechanical_breakdown: MechanicalProjectEntry[];
  infra_by_service: Record<string, number>;
  totals: {
    external_api: number;
    billable_api?: number;
    platform_loss_api?: number;
    unattributed_api?: number;
    infra: number;
    project_attributed_infra?: number;
    unattributed_infra?: number;
    grand_total: number;
  };
  /** User-billable vs platform-loss (error-recovery redos) API spend. */
  charge_split?: {
    billable_usd: number;
    platform_loss_usd: number;
    unattributed_usd: number;
    note: string;
  };
  cost_reconciliation?: {
    project_attributed_infra: number;
    unattributed_infra: number;
    note: string;
  };
  generated_at: string;
}

export async function fetchCostsOverview(
  teamId: string,
  opts: AdminConsoleApiOptions & { period?: string },
): Promise<CostsOverviewResponse> {
  const params = new URLSearchParams();
  if (opts.period) params.set('period', opts.period);
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/costs/overview${query}`, opts);
}

export interface ProjectMechanicalResponse {
  period: string;
  month_start: string;
  month_end: string;
  totals: MechanicalTotals;
  projects: MechanicalProjectEntry[];
  generated_at: string;
}

export async function fetchProjectMechanicalBreakdown(
  teamId: string,
  opts: AdminConsoleApiOptions & { period?: string },
): Promise<ProjectMechanicalResponse> {
  const params = new URLSearchParams();
  if (opts.period) params.set('period', opts.period);
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/projects/mechanical${query}`, opts);
}

export interface StaffMember {
  id: string;
  email: string;
  role: string;
  permissions: string[];
  expires_at: string | null;
  granted_by_email: string;
  note: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface StaffAuditEntry {
  id: string;
  actor_email: string;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  team_id: string | null;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface StaffResponse {
  staff: StaffMember[];
  audit_log: StaffAuditEntry[];
  limit: number;
  offset: number;
}

export async function fetchStaff(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number },
): Promise<StaffResponse> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/staff${query}`, opts);
}

export interface ExternalMember {
  id: string;
  email: string;
  role: string;
  permissions: string[];
  expires_at: string | null;
  granted_by_email: string;
  note: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AccessRequest {
  id: string;
  requester_email: string;
  name: string | null;
  company: string | null;
  interest: string | null;
  source_role: string | null;
  status: string;
  created_at: string;
}

export interface ExternalMembersResponse {
  members: ExternalMember[];
  access_requests: AccessRequest[];
  limit: number;
  offset: number;
}

export async function fetchExternalMembers(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number; role?: string },
): Promise<ExternalMembersResponse> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  if (opts.role) params.set('role', opts.role);
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/members/external${query}`, opts);
}

export interface WorkerFleetWorker {
  worker_name: string;
  service_name: string;
  host_id: string | null;
  version: string | null;
  status: 'healthy' | 'warning' | 'error' | 'stale';
  breaker_state: string;
  error_rate_60s: number;
  avg_latency_ms: number;
  p99_latency_ms: number;
  concurrency_level: number;
  sensitivity_text: string | null;
  updated_at: string;
  is_stale: boolean;
}

export interface QueueJob {
  project_id: string | null;
  job_key: string;
  phase: number | null;
  progress: number | null;
  worker: string | null;
  updated_at: string;
}

export interface WorkerFleetResponse {
  workers: WorkerFleetWorker[];
  queue: {
    running: number;
    queued: number;
    stuck: number;
    running_jobs: QueueJob[];
  };
  generated_at: string;
}

export async function fetchWorkerFleet(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<WorkerFleetResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/worker-fleet`, opts);
}

export interface Deployment {
  id: string;
  service_name: string;
  version: string | null;
  commit_sha: string | null;
  deployed_by: string | null;
  status: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface DeploymentsResponse {
  deployments: Deployment[];
  limit: number;
  offset: number;
  generated_at: string;
}

export async function fetchDeployments(
  teamId: string,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number },
): Promise<DeploymentsResponse> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/deployments${query}`, opts);
}

// ---------------------------------------------------------------------------
// News Posts v2 — structured block editor
// ---------------------------------------------------------------------------

export interface NewsPostBlock {
  type: 'paragraph' | 'heading' | 'bullet' | 'embed';
  content: string;
  attrs?: Record<string, unknown>;
}

export interface NewsPostV2 {
  id: string;
  title: string;
  slug: string;
  eyebrow: string;
  summary: string;
  blocks: NewsPostBlock[];
  cover_image_url: string | null;
  status: 'draft' | 'published' | 'scheduled' | 'archived';
  featured: boolean;
  sort_order: number;
  published_at: string | null;
  created_by_email: string | null;
  created_at: string;
  updated_at: string;
}

export interface NewsPostsV2Response {
  posts: NewsPostV2[];
  limit: number;
  offset: number;
}

export async function fetchNewsPostsV2(
  teamId: string,
  opts: AdminConsoleApiOptions & { includeDrafts?: boolean; limit?: number; offset?: number },
): Promise<NewsPostsV2Response> {
  const params = new URLSearchParams();
  if (opts.includeDrafts != null) params.set('include_drafts', opts.includeDrafts ? 'true' : 'false');
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/news-posts${query}`, opts);
}

export async function createNewsPostV2(
  teamId: string,
  payload: {
    title: string;
    slug?: string;
    eyebrow?: string;
    summary?: string;
    blocks?: NewsPostBlock[];
    cover_image_url?: string | null;
    status?: string;
    featured?: boolean;
    sort_order?: number;
    published_at?: string | null;
  },
  opts: AdminConsoleApiOptions,
): Promise<{ post: NewsPostV2 }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/news-posts`, opts, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateNewsPostV2(
  teamId: string,
  postId: string,
  payload: Partial<NewsPostV2>,
  opts: AdminConsoleApiOptions,
): Promise<{ post: NewsPostV2 }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/news-posts/${encodeURIComponent(postId)}`, opts, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function deleteNewsPostV2(
  teamId: string,
  postId: string,
  opts: AdminConsoleApiOptions,
): Promise<{ ok: boolean; deleted: boolean }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/news-posts/${encodeURIComponent(postId)}`, opts, {
    method: 'DELETE',
  });
}

// ---- Financials (admin-only business model + projections) ----

export interface FinancialsUtilizationPoint {
  utilization: number;
  provider_cost: number;
  payment_processing_cost?: number;
  gross_margin_usd: number;
  gross_margin_pct: number;
}

export interface FinancialsTier {
  name: string;
  price: number;          // monthly subscription price
  markup: number;
  credit_price: number;   // tier $/credit (the subscription discount)
  bundle_credits: number; // monthly included-credit bundle
  job_margin: { margin_pct: number; credits_charged: number; revenue_usd: number; base_cost_usd: number; markup: number; credit_price: number };
  per_user: { provider_cost: number; payment_processing_cost?: number; infra_cost: number; total_cost: number; revenue: number; gross_margin_usd: number; gross_margin_pct: number };
  utilization_sensitivity: FinancialsUtilizationPoint[];
}

export interface FinancialsModelCredit {
  raw_usd: number;
  credits: number;
  payg_price_usd: number;
  pro_price_usd: number;
}

export interface FinancialsSummary {
  usd_per_credit_payg: number;
  credit_cost_basis: number;
  representative_job_cost: { frames: number; cast_location: number; video: number; llm: number; total: number; credits: number };
  tiers: Record<string, FinancialsTier>;
  model_credit_costs: Record<string, FinancialsModelCredit>;
  credit_packs: Record<string, {
    price: number;
    credits: number;
    modeled_payment_fee_usd?: number;
    contribution_margin_pct?: number;
    subscriber_quotes?: Record<string, {
      pricing_tier_id: string;
      base_credits: number;
      credits: number;
      subscriber_discount_pct: number;
      effective_price_per_credit_usd: number;
      provider_margin_pct: number;
      contribution_margin_pct: number;
    }>;
  }>;
  payment_processing: { domestic_card_rate: number; fixed_fee: number; payg_modeled_charge_usd: number };
  infra: { railway_compute_monthly: number; fixed_monthly: number; variable_per_user: number };
  assumptions: Record<string, unknown>;
  projection: Array<Record<string, number>>;
}

export interface FinancialsBaseline {
  monthly_provider_cost_usd: number;
  monthly_usage_units: number;
  monthly_jobs: number;
  months_active: number;
  first: string;
  last: string;
}

export interface FinancialsResponse {
  summary: FinancialsSummary;
  baseline: FinancialsBaseline | null;
  generated_at: string;
}

export async function fetchFinancials(teamId: string, opts: AdminConsoleApiOptions): Promise<FinancialsResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/financials`, opts);
}

export async function downloadFinancialsXlsx(teamId: string, opts: AdminConsoleApiOptions): Promise<void> {
  const res = await fetch(`/api/team/${encodeURIComponent(teamId)}/financials/export.xlsx`, {
    headers: { Authorization: `Bearer ${opts.accessToken}` },
    signal: opts.signal,
  });
  if (!res.ok) throw new Error(`Export failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'morpheus_wire_financials.xlsx';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// ── Credit / token allowances (admin-only) ─────────────────────────────

export interface UserAllowance {
  user_id: string;
  email: string | null;
  balance_credits: number;
  lifetime_purchased: number;
  lifetime_spent: number;
  lifetime_granted: number;
  tier_id: string | null;
  last_sign_in_at: string | null;
  updated_at: string;
}

export interface AllowanceTransaction {
  id: string;
  user_id: string;
  kind: string;
  credits: number;
  balance_after: number;
  description: string | null;
  created_at: string;
}

export async function listAllowances(opts: AdminConsoleApiOptions): Promise<UserAllowance[]> {
  const payload = await request<{ allowances: UserAllowance[] }>('/api/admin/allowances', opts);
  return payload.allowances;
}

export async function listAllowanceTransactions(
  userId: string,
  opts: AdminConsoleApiOptions,
): Promise<AllowanceTransaction[]> {
  const payload = await request<{ transactions: AllowanceTransaction[] }>(
    `/api/admin/allowances/${encodeURIComponent(userId)}/transactions`,
    opts,
  );
  return payload.transactions;
}

export async function grantAllowance(
  params: { userId?: string; email?: string; credits: number; description?: string },
  opts: AdminConsoleApiOptions,
): Promise<{ ok: boolean; wallet: UserAllowance | null }> {
  return request('/api/admin/allowances/grant', opts, {
    method: 'POST',
    body: JSON.stringify({
      user_id: params.userId ?? null,
      email: params.email ?? null,
      credits: params.credits,
      description: params.description ?? null,
    }),
  });
}

// ---------------------------------------------------------------------------
// Project Debug View — stage-grouped recorded IO, debug settings, PDF report
// ---------------------------------------------------------------------------

export interface DebugStageSummary {
  index: number;
  key: string;
  label: string;
  status: 'pending' | 'active' | 'complete' | 'errored' | string;
  api_call_count: number;
  generation_count: number;
  failed_api_calls: number;
  process_count: number;
  agent_run_count: number;
  /** LLM token_usage rows attributed to this stage. */
  token_call_count?: number;
  /** Sum of input+output(+reasoning/cached) tokens for the stage. */
  token_count?: number;
  error_count: number;
  unresolved_error_count: number;
  asset_count: number;
  cost_usd: number;
  first_activity: string | null;
  last_activity: string | null;
}

export interface DebugSettings {
  debug_retention: boolean;
  raw_capture: boolean;
  raw_capture_expires_at: string | null;
  improvement_capture_active: boolean;
  improvement_capture_eligible: boolean;
  improvement_capture_source: 'beta_onboarding' | 'profile' | 'admin_suppression' | null;
  improvement_capture_updated_at: string | null;
  improvement_sample_count: number;
  improvement_retention_days: number;
  staff_can_enable: false;
}

export interface DebugProjectRow {
  id: string;
  ulid: string | null;
  name: string;
  description: string | null;
  owner_user_id: string | null;
  owner_email: string | null;
  status: string;
  progress: number;
  current_gate: string | null;
  cover_image_url: string | null;
  created_at: string;
  updated_at: string;
  beta_observability_enabled?: boolean;
  debug_retention?: boolean;
}

export interface DebugJobRow {
  id: string;
  job_key: string;
  status: string;
  target_phase: number | null;
  active_phase: number | null;
  progress: number | null;
  message: string | null;
  worker_name: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface DebugEventRow {
  id: string;
  job_key: string | null;
  phase: string | number | null;
  stage?: string | null;
  event: string;
  level: string;
  kind?: string | null;
  item_id?: string | null;
  message: string | null;
  error_type: string | null;
  details?: Record<string, unknown> | null;
  resolved_at: string | null;
  resolved_by?: string | null;
  resolution_note?: string | null;
  repeat_count: number | null;
  last_seen_at?: string | null;
  created_at: string;
}

export interface ProjectDebugOverview {
  project: DebugProjectRow;
  stages: DebugStageSummary[];
  active_phase: number | null;
  jobs: DebugJobRow[];
  recent_errors: DebugEventRow[];
  settings: DebugSettings;
  workflow: {
    runs: Record<string, unknown>[];
    stages: Record<string, unknown>[];
    commits: Record<string, unknown>[];
    anomalies: Record<string, unknown>[];
    contracts: Array<{
      phase: number;
      key: string;
      version: string;
      label: string;
      contract_hash: string;
      transactional: boolean;
      requires_native_3d: boolean;
      prior_frame_conditioning: boolean;
    }>;
  };
  totals: {
    cost_usd: number;
    token_count?: number;
    token_calls?: number;
    unattributed_cost_usd?: number;
    provider_reported_cost_calls?: number;
    estimated_cost_calls?: number;
    unpriced_cost_calls?: number;
    api_calls: number;
    failed_api_calls: number;
    generations: number;
    events: number;
    unresolved_errors: number;
    assets: number;
    io_rows_truncated: boolean;
  };
  generated_at: string;
}

export interface LedgerInputAsset {
  position: number;
  label: string;
  kind: string;
  dropped: boolean;
  source: string;
  logical_path: string | null;
  thumb_url: string | null;
  url: string | null;
}

export interface LedgerRow {
  id: string;
  created_at: string;
  provider: string;
  api_name: string | null;
  model: string | null;
  handler: string | null;
  generation_stage: string | null;
  job_key: string | null;
  correlation_id: string | null;
  status_code: number | null;
  success: boolean;
  latency_ms: number | null;
  error_type: string | null;
  error_message: string | null;
  prompt_text: string | null;
  inputs: LedgerInputAsset[];
  output_asset_path: string | null;
  output_logical_path: string | null;
  output_thumb_url: string | null;
  output_url: string | null;
  raw_payload_captured: boolean;
  request_payload?: Record<string, unknown> | null;
  response_payload?: Record<string, unknown> | null;
}

export interface DebugProcessRow {
  kind: 'usage_job' | 'agent_run' | 'token_usage';
  id: string;
  label: string | null;
  handler: string | null;
  provider?: string | null;
  model?: string | null;
  frame_id?: string | null;
  beat_id?: string | null;
  asset_id?: string | null;
  status: string | null;
  error_type?: string | null;
  error_message?: string | null;
  duration_ms?: number | null;
  latency_ms?: number | null;
  prompt_chars?: number | null;
  response_chars?: number | null;
  parse_success?: boolean | null;
  parse_success_rate?: number | null;
  self_check_score?: number | null;
  prompt_version_hash?: string | null;
  token_usage?: Record<string, unknown> | null;
  metadata?: Record<string, unknown> | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  reasoning_tokens?: number | null;
  cached_input_tokens?: number | null;
  total_tokens?: number | null;
  cost_usd?: number | null;
  estimated_cost_usd?: number | null;
  provider_reported_cost_usd?: number | null;
  cost_source?: 'provider_reported' | 'rate_card_estimate' | 'unavailable' | string;
  created_at: string;
}

export interface DebugIoRow {
  id: string;
  job_key: string | null;
  run_id: string | null;
  correlation_id: string | null;
  provider: string;
  api_name: string | null;
  method: string | null;
  endpoint: string | null;
  status_code: number | null;
  success: boolean;
  latency_ms: number | null;
  request_id: string | null;
  error_type: string | null;
  error_message: string | null;
  raw_payload_captured: boolean;
  created_at: string;
  request_payload?: Record<string, unknown> | null;
  response_payload?: Record<string, unknown> | null;
}

/** Role tags from admin project_debug classify_debug_media_asset. */
export type DebugMediaRole =
  | 'build_up'
  | 'photo_grid'
  | 'variant'
  | 'cast'
  | 'prop'
  | 'other';

export interface DebugAssetRow {
  id: string;
  logical_path: string;
  asset_kind: string;
  file_name: string;
  content_type: string | null;
  byte_size: number | null;
  created_at: string;
  updated_at: string;
  url: string | null;
  thumb_url: string | null;
  /** Studio-parity role for Phase-4 location media browser. */
  media_role?: DebugMediaRole | string;
  display_label?: string | null;
  entity_id?: string | null;
  cell_key?: string | null;
}

export interface DebugMediaSummary {
  total: number;
  build_up: number;
  photo_grid: number;
  variant: number;
  cast: number;
  prop: number;
  other: number;
}

export interface DebugFrameRow {
  frame_id: string;
  image_path: string | null;
  image_url: string | null;
  image_thumb_url: string | null;
  video_path: string | null;
  video_url: string | null;
  agent_run_count: number;
  failed_agent_runs: number;
  generation: {
    api_call_id: string | null;
    model: string | null;
    success: boolean;
    latency_ms: number | null;
    error_type: string | null;
    prompt_recorded: boolean;
    created_at: string | null;
  } | null;
  created_at: string | null;
}

export interface ProjectDebugStageDetail {
  stage: {
    index: number;
    key: string;
    label: string;
    cost_usd?: number;
    token_count?: number;
    token_call_count?: number;
  };
  ledger: LedgerRow[];
  processes: DebugProcessRow[];
  frames: DebugFrameRow[] | null;
  io: { rows: DebugIoRow[]; total: number; limit: number; offset: number };
  assets: DebugAssetRow[];
  /** Role counts for media browser filters (Phase 4 location/cast/prop). */
  media_summary?: DebugMediaSummary | null;
  events: DebugEventRow[];
  graph: {
    snapshots: Record<string, unknown>[];
    recent_ops: Record<string, unknown>[];
  } | null;
  workflow: {
    stages: Record<string, unknown>[];
    commits: Record<string, unknown>[];
    anomalies: Record<string, unknown>[];
    contract: { key: string; version: string; contract_hash: string };
  };
  payloads_included: boolean;
  generated_at: string;
}

export async function fetchProjectDebug(
  teamId: string,
  projectId: string,
  opts: AdminConsoleApiOptions,
): Promise<ProjectDebugOverview> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/admin/projects/${encodeURIComponent(projectId)}/debug`,
    opts,
  );
}

export async function fetchProjectDebugStage(
  teamId: string,
  projectId: string,
  stage: number,
  opts: AdminConsoleApiOptions & { limit?: number; offset?: number },
): Promise<ProjectDebugStageDetail> {
  const params = new URLSearchParams();
  if (opts.limit != null) params.set('limit', String(opts.limit));
  if (opts.offset != null) params.set('offset', String(opts.offset));
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(
    `/api/team/${encodeURIComponent(teamId)}/admin/projects/${encodeURIComponent(projectId)}/debug/stage/${stage}${query}`,
    opts,
  );
}

export async function updateProjectDebugSettings(
  teamId: string,
  projectId: string,
  payload: { suppress_capture?: boolean; purge_improvement_samples?: boolean },
  opts: AdminConsoleApiOptions,
): Promise<{ settings: DebugSettings; project_id: string }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/admin/projects/${encodeURIComponent(projectId)}/debug-settings`,
    opts,
    { method: 'PATCH', body: JSON.stringify(payload) },
  );
}

export async function fetchProjectDebugMediaUrls(
  teamId: string,
  projectId: string,
  paths: string[],
  opts: AdminConsoleApiOptions,
): Promise<{ urls: Record<string, { url: string; thumb_url: string }> }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/admin/projects/${encodeURIComponent(projectId)}/debug/media-urls`,
    opts,
    { method: 'POST', body: JSON.stringify({ paths }) },
  );
}

export interface ProjectReportResponse {
  report: Record<string, unknown>;
  download_url: string | null;
  expires_in: number | null;
  pdf_size_bytes: number;
}

export async function generateProjectReport(
  teamId: string,
  projectId: string,
  opts: AdminConsoleApiOptions & { embedImages?: boolean },
): Promise<ProjectReportResponse> {
  const params = new URLSearchParams();
  if (opts.embedImages === false) params.set('embed_images', 'false');
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(
    `/api/team/${encodeURIComponent(teamId)}/admin/projects/${encodeURIComponent(projectId)}/report${query}`,
    opts,
    { method: 'POST' },
  );
}

// ---------------------------------------------------------------------------
// Finance — margins + CSV exports
// ---------------------------------------------------------------------------

export interface MarginDay {
  day: string;
  revenue_usd: number;
  orders: number;
  api_cost_usd: number;
  infra_cost_usd: number;
  margin_usd: number;
  margin_pct: number | null;
}

export interface FinanceMarginsResponse {
  from: string;
  to: string;
  daily: MarginDay[];
  totals: {
    revenue_usd: number;
    orders: number;
    api_cost_usd: number;
    infra_cost_usd: number;
    margin_usd: number;
    margin_pct: number | null;
  };
  projects: {
    project_id: string;
    jobs_count: number;
    total_tokens: number;
    api_cost_usd: number;
  }[];
  generated_at: string;
}

export async function fetchFinanceMargins(
  teamId: string,
  opts: AdminConsoleApiOptions & { from?: string; to?: string },
): Promise<FinanceMarginsResponse> {
  const params = new URLSearchParams();
  if (opts.from) params.set('from', opts.from);
  if (opts.to) params.set('to', opts.to);
  const query = params.toString() ? `?${params.toString()}` : '';
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/finance/margins${query}`, opts);
}

export type FinanceReportKind = 'costs' | 'revenue' | 'margins' | 'usage';

export interface ChargeRateView {
  id: string;
  slot: string;
  rateKind: string;
  unit: string;
  usdPerCredit: number | null;
  markup: number | null;
  creditsPerUnit: number | null;
  minCredits: number;
  rounding: string;
  belowCostAck: boolean;
  status: string;
  reason: string;
  source: string;
  effectiveAt?: string;
  createdByEmail?: string;
}

export interface ChargeRatesResponse {
  slots: { slot: string; label: string; unit: string; rate: ChargeRateView }[];
  floors: Record<
    string,
    {
      tierId: string;
      floorCredits: number;
      source: string;
      id: string;
      reason: string;
      effectiveAt?: string;
    }
  >;
  rateKinds: string[];
  rounding: string[];
}

export async function fetchChargeRates(
  teamId: string,
  opts: AdminConsoleApiOptions,
): Promise<ChargeRatesResponse> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/rates`, opts);
}

export async function createChargeRate(
  teamId: string,
  body: Record<string, unknown>,
  opts: AdminConsoleApiOptions,
): Promise<{ rate: ChargeRateView; status: string }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/rates`, opts, {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export async function activateChargeRate(
  teamId: string,
  rateId: string,
  body: Record<string, unknown>,
  opts: AdminConsoleApiOptions,
): Promise<{ rate: ChargeRateView; status: string }> {
  return request(
    `/api/team/${encodeURIComponent(teamId)}/admin/rates/${encodeURIComponent(rateId)}/activate`,
    opts,
    { method: 'POST', body: JSON.stringify(body) },
  );
}

export async function setOverdraftFloor(
  teamId: string,
  body: Record<string, unknown>,
  opts: AdminConsoleApiOptions,
): Promise<{ floor: Record<string, unknown> }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/rates/floors`, opts, {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export async function previewChargeRate(
  teamId: string,
  body: Record<string, unknown>,
  opts: AdminConsoleApiOptions,
): Promise<{ samples: { usd: number; currentCredits: number; proposedCredits: number }[] }> {
  return request(`/api/team/${encodeURIComponent(teamId)}/admin/rates/preview`, opts, {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export async function downloadFinanceCsv(
  teamId: string,
  report: FinanceReportKind,
  opts: AdminConsoleApiOptions & { from?: string; to?: string },
): Promise<void> {
  const params = new URLSearchParams({ report });
  if (opts.from) params.set('from', opts.from);
  if (opts.to) params.set('to', opts.to);
  const res = await fetch(
    `/api/team/${encodeURIComponent(teamId)}/admin/finance/export?${params.toString()}`,
    { headers: { Authorization: `Bearer ${opts.accessToken}` }, signal: opts.signal },
  );
  if (!res.ok) throw new Error(`Finance export failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `finance-${report}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
