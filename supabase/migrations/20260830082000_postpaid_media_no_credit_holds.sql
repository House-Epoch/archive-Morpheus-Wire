-- Media work is strictly post-paid. The pre-call RPC acquires only an
-- idempotency lease; it never moves credits. Settlement debits the actual
-- completed call exactly once after its durable artifact exists.

create or replace function public.economy_reserve_media_item(
    p_authorization_id uuid, p_user_id uuid, p_pipeline_job_id text,
    p_stage text, p_item_id text, p_input_hash text, p_provider text,
    p_model text, p_max_cost_usd numeric, p_reserved_credits numeric,
    p_tier_id text, p_api_markup_rate numeric,
    p_usage_job_id uuid default null, p_metadata jsonb default '{}'::jsonb
) returns jsonb language plpgsql security definer set search_path = public as $$
declare
    v_auth public.morpheuswire_media_execution_authorizations;
    v_item public.morpheuswire_media_item_charges;
    v_lease uuid := gen_random_uuid();
    v_revision text := btrim(coalesce(p_metadata->>'authoring_revision', ''));
begin
    select * into v_auth from public.morpheuswire_media_execution_authorizations
     where id = p_authorization_id for update;
    if not found or v_auth.status <> 'authorized' then
        return jsonb_build_object('transitioned', false, 'reason', 'authorization_unavailable');
    end if;
    if v_auth.actor_id <> p_user_id
       or v_auth.project_id <> split_part(p_pipeline_job_id, ':', 1)
       or v_auth.stage <> p_stage then
        return jsonb_build_object('transitioned', false, 'reason', 'authorization_scope_mismatch');
    end if;
    if v_auth.defer_authoring_binding then
        if v_revision = '' then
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

create or replace function public.economy_settle_media_item(
    p_item_charge_id uuid, p_lease_token uuid, p_actual_cost_usd numeric,
    p_settled_credits numeric, p_provider_request_id text default null,
    p_artifact_content_hash text default null, p_metadata jsonb default '{}'::jsonb
) returns jsonb language plpgsql security definer set search_path = public as $$
declare
    v_item public.morpheuswire_media_item_charges;
    v_wallet public.morpheuswire_credit_wallets;
    v_txn public.morpheuswire_credit_transactions;
    v_credits numeric := greatest(0,ceil(coalesce(p_settled_credits,0)));
    v_after numeric;
begin
    select * into v_item from public.morpheuswire_media_item_charges
     where id=p_item_charge_id for update;
    if not found then return jsonb_build_object('transitioned',false,'reason','item_not_found'); end if;
    if v_item.status='settled' then
      return jsonb_build_object('transitioned',false,'reason','already_settled',
        'status',v_item.status,'charged_credits',v_item.settled_credits);
    end if;
    if v_item.status<>'reserved' or v_item.lease_token<>p_lease_token then
      return jsonb_build_object('transitioned',false,'reason','lease_mismatch','status',v_item.status);
    end if;
    if nullif(btrim(coalesce(p_artifact_content_hash,'')),'') is null then
      return jsonb_build_object('transitioned',false,'reason','durable_artifact_required');
    end if;
    select * into v_wallet from public.morpheuswire_credit_wallets
     where user_id=v_item.user_id for update;
    if not found then return jsonb_build_object('transitioned',false,'reason','wallet_not_found'); end if;
    v_after := v_wallet.balance_credits-v_credits;
    if v_after < public.morpheuswire_overdraft_floor() then
      return jsonb_build_object('transitioned',false,'reason','insufficient_credits',
        'balance_credits',v_wallet.balance_credits,'required_credits',v_credits);
    end if;
    if v_credits>0 then
      update public.morpheuswire_credit_wallets set balance_credits=v_after,
        lifetime_spent=lifetime_spent+v_credits,updated_at=now() where user_id=v_item.user_id;
      insert into public.morpheuswire_credit_transactions
        (user_id,kind,credits,balance_after,reference_id,reference_kind,tier_id,
         api_markup_rate,description,metadata)
      values (v_item.user_id,'job_settle',-v_credits,v_after,v_item.id::text,
        'media_item',v_item.tier_id,v_item.api_markup_rate,'Charge for completed media generation',
        coalesce(p_metadata,'{}'::jsonb)||jsonb_build_object('billing_mode','postpaid_item',
        'pipeline_job_id',v_item.pipeline_job_id,'stage',v_item.stage,'item_id',v_item.item_id))
      returning * into v_txn;
    end if;
    update public.morpheuswire_media_item_charges set status='settled',
      actual_cost_usd=greatest(0,coalesce(p_actual_cost_usd,0)),settled_credits=v_credits,
      reserved_credits=0,provider_request_id=nullif(btrim(coalesce(p_provider_request_id,'')),''),
      artifact_content_hash=nullif(btrim(coalesce(p_artifact_content_hash,'')),''),
      metadata=metadata||coalesce(p_metadata,'{}'::jsonb)||jsonb_build_object('billing_mode','postpaid_item'),
      lease_token=null,settled_at=now(),updated_at=now() where id=v_item.id;
    return jsonb_build_object('transitioned',true,'reason','settled','status','settled',
      'charged_credits',v_credits,'refunded_credits',0,'transaction_id',v_txn.id);
end; $$;
