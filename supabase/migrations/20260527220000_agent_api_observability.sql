-- EO-AAR backend observability ledgers.
--
-- Adds agent-run strain gauges, API-call logging, beta opt-in project
-- controls, and a report-kind-aware pipeline report uniqueness constraint.

alter table if exists public.morpheuswire_pipeline_events
  add column if not exists agent_context jsonb not null default '{}'::jsonb;

comment on column public.morpheuswire_pipeline_events.agent_context is
  'Current AI agent context at event emission time: agent name, prompt hash, beat/frame, and attribution hints.';

create table if not exists public.morpheuswire_agent_runs (
  id uuid primary key default gen_random_uuid(),
  project_id text,
  team_id uuid references public.morpheuswire_teams(id) on delete set null,
  user_id uuid references auth.users(id) on delete set null,
  job_key text,
  run_id text,
  correlation_id text,
  agent_name text not null,
  agent_role text,
  provider text,
  model text,
  prompt_version_hash text not null,
  prompt_chars integer not null default 0,
  response_chars integer not null default 0,
  beat_id text,
  frame_id text,
  phase text,
  creative_freedom_tier text,
  parse_success boolean,
  parse_success_rate numeric,
  self_check_score numeric,
  status text not null default 'running',
  error_type text,
  error_message text,
  latency_ms integer,
  token_usage jsonb not null default '{}'::jsonb,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  completed_at timestamptz
);

create index if not exists idx_morpheuswire_agent_runs_project_created
  on public.morpheuswire_agent_runs(project_id, created_at desc);

create index if not exists idx_morpheuswire_agent_runs_agent_created
  on public.morpheuswire_agent_runs(agent_name, created_at desc);

create index if not exists idx_morpheuswire_agent_runs_correlation
  on public.morpheuswire_agent_runs(correlation_id, created_at desc)
  where correlation_id is not null;

create index if not exists idx_morpheuswire_agent_runs_prompt_hash
  on public.morpheuswire_agent_runs(prompt_version_hash, created_at desc);

alter table public.morpheuswire_agent_runs enable row level security;

drop policy if exists morpheuswire_agent_runs_service_role_all
  on public.morpheuswire_agent_runs;
create policy morpheuswire_agent_runs_service_role_all
  on public.morpheuswire_agent_runs
  for all
  to service_role
  using (true)
  with check (true);

drop policy if exists morpheuswire_agent_runs_team_member_select
  on public.morpheuswire_agent_runs;
create policy morpheuswire_agent_runs_team_member_select
  on public.morpheuswire_agent_runs
  for select
  to authenticated
  using (
    team_id is not null
    and exists (
      select 1
      from public.morpheuswire_team_members mtm
      where mtm.team_id = morpheuswire_agent_runs.team_id
        and mtm.user_id = auth.uid()
    )
  );

create table if not exists public.morpheuswire_api_call_logs (
  id uuid primary key default gen_random_uuid(),
  project_id text,
  team_id uuid references public.morpheuswire_teams(id) on delete set null,
  user_id uuid references auth.users(id) on delete set null,
  job_key text,
  run_id text,
  correlation_id text,
  provider text not null,
  api_name text,
  method text,
  endpoint text,
  status_code integer,
  success boolean not null default false,
  latency_ms integer,
  request_id text,
  request_payload_sanitized jsonb,
  response_payload_sanitized jsonb,
  error_type text,
  error_message text,
  raw_payload_captured boolean not null default false,
  metadata jsonb not null default '{}'::jsonb,
  expires_at timestamptz not null default (timezone('utc', now()) + interval '7 days'),
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_morpheuswire_api_call_logs_project_created
  on public.morpheuswire_api_call_logs(project_id, created_at desc);

create index if not exists idx_morpheuswire_api_call_logs_provider_created
  on public.morpheuswire_api_call_logs(provider, created_at desc);

create index if not exists idx_morpheuswire_api_call_logs_correlation
  on public.morpheuswire_api_call_logs(correlation_id, created_at desc)
  where correlation_id is not null;

create index if not exists idx_morpheuswire_api_call_logs_expires
  on public.morpheuswire_api_call_logs(expires_at);

alter table public.morpheuswire_api_call_logs enable row level security;

drop policy if exists morpheuswire_api_call_logs_service_role_all
  on public.morpheuswire_api_call_logs;
create policy morpheuswire_api_call_logs_service_role_all
  on public.morpheuswire_api_call_logs
  for all
  to service_role
  using (true)
  with check (true);

drop policy if exists morpheuswire_api_call_logs_team_member_select
  on public.morpheuswire_api_call_logs;
create policy morpheuswire_api_call_logs_team_member_select
  on public.morpheuswire_api_call_logs
  for select
  to authenticated
  using (
    team_id is not null
    and exists (
      select 1
      from public.morpheuswire_team_members mtm
      where mtm.team_id = morpheuswire_api_call_logs.team_id
        and mtm.user_id = auth.uid()
    )
  );

alter table if exists public.user_projects
  add column if not exists beta_observability_enabled boolean not null default false,
  add column if not exists beta_observability_granted_at timestamptz,
  add column if not exists beta_observability_expires_at timestamptz,
  add column if not exists beta_observability_granted_by uuid references auth.users(id) on delete set null;

alter table if exists public.morpheuswire_projects
  add column if not exists beta_observability_enabled boolean not null default false,
  add column if not exists beta_observability_granted_at timestamptz,
  add column if not exists beta_observability_expires_at timestamptz,
  add column if not exists beta_observability_granted_by uuid references auth.users(id) on delete set null;

create index if not exists idx_user_projects_beta_observability
  on public.user_projects(beta_observability_enabled, beta_observability_expires_at)
  where beta_observability_enabled = true;

create index if not exists idx_morpheuswire_projects_beta_observability
  on public.morpheuswire_projects(beta_observability_enabled, beta_observability_expires_at)
  where beta_observability_enabled = true;

comment on column public.user_projects.beta_observability_enabled is
  'Beta full-pipeline observability opt-in: enables verbose API/log capture and text-only pipeline output PDFs.';
comment on column public.morpheuswire_projects.beta_observability_enabled is
  'Beta full-pipeline observability opt-in mirror for persisted Morpheus Wire project rows.';

do $$
begin
  if exists (
    select 1
    from pg_constraint
    where conname = 'screenwire_pipeline_reports_project_job_key_unique'
      and conrelid = 'public.morpheuswire_pipeline_reports'::regclass
  ) then
    alter table public.morpheuswire_pipeline_reports
      drop constraint screenwire_pipeline_reports_project_job_key_unique;
  end if;
  if exists (
    select 1
    from pg_constraint
    where conname = 'morpheuswire_pipeline_reports_project_job_key_unique'
      and conrelid = 'public.morpheuswire_pipeline_reports'::regclass
  ) then
    alter table public.morpheuswire_pipeline_reports
      drop constraint morpheuswire_pipeline_reports_project_job_key_unique;
  end if;
end $$;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'morpheuswire_pipeline_reports_project_job_kind_unique'
      and conrelid = 'public.morpheuswire_pipeline_reports'::regclass
  ) then
    alter table public.morpheuswire_pipeline_reports
      add constraint morpheuswire_pipeline_reports_project_job_kind_unique
      unique (project_id, job_key, report_kind);
  end if;
end $$;

create index if not exists idx_morpheuswire_pipeline_reports_kind_created
  on public.morpheuswire_pipeline_reports(report_kind, created_at desc);

create or replace function public.purge_expired_morpheuswire_api_call_logs()
returns integer
language plpgsql
security definer
as $$
declare
  deleted_count integer;
begin
  delete from public.morpheuswire_api_call_logs
  where expires_at < timezone('utc', now());
  get diagnostics deleted_count = row_count;
  return deleted_count;
end;
$$;
