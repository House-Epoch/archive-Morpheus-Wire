-- Admin Console redesign — IO-recording data foundation (plan §3).
--
-- 1. Retention: api_call_logs default retention widens 7d → 90d, and projects
--    flagged `debug_retention = true` (default true while tuning) are excluded
--    from the purge entirely so their recorded IO survives for the Project
--    Debug View / exported debug reports.
-- 2. Stage attribution + generation ledger: dedicated columns for the pipeline
--    phase, the ordered input-image manifest (exactly as sent, in request
--    order), the final assembled prompt string as transmitted, and the output
--    asset path — linking image <-> prompt <-> IO row without joins through
--    jobs. Writers also mirror these into `metadata` for older deployments.

alter table if exists public.morpheuswire_api_call_logs
  alter column expires_at set default (timezone('utc', now()) + interval '90 days');

alter table if exists public.morpheuswire_api_call_logs
  add column if not exists phase text,
  add column if not exists input_assets jsonb,
  add column if not exists prompt_text text,
  add column if not exists output_asset_path text;

comment on column public.morpheuswire_api_call_logs.phase is
  'Pipeline phase attribution (e.g. phase_5_frames or bare index) so the admin Debug View can group IO by stage without joining jobs.';
comment on column public.morpheuswire_api_call_logs.input_assets is
  'Ordered input-image manifest exactly as sent to the provider: [{position, label, kind, sha256, source, dropped}].';
comment on column public.morpheuswire_api_call_logs.prompt_text is
  'Final assembled prompt string exactly as transmitted (not the template).';
comment on column public.morpheuswire_api_call_logs.output_asset_path is
  'Project-relative path of the asset produced by this call (links call -> project_assets.logical_path).';

create index if not exists idx_morpheuswire_api_call_logs_project_phase
  on public.morpheuswire_api_call_logs(project_id, phase, created_at desc)
  where phase is not null;

-- Per-project retention flag (default ON while tuning; flip off for GA).
alter table if exists public.user_projects
  add column if not exists debug_retention boolean not null default true;

alter table if exists public.morpheuswire_projects
  add column if not exists debug_retention boolean not null default true;

comment on column public.user_projects.debug_retention is
  'When true, morpheuswire_api_call_logs rows for this project are exempt from the expiry purge (admin debug/tuning retention).';

-- Raw IO capture defaults ON while tuning: beta_observability_enabled is the
-- per-project raw-capture switch the worker reads at job start. New projects
-- capture full sanitized request/response payloads by default, and existing
-- projects are backfilled (expiry cleared so the grant never lapses). Turn
-- individual projects off from the Debug View's "Raw capture" toggle.
alter table if exists public.user_projects
  alter column beta_observability_enabled set default true;

alter table if exists public.morpheuswire_projects
  alter column beta_observability_enabled set default true;

update public.user_projects
set beta_observability_enabled = true,
    beta_observability_granted_at = coalesce(beta_observability_granted_at, timezone('utc', now())),
    beta_observability_expires_at = null
where beta_observability_enabled = false
   or beta_observability_expires_at is not null;

update public.morpheuswire_projects
set beta_observability_enabled = true,
    beta_observability_granted_at = coalesce(beta_observability_granted_at, timezone('utc', now())),
    beta_observability_expires_at = null
where beta_observability_enabled = false
   or beta_observability_expires_at is not null;

-- Purge honors the retention flag: expired rows are kept while their owning
-- project (matched by user_projects.id — the text slug api_call_logs carries)
-- has debug_retention = true.
create or replace function public.purge_expired_morpheuswire_api_call_logs()
returns integer
language plpgsql
security definer
as $$
declare
  deleted_count integer;
begin
  delete from public.morpheuswire_api_call_logs l
  where l.expires_at < timezone('utc', now())
    and not exists (
      select 1
      from public.user_projects p
      where p.id = l.project_id
        and p.debug_retention = true
    );
  get diagnostics deleted_count = row_count;
  return deleted_count;
end;
$$;
