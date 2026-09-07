-- Preserve the pre-submit fence check without counting the reserved audit twice.
begin;
CREATE OR REPLACE FUNCTION public.morpheuswire_require_production_av_capacity(p_run_id uuid, p_owner_user_id uuid, p_media_attempt_id uuid, p_job_id uuid, p_fence_token uuid, p_fence_version bigint)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare budget public.morpheuswire_production_budgets%rowtype; media public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  select * into media from public.morpheuswire_production_attempts where id=p_media_attempt_id and run_id=p_run_id;
  if not found or media.category<>'video' or media.status<>'reserved' then raise exception 'production_av_unsubmitted_source_required'; end if;
  -- The full audit is already included in held money and the call counter.
  if exists(select 1 from public.morpheuswire_av_commitments c
    where c.media_attempt_id=media.id and c.run_id=p_run_id and c.state='held'
      and c.revision_stamp=media.revision_stamp and c.repair=media.repair and c.maximum_micro_usd=5800000)
    then return; end if;
  if budget.committed_micro_usd+budget.held_micro_usd+5800000>(budget.plan->>'authorized_micro_usd')::bigint
    or (not media.repair and budget.normal_committed_micro_usd+budget.normal_held_micro_usd+5800000
      >(budget.plan->>'authorized_micro_usd')::bigint-(budget.plan->>'repair_hold_micro_usd')::bigint)
    then raise exception 'production_av_observation_funding_required'; end if;
  if (budget.counters->>'agent_call_cap')::bigint+1>(budget.plan->>'agent_call_cap')::bigint
    then raise exception 'production_av_observation_call_capacity_required'; end if;
end; $function$;
revoke all on function public.morpheuswire_require_production_av_capacity(uuid,uuid,uuid,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_require_production_av_capacity(uuid,uuid,uuid,uuid,uuid,bigint) to service_role;
commit;
