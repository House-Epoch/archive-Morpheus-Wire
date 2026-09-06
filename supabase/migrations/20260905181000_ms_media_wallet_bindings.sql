-- Media attempt recovery reuses the exact post-paid wallet lease; it must not
-- release a paid reservation merely because a different worker is recovering.
begin;
alter table public.morpheuswire_production_attempts add column media_wallet jsonb;

create function public.morpheuswire_bind_production_media_wallet(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_item_charge_id uuid,p_lease_token uuid
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  binding jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.category not in ('image','video') then raise exception 'production_media_attempt_unavailable'; end if;
  select * into wallet from public.morpheuswire_media_item_charges where id=p_item_charge_id for update;
  if not found or wallet.user_id is distinct from p_owner_user_id or wallet.project_id is distinct from budget.project_id
     or wallet.item_id is distinct from attempt.target_id or wallet.input_hash is distinct from attempt.request_digest
     or wallet.provider is distinct from attempt.tariff_snapshot->>'provider' or wallet.model is distinct from attempt.tariff_snapshot->>'model'
     or wallet.stage is distinct from (case when attempt.category='video' then 'clips' else 'frames' end)
     or wallet.metadata->>'production_attempt_id' is distinct from p_attempt_id::text then
    raise exception 'production_media_wallet_identity_conflict';
  end if;
  binding:=jsonb_build_object('item_charge_id',p_item_charge_id,'lease_token',p_lease_token,'stage',wallet.stage);
  if attempt.media_wallet is not null then
    if attempt.media_wallet is distinct from binding then raise exception 'production_media_wallet_binding_conflict'; end if;
    return to_jsonb(attempt);
  end if;
  if attempt.status<>'reserved' or budget.state<>'authorized' or attempt.revision_stamp is distinct from budget.revision_stamp
     or wallet.status<>'reserved' or wallet.lease_token is distinct from p_lease_token
     or wallet.max_cost_usd*1000000<attempt.maximum_micro_usd then raise exception 'production_media_wallet_unavailable'; end if;
  update public.morpheuswire_production_attempts set media_wallet=binding,updated_at=now()
    where id=p_attempt_id returning * into attempt;
  return to_jsonb(attempt);
end;
$$;

create function public.morpheuswire_begin_media_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_request_digest text
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.category not in ('image','video') or attempt.media_wallet is null then
    raise exception 'production_media_wallet_required';
  end if;
  if attempt.status='reserved' then
    perform 1 from public.morpheuswire_media_item_charges w
      join public.morpheuswire_media_execution_authorizations a on a.id=w.authorization_id
      where w.id=(attempt.media_wallet->>'item_charge_id')::uuid
        and w.lease_token=(attempt.media_wallet->>'lease_token')::uuid and w.status='reserved'
        and w.user_id=p_owner_user_id and w.project_id=budget.project_id and w.input_hash=p_request_digest
        and a.status='authorized' and a.actor_id=p_owner_user_id and a.project_id=budget.project_id and a.stage=w.stage
        and a.authoring_revision=w.metadata->>'authoring_revision'
        and a.authoring_revision=budget.revision_stamp->>'story_revision'
        and a.metadata->>'mode'='ms.director'
        and a.metadata->>'production_run_id'=p_run_id::text
        and a.metadata->>'budget_revision'=budget.revision_stamp->>'budget_revision'
        and w.metadata->>'production_run_id'=p_run_id::text
        and w.metadata->>'mode'='ms.director'
        and w.metadata->>'budget_revision'=attempt.revision_stamp->>'budget_revision' for share of w,a;
    if not found then raise exception 'production_media_wallet_authorization_expired'; end if;
  end if;
  return public.morpheuswire_begin_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_job_id,p_fence_token,p_fence_version,p_request_digest);
end;
$$;
create function public.morpheuswire_settle_media_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_actual_micro_usd bigint,p_actual_generated_ms bigint,
  p_artifact_id uuid,p_terminal_receipt jsonb,p_cost_basis text,p_provider_cost_ticks bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  usage_job public.morpheuswire_usage_jobs%rowtype;
  existing public.morpheuswire_token_usage%rowtype;
  usage_metadata jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.category not in ('image','video') or attempt.media_wallet is null or attempt.response_manifest is null then
    raise exception 'production_media_paid_evidence_required';
  end if;
  select * into wallet from public.morpheuswire_media_item_charges where id=(attempt.media_wallet->>'item_charge_id')::uuid for share;
  if not found or wallet.user_id is distinct from p_owner_user_id or wallet.project_id is distinct from budget.project_id
     or wallet.status<>'settled' or wallet.actual_cost_usd*1000000 is distinct from p_actual_micro_usd::numeric
     or wallet.provider_request_id is distinct from attempt.provider_request_id then raise exception 'production_media_wallet_unsettled'; end if;
  perform 1 from public.morpheuswire_project_assets where id=p_artifact_id and project_id=budget.project_id
    and checksum_sha256=wallet.artifact_content_hash and asset_kind='ms_artifact'
    and metadata->>'role'=case when attempt.category='image' then 'frame' else 'clip' end;
  if not found then raise exception 'production_media_wallet_artifact_mismatch'; end if;
  select * into usage_job from public.morpheuswire_usage_jobs where id=wallet.usage_job_id;
  if not found or usage_job.project_id is distinct from budget.project_id or usage_job.user_id is distinct from p_owner_user_id then
    raise exception 'production_media_usage_attribution_required';
  end if;
  if p_cost_basis is null or p_cost_basis not in ('provider_invoice','observed_units_at_authorized_fee_inclusive_tariff')
     or (p_cost_basis='provider_invoice' and (p_provider_cost_ticks is null or p_provider_cost_ticks<0
       or ceil(p_provider_cost_ticks::numeric/10000)<>p_actual_micro_usd))
     or (p_cost_basis<>'provider_invoice' and p_provider_cost_ticks is not null) then raise exception 'production_media_actual_cost_invalid'; end if;
  usage_metadata:=jsonb_build_object('production_run_id',p_run_id,'production_attempt_id',p_attempt_id,
    'request_digest',attempt.request_digest,'response_manifest',attempt.response_manifest,
    'output_artifact_id',p_artifact_id,'cost_basis',p_cost_basis,'tariff_revision',attempt.tariff_snapshot->>'revision',
    'actual_generated_ms',p_actual_generated_ms);
  select * into existing from public.morpheuswire_token_usage where id=p_attempt_id;
  if found then
    if existing.usage_job_id is distinct from wallet.usage_job_id or existing.billing_item_id is distinct from wallet.id
       or existing.request_id is distinct from attempt.provider_request_id or existing.metadata is distinct from usage_metadata
       or existing.estimated_cost_usd is distinct from p_actual_micro_usd::numeric/1000000
       or existing.provider_cost_ticks is distinct from p_provider_cost_ticks then raise exception 'production_media_usage_identity_conflict'; end if;
  else
    insert into public.morpheuswire_token_usage(id,usage_job_id,billing_item_id,project_id,team_id,user_id,provider,model,
      request_kind,request_id,input_tokens,output_tokens,cached_input_tokens,reasoning_tokens,
      estimated_cost_usd,rate_card_estimate_usd,provider_cost_ticks,provider_reported_cost_usd,metadata)
    values(p_attempt_id,wallet.usage_job_id,wallet.id,budget.project_id,usage_job.team_id,p_owner_user_id,
      attempt.tariff_snapshot->>'provider',attempt.tariff_snapshot->>'model',attempt.category,attempt.provider_request_id,
      0,0,0,0,p_actual_micro_usd::numeric/1000000,p_actual_micro_usd::numeric/1000000,p_provider_cost_ticks,
      case when p_cost_basis='provider_invoice' then p_provider_cost_ticks::numeric/10000000000 else null end,usage_metadata);
  end if;
  return public.morpheuswire_settle_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
    p_actual_generated_ms,'delivered',p_artifact_id,p_terminal_receipt);
end;
$$;
revoke all on function public.morpheuswire_bind_production_media_wallet(uuid,uuid,uuid,uuid,uuid),
  public.morpheuswire_begin_media_request(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_media_request(uuid,uuid,uuid,bigint,bigint,uuid,jsonb,text,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_bind_production_media_wallet(uuid,uuid,uuid,uuid,uuid),
  public.morpheuswire_begin_media_request(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_media_request(uuid,uuid,uuid,bigint,bigint,uuid,jsonb,text,bigint) to service_role;
commit;
