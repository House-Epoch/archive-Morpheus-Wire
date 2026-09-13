-- Operator-only read through the authorized Supabase connector.
-- Aggregates and bounded diagnostics; no source text, tokens, or media URLs.
-- Job counts include maintenance tasks and are NOT customer success rates.
begin read only;
select jsonb_build_object(
  'observed_at', now(),
  'job_counts_72h', (
    select jsonb_agg(to_jsonb(s)) from (
      select status, count(*) as jobs
      from public.morpheuswire_pipeline_jobs
      where created_at >= now() - interval '72 hours'
      group by status order by status
    ) s
  ),
  'latest_diagnostics', (
    select jsonb_agg(to_jsonb(s)) from (
      select production_run_id, status, stage, reason_code,
             last_successful_stage, updated_at
      from public.morpheuswire_run_diagnostics
      order by updated_at desc limit 5
    ) s
  ),
  'recent_error_classes', (
    select jsonb_agg(to_jsonb(s)) from (
      select error_type, count(*) as events, max(created_at) as last_seen
      from public.morpheuswire_pipeline_events
      where created_at >= now() - interval '24 hours'
        and error_type is not null
      group by error_type order by max(created_at) desc limit 8
    ) s
  ),
  'recent_migrations', (
    select jsonb_agg(to_jsonb(s)) from (
      select version, name from supabase_migrations.schema_migrations
      order by version desc limit 6
    ) s
  )
) as snapshot;
commit;
