-- Migration: 20261005180000_fix_reservation_auth_status.sql
-- Allow status = 'authorized' in economy_reserve_media_item_unchecked (matching canonical authorization status)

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
    if v_auth.status not in ('authorized', 'active') or v_auth.stage <> p_stage then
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
