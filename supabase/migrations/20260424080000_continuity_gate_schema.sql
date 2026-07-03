-- Adds the schema the continuity-halt + preflight gate modules expect.
-- Two concrete symptoms this closes on production:
--
--   1. `ERROR: column screenwire_projects.continuity_score does not exist`
--      — read path in workspace_api checks continuity_score to decide
--      whether Phase 3 can proceed. The column was referenced from code
--      and docs but the DDL never shipped.
--
--   2. Alert inserts against `screenwire_usage_alerts` with alert_kind
--      in ('continuity_halt', 'continuity_score_below_threshold',
--      'preflight_estimate') fail the existing CHECK constraint because
--      the initial admin console usage migration only allowed quota /
--      cost / failed-job kinds. Widen the CHECK to accept the pipeline-
--      gate kinds too (plus a couple that graph.preflight_gate and
--      graph.continuity_quarantine write).

alter table public.screenwire_projects
    add column if not exists continuity_score numeric(6,4);

-- Sparse index so queries "show me projects under the score floor" stay
-- fast without weighing down inserts for the vast majority of rows that
-- never see a score (the column is populated only after Phase 2C).
create index if not exists idx_screenwire_projects_continuity_score
    on public.screenwire_projects (continuity_score)
    where continuity_score is not null;

-- Recreate the CHECK with the pipeline-gate alert kinds added. Postgres
-- has no "alter check", so drop-by-search-then-add is the only portable
-- path. The existing column name is `screenwire_usage_alerts_alert_kind_check`
-- per the standard Postgres auto-name; if a hand-dropped version already
-- exists we simply skip.
do $$
declare
    existing_check text;
begin
    select conname into existing_check
    from pg_constraint
    where conrelid = 'public.screenwire_usage_alerts'::regclass
      and contype = 'c'
      and pg_get_constraintdef(oid) ilike '%alert_kind%in%';
    if existing_check is not null then
        execute format('alter table public.screenwire_usage_alerts drop constraint %I', existing_check);
    end if;
end$$;

alter table public.screenwire_usage_alerts
    add constraint screenwire_usage_alerts_alert_kind_check
    check (alert_kind in (
        'quota_warning',
        'quota_exceeded',
        'cost_spike',
        'failed_jobs_spike',
        'continuity_halt',
        'continuity_score_below_threshold',
        'preflight_estimate',
        'pipeline_stall'
    ));
