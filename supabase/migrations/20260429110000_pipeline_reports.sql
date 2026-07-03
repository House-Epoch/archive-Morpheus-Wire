-- Pipeline Reports table
-- Stores generated PDF audit reports for pipeline job completions.
-- Linked to projects so RLS can scope by team membership.

create table if not exists public.screenwire_pipeline_reports (
  id uuid primary key default gen_random_uuid(),
  project_id text not null references public.screenwire_projects(id) on delete cascade,
  job_key text not null,
  phase_completed integer,
  report_path text not null,            -- relative path within project dir or signed URL
  report_kind text not null default 'phase_translation_audit',
  findings_summary jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_screenwire_pipeline_reports_project on public.screenwire_pipeline_reports(project_id, created_at desc);
create index if not exists idx_screenwire_pipeline_reports_job on public.screenwire_pipeline_reports(project_id, job_key);

-- Enable RLS
alter table public.screenwire_pipeline_reports enable row level security;

-- Allow team members to read reports for projects they have access to.
-- The admin_console_api already enforces team membership before querying.
create policy "Team members can view pipeline reports"
  on public.screenwire_pipeline_reports
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.screenwire_projects sp
      join public.screenwire_team_members tm
        on sp.team_id = tm.team_id
      where sp.id = screenwire_pipeline_reports.project_id
        and tm.user_id = auth.uid()
    )
    or exists (
      select 1
      from public.screenwire_projects sp
      where sp.id = screenwire_pipeline_reports.project_id
        and sp.owner_user_id = auth.uid()
    )
  );

-- Allow service role / workers to insert reports
create policy "Service role can insert pipeline reports"
  on public.screenwire_pipeline_reports
  for insert
  to service_role
  with check (true);
