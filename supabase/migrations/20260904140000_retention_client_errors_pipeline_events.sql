-- Retention for the two append-only telemetry tables (WP-12 Part J, O-4).
--
-- morpheuswire_client_errors grows with every toast and unhandled rejection;
-- morpheuswire_pipeline_events with every worker heartbeat. Neither had a
-- delete path, so both grow without bound and every admin-console read gets
-- slower. pg_cron is available on Supabase; the schedule is skipped (with a
-- notice) where the extension is absent so the migration stays safe to
-- apply anywhere.

create index if not exists morpheuswire_client_errors_created_at_idx
  on public.morpheuswire_client_errors (created_at);

create index if not exists morpheuswire_pipeline_events_created_at_idx
  on public.morpheuswire_pipeline_events (created_at);

create or replace function public.morpheuswire_prune_telemetry()
returns table (client_errors_deleted bigint, pipeline_events_deleted bigint)
language plpgsql
security definer
set search_path = public
as $$
declare
  errors_deleted bigint := 0;
  events_deleted bigint := 0;
begin
  -- Client errors: 30 days is longer than any support thread has needed.
  with gone as (
    delete from public.morpheuswire_client_errors
    where created_at < now() - interval '30 days'
    returning 1
  )
  select count(*) into errors_deleted from gone;

  -- Pipeline events: 90 days keeps a quarter of run history for
  -- reconciliation; billing rows live in their own tables and are untouched.
  with gone as (
    delete from public.morpheuswire_pipeline_events
    where created_at < now() - interval '90 days'
    returning 1
  )
  select count(*) into events_deleted from gone;

  return query select errors_deleted, events_deleted;
end;
$$;

revoke all on function public.morpheuswire_prune_telemetry() from public;

do $$
begin
  if exists (select 1 from pg_extension where extname = 'pg_cron') then
    -- Idempotent: unschedule any previous copy of the job first.
    perform cron.unschedule(jobid)
      from cron.job
     where jobname = 'morpheuswire_prune_telemetry';
    perform cron.schedule(
      'morpheuswire_prune_telemetry',
      '17 3 * * *',
      $job$ select public.morpheuswire_prune_telemetry(); $job$
    );
  else
    raise notice 'pg_cron not installed: run select public.morpheuswire_prune_telemetry() from an external scheduler';
  end if;
end
$$;
