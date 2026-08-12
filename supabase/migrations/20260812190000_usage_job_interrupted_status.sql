-- A semantic-stall recovery and a rolling deploy are interrupted attempts,
-- not failures and never billable. The application has emitted this status
-- since July, but the original database check rejected the terminal PATCH and
-- left those rows permanently `running`, hiding platform loss and confusing
-- later settlement.

begin;

alter table public.morpheuswire_usage_jobs
    drop constraint if exists screenwire_usage_jobs_status_check;

alter table public.morpheuswire_usage_jobs
    drop constraint if exists morpheuswire_usage_jobs_status_check;

alter table public.morpheuswire_usage_jobs
    add constraint morpheuswire_usage_jobs_status_check
    check (status in (
        'queued',
        'running',
        'succeeded',
        'failed',
        'canceled',
        'interrupted'
    )) not valid;

commit;
