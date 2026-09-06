-- A retry may reuse the same pipeline-job UUID and replace its payload. Paid
-- attribution resolves the one original usage lifetime, never that mutable field.
begin;
alter table public.morpheuswire_media_usage_attributions add column original_usage_snapshot jsonb;
alter table public.morpheuswire_media_usage_attributions add constraint mw_media_original_usage_object
  check(original_usage_snapshot is null or jsonb_typeof(original_usage_snapshot)='object');

create function public.morpheuswire_resolve_original_media_usage(p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  source_job public.morpheuswire_pipeline_jobs%rowtype;
  matches uuid[]; expected_stage text; response_created_at timestamptz;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id;
  if not found or attempt.category not in ('image','video') or attempt.job_id is null or attempt.created_at is null
    or attempt.provider_request_id is null or attempt.status not in ('submitted','complete')
    then raise exception 'production_media_original_usage_attempt_required'; end if;
  expected_stage:=case when attempt.category='image' then 'frame_generation' else 'video_generation' end;
  select * into source_job from public.morpheuswire_pipeline_jobs where id=attempt.job_id;
  if not found or source_job.project_id is distinct from budget.project_id or source_job.owner_user_id is distinct from p_owner_user_id
    or source_job.job_key is distinct from expected_stage then raise exception 'production_media_original_usage_job_conflict'; end if;
  -- Reservation alone cannot identify a submission resumed by another execution
  -- of the same queue job. The exact saved terminal response must lie in the
  -- same usage lifetime. Never substitute wallet updated_at or queue payload.
  select a.created_at into response_created_at from public.morpheuswire_project_assets a
    where a.id=(attempt.response_manifest->>'artifact_id')::uuid and a.project_id=budget.project_id
      and a.asset_kind='ms_artifact' and a.byte_size>0 and a.content_type='application/json'
      and a.metadata->>'role'='observation' and a.metadata->>'namespace'='production'
      and a.checksum_sha256=attempt.response_manifest->>'sha256'
      and a.content_type=attempt.response_manifest->>'media_type'
      and attempt.response_manifest->>'durable_uri'='supabase://'||a.storage_bucket||'/'||a.storage_object_path;
  if not found or response_created_at is null or response_created_at<attempt.created_at
    then raise exception 'production_media_original_usage_response_required'; end if;
  -- Lock every existing candidate row, not just a chosen one. NOWAIT permits
  -- a bounded same-receipt retry if the usage tracker is completing its row.
  perform 1 from public.morpheuswire_usage_jobs u where u.pipeline_job_id=attempt.job_id
    and u.project_id=budget.project_id and u.user_id=p_owner_user_id and u.job_type='pipeline_run'
    and u.run_id=expected_stage and u.created_at<=response_created_at order by u.id for share nowait;
  select array_agg(u.id order by u.id) into matches from public.morpheuswire_usage_jobs u
    where u.pipeline_job_id=attempt.job_id and u.project_id=budget.project_id and u.user_id=p_owner_user_id
      and u.job_type='pipeline_run' and u.run_id=expected_stage
      and u.created_at<=attempt.created_at and u.started_at<=attempt.created_at
      and ((u.completed_at>=response_created_at and u.status in ('succeeded','failed','canceled','interrupted'))
        or (u.status='running' and u.completed_at is null));
  if coalesce(cardinality(matches),0)<>1 then raise exception 'production_media_original_usage_interval_not_unique'; end if;
  -- A stale running usage row cannot absorb a later execution that began
  -- between reservation and archive. Any partial overlap is ambiguous too.
  if exists(select 1 from public.morpheuswire_usage_jobs u where u.id<>matches[1]
    and u.pipeline_job_id=attempt.job_id and u.project_id=budget.project_id and u.user_id=p_owner_user_id
    and u.job_type='pipeline_run' and u.run_id=expected_stage
    and u.created_at<=response_created_at and u.started_at<=response_created_at
    and (u.completed_at is null or u.completed_at>=attempt.created_at))
    then raise exception 'production_media_original_usage_interval_not_unique'; end if;
  return jsonb_build_object('format','ms.original_media_usage/v1','run_id',p_run_id,'attempt_id',p_attempt_id,
    'project_id',budget.project_id,'owner_user_id',p_owner_user_id,'original_job_id',attempt.job_id,'usage_job_id',matches[1]);
end; $$;
revoke all on function public.morpheuswire_resolve_original_media_usage(uuid,uuid,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_resolve_original_media_usage(uuid,uuid,uuid) to service_role;

create or replace function public.morpheuswire_attribute_settled_media_usage(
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
    then raise exception 'production_media_attribution_original_job_conflict'; end if;
  if public.morpheuswire_resolve_original_media_usage(p_run_id,p_owner_user_id,p_attempt_id)->>'usage_job_id'
    is distinct from p_usage_job_id::text then raise exception 'production_media_attribution_usage_interval_conflict'; end if;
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
    before_attempt,before_wallet,recovery_job_id,recovery_fence_version,original_usage_snapshot)
  values(p_attempt_id,p_run_id,p_owner_user_id,p_original_job_id,p_usage_job_id,wallet.id,p_request_digest,p_provider_request_id,
    p_output_reference,p_diagnostic_reference,p_response_reference,to_jsonb(attempt),to_jsonb(wallet),p_job_id,p_fence_version,to_jsonb(usage_row))
    returning * into prior;
  update public.morpheuswire_media_item_charges set usage_job_id=p_usage_job_id,updated_at=now() where id=wallet.id;
  update public.morpheuswire_production_attempts set usage_job_id=p_usage_job_id,updated_at=now() where id=p_attempt_id;
  return to_jsonb(prior);
end; $$;
commit;
