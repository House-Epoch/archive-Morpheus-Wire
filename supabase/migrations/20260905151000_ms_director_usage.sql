-- The paid director must have durable billing attribution before submission.
-- Its budget settlement and token-usage row commit together. Wallet settlement
-- still belongs to the existing stage billing path; this RPC never debits it.
begin;
alter table public.morpheuswire_production_attempts add column usage_job_id uuid
  references public.morpheuswire_usage_jobs(id);

create function public.morpheuswire_reserve_director_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_target_id text,p_category text,p_repair boolean,
  p_request_digest text,p_tariff_snapshot jsonb,p_revision_stamp jsonb,p_maximum_micro_usd bigint,
  p_generated_ms bigint,p_purpose text,p_input_manifest jsonb,p_usage_job_id uuid
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.morpheuswire_usage_jobs where id=p_usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'director_usage_job_forbidden'; end if;
  if p_category is distinct from 'agent' or right(p_target_id,9) is distinct from ':director'
    or p_tariff_snapshot->>'provider' is distinct from 'xai'
    or p_tariff_snapshot->>'operation' is distinct from 'responses' then raise exception 'director_route_required'; end if;
  perform public.morpheuswire_reserve_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,
    p_category,p_repair,p_request_digest,p_tariff_snapshot,p_revision_stamp,p_maximum_micro_usd,p_generated_ms,p_purpose,p_input_manifest);
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if attempt.usage_job_id is not null then
    if attempt.usage_job_id is distinct from p_usage_job_id then raise exception 'director_usage_job_conflict'; end if;
    return to_jsonb(attempt);
  end if;
  if attempt.status <> 'reserved' then raise exception 'director_usage_job_too_late'; end if;
  update public.morpheuswire_production_attempts set usage_job_id=p_usage_job_id,updated_at=now()
    where id=p_attempt_id returning * into attempt;
  return to_jsonb(attempt);
end;
$$;

create function public.morpheuswire_begin_director_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_request_digest text
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found then raise exception 'production_attempt_missing'; end if;
  perform 1 from public.morpheuswire_usage_jobs where id=attempt.usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id and pipeline_job_id=p_job_id and status='running';
  if not found then raise exception 'director_active_usage_job_required'; end if;
  return public.morpheuswire_begin_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_job_id,
    p_fence_token,p_fence_version,p_request_digest);
end;
$$;

create function public.morpheuswire_settle_director_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_actual_micro_usd bigint,
  p_actual_generated_ms bigint,p_outcome text,p_artifact_id uuid,p_terminal_receipt jsonb,p_provider_usage jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  usage_job public.morpheuswire_usage_jobs%rowtype;
  existing public.morpheuswire_token_usage%rowtype;
  ticks bigint;
  inputs integer;
  outputs integer;
  cached integer;
  reasoning integer;
  usage_metadata jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found then raise exception 'production_attempt_missing'; end if;
  select * into usage_job from public.morpheuswire_usage_jobs where id=attempt.usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'director_usage_job_forbidden'; end if;
  if attempt.category <> 'agent' or right(attempt.target_id,9) <> ':director'
    or attempt.tariff_snapshot->>'provider' <> 'xai' or attempt.tariff_snapshot->>'operation' <> 'responses'
    or attempt.response_manifest is null
    or p_terminal_receipt->>'response_digest' is distinct from attempt.response_manifest->>'sha256' then
    raise exception 'director_durable_response_required';
  end if;
  if jsonb_typeof(p_provider_usage) is distinct from 'object'
    or jsonb_typeof(p_provider_usage->'cost_in_usd_ticks') is distinct from 'number'
    or coalesce(p_provider_usage->>'cost_in_usd_ticks','') !~ '^[0-9]+$' then
    raise exception 'director_actual_cost_required';
  end if;
  ticks := (p_provider_usage->>'cost_in_usd_ticks')::bigint;
  if p_actual_micro_usd is distinct from ceil(ticks::numeric/10000)::bigint then raise exception 'director_actual_cost_conflict'; end if;
  -- Responses counts include cached input and reasoning output. Keep the raw
  -- usage as provenance and split the inclusive totals for the existing schema.
  inputs := coalesce((p_provider_usage->>'input_tokens')::integer,0);
  outputs := coalesce((p_provider_usage->>'output_tokens')::integer,0);
  cached := coalesce((p_provider_usage#>>'{input_tokens_details,cached_tokens}')::integer,0);
  reasoning := coalesce((p_provider_usage#>>'{output_tokens_details,reasoning_tokens}')::integer,0);
  if inputs<0 or outputs<0 or cached<0 or reasoning<0 or cached>inputs or reasoning>outputs then
    raise exception 'director_token_usage_invalid';
  end if;
  usage_metadata := jsonb_build_object('production_run_id',p_run_id,'production_attempt_id',p_attempt_id,
    'target_id',attempt.target_id,'request_digest',attempt.request_digest,'response_manifest',attempt.response_manifest,
    'output_artifact_id',p_artifact_id,'provider_usage',p_provider_usage,'tariff_revision',attempt.tariff_snapshot->>'revision');
  select * into existing from public.morpheuswire_token_usage where id=p_attempt_id;
  if found then
    if existing.usage_job_id is distinct from attempt.usage_job_id or existing.project_id is distinct from budget.project_id
      or existing.user_id is distinct from p_owner_user_id or existing.provider is distinct from 'xai'
      or existing.model is distinct from attempt.tariff_snapshot->>'model' or existing.request_kind is distinct from 'responses'
      or existing.request_id is distinct from attempt.provider_request_id or existing.provider_cost_ticks is distinct from ticks
      or existing.provider_reported_cost_usd is distinct from ticks::numeric/10000000000
      or existing.metadata is distinct from usage_metadata then raise exception 'director_usage_identity_conflict'; end if;
  else
    insert into public.morpheuswire_token_usage(id,usage_job_id,project_id,team_id,user_id,provider,model,request_kind,
      request_id,input_tokens,output_tokens,cached_input_tokens,reasoning_tokens,provider_cost_ticks,provider_reported_cost_usd,metadata)
      values(p_attempt_id,attempt.usage_job_id,budget.project_id,usage_job.team_id,p_owner_user_id,'xai',
        attempt.tariff_snapshot->>'model','responses',attempt.provider_request_id,inputs-cached,outputs-reasoning,
        cached,reasoning,ticks,ticks::numeric/10000000000,usage_metadata);
  end if;
  -- If this fails, the usage insert rolls back too. Replaying a completed call
  -- checks both identities without adding another usage row or rollup delta.
  return public.morpheuswire_settle_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
    p_actual_generated_ms,p_outcome,p_artifact_id,p_terminal_receipt);
end;
$$;

revoke all on function public.morpheuswire_reserve_director_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid),
  public.morpheuswire_begin_director_request(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_director_request(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_director_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid),
  public.morpheuswire_begin_director_request(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_director_request(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb) to service_role;
commit;
