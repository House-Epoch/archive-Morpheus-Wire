-- Migration: 20261005170000_patch_reference_purchase_usage_and_reservation.sql
-- Fixes reference_purchase journal RPC and economy_reserve_media_item_unchecked
-- to reliably associate running usage_job_id and fence identity across worker retries.

create or replace function public.economy_reserve_media_item_unchecked(
    p_authorization_id uuid,
    p_user_id uuid,
    p_pipeline_job_id text,
    p_stage text,
    p_item_id text,
    p_input_hash text,
    p_provider text,
    p_model text,
    p_max_cost_usd numeric,
    p_reserved_credits numeric,
    p_tier_id text,
    p_api_markup_rate numeric,
    p_usage_job_id uuid default null,
    p_metadata jsonb default '{}'::jsonb
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
    v_auth public.morpheuswire_media_execution_authorizations;
    v_item public.morpheuswire_media_item_charges;
    v_lease uuid := gen_random_uuid();
    v_revision text;
begin
    select * into v_auth from public.morpheuswire_media_execution_authorizations
     where id = p_authorization_id for update;
    if not found then
        return jsonb_build_object('transitioned', false, 'reason', 'authorization_not_found');
    end if;
    if v_auth.status <> 'active' or v_auth.stage <> p_stage then
        return jsonb_build_object('transitioned', false, 'reason', 'authorization_inactive');
    end if;

    v_revision := p_metadata->>'authoring_revision';
    if v_auth.defer_authoring_binding then
        if nullif(btrim(coalesce(v_revision, '')), '') is null then
            return jsonb_build_object('transitioned', false, 'reason', 'authoring_revision_missing');
        end if;
        update public.morpheuswire_media_execution_authorizations
           set authoring_revision=v_revision, defer_authoring_binding=false, updated_at=now()
         where id=v_auth.id;
    elsif v_auth.authoring_revision <> v_revision then
        return jsonb_build_object('transitioned', false, 'reason', 'authoring_revision_mismatch');
    end if;

    insert into public.morpheuswire_media_item_charges
      (authorization_id,user_id,project_id,pipeline_job_id,stage,item_id,input_hash,
       provider,model,max_cost_usd,tier_id,api_markup_rate,usage_job_id,metadata)
    values
      (p_authorization_id,p_user_id,v_auth.project_id,p_pipeline_job_id,p_stage,
       p_item_id,p_input_hash,coalesce(p_provider,''),coalesce(p_model,''),
       greatest(0,coalesce(p_max_cost_usd,0)),p_tier_id,p_api_markup_rate,
       p_usage_job_id,coalesce(p_metadata,'{}'::jsonb))
    on conflict (authorization_id,stage,item_id,input_hash) do nothing;

    select * into v_item from public.morpheuswire_media_item_charges
     where authorization_id=p_authorization_id and stage=p_stage
       and item_id=p_item_id and input_hash=p_input_hash for update;
    if v_item.status='settled' then
        return jsonb_build_object('transitioned',false,'reason','already_settled',
          'status',v_item.status,'item_charge_id',v_item.id,'settled_credits',v_item.settled_credits);
    end if;
    if v_item.status='reserved' then
        if p_usage_job_id is not null and (v_item.usage_job_id is null or v_item.usage_job_id is distinct from p_usage_job_id) then
            update public.morpheuswire_media_item_charges set
                usage_job_id = p_usage_job_id,
                metadata = metadata || coalesce(p_metadata, '{}'::jsonb),
                updated_at = now()
            where id = v_item.id returning * into v_item;
        elsif p_metadata is not null and p_metadata <> '{}'::jsonb then
            update public.morpheuswire_media_item_charges set
                metadata = metadata || coalesce(p_metadata, '{}'::jsonb),
                updated_at = now()
            where id = v_item.id returning * into v_item;
        end if;
        return jsonb_build_object('transitioned',false,'reason','already_reserved',
          'status',v_item.status,'item_charge_id',v_item.id,'lease_token',v_item.lease_token,
          'reserved_at',v_item.reserved_at,'reserved_credits',0,'metadata',v_item.metadata);
    end if;
    if v_item.status='cancelled' then
        return jsonb_build_object('transitioned',false,'reason','item_cancelled','item_charge_id',v_item.id);
    end if;

    update public.morpheuswire_media_item_charges set status='reserved',
      pipeline_job_id=p_pipeline_job_id, provider=coalesce(p_provider,''),
      model=coalesce(p_model,''), max_cost_usd=greatest(0,coalesce(p_max_cost_usd,0)),
      reserved_credits=0, settled_credits=0, tier_id=p_tier_id,
      api_markup_rate=p_api_markup_rate, usage_job_id=coalesce(p_usage_job_id,usage_job_id),
      lease_token=v_lease, attempt_count=attempt_count+1, last_failure=null,
      metadata=metadata||coalesce(p_metadata,'{}'::jsonb)||jsonb_build_object('billing_mode','postpaid_item'),
      reserved_at=now(), settled_at=null, updated_at=now() where id=v_item.id;
    return jsonb_build_object('transitioned',true,'reason','reserved','status','reserved',
      'item_charge_id',v_item.id,'lease_token',v_lease,'reserved_credits',0);
end; $$;
revoke all on function public.economy_reserve_media_item_unchecked(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb)
  from public,anon,authenticated,service_role;

create or replace function public.morpheuswire_reference_purchase(
  p_id uuid,
  p_operation text,
  p_data jsonb default '{}'::jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  r public.morpheuswire_reference_purchases%rowtype;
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
    if nullif(btrim(coalesce(p_data->>'usage_job_id','')),'') is not null then
      select * into usage from public.morpheuswire_usage_jobs
       where id=(p_data->>'usage_job_id')::uuid for share;
    else
      select * into usage from public.morpheuswire_usage_jobs
       where project_id=project_id and user_id=owner_id and status='running' and pipeline_job_id is not null
       order by started_at desc limit 1 for share;
    end if;
    if not found or usage.project_id is distinct from project_id or usage.user_id is distinct from owner_id
      or usage.status<>'running' or usage.pipeline_job_id is null then
      raise exception 'reference_purchase_usage_required'; end if;

    if charge.usage_job_id is null or charge.usage_job_id is distinct from usage.id then
      if charge.status='reserved' and (r.id is null or r.state in ('absent','prepared')) then
        update public.morpheuswire_media_item_charges
           set usage_job_id=usage.id, updated_at=clock_timestamp()
         where id=charge.id;
        charge.usage_job_id:=usage.id;
      else
        raise exception 'reference_purchase_usage_required';
      end if;
    end if;

    job_id:=usage.pipeline_job_id;
    select * into job from public.morpheuswire_pipeline_jobs where id=job_id for share nowait;
    if not found or job.project_id is distinct from project_id or job.owner_user_id is distinct from owner_id
      or job.job_key<>'reference_build' or job.status<>'running' or job.cancel_requested
      or job.expected_authoring_revision is distinct from p_data->>'source_revision'
      or charge.metadata->>'authoring_revision' is distinct from p_data->>'source_revision'
      or charge.input_hash is distinct from p_data->>'input_hash'
      or charge.status<>'reserved' or charge.lease_token is distinct from (p_data->>'lease_token')::uuid
      or charge.pipeline_job_id not in (job.id::text,project_id||':reference_build')
      or (nullif(btrim(coalesce(p_data->>'fence_token','')),'') is not null and job.project_fence_token is distinct from (p_data->>'fence_token')::uuid)
      or (nullif(btrim(coalesce(p_data->>'fence_version','')),'') is not null and job.project_fence_version is distinct from (p_data->>'fence_version')::bigint) then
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
