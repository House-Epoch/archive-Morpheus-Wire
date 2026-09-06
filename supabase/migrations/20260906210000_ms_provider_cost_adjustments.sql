-- Append-only, evidence-bound accounting corrections. No wallet, usage,
-- receipt, attempt, budget, timing counter or discrepancy state is rewritten.
begin;
create table public.morpheuswire_provider_cost_adjustments (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_budgets(id) on delete restrict,
  attempt_id uuid not null unique references public.morpheuswire_production_attempts(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  project_id text not null references public.user_projects(id) on delete restrict,
  response_sha256 text not null check (response_sha256 ~ '^[a-f0-9]{64}$'),
  billing_config_sha256 text not null check (billing_config_sha256 ~ '^[a-f0-9]{64}$'),
  original_micro_usd bigint not null check (original_micro_usd > 0),
  corrected_micro_usd bigint not null check (corrected_micro_usd > 0),
  adjustment_micro_usd bigint not null check (adjustment_micro_usd < 0),
  wallet_credit_adjustment bigint not null check (wallet_credit_adjustment = 0),
  proposal_reference jsonb not null,
  proposal jsonb not null,
  created_at timestamptz not null default now(),
  check (corrected_micro_usd = original_micro_usd + adjustment_micro_usd),
  unique(attempt_id,response_sha256,billing_config_sha256)
);
alter table public.morpheuswire_provider_cost_adjustments enable row level security;
revoke all on public.morpheuswire_provider_cost_adjustments from public,anon,authenticated,service_role;
grant select on public.morpheuswire_provider_cost_adjustments to service_role;
create policy mw_provider_cost_adjustment_service_read on public.morpheuswire_provider_cost_adjustments
  for select to service_role using (true);

create function public.morpheuswire_reject_cost_adjustment_mutation()
returns trigger language plpgsql set search_path=public,pg_temp as $$
begin raise exception 'provider_cost_adjustment_immutable'; end;
$$;
create trigger mw_provider_cost_adjustment_immutable before update or delete
  on public.morpheuswire_provider_cost_adjustments for each row
  execute function public.morpheuswire_reject_cost_adjustment_mutation();

create function public.morpheuswire_append_provider_cost_adjustment(
  p_owner_user_id uuid,p_proposal_reference jsonb,p_proposal_canonical text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  p_proposal jsonb;
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  usage_row public.morpheuswire_token_usage%rowtype;
  existing public.morpheuswire_provider_cost_adjustments%rowtype;
  reference jsonb; role_name text;
  original_cost bigint; corrected_cost bigint; delta bigint; credits numeric;
  tariff jsonb; meter jsonb;
begin
  if p_proposal_canonical is null or octet_length(p_proposal_canonical)>4194304
    or encode(sha256(convert_to(p_proposal_canonical,'UTF8')),'hex') is distinct from p_proposal_reference->>'sha256' then
    raise exception 'provider_cost_adjustment_reviewed_bytes_conflict';
  end if;
  p_proposal:=p_proposal_canonical::jsonb;
  if p_proposal->>'format' is distinct from 'ms.provider_cost_adjustment/v1'
    or p_proposal->>'owner_user_id' is distinct from p_owner_user_id::text
    or p_proposal->>'basis' is distinct from 'provider_metric_at_original_authorized_fee_inclusive_tariff'
    or p_proposal->'preserve_media_discrepancy' is distinct from 'true'::jsonb
    or p_proposal->'wallet_credit_adjustment' is distinct from '0'::jsonb
    or p_proposal->>'billing_metric' is distinct from 'video_output_duration_seconds'
    or coalesce(p_proposal->>'billing_config_sha256','') !~ '^[a-f0-9]{64}$' then
    raise exception 'provider_cost_adjustment_contract_invalid';
  end if;
  select * into budget from public.morpheuswire_production_budgets where id=(p_proposal->>'run_id')::uuid for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id
    or budget.project_id is distinct from p_proposal->>'project_id' then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.user_projects where id=budget.project_id and owner_user_id=p_owner_user_id for share;
  if not found then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts
    where id=(p_proposal->>'attempt_id')::uuid and run_id=budget.id for update;
  if not found or attempt.status<>'complete' or attempt.category<>'video' or attempt.outcome<>'delivered'
    or attempt.provider_request_id is distinct from p_proposal->>'provider_request_id'
    or attempt.response_manifest is distinct from p_proposal->'response_reference'
    or attempt.input_manifest is distinct from p_proposal->'request_reference'
    or to_jsonb(attempt) is distinct from p_proposal->'original'->'attempt' then
    raise exception 'provider_cost_adjustment_original_attempt_conflict';
  end if;
  select * into wallet from public.morpheuswire_media_item_charges
    where id=(attempt.media_wallet->>'item_charge_id')::uuid for share;
  if not found or wallet.status<>'settled' or wallet.user_id is distinct from p_owner_user_id
    or wallet.project_id is distinct from budget.project_id or wallet.stage<>'clips'
    or wallet.provider_request_id is distinct from attempt.provider_request_id
    or wallet.item_id is distinct from attempt.target_id or wallet.input_hash is distinct from attempt.request_digest
    or wallet.provider<>'replicate' or wallet.model<>'bytedance/seedance-2.5'
    or to_jsonb(wallet) is distinct from p_proposal->'original'->'wallet' then
    raise exception 'provider_cost_adjustment_original_wallet_conflict';
  end if;
  select * into usage_row from public.morpheuswire_token_usage where id=attempt.id for share;
  if not found or usage_row.user_id is distinct from p_owner_user_id or usage_row.project_id is distinct from budget.project_id
    or usage_row.billing_item_id is distinct from wallet.id or usage_row.usage_job_id is distinct from wallet.usage_job_id
    or usage_row.request_id is distinct from attempt.provider_request_id
    or usage_row.provider_cost_ticks is not null or usage_row.provider_reported_cost_usd is not null
    or usage_row.metadata->>'cost_basis' is distinct from 'observed_units_at_authorized_fee_inclusive_tariff'
    or to_jsonb(usage_row) is distinct from p_proposal->'original'->'usage' then
    raise exception 'provider_cost_adjustment_original_usage_conflict';
  end if;
  original_cost:=(p_proposal->>'original_micro_usd')::bigint;
  corrected_cost:=(p_proposal->>'corrected_micro_usd')::bigint;
  delta:=(p_proposal->>'adjustment_micro_usd')::bigint;
  credits:=(p_proposal->>'settled_credits')::numeric;
  if original_cost is null or corrected_cost is null or delta is null or credits is null
    or original_cost is distinct from attempt.actual_micro_usd
    or original_cost::numeric is distinct from wallet.actual_cost_usd*1000000
    or original_cost::numeric is distinct from usage_row.estimated_cost_usd*1000000
    or credits is distinct from wallet.settled_credits
    or corrected_cost<=0 or corrected_cost>=original_cost or corrected_cost-original_cost<>delta then
    raise exception 'provider_cost_adjustment_amount_conflict';
  end if;
  -- The installed unit conversion is ceil(provider microUSD / 35000), with
  -- one credit for a positive amount. This bounded correction cannot alter it.
  if ceil(original_cost::numeric/35000)<>credits or ceil(corrected_cost::numeric/35000)<>credits then
    raise exception 'provider_cost_adjustment_wallet_change_forbidden';
  end if;
  tariff:=attempt.tariff_snapshot;
  select value into meter from jsonb_array_elements(tariff->'meters') where value->>'name'='generated_ms';
  if tariff->>'provider' is distinct from 'replicate' or tariff->>'model' is distinct from 'bytedance/seedance-2.5'
    or tariff->'fees_and_taxes_included' is distinct from 'true'::jsonb
    or tariff->'fixed_micro_usd' is distinct from '0'::jsonb or tariff->'surcharge_basis_points' is distinct from '0'::jsonb
    or (tariff->'additional_max_micro_usd' is not null and tariff->'additional_max_micro_usd' not in ('0'::jsonb,'null'::jsonb))
    or (select count(*) from jsonb_array_elements(tariff->'meters') where value->>'name'='generated_ms')<>1
    or jsonb_array_length(tariff->'meters') not in (1,2)
    or exists(select 1 from jsonb_array_elements(tariff->'meters') where value->>'name' is distinct from 'generated_ms'
      and (value->>'name' is distinct from 'input_images' or value->'micro_usd_per_unit' is distinct from '0'::jsonb
        or value->'units_per_price' is distinct from '1'::jsonb))
    or (p_proposal->>'unit_micro_usd')::numeric is null or (p_proposal->>'unit_micro_usd')::numeric<=0
    or (p_proposal->>'provider_quantity')::numeric is null or (p_proposal->>'provider_quantity')::numeric<=0
    or (meter->>'units_per_price')::numeric is null or (meter->>'units_per_price')::numeric<=0
    or (meter->>'micro_usd_per_unit')::numeric*1000 is distinct from
      (p_proposal->>'unit_micro_usd')::numeric*(meter->>'units_per_price')::numeric
    or ceil((p_proposal->>'provider_quantity')::numeric*(p_proposal->>'unit_micro_usd')::numeric) is distinct from corrected_cost::numeric then
    raise exception 'provider_cost_adjustment_tariff_conflict';
  end if;
  -- Storage bytes are rehashed by the service. This transaction pins every
  -- immutable registered reference under locks before appending its proof.
  for reference,role_name in select value,case when key='response' then 'observation' else 'manifest' end
    from jsonb_each(jsonb_build_object('proposal',p_proposal_reference,'response',p_proposal->'response_reference',
      'request',p_proposal->'request_reference','proof',p_proposal->'billing_proof_reference')) loop
    perform 1 from public.morpheuswire_project_assets a
      where a.id=(reference->>'artifact_id')::uuid and a.project_id=budget.project_id
        and a.asset_kind='ms_artifact' and a.metadata->>'namespace'='production' and a.metadata->>'role'=role_name
        and a.checksum_sha256=reference->>'sha256' and a.content_type='application/json' and a.byte_size>0
        and reference->>'media_type'='application/json'
        and a.storage_object_path=budget.project_id||'/ms/production/'||role_name||'/'||a.id::text||'/'||a.checksum_sha256
        and reference->>'durable_uri'='supabase://'||a.storage_bucket||'/'||a.storage_object_path for share;
    if not found then raise exception 'provider_cost_adjustment_evidence_conflict'; end if;
  end loop;
  select * into existing from public.morpheuswire_provider_cost_adjustments where attempt_id=attempt.id;
  if found then
    if existing.id is distinct from (p_proposal->>'adjustment_id')::uuid
      or existing.proposal is distinct from p_proposal or existing.proposal_reference is distinct from p_proposal_reference then
      raise exception 'provider_cost_adjustment_replay_conflict';
    end if;
    return jsonb_build_object('appended',false,'adjustment',to_jsonb(existing));
  end if;
  insert into public.morpheuswire_provider_cost_adjustments(id,run_id,attempt_id,owner_user_id,project_id,
    response_sha256,billing_config_sha256,original_micro_usd,corrected_micro_usd,adjustment_micro_usd,
    wallet_credit_adjustment,proposal_reference,proposal)
  values((p_proposal->>'adjustment_id')::uuid,budget.id,attempt.id,p_owner_user_id,budget.project_id,
    p_proposal->'response_reference'->>'sha256',p_proposal->>'billing_config_sha256',original_cost,corrected_cost,delta,
    0,p_proposal_reference,p_proposal) returning * into existing;
  return jsonb_build_object('appended',true,'adjustment',to_jsonb(existing));
end;
$$;

create function public.morpheuswire_provider_cost_totals(p_run_id uuid,p_owner_user_id uuid)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; delta bigint;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select coalesce(sum(adjustment_micro_usd),0) into delta from public.morpheuswire_provider_cost_adjustments where run_id=p_run_id;
  return jsonb_build_object('run_id',budget.id,'original_committed_micro_usd',budget.committed_micro_usd,
    'adjustment_micro_usd',delta,'effective_committed_micro_usd',budget.committed_micro_usd+delta,
    'held_micro_usd',budget.held_micro_usd,'state',budget.state,'wallet_credit_adjustment',0,
    'spending_authority_changed',false);
end;
$$;
revoke all on function public.morpheuswire_reject_cost_adjustment_mutation(),
  public.morpheuswire_append_provider_cost_adjustment(uuid,jsonb,text),
  public.morpheuswire_provider_cost_totals(uuid,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_append_provider_cost_adjustment(uuid,jsonb,text),
  public.morpheuswire_provider_cost_totals(uuid,uuid) to service_role;
commit;
