-- screenwire_pipeline_reports unique constraint on (project_id, job_key).
--
-- The original migration (20260429110000_pipeline_reports.sql) created
-- a regular index on (project_id, job_key) but no unique constraint.
-- persistence.pipeline_reports.insert_pipeline_report tries to upsert with
-- `on_conflict=project_id,job_key` and Postgres returns 42P10:
--
--   "there is no unique or exclusion constraint matching the
--    ON CONFLICT specification"
--
-- Every Phase 1 / Phase 2 / Phase 4 completion logs a 400 from the
-- audit-PDF metadata insert — the pipeline still progresses (the
-- helper catches the exception) but the error noise drowns the
-- Errors UI and obscures real issues. Adding the unique constraint
-- matches the application code's "one current report row per
-- (project_id, job_key)" intent: subsequent runs of the same job
-- replace the row, mirroring the pattern used by every other
-- screenwire_* upsert in the persistence package.
--
-- The disk-side filename still includes the UTC timestamp
-- (phase_translation_audit_{job_key}_{ts}.pdf) so the underlying
-- PDFs accumulate as a chronological archive even when the metadata
-- row gets replaced — operators who want a full history can list
-- the storage prefix.

-- Drop the non-unique index so we can replace it with the unique
-- one (Postgres allows both, but two indexes covering the same
-- columns is wasted overhead).
drop index if exists public.idx_screenwire_pipeline_reports_job;

-- Add the unique constraint. `if not exists` makes the migration
-- idempotent.
do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'screenwire_pipeline_reports_project_job_key_unique'
      and conrelid = 'public.screenwire_pipeline_reports'::regclass
  ) then
    -- Before adding the constraint, dedupe any existing rows that
    -- would violate it (keep the most recent). The pre-fix
    -- application code never successfully upserted, so duplicates
    -- only exist if a manual insert path was used. Defensive
    -- regardless.
    delete from public.screenwire_pipeline_reports r1
    using public.screenwire_pipeline_reports r2
    where r1.project_id = r2.project_id
      and r1.job_key = r2.job_key
      and r1.id <> r2.id
      and r1.created_at < r2.created_at;

    alter table public.screenwire_pipeline_reports
      add constraint screenwire_pipeline_reports_project_job_key_unique
      unique (project_id, job_key);
  end if;
end $$;

-- Re-create the lookup index so per-project listings ordered by
-- created_at stay fast. The unique constraint covers the same
-- columns but the partial-key direction matters for the listing
-- query pattern.
create index if not exists idx_screenwire_pipeline_reports_job
  on public.screenwire_pipeline_reports(project_id, job_key, created_at desc);
