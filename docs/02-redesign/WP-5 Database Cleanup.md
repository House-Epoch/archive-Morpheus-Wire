---
aliases: [WP-5, database cleanup, drop legacy tables]
tags: [type/workpackage, area/data, project/morpheus-wire, status/planned]
updated: 2026-09-03
depends_on: "[[WP-2 Configuration and Schema Hygiene]] (CI database job), [[Durable State Migration]] (decides which dormant tables become durable homes)"
---
# WP-5 Database Cleanup

## Goal

Drop what nothing reads, make the RLS helpers query base tables, and keep the
two project tables in sync by trigger. Forward-only migrations, each idempotent.

## Pre-flight (read-only, run before writing the migration)

```sql
-- any policy still referencing a screenwire_* view?
select schemaname, tablename, policyname, qual from pg_policies where qual like '%screenwire_%';
-- grants on the compat views
select table_name, grantee, privilege_type from information_schema.role_table_grants
 where table_schema='public' and table_name like 'screenwire_%';
-- dormant tables really empty / unreferenced?
select relname, n_live_tup from pg_stat_user_tables
 where relname in ('morpheuswire_artifacts','morpheuswire_artifact_edges','morpheuswire_work_items',
 'morpheuswire_work_attempts','morpheuswire_invalidations','morpheuswire_stage_leases',
 'morpheuswire_pipeline_runs','morpheuswire_stage_runs','morpheuswire_workflow_anomalies',
 'morpheuswire_stage_commits','morpheuswire_graph_revisions','job_queue',
 'morpheuswire_charge_rates_v0_stub','screenwire_pipeline_phase_renumber_backup','projects','project_assets');
```
Also `grep -rn "public.projects\|\"projects\"\|from projects" persistence web workers core`
must return nothing but `user_projects`/`morpheuswire_projects` hits.

## Migration 1 — helpers on base tables (`…_rls_helpers_on_base_tables.sql`)

Replace the three SECURITY DEFINER helpers in place (same names, so the
storage policies that call `is_screenwire_project_member` keep working):

```sql
create or replace function public.is_screenwire_project_member(p_project_id text, p_user_id uuid)
returns boolean language sql stable security definer set search_path = public as $$
  select exists (
    select 1 from public.morpheuswire_projects p
    where p.id = p_project_id and p.owner_user_id = p_user_id
  ) or exists (
    select 1 from public.morpheuswire_project_memberships m
    where m.project_id = p_project_id and m.user_id = p_user_id
  );
$$;
create or replace function public.is_screenwire_team_member(p_team_id uuid, p_user_id uuid)
returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.morpheuswire_team_members t where t.team_id = p_team_id and t.user_id = p_user_id);
$$;
create or replace function public.is_screenwire_team_admin(p_team_id uuid, p_user_id uuid)
returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.morpheuswire_team_members t
                 where t.team_id = p_team_id and t.user_id = p_user_id and t.role in ('owner','admin'));
$$;
```
(Check the real parameter types against the current definitions with
`\df+ public.is_screenwire_*` or `pg_get_functiondef` before writing.)
Then create `is_morpheuswire_*` as aliases and switch policies to them in a
later migration; the `screenwire` names die with the last policy.

## Migration 2 — drop dead objects (`…_drop_retired_ledger_and_legacy.sql`)

```sql
-- 1. workflow-ledger mirrors that never had a writer
drop table if exists public.morpheuswire_artifact_edges, public.morpheuswire_artifacts,
  public.morpheuswire_work_attempts, public.morpheuswire_work_items, public.morpheuswire_invalidations,
  public.morpheuswire_stage_leases, public.morpheuswire_stage_commits, public.morpheuswire_stage_runs,
  public.morpheuswire_pipeline_runs, public.morpheuswire_workflow_anomalies, public.morpheuswire_graph_revisions cascade;
-- 2. their RPCs (signature-agnostic)
do $$ declare r record; begin
  for r in select oid::regprocedure as sig from pg_proc
   where pronamespace = 'public'::regnamespace and proname in
   ('morpheuswire_acquire_stage_lease','morpheuswire_begin_stage','morpheuswire_commit_stage',
    'morpheuswire_heartbeat_stage_lease','morpheuswire_release_stage_lease',
    'claim_job_queue','requeue_stale_job_queue')
  loop execute 'drop function if exists ' || r.sig; end loop; end $$;
-- 3. the original queue, stubs, one-shot backups, showcase tables
drop table if exists public.job_queue, public.morpheuswire_charge_rates_v0_stub,
  public.screenwire_pipeline_phase_renumber_backup cascade;
drop table if exists public.project_assets, public.projects cascade;   -- only after the grep above is clean
-- 4. the 24 compat views (all of them are views named screenwire_*)
do $$ declare r record; begin
  for r in select table_name from information_schema.views
   where table_schema='public' and table_name like 'screenwire_%'
  loop execute format('drop view if exists public.%I cascade', r.table_name); end loop; end $$;
```
Keep `morpheuswire_approval_events` and `morpheuswire_timeline_selections`:
[[Durable State Migration]] uses them as the durable homes for approvals and
timeline selection.

## Migration 3 — project mirror by trigger (`…_user_projects_mirror_trigger.sql`)

```sql
create or replace function public.mirror_user_project() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into public.morpheuswire_projects (id, slug, name, owner_user_id, team_id, status, storage_prefix, ulid)
  values (new.id, new.id, new.name, new.owner_user_id, new.team_id, new.status,
          coalesce(new.storage_prefix, new.owner_user_id::text || '/' || new.id), new.ulid)
  on conflict (id) do update
    set name = excluded.name, owner_user_id = excluded.owner_user_id, team_id = excluded.team_id,
        status = excluded.status, storage_prefix = excluded.storage_prefix;
  return new;
end $$;
drop trigger if exists trg_mirror_user_project on public.user_projects;
create trigger trg_mirror_user_project after insert or update on public.user_projects
  for each row execute function public.mirror_user_project();
-- backfill any drift once
insert into public.morpheuswire_projects (id, slug, name, owner_user_id, team_id, status, storage_prefix, ulid)
select id, id, name, owner_user_id, team_id, status, coalesce(storage_prefix, owner_user_id::text||'/'||id), ulid
from public.user_projects on conflict (id) do nothing;
```
With the trigger in place, `persistence/projects.py::ensure_project` stops
upserting `morpheuswire_projects` itself (delete that upsert; keep the read).

## Verification

- `supabase db reset` green in CI; `supabase test db` green.
- `select count(*) from pg_policies where qual like '%screenwire_%'` = 0.
- `select count(*) from information_schema.views where table_name like 'screenwire_%'` = 0.
- Live canary: create a project in the Studio; `morpheuswire_projects` has the
  row within the same transaction; run outline → references; jobs and assets
  attach with no FK errors (`23503`).

## Rollback

Additive migrations only. If a drop turns out to be needed, restore from the
Supabase point-in-time backup taken immediately before applying Migration 2
(record the restore point id in the PR).
