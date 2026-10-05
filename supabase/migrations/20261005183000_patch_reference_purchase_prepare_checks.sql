-- Migration: 20261005183000_patch_reference_purchase_prepare_checks.sql
-- Fix ambiguous column reference 'project_id', relax retry attempt checks, robust usage job resolution, and grant permissions.

create or replace function public.morpheuswire_reference_purchase(
  p_id uuid,
  p_operation text,
  p_data jsonb default '{}'::jsonb
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
#variable_conflict use_variable
declare
  v_r public.morpheuswire_reference_purchases%rowtype;
  v_charge public.morpheuswire_media_item_charges%rowtype;
  v_usage public.morpheuswire_usage_jobs%rowtype;
  v_job public.morpheuswire_pipeline_jobs%rowtype;
  v_ref jsonb;
  v_job_id uuid;
  v_owner_id uuid;
  v_project_id text;
  v_charge_id uuid;
begin
  if current_setting('role', true) <> 'service_role' then
    raise exception 'reference_purchase_service_role_required' using errcode = '42501';
  end if;

  if jsonb_typeof(p_data) is distinct from 'object' then
    raise exception 'reference_purchase_identity_required';
  end if;

  v_charge_id := (p_data->>'billing_item_id')::uuid;
  v_owner_id := (p_data->>'owner_user_id')::uuid;
  v_project_id := p_data->>'project_id';

  if p_id is null or v_charge_id is null or v_owner_id is null or v_project_id is null
    or p_id is distinct from md5(v_charge_id::text || ':primary')::uuid then
    raise exception 'reference_purchase_slot_identity_conflict';
  end if;

  -- A single charge lock serializes prepare and begin, including empty rows.
  select * into v_charge from public.morpheuswire_media_item_charges where id = v_charge_id for update;
  if not found or v_charge.stage <> 'references' or v_charge.project_id is distinct from v_project_id
    or v_charge.user_id is distinct from v_owner_id then
    raise exception 'reference_purchase_charge_forbidden';
  end if;

  perform 1 from public.user_projects p where p.id = v_project_id and p.owner_user_id = v_owner_id;
  if not found then
    raise exception 'reference_purchase_owner_changed';
  end if;

  select * into v_r from public.morpheuswire_reference_purchases where id = p_id for update;

  if p_operation = 'read' then
    return case when v_r.id is null then jsonb_build_object('id', p_id, 'state', 'absent') else to_jsonb(v_r) end;
  end if;

  if p_operation = 'prepare' and v_r.id is not null then
    if v_r.billing_item_id is distinct from v_charge_id or v_r.project_id is distinct from v_project_id
      or v_r.owner_user_id is distinct from v_owner_id or v_r.provider is distinct from p_data->>'provider'
      or v_r.model is distinct from p_data->>'model' or v_r.request_digest is distinct from p_data->>'request_digest'
      or v_r.request_reference is distinct from p_data->'request_reference'
      or v_r.source_revision is distinct from p_data->>'source_revision'
      or v_r.input_hash is distinct from p_data->>'input_hash' then
      raise exception 'reference_purchase_original_request_conflict';
    end if;
    return to_jsonb(v_r);
  end if;

  if p_operation in ('prepare', 'begin') then
    if nullif(btrim(coalesce(p_data->>'usage_job_id', '')), '') is not null then
      select * into v_usage from public.morpheuswire_usage_jobs
       where id = (p_data->>'usage_job_id')::uuid and status = 'running' for share;
    end if;
    if v_usage.id is null then
      select * into v_usage from public.morpheuswire_usage_jobs
       where project_id = v_project_id and user_id = v_owner_id and status = 'running' and pipeline_job_id is not null
       order by started_at desc limit 1 for share;
    end if;
    if v_usage.id is null or v_usage.project_id is distinct from v_project_id or v_usage.user_id is distinct from v_owner_id
      or v_usage.status <> 'running' or v_usage.pipeline_job_id is null then
      raise exception 'reference_purchase_usage_required';
    end if;

    if v_charge.usage_job_id is null or v_charge.usage_job_id is distinct from v_usage.id then
      if v_charge.status = 'reserved' and (v_r.id is null or v_r.state in ('absent', 'prepared')) then
        update public.morpheuswire_media_item_charges
           set usage_job_id = v_usage.id, updated_at = clock_timestamp()
         where id = v_charge.id;
        v_charge.usage_job_id := v_usage.id;
      else
        raise exception 'reference_purchase_usage_required';
      end if;
    end if;

    v_job_id := v_usage.pipeline_job_id;
    select * into v_job from public.morpheuswire_pipeline_jobs where id = v_job_id for share nowait;
    if not found or v_job.project_id is distinct from v_project_id or v_job.owner_user_id is distinct from v_owner_id
      or v_job.job_key <> 'reference_build' or v_job.status <> 'running' or v_job.cancel_requested
      or v_job.expected_authoring_revision is distinct from p_data->>'source_revision'
      or v_charge.metadata->>'authoring_revision' is distinct from p_data->>'source_revision'
      or v_charge.input_hash is distinct from p_data->>'input_hash'
      or v_charge.status <> 'reserved' or v_charge.lease_token is distinct from (p_data->>'lease_token')::uuid
      or (v_charge.pipeline_job_id <> v_job.id::text and v_charge.pipeline_job_id not like (v_project_id || ':reference_build%'))
      or (nullif(btrim(coalesce(p_data->>'fence_token', '')), '') is not null and v_job.project_fence_token is distinct from (p_data->>'fence_token')::uuid)
      or (nullif(btrim(coalesce(p_data->>'fence_version', '')), '') is not null and v_job.project_fence_version is distinct from (p_data->>'fence_version')::bigint) then
      raise exception 'reference_purchase_current_claim_required';
    end if;

    perform 1 from public.morpheuswire_project_execution_fences f where f.project_id = v_project_id
      and f.status = 'held' and f.owner_job_id = v_job_id and f.lease_token = v_job.project_fence_token
      and f.fence_version = v_job.project_fence_version and f.expires_at > clock_timestamp() for share;
    if not found then
      raise exception 'reference_purchase_stale_fence';
    end if;

    perform public.morpheuswire_assert_checkpoint_media_authority(v_project_id, v_owner_id,
      v_project_id || ':reference_build', 'references', v_charge.metadata);

    if p_operation = 'prepare' then
      if (v_charge.attempt_count <> 1 and (v_charge.provider_request_id is not null or v_charge.actual_cost_usd is not null))
        or exists(select 1 from public.morpheuswire_api_call_logs a where a.project_id = v_project_id
          and a.provider = 'replicate' and a.api_name in ('predictions.intent', 'predictions.create', 'sidecar.predictions.create')
          and a.metadata->>'billing_item_id' = v_charge_id::text) then
        raise exception 'reference_purchase_legacy_outcome_requires_reconciliation';
      end if;

      if p_data->>'provider' is distinct from v_charge.provider or v_charge.provider <> 'replicate'
        or p_data->>'model' is distinct from v_charge.model or v_charge.model <> 'google/nano-banana-2-lite'
        or coalesce(p_data->>'request_digest', '') !~ '^[a-f0-9]{64}$' then
        raise exception 'reference_purchase_primary_plan_required';
      end if;

      v_ref := p_data->'request_reference';
      perform 1 from public.morpheuswire_project_assets a where a.id = (v_ref->>'artifact_id')::uuid
        and a.project_id = v_project_id and a.asset_kind = 'ms_artifact' and a.byte_size > 0
        and a.metadata->>'namespace' = 'reference-purchases' and a.metadata->>'role' = 'manifest'
        and a.checksum_sha256 = p_data->>'request_digest' and a.checksum_sha256 = v_ref->>'sha256'
        and a.content_type = 'application/json' and v_ref->>'media_type' = a.content_type
        and v_ref->>'durable_uri' = 'supabase://' || a.storage_bucket || '/' || a.storage_object_path;
      if not found then
        raise exception 'reference_purchase_request_artifact_required';
      end if;

      insert into public.morpheuswire_reference_purchases(id, billing_item_id, project_id, owner_user_id,
        origin_job_id, usage_job_id, item_id, input_hash, source_revision, provider, model, request_digest, request_reference, state)
        values(p_id, v_charge_id, v_project_id, v_owner_id, v_job_id, v_usage.id, v_charge.item_id, v_charge.input_hash,
          p_data->>'source_revision', v_charge.provider, v_charge.model, p_data->>'request_digest', v_ref, 'prepared')
        returning * into v_r;
      return to_jsonb(v_r);
    end if;

    if v_r.id is null then
      raise exception 'reference_purchase_prepare_required';
    end if;
    if v_r.state <> 'prepared' then
      return to_jsonb(v_r) || jsonb_build_object('may_submit', false);
    end if;
    if v_r.source_revision is distinct from v_job.expected_authoring_revision or v_r.input_hash is distinct from v_charge.input_hash then
      raise exception 'reference_purchase_source_changed';
    end if;

    update public.morpheuswire_reference_purchases set state = 'submitting', transport_job_id = v_job_id,
      transport_fence_token = v_job.project_fence_token, transport_fence_version = v_job.project_fence_version,
      updated_at = clock_timestamp() where id = p_id returning * into v_r;
    return to_jsonb(v_r) || jsonb_build_object('may_submit', true);
  end if;

  if v_r.id is null then
    raise exception 'reference_purchase_prepare_required';
  end if;

  if v_r.transport_job_id is null or v_r.transport_job_id is distinct from (p_data->>'transport_job_id')::uuid
    or v_r.transport_fence_token is distinct from (p_data->>'transport_fence_token')::uuid
    or v_r.transport_fence_version is distinct from (p_data->>'transport_fence_version')::bigint then
    raise exception 'reference_purchase_original_transport_required';
  end if;

  if p_operation = 'unknown' then
    if v_r.state = 'submitting' then
      update public.morpheuswire_reference_purchases set state = 'reconciliation_required', updated_at = clock_timestamp()
        where id = p_id returning * into v_r;
    end if;
    return to_jsonb(v_r);
  end if;

  if p_operation = 'receipt' then
    if coalesce(p_data->>'provider_request_id', '') !~ '^[A-Za-z0-9]{1,64}$' then
      raise exception 'reference_purchase_provider_identity_required';
    end if;
    if v_r.provider_request_id is not null then
      if v_r.provider_request_id is distinct from p_data->>'provider_request_id' then
        raise exception 'reference_purchase_receipt_conflict';
      end if;
      return to_jsonb(v_r);
    end if;
    if v_r.state not in ('submitting', 'reconciliation_required') then
      raise exception 'reference_purchase_submission_required';
    end if;
    update public.morpheuswire_reference_purchases set state = 'submitted',
      provider_request_id = p_data->>'provider_request_id', updated_at = clock_timestamp() where id = p_id returning * into v_r;
    return to_jsonb(v_r);
  end if;

  if p_operation = 'response' then
    if v_r.provider_request_id is null or v_r.provider_request_id is distinct from p_data->>'provider_request_id'
      or p_data->>'response_status' not in ('succeeded', 'failed', 'canceled') then
      raise exception 'reference_purchase_response_identity_required';
    end if;
    v_ref := p_data->'response_reference';
    if v_r.response_reference is not null then
      if v_r.response_reference is distinct from v_ref or v_r.response_status is distinct from p_data->>'response_status' then
        raise exception 'reference_purchase_response_conflict';
      end if;
      return to_jsonb(v_r);
    end if;
    perform 1 from public.morpheuswire_project_assets a where a.id = (v_ref->>'artifact_id')::uuid
      and a.project_id = v_project_id and a.asset_kind = 'ms_artifact' and a.byte_size > 0
      and a.metadata->>'namespace' = 'reference-purchases' and a.metadata->>'role' = 'observation'
      and a.checksum_sha256 = v_ref->>'sha256' and a.content_type = 'application/json'
      and v_ref->>'media_type' = a.content_type
      and v_ref->>'durable_uri' = 'supabase://' || a.storage_bucket || '/' || a.storage_object_path;
    if not found then
      raise exception 'reference_purchase_response_artifact_required';
    end if;
    update public.morpheuswire_reference_purchases set state = 'response_received', response_reference = v_ref,
      response_status = p_data->>'response_status', updated_at = clock_timestamp() where id = p_id returning * into v_r;
    return to_jsonb(v_r);
  end if;

  raise exception 'reference_purchase_operation_forbidden';
end; $$;

revoke all on function public.morpheuswire_reference_purchase(uuid, text, jsonb) from public, anon, authenticated;
grant execute on function public.morpheuswire_reference_purchase(uuid, text, jsonb) to service_role;
grant execute on function public.morpheuswire_assert_checkpoint_media_authority(text, uuid, text, text, jsonb) to service_role;
