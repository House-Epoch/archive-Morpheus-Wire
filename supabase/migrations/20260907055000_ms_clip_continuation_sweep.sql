-- Extend the inspected deployed cold sweep to authorized clip continuations.
-- Accounting, context, predecessor settlement and fencing guards are unchanged.
begin;
CREATE OR REPLACE FUNCTION public.morpheuswire_advance_pending_automatic_continuations(p_worker_revision text, p_limit integer DEFAULT 20)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare intent_id uuid; result jsonb; results jsonb:='[]'::jsonb;
begin
  if p_limit is null or p_limit not between 1 and 100 then raise exception 'automatic_batch_limit_invalid'; end if;
  if p_worker_revision is null or p_worker_revision !~ '^[a-f0-9]{7,40}$' then raise exception 'automatic_cloud_revision_required'; end if;
  for intent_id in select i.id from public.morpheuswire_automatic_continuations i
    join public.morpheuswire_production_runs r on r.run_id=i.run_id and r.status<>'closed'
      and r.context->>'review_policy'='automatic_clear' and r.context_reference=i.context_reference
    join public.morpheuswire_production_budgets b on b.id=i.run_id and b.state='authorized' and b.revision_stamp=i.revision_stamp
    where not exists(select 1 from public.morpheuswire_automatic_dispatches d where d.intent_id=i.id)
      and i.next_stage in ('prepare','frames','clips')
      and not exists(select 1 from public.morpheuswire_pipeline_jobs j where j.project_id=i.project_id
        and j.status in ('queued','running','cancel_requested','paused'))
      and not exists(select 1 from public.morpheuswire_project_execution_fences f where f.project_id=i.project_id
        and f.status='held' and f.expires_at>clock_timestamp())
      and (i.source_job_id is null or (exists(select 1 from public.morpheuswire_pipeline_jobs j where j.id=i.source_job_id
        and j.status='complete' and not j.cancel_requested) and exists(select 1 from public.morpheuswire_usage_jobs u
          where u.id=i.source_usage_job_id and u.status='succeeded' and u.completed_at is not null)))
    order by i.created_at,i.id limit p_limit
  loop
    begin
      result:=public.morpheuswire_advance_automatic_continuation(intent_id,p_worker_revision);
    exception when lock_not_available or serialization_failure then
      result:=jsonb_build_object('status','waiting','reason','database_transaction_retry');
    end;
    results:=results||jsonb_build_array(jsonb_build_object('intent_id',intent_id)||result);
  end loop;
  return jsonb_build_object('results',results);
end; $function$
;
commit;

