begin;

-- Submission facts have one owner here. Existing media_item_charges remains
-- the only item/wallet/cost owner. This child is needed because charge leases
-- are replaceable and a charge's final provider_request_id is not a POST CAS.
-- Initial scope: one explicitly planned primary Replicate reference call.
-- No retry, fallback, upscale, new body, or replacement purchase is authorized.
create table public.morpheuswire_reference_purchases (
  id uuid primary key,
  billing_item_id uuid not null references public.morpheuswire_media_item_charges(id) on delete restrict,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  origin_job_id uuid not null references public.morpheuswire_pipeline_jobs(id) on delete restrict,
  usage_job_id uuid not null references public.morpheuswire_usage_jobs(id) on delete restrict,
  call_slot text not null default 'primary' check(call_slot='primary'),
  item_id text not null, input_hash text not null check(input_hash ~ '^[a-f0-9]{64}$'),
  source_revision text not null check(length(source_revision)>0),
  provider text not null check(provider='replicate'), model text not null,
  request_digest text not null check(request_digest ~ '^[a-f0-9]{64}$'),
  request_reference jsonb not null,
  state text not null check(state in ('prepared','submitting','reconciliation_required','submitted','response_received')),
  transport_job_id uuid references public.morpheuswire_pipeline_jobs(id) on delete restrict,
  transport_fence_token uuid, transport_fence_version bigint,
  provider_request_id text check(provider_request_id ~ '^[A-Za-z0-9]{1,64}$'),
  response_reference jsonb,
  response_status text check(response_status in ('succeeded','failed','canceled')),
  created_at timestamptz not null default clock_timestamp(),
  updated_at timestamptz not null default clock_timestamp(),
  unique(billing_item_id,call_slot),
  unique(provider,provider_request_id),
  check ((response_reference is null)=(response_status is null))
);
alter table public.morpheuswire_reference_purchases enable row level security;
revoke all on public.morpheuswire_reference_purchases from public,anon,authenticated,service_role;
grant select on public.morpheuswire_reference_purchases to service_role;

-- Existing token_usage is still the cost ledger. Recovery may emit the same
-- observed cost again, but it must not create a second payable row. Current
-- flat-rate tracking puts the provider ID in metadata.prediction_id.
create unique index reference_purchase_observed_cost_once
  on public.morpheuswire_token_usage(billing_item_id,provider,(metadata->>'prediction_id'))
  where metadata ? 'reference_purchase_id';

create function public.morpheuswire_reference_purchase(p_id uuid,p_operation text,p_data jsonb)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
#variable_conflict use_variable
declare r public.morpheuswire_reference_purchases%rowtype;
  charge public.morpheuswire_media_item_charges%rowtype;
  usage public.morpheuswire_usage_jobs%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  ref jsonb; job_id uuid; owner_id uuid; project_id text; charge_id uuid;
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'reference_purchase_service_role_required' using errcode='42501';
  end if;
  if jsonb_typeof(p_data) is distinct from 'object' then
    raise exception 'reference_purchase_identity_required'; end if;
  charge_id:=(p_data->>'billing_item_id')::uuid;
  owner_id:=(p_data->>'owner_user_id')::uuid; project_id:=p_data->>'project_id';
  if p_id is null or charge_id is null or owner_id is null or project_id is null
    or p_id is distinct from md5(charge_id::text||':primary')::uuid then
    raise exception 'reference_purchase_slot_identity_conflict'; end if;
  -- A single charge lock serializes prepare and begin, including empty rows.
  select * into charge from public.morpheuswire_media_item_charges where id=charge_id for update;
  if not found or charge.stage<>'references' or charge.project_id is distinct from project_id
    or charge.user_id is distinct from owner_id then
    raise exception 'reference_purchase_charge_forbidden'; end if;
  perform 1 from public.user_projects p where p.id=project_id and p.owner_user_id=owner_id;
  if not found then raise exception 'reference_purchase_owner_changed'; end if;
  select * into r from public.morpheuswire_reference_purchases where id=p_id for update;
  if p_operation='read' then
    return case when r.id is null then jsonb_build_object('id',p_id,'state','absent') else to_jsonb(r) end;
  end if;
  if p_operation='prepare' and r.id is not null then
    if r.billing_item_id is distinct from charge_id or r.project_id is distinct from project_id
      or r.owner_user_id is distinct from owner_id or r.provider is distinct from p_data->>'provider'
      or r.model is distinct from p_data->>'model' or r.request_digest is distinct from p_data->>'request_digest'
      or r.request_reference is distinct from p_data->'request_reference'
      or r.source_revision is distinct from p_data->>'source_revision'
      or r.input_hash is distinct from p_data->>'input_hash' then
      raise exception 'reference_purchase_original_request_conflict'; end if;
    return to_jsonb(r);
  end if;
  if p_operation in ('prepare','begin') then
    select * into usage from public.morpheuswire_usage_jobs where id=(p_data->>'usage_job_id')::uuid for share;
    if not found or usage.project_id is distinct from project_id or usage.user_id is distinct from owner_id
      or usage.status<>'running' or usage.pipeline_job_id is null
      or charge.usage_job_id is distinct from usage.id then
      raise exception 'reference_purchase_usage_required'; end if;
    job_id:=usage.pipeline_job_id;
    select * into job from public.morpheuswire_pipeline_jobs where id=job_id for share nowait;
    if not found or job.project_id is distinct from project_id or job.owner_user_id is distinct from owner_id
      or job.job_key<>'reference_build' or job.status<>'running' or job.cancel_requested
      or job.expected_authoring_revision is distinct from p_data->>'source_revision'
      or charge.metadata->>'authoring_revision' is distinct from p_data->>'source_revision'
      or charge.input_hash is distinct from p_data->>'input_hash'
      or charge.status<>'reserved' or charge.lease_token is distinct from (p_data->>'lease_token')::uuid
      or charge.pipeline_job_id not in (job.id::text,project_id||':reference_build')
      or job.project_fence_token is distinct from (p_data->>'fence_token')::uuid
      or job.project_fence_version is distinct from (p_data->>'fence_version')::bigint then
      raise exception 'reference_purchase_current_claim_required'; end if;
    perform 1 from public.morpheuswire_project_execution_fences f where f.project_id=project_id
      and f.status='held' and f.owner_job_id=job_id and f.lease_token=job.project_fence_token
      and f.fence_version=job.project_fence_version and f.expires_at>clock_timestamp() for share;
    if not found then raise exception 'reference_purchase_stale_fence'; end if;
    perform public.morpheuswire_assert_checkpoint_media_authority(project_id,owner_id,
      project_id||':reference_build','references',charge.metadata);
    if p_operation='prepare' then
      if charge.attempt_count<>1 or charge.provider_request_id is not null or charge.actual_cost_usd is not null
        or exists(select 1 from public.morpheuswire_api_call_logs a where a.project_id=project_id
          and a.provider='replicate' and a.api_name in ('predictions.intent','predictions.create','sidecar.predictions.create')
          and a.metadata->>'billing_item_id'=charge_id::text) then
        raise exception 'reference_purchase_legacy_outcome_requires_reconciliation'; end if;
      if p_data->>'provider' is distinct from charge.provider or charge.provider<>'replicate'
        or p_data->>'model' is distinct from charge.model or charge.model<>'google/nano-banana-2-lite'
        or coalesce(p_data->>'request_digest','') !~ '^[a-f0-9]{64}$' then
        raise exception 'reference_purchase_primary_plan_required'; end if;
      ref:=p_data->'request_reference';
      perform 1 from public.morpheuswire_project_assets a where a.id=(ref->>'artifact_id')::uuid
        and a.project_id=project_id and a.asset_kind='ms_artifact' and a.byte_size>0
        and a.metadata->>'namespace'='reference-purchases' and a.metadata->>'role'='manifest'
        and a.checksum_sha256=p_data->>'request_digest' and a.checksum_sha256=ref->>'sha256'
        and a.content_type='application/json' and ref->>'media_type'=a.content_type
        and ref->>'durable_uri'='supabase://'||a.storage_bucket||'/'||a.storage_object_path;
      if not found then raise exception 'reference_purchase_request_artifact_required'; end if;
      insert into public.morpheuswire_reference_purchases(id,billing_item_id,project_id,owner_user_id,
        origin_job_id,usage_job_id,item_id,input_hash,source_revision,provider,model,request_digest,request_reference,state)
        values(p_id,charge_id,project_id,owner_id,job_id,usage.id,charge.item_id,charge.input_hash,
          p_data->>'source_revision',charge.provider,charge.model,p_data->>'request_digest',ref,'prepared') returning * into r;
      return to_jsonb(r);
    end if;
    if r.id is null then raise exception 'reference_purchase_prepare_required'; end if;
    if r.state<>'prepared' then return to_jsonb(r)||jsonb_build_object('may_submit',false); end if;
    if r.source_revision is distinct from job.expected_authoring_revision or r.input_hash is distinct from charge.input_hash then
      raise exception 'reference_purchase_source_changed'; end if;
    update public.morpheuswire_reference_purchases set state='submitting',transport_job_id=job_id,
      transport_fence_token=job.project_fence_token,transport_fence_version=job.project_fence_version,
      updated_at=clock_timestamp() where id=p_id returning * into r;
    return to_jsonb(r)||jsonb_build_object('may_submit',true);
  end if;
  if r.id is null then raise exception 'reference_purchase_prepare_required'; end if;
  -- Append purchase facts after expiry/Stop only under the ORIGINAL transport
  -- identity. Read-only recovery can store the same bought response. Nothing
  -- here authorizes new spend, wallet movement, or checkpoint publication.
  if r.transport_job_id is null or r.transport_job_id is distinct from (p_data->>'transport_job_id')::uuid
    or r.transport_fence_token is distinct from (p_data->>'transport_fence_token')::uuid
    or r.transport_fence_version is distinct from (p_data->>'transport_fence_version')::bigint then
    raise exception 'reference_purchase_original_transport_required'; end if;
  if p_operation='unknown' then
    if r.state='submitting' then
      update public.morpheuswire_reference_purchases set state='reconciliation_required',updated_at=clock_timestamp()
        where id=p_id returning * into r;
    end if;
    return to_jsonb(r);
  end if;
  if p_operation='receipt' then
    if coalesce(p_data->>'provider_request_id','') !~ '^[A-Za-z0-9]{1,64}$' then
      raise exception 'reference_purchase_provider_identity_required'; end if;
    if r.provider_request_id is not null then
      if r.provider_request_id is distinct from p_data->>'provider_request_id' then
        raise exception 'reference_purchase_receipt_conflict'; end if;
      return to_jsonb(r);
    end if;
    if r.state not in ('submitting','reconciliation_required') then
      raise exception 'reference_purchase_submission_required'; end if;
    update public.morpheuswire_reference_purchases set state='submitted',
      provider_request_id=p_data->>'provider_request_id',updated_at=clock_timestamp() where id=p_id returning * into r;
    return to_jsonb(r);
  end if;
  if p_operation='response' then
    if r.provider_request_id is null or r.provider_request_id is distinct from p_data->>'provider_request_id'
      or p_data->>'response_status' not in ('succeeded','failed','canceled') then
      raise exception 'reference_purchase_response_identity_required'; end if;
    ref:=p_data->'response_reference';
    if r.response_reference is not null then
      if r.response_reference is distinct from ref or r.response_status is distinct from p_data->>'response_status' then
        raise exception 'reference_purchase_response_conflict'; end if;
      return to_jsonb(r);
    end if;
    perform 1 from public.morpheuswire_project_assets a where a.id=(ref->>'artifact_id')::uuid
      and a.project_id=project_id and a.asset_kind='ms_artifact' and a.byte_size>0
      and a.metadata->>'namespace'='reference-purchases' and a.metadata->>'role'='observation'
      and a.checksum_sha256=ref->>'sha256' and a.content_type='application/json'
      and ref->>'media_type'=a.content_type
      and ref->>'durable_uri'='supabase://'||a.storage_bucket||'/'||a.storage_object_path;
    if not found then raise exception 'reference_purchase_response_artifact_required'; end if;
    update public.morpheuswire_reference_purchases set state='response_received',response_reference=ref,
      response_status=p_data->>'response_status',updated_at=clock_timestamp() where id=p_id returning * into r;
    return to_jsonb(r);
  end if;
  raise exception 'reference_purchase_operation_forbidden';
end; $$;
revoke all on function public.morpheuswire_reference_purchase(uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_reference_purchase(uuid,text,jsonb) to service_role;

create function public.morpheuswire_guard_reference_purchase_cost()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if tg_op='UPDATE' and old.metadata ? 'reference_purchase_id' and new is distinct from old then
    raise exception 'reference_purchase_observed_cost_conflict';
  end if;
  if new.metadata ? 'reference_purchase_id' then
    perform 1 from public.morpheuswire_reference_purchases r where r.id=(new.metadata->>'reference_purchase_id')::uuid
      and r.billing_item_id=new.billing_item_id and r.provider=new.provider and r.model=new.model
      and r.provider_request_id=new.metadata->>'prediction_id'
      and r.state='response_received' and r.response_status='succeeded';
    if not found then raise exception 'reference_purchase_cost_identity_required'; end if;
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_reference_purchase_cost() from public,anon,authenticated,service_role;
create trigger reference_purchase_cost_guard before insert or update on public.morpheuswire_token_usage
  for each row execute function public.morpheuswire_guard_reference_purchase_cost();

-- Historical usage may already be closed. It is not replaced with a new
-- running usage ID merely to satisfy the generic new-spend validator.
-- This read-only proof owns only References recovery admission, never spend.
create function public.morpheuswire_validate_reference_recovery_claim(
  p_claim jsonb,p_usage_job_id uuid,p_billing_item_ids uuid[]
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare job public.morpheuswire_pipeline_jobs%rowtype;
  usage public.morpheuswire_usage_jobs%rowtype;
  charge public.morpheuswire_media_item_charges%rowtype;
  purchase public.morpheuswire_reference_purchases%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  charge_id uuid; source_assets jsonb;
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'reference_recovery_service_role_required' using errcode='42501';
  end if;
  if jsonb_typeof(p_claim) is distinct from 'object' or p_usage_job_id is null
    or coalesce(cardinality(p_billing_item_ids),0) not between 1 and 100
    or exists(select 1 from unnest(p_billing_item_ids) x where x is null)
    or cardinality(p_billing_item_ids)<>(select count(distinct x) from unnest(p_billing_item_ids) x) then
    raise exception 'reference_recovery_identity_required'; end if;
  select * into job from public.morpheuswire_pipeline_jobs
    where id=(p_claim->>'job_id')::uuid for share nowait;
  if not found or job.project_id is distinct from p_claim->>'project_id'
    or job.owner_user_id::text is distinct from p_claim->>'owner_id'
    or job.job_key<>'reference_build' or job.status<>'running' or job.cancel_requested
    or job.payload->>'checkpoint_publication_contract' is distinct from 'v1'
    or job.expected_authoring_revision is distinct from p_claim->>'input_revision'
    or job.project_fence_token::text is distinct from p_claim->>'fence_token'
    or job.project_fence_version::text is distinct from p_claim->>'fence_version'
    or nullif(p_claim->>'input_revision','') is null then
    raise exception 'reference_recovery_current_claim_required'; end if;
  if not exists(select 1 from public.morpheuswire_checkpoint_publication_policy
    where gate='references' and enabled) then
    raise exception 'reference_recovery_policy_closed'; end if;
  -- This existing authority function checks owner, held/unexpired fence,
  -- consumed approval command/revision, and its exact current source vector.
  perform public.morpheuswire_assert_checkpoint_media_authority(job.project_id,
    job.owner_user_id,job.project_id||':reference_build','references',
    jsonb_build_object('fence_token',p_claim->>'fence_token'));
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=job.project_id and gate='pre_assets' for share;
  source_assets:=public.morpheuswire_approval_source_assets(job.project_id);
  if not found or source_assets='[]'::jsonb or source_assets is distinct from
      public.morpheuswire_approval_launch_source_assets(job.project_id) then
    raise exception 'reference_recovery_current_source_required'; end if;
  -- Follow the consumed approval, never a newer unapproved publication.
  if not exists (
    select 1 from public.morpheuswire_checkpoint_commands command
    join public.morpheuswire_checkpoint_publications publication
      on publication.id::text=lower(command.evidence->>'publication_id')
    where command.project_id=binding.project_id and command.command_id=binding.command_id
      and command.action='approve' and command.gate=binding.gate
      and command.actor_user_id=job.owner_user_id
      and publication.project_id=command.project_id and publication.gate=command.gate
      and publication.owner_user_id=command.actor_user_id
      and command.evidence->>'input_revision'=publication.input_revision
      and command.evidence->>'output_revision'=publication.output_revision
      and command.evidence->'source_assets'=binding.source_assets
      and command.evidence->'source_context'=binding.source_context
      and command.evidence->'review_assets'=binding.review_assets
      and command.evidence->'producer_jobs'=binding.producer_jobs
      and publication.source_assets=binding.source_assets
      and publication.source_context=binding.source_context
      and publication.review_assets=binding.review_assets
      and command.result->>'approvalRevision'=binding.approval_revision::text
      and publication.output_revision=job.expected_authoring_revision
  ) then raise exception 'reference_recovery_current_source_required'; end if;
  select * into usage from public.morpheuswire_usage_jobs where id=p_usage_job_id for share;
  if not found or usage.project_id is distinct from job.project_id
    or usage.user_id is distinct from job.owner_user_id
    or usage.pipeline_job_id is distinct from job.id then
    raise exception 'reference_recovery_original_usage_required'; end if;
  foreach charge_id in array p_billing_item_ids loop
    select * into charge from public.morpheuswire_media_item_charges where id=charge_id for share;
    if not found or charge.status<>'settled' or charge.stage<>'references'
      or charge.project_id is distinct from job.project_id or charge.user_id is distinct from job.owner_user_id
      or charge.usage_job_id is distinct from usage.id
      or charge.pipeline_job_id is null
      or charge.pipeline_job_id not in (job.id::text,job.project_id||':reference_build')
      or charge.metadata->>'authoring_revision' is distinct from job.expected_authoring_revision then
      raise exception 'reference_recovery_settled_charge_required'; end if;
    select * into purchase from public.morpheuswire_reference_purchases
      where id=md5(charge.id::text||':primary')::uuid for share;
    if not found or purchase.billing_item_id is distinct from charge.id
      or purchase.project_id is distinct from charge.project_id
      or purchase.owner_user_id is distinct from charge.user_id
      or purchase.origin_job_id is distinct from job.id or purchase.usage_job_id is distinct from usage.id
      or purchase.item_id is distinct from charge.item_id or purchase.input_hash is distinct from charge.input_hash
      or purchase.source_revision is distinct from job.expected_authoring_revision
      or purchase.provider is distinct from charge.provider or purchase.model is distinct from charge.model
      or purchase.state<>'response_received' or purchase.response_status<>'succeeded'
      or purchase.response_reference is null or purchase.provider_request_id is null
      or charge.provider_request_id is distinct from purchase.provider_request_id
      or charge.actual_cost_usd is null then
      raise exception 'reference_recovery_original_purchase_required'; end if;
    -- The same sole cost ledger must contain the immutable original observation.
    if not exists(select 1 from public.morpheuswire_token_usage cost
      where cost.billing_item_id=charge.id and cost.usage_job_id=usage.id
        and cost.project_id=charge.project_id and cost.user_id=charge.user_id
        and cost.provider=purchase.provider and cost.model=purchase.model
        and cost.metadata->>'reference_purchase_id'=purchase.id::text
        and cost.metadata->>'prediction_id'=purchase.provider_request_id) then
      raise exception 'reference_recovery_original_cost_required'; end if;
  end loop;
  return jsonb_build_object('mode','settled_recovery','may_submit',false,
    'usage_job_id',usage.id,'billing_item_ids',to_jsonb(p_billing_item_ids));
end; $$;
revoke all on function public.morpheuswire_validate_reference_recovery_claim(jsonb,uuid,uuid[])
  from public,anon,authenticated;
grant execute on function public.morpheuswire_validate_reference_recovery_claim(jsonb,uuid,uuid[])
  to service_role;

commit;
