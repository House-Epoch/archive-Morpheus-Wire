-- Repair only missing original-job attribution after a real settled media item.
-- No provider submission, credit movement, tariff change or invoice replacement.
begin;

create table public.morpheuswire_media_usage_attributions (
  attempt_id uuid primary key references public.morpheuswire_production_attempts(id),
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  owner_user_id uuid not null,
  original_job_id uuid not null,
  usage_job_id uuid not null references public.morpheuswire_usage_jobs(id),
  item_charge_id uuid not null references public.morpheuswire_media_item_charges(id),
  request_digest text not null,
  provider_request_id text not null,
  output_reference jsonb not null,
  diagnostic_reference jsonb not null,
  response_reference jsonb not null,
  before_attempt jsonb not null,
  before_wallet jsonb not null,
  recovery_job_id uuid not null,
  recovery_fence_version bigint not null,
  created_at timestamptz not null default now()
);
alter table public.morpheuswire_media_usage_attributions enable row level security;
revoke all on public.morpheuswire_media_usage_attributions from public,anon,authenticated,service_role;
grant select,insert on public.morpheuswire_media_usage_attributions to service_role;

create function public.morpheuswire_attribute_settled_media_usage(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_original_job_id uuid,p_usage_job_id uuid,
  p_request_digest text,p_provider_request_id text,p_output_reference jsonb,p_diagnostic_reference jsonb,
  p_response_reference jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  original_job public.morpheuswire_pipeline_jobs%rowtype;
  usage_row public.morpheuswire_usage_jobs%rowtype;
  prior public.morpheuswire_media_usage_attributions%rowtype;
  expected_stage text;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.category not in ('image','video') or attempt.status not in ('submitted','complete')
    or attempt.request_digest is distinct from p_request_digest or attempt.provider_request_id is distinct from p_provider_request_id
    or attempt.job_id is distinct from p_original_job_id or attempt.response_manifest is distinct from p_response_reference
    or attempt.media_wallet is null or not (attempt.diagnostic_manifests @> jsonb_build_array(p_diagnostic_reference))
    then raise exception 'production_media_attribution_attempt_conflict'; end if;
  expected_stage:=case when attempt.category='image' then 'frames' else 'clips' end;
  select * into wallet from public.morpheuswire_media_item_charges
    where id=(attempt.media_wallet->>'item_charge_id')::uuid for update;
  if not found or wallet.status<>'settled' or wallet.user_id is distinct from p_owner_user_id
    or wallet.project_id is distinct from budget.project_id or wallet.stage is distinct from expected_stage
    or wallet.item_id is distinct from attempt.target_id or wallet.input_hash is distinct from p_request_digest
    or wallet.provider_request_id is distinct from p_provider_request_id
    or wallet.provider is distinct from attempt.tariff_snapshot->>'provider'
    or wallet.model is distinct from attempt.tariff_snapshot->>'model'
    or wallet.artifact_content_hash is distinct from p_output_reference->>'sha256'
    or wallet.actual_cost_usd is null or wallet.actual_cost_usd<0
    or wallet.metadata->>'mode' is distinct from 'ms.director'
    or wallet.metadata->>'production_attempt_id' is distinct from p_attempt_id::text
    or wallet.metadata->>'production_run_id' is distinct from p_run_id::text
    or wallet.metadata->>'budget_revision' is distinct from attempt.revision_stamp->>'budget_revision'
    or wallet.metadata->>'authoring_revision' is distinct from attempt.revision_stamp->>'story_revision'
    or wallet.metadata->'cloud_artifact' is distinct from p_output_reference
    or wallet.metadata->'response_reference' is distinct from p_response_reference
    then raise exception 'production_media_attribution_wallet_conflict'; end if;
  select * into original_job from public.morpheuswire_pipeline_jobs where id=p_original_job_id for share nowait;
  if not found or original_job.project_id is distinct from budget.project_id
    or original_job.owner_user_id is distinct from p_owner_user_id
    or original_job.job_key is distinct from (case when attempt.category='image' then 'frame_generation' else 'video_generation' end)
    or original_job.payload->'ms_director'->>'run_id' is distinct from p_run_id::text
    or original_job.payload->>'ms_director_usage_job_id' is distinct from p_usage_job_id::text
    then raise exception 'production_media_attribution_original_job_conflict'; end if;
  select * into usage_row from public.morpheuswire_usage_jobs where id=p_usage_job_id for share;
  if not found or usage_row.project_id is distinct from budget.project_id or usage_row.user_id is distinct from p_owner_user_id
    or usage_row.run_id is distinct from original_job.job_key or usage_row.created_at>attempt.created_at
    then raise exception 'production_media_attribution_usage_conflict'; end if;
  -- Claim rows stay locked until the null-only attribution and journal commit.
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id
    and payload->'ms_director'->>'run_id'=p_run_id::text for share nowait;
  if not found then raise exception 'production_media_attribution_recovery_job_conflict'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id for share nowait;
  perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  perform 1 from public.morpheuswire_media_contract_checks where attempt_id=p_attempt_id and run_id=p_run_id
    and request_digest=p_request_digest and output_reference=p_output_reference
    and diagnostic_reference=p_diagnostic_reference;
  if not found then raise exception 'production_media_attribution_contract_required'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_output_reference->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact' and byte_size>0
    and metadata->>'role'=case when attempt.category='image' then 'frame' else 'clip' end
    and metadata->>'namespace'='production' and metadata->>'source_request_id'=p_provider_request_id
    and checksum_sha256=p_output_reference->>'sha256' and content_type=p_output_reference->>'media_type'
    and p_output_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_media_attribution_output_required'; end if;
  select * into prior from public.morpheuswire_media_usage_attributions where attempt_id=p_attempt_id;
  if found then
    if prior.run_id is distinct from p_run_id or prior.owner_user_id is distinct from p_owner_user_id
      or prior.original_job_id is distinct from p_original_job_id or prior.usage_job_id is distinct from p_usage_job_id
      or prior.request_digest is distinct from p_request_digest or prior.provider_request_id is distinct from p_provider_request_id
      or prior.output_reference is distinct from p_output_reference or prior.diagnostic_reference is distinct from p_diagnostic_reference
      or prior.response_reference is distinct from p_response_reference or prior.item_charge_id is distinct from wallet.id
      or wallet.usage_job_id is distinct from p_usage_job_id or attempt.usage_job_id is distinct from p_usage_job_id
      then raise exception 'production_media_attribution_replay_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if attempt.status<>'submitted' or attempt.usage_job_id is not null or wallet.usage_job_id is not null
    then raise exception 'production_media_attribution_not_missing'; end if;
  insert into public.morpheuswire_media_usage_attributions(attempt_id,run_id,owner_user_id,original_job_id,usage_job_id,
    item_charge_id,request_digest,provider_request_id,output_reference,diagnostic_reference,response_reference,
    before_attempt,before_wallet,recovery_job_id,recovery_fence_version)
  values(p_attempt_id,p_run_id,p_owner_user_id,p_original_job_id,p_usage_job_id,wallet.id,p_request_digest,p_provider_request_id,
    p_output_reference,p_diagnostic_reference,p_response_reference,to_jsonb(attempt),to_jsonb(wallet),p_job_id,p_fence_version)
    returning * into prior;
  update public.morpheuswire_media_item_charges set usage_job_id=p_usage_job_id,updated_at=now() where id=wallet.id;
  update public.morpheuswire_production_attempts set usage_job_id=p_usage_job_id,updated_at=now() where id=p_attempt_id;
  return to_jsonb(prior);
end; $$;
revoke all on function public.morpheuswire_attribute_settled_media_usage(uuid,uuid,uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_attribute_settled_media_usage(uuid,uuid,uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,uuid,bigint)
  to service_role;

-- Refuse a fresh irreversible POST with the same missing attribution defect.
alter function public.morpheuswire_begin_media_request(uuid,uuid,uuid,uuid,uuid,bigint,text)
  rename to morpheuswire_begin_media_request_before_usage_guard;
revoke all on function public.morpheuswire_begin_media_request_before_usage_guard(uuid,uuid,uuid,uuid,uuid,bigint,text)
  from public,anon,authenticated,service_role;
create function public.morpheuswire_begin_media_request(p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_request_digest text)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare attempt public.morpheuswire_production_attempts%rowtype; wallet public.morpheuswire_media_item_charges%rowtype;
begin
  perform 1 from public.morpheuswire_production_budgets where id=p_run_id and owner_user_id=p_owner_user_id for update;
  if not found then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if found and attempt.status='reserved' then
    select * into wallet from public.morpheuswire_media_item_charges where id=(attempt.media_wallet->>'item_charge_id')::uuid for share;
    perform 1 from public.morpheuswire_usage_jobs u join public.morpheuswire_pipeline_jobs j on j.id=p_job_id
      where u.id=wallet.usage_job_id and u.project_id=wallet.project_id and u.user_id=p_owner_user_id
      and j.project_id=wallet.project_id and j.owner_user_id=p_owner_user_id
      and j.payload->>'ms_director_usage_job_id'=u.id::text and j.payload->'ms_director'->>'run_id'=p_run_id::text
      and u.run_id=j.job_key;
    if not found then raise exception 'production_media_usage_required_before_submission'; end if;
  end if;
  return public.morpheuswire_begin_media_request_before_usage_guard(p_run_id,p_owner_user_id,p_attempt_id,
    p_job_id,p_fence_token,p_fence_version,p_request_digest);
end; $$;
revoke all on function public.morpheuswire_begin_media_request(uuid,uuid,uuid,uuid,uuid,bigint,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_begin_media_request(uuid,uuid,uuid,uuid,uuid,bigint,text) to service_role;
commit;
