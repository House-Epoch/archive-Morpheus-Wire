-- Validate separately from constraint creation so PostgreSQL does not hold an
-- ACCESS EXCLUSIVE lock while scanning existing usage rows.

alter table public.morpheuswire_usage_jobs
    validate constraint morpheuswire_usage_jobs_status_check;
