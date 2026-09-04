-- The retention migration (20260904140000) found pg_cron absent and skipped
-- the schedule. Enable the extension (Supabase allows it for the postgres
-- role) and schedule the nightly prune. Idempotent: safe to re-run.

create extension if not exists pg_cron;

do $$
begin
  perform cron.unschedule(jobid)
    from cron.job
   where jobname = 'morpheuswire_prune_telemetry';
  perform cron.schedule(
    'morpheuswire_prune_telemetry',
    '17 3 * * *',
    $job$ select public.morpheuswire_prune_telemetry(); $job$
  );
end
$$;
