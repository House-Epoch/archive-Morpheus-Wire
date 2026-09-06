-- Operator-only full audiovisual inspection: two finite priced requests, no
-- acceptance authority. Existing xAI director functions remain unchanged.
begin;

create table public.morpheuswire_av_observation_authorizations (
  attempt_id uuid primary key references public.morpheuswire_production_attempts(id),
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  request_profile_id text not null check(request_profile_id in ('gemini31_av_24fps_v1','whisper_diarization_120s_v1')),
  approval_reference jsonb not null,
  approval jsonb not null,
  created_at timestamptz not null default now(),
  unique(run_id,request_profile_id)
);
alter table public.morpheuswire_av_observation_authorizations enable row level security;
revoke all on public.morpheuswire_av_observation_authorizations from public,anon,authenticated;
grant select,insert on public.morpheuswire_av_observation_authorizations to service_role;
create policy av_observation_service_only on public.morpheuswire_av_observation_authorizations
  for all to service_role using(true) with check(true);

create function public.morpheuswire_av_authorization_immutable()
returns trigger language plpgsql set search_path = public, pg_temp as $$
begin raise exception 'av_authorization_immutable'; end;
$$;
create trigger av_authorization_immutable before update or delete
  on public.morpheuswire_av_observation_authorizations
  for each row execute function public.morpheuswire_av_authorization_immutable();

create function public.morpheuswire_av_require_reference(p_reference jsonb,p_project_id text,p_role text,p_mime text)
returns void language plpgsql security invoker set search_path = public, pg_temp as $$
begin
  if jsonb_typeof(p_reference) is distinct from 'object'
    or p_reference-array['artifact_id','sha256','media_type','durable_uri'] <> '{}'::jsonb
    or coalesce(p_reference->>'sha256','') !~ '^[a-f0-9]{64}$' then raise exception 'av_reference_invalid'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_reference->>'artifact_id')::uuid
    and project_id=p_project_id and asset_kind='ms_artifact' and byte_size>0 and content_type=p_mime
    and metadata->>'role'=p_role and metadata->>'namespace'='production'
    and checksum_sha256=p_reference->>'sha256' and p_reference->>'media_type'=content_type
    and storage_object_path=p_project_id||'/ms/production/'||p_role||'/'||id::text||'/'||checksum_sha256
    and p_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'av_owned_immutable_reference_required'; end if;
end;
$$;

create function public.morpheuswire_reserve_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_target_id text,p_request_digest text,
  p_tariff_snapshot jsonb,p_revision_stamp jsonb,p_input_manifest jsonb,p_usage_job_id uuid,
  p_approval_reference jsonb,p_approval_canonical text
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  previous public.morpheuswire_av_observation_authorizations%rowtype;
  approval_body jsonb;
  profile text;
  expected_tariff jsonb;
  maximum bigint;
  recorded timestamptz;
  expiry timestamptz;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform public.morpheuswire_av_require_reference(p_approval_reference,budget.project_id,'manifest','application/json');
  if p_approval_canonical is null or octet_length(p_approval_canonical)>1000000
    or encode(sha256(convert_to(p_approval_canonical,'UTF8')),'hex') is distinct from p_approval_reference->>'sha256' then
    raise exception 'av_exact_approval_bytes_required';
  end if;
  approval_body:=p_approval_canonical::jsonb;
  if jsonb_typeof(approval_body) is distinct from 'object'
    or approval_body-array['format','project_id','owner_user_id','run_id','source_reference','request_profile_ids',
      'maximum_micro_usd','evidence_sha256','automatic_acceptance','operator_authorized','reason','recorded_at',
      'expires_at','revision_stamp','evidence_reference'] <> '{}'::jsonb
    or approval_body->>'format' is distinct from 'ms.operator_av_approval/v1'
    or approval_body->>'project_id' is distinct from budget.project_id
    or approval_body->>'owner_user_id' is distinct from p_owner_user_id::text
    or approval_body->>'run_id' is distinct from p_run_id::text
    or approval_body->'revision_stamp' is distinct from p_revision_stamp
    or approval_body->'request_profile_ids' is distinct from '["gemini31_av_24fps_v1","whisper_diarization_120s_v1"]'::jsonb
    or approval_body->'maximum_micro_usd' is distinct from '6000000'::jsonb
    or approval_body->>'evidence_sha256' is distinct from 'dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8'
    or approval_body->'automatic_acceptance' is distinct from 'false'::jsonb
    or approval_body->'operator_authorized' is distinct from 'true'::jsonb
    or coalesce(approval_body->>'recorded_at','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T.*(Z|[+-][0-9]{2}:[0-9]{2})$'
    or coalesce(approval_body->>'expires_at','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T.*(Z|[+-][0-9]{2}:[0-9]{2})$'
    or jsonb_typeof(approval_body->'reason') is distinct from 'string' or length(btrim(approval_body->>'reason'))=0 then
    raise exception 'av_operator_approval_required';
  end if;
  perform public.morpheuswire_av_require_reference(approval_body->'source_reference',budget.project_id,'clip','video/mp4');
  perform public.morpheuswire_av_require_reference(approval_body->'evidence_reference',budget.project_id,'manifest','application/json');
  if approval_body#>>'{evidence_reference,sha256}' is distinct from approval_body->>'evidence_sha256' then
    raise exception 'av_exact_evidence_required';
  end if;
  if p_target_id=(approval_body#>>'{source_reference,artifact_id}')||':av_audit' then
    profile:='gemini31_av_24fps_v1'; maximum:=5800000;
    expected_tariff:=jsonb_build_object('provider','replicate','model','google/gemini-3.1-pro','operation','av_observation',
      'meters','[{"name":"input_tokens","micro_usd_per_unit":4,"units_per_price":1,"maximum_quantity":1048576},
        {"name":"output_tokens","micro_usd_per_unit":18,"units_per_price":1,"maximum_quantity":65536}]'::jsonb,
      'additional_max_micro_usd',426048);
  elsif p_target_id=(approval_body#>>'{source_reference,artifact_id}')||':audio_audit' then
    profile:='whisper_diarization_120s_v1'; maximum:=200000;
    expected_tariff:=jsonb_build_object('provider','replicate','model','thomasmol/whisper-diarization','operation','audio_observation',
      'meters','[{"name":"compute_ms","micro_usd_per_unit":975,"units_per_price":1000,"maximum_quantity":120000}]'::jsonb,
      'additional_max_micro_usd',83000);
  else raise exception 'av_exact_source_target_required'; end if;
  expected_tariff:=expected_tariff||jsonb_build_object('revision',budget.plan->>'tariff_revision',
    'recorded_at',p_tariff_snapshot->>'recorded_at','fixed_micro_usd',0,'surcharge_basis_points',0,
    'fees_and_taxes_included',false,'maximum_micro_usd',maximum);
  if p_tariff_snapshot is distinct from expected_tariff or coalesce(p_tariff_snapshot->>'recorded_at','')=''
    then raise exception 'av_finite_tariff_required'; end if;
  if coalesce((budget.plan->>'authorized_micro_usd')::bigint,0) not between 1 and 6000000
    or budget.plan->'agent_call_cap' is distinct from '2'::jsonb
    or budget.plan->'image_attempt_cap' is distinct from '0'::jsonb
    or budget.plan->'video_attempt_cap' is distinct from '0'::jsonb
    or budget.plan->'generated_video_ms_cap' is distinct from '0'::jsonb
    or budget.plan->'delivered_video_ms_cap' is distinct from '0'::jsonb
    or budget.plan->'repair_hold_micro_usd' is distinct from '0'::jsonb
    or budget.plan->'contract_repair_call_cap' is distinct from '0'::jsonb
    or budget.plan->'semantic_replan_cap' is distinct from '0'::jsonb then
    raise exception 'av_dedicated_two_call_budget_required';
  end if;
  perform 1 from public.morpheuswire_usage_jobs where id=p_usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'av_usage_job_forbidden'; end if;
  if exists(select 1 from public.morpheuswire_av_observation_authorizations a where a.run_id=p_run_id
    and (a.approval_reference is distinct from p_approval_reference or a.approval is distinct from approval_body)) then
    raise exception 'av_run_approval_conflict'; end if;
  select * into previous from public.morpheuswire_av_observation_authorizations where run_id=p_run_id and request_profile_id=profile;
  if found then
    if previous.attempt_id is distinct from p_attempt_id or previous.approval_reference is distinct from p_approval_reference
      or previous.approval is distinct from approval_body then raise exception 'av_profile_already_authorized'; end if;
  else
    recorded:=(approval_body->>'recorded_at')::timestamptz; expiry:=(approval_body->>'expires_at')::timestamptz;
    if recorded is null or expiry is null or recorded>now() or expiry<=now() or expiry<=recorded
      or expiry-recorded>interval '24 hours' then raise exception 'av_approval_expired'; end if;
    if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id) then
      raise exception 'av_unbound_attempt_exists'; end if;
  end if;
  perform public.morpheuswire_reserve_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,
    'agent',false,p_request_digest,p_tariff_snapshot,p_revision_stamp,maximum,0,'normal',p_input_manifest);
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if attempt.usage_job_id is not null then
    if attempt.usage_job_id is distinct from p_usage_job_id then raise exception 'av_usage_job_conflict'; end if;
  else
    if attempt.status <> 'reserved' then raise exception 'av_usage_job_too_late'; end if;
    update public.morpheuswire_production_attempts set usage_job_id=p_usage_job_id,updated_at=now()
      where id=p_attempt_id returning * into attempt;
  end if;
  if previous.attempt_id is null then
    insert into public.morpheuswire_av_observation_authorizations(attempt_id,run_id,request_profile_id,approval_reference,approval)
      values(p_attempt_id,p_run_id,profile,p_approval_reference,approval_body);
  end if;
  return to_jsonb(attempt);
end;
$$;

create function public.morpheuswire_begin_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_request_digest text
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  audit_grant public.morpheuswire_av_observation_authorizations%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  select * into audit_grant from public.morpheuswire_av_observation_authorizations where attempt_id=p_attempt_id and run_id=p_run_id;
  if not found or attempt.id is null then raise exception 'av_authorized_attempt_required'; end if;
  if attempt.status='reserved' and ((audit_grant.approval->>'recorded_at')::timestamptz>now()
    or (audit_grant.approval->>'expires_at')::timestamptz<=now()) then raise exception 'av_approval_expired'; end if;
  if attempt.status='reserved' then
    perform public.morpheuswire_av_require_reference(audit_grant.approval_reference,budget.project_id,'manifest','application/json');
    perform public.morpheuswire_av_require_reference(audit_grant.approval->'source_reference',budget.project_id,'clip','video/mp4');
    perform public.morpheuswire_av_require_reference(audit_grant.approval->'evidence_reference',budget.project_id,'manifest','application/json');
  end if;
  return public.morpheuswire_begin_director_request(p_run_id,p_owner_user_id,p_attempt_id,p_job_id,
    p_fence_token,p_fence_version,p_request_digest);
end;
$$;

create function public.morpheuswire_settle_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_actual_micro_usd bigint,
  p_actual_generated_ms bigint,p_outcome text,p_artifact_id uuid,p_terminal_receipt jsonb,p_provider_usage jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  audit_grant public.morpheuswire_av_observation_authorizations%rowtype;
  usage_job public.morpheuswire_usage_jobs%rowtype;
  existing public.morpheuswire_token_usage%rowtype;
  inputs integer:=0; outputs integer:=0; input_rate integer; output_rate integer;
  seconds numeric; actual bigint; expected_usage jsonb; usage_metadata jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  select * into audit_grant from public.morpheuswire_av_observation_authorizations where attempt_id=p_attempt_id and run_id=p_run_id;
  if not found or attempt.id is null then raise exception 'av_authorized_attempt_required'; end if;
  select * into usage_job from public.morpheuswire_usage_jobs where id=attempt.usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'av_usage_job_forbidden'; end if;
  if attempt.category is distinct from 'agent' or attempt.repair or attempt.purpose is distinct from 'normal'
    or attempt.tariff_snapshot->>'provider' is distinct from 'replicate'
    or attempt.response_manifest is null or p_artifact_id is null
    or p_actual_generated_ms is distinct from 0 or p_outcome is distinct from 'delivered'
    or p_terminal_receipt->>'status' is distinct from 'succeeded'
    or p_terminal_receipt->>'response_digest' is distinct from attempt.response_manifest->>'sha256' then
    raise exception 'av_delivered_response_and_cost_required';
  end if;
  perform 1 from public.morpheuswire_project_assets where id=p_artifact_id and project_id=budget.project_id
    and asset_kind='ms_artifact' and content_type='application/json' and byte_size>0
    and metadata->>'role'='observation' and metadata->>'namespace'='production'
    and storage_object_path=budget.project_id||'/ms/production/observation/'||id::text||'/'||checksum_sha256;
  if not found then raise exception 'av_owned_observation_output_required'; end if;
  if jsonb_typeof(p_provider_usage) is distinct from 'object' or jsonb_typeof(p_provider_usage->'metrics') is distinct from 'object'
    or p_provider_usage->>'basis' is distinct from 'provider_metrics_at_authorized_tariff'
    or p_provider_usage->>'request_profile_id' is distinct from audit_grant.request_profile_id
    or p_provider_usage->>'evidence_sha256' is distinct from audit_grant.approval->>'evidence_sha256' then
    raise exception 'av_observed_billing_metrics_required';
  end if;
  -- A second, unsupported invoice or billing quantity is reconciliation
  -- evidence. Do not silently ignore it while pricing the named metrics.
  if exists(select 1 from jsonb_each(p_provider_usage->'metrics') as metric
    where metric.key ~* 'cost|bill|invoice|price|usage' and metric.value <> 'null'::jsonb) then
    raise exception 'av_independent_billing_evidence_requires_reconciliation';
  end if;
  expected_usage:=jsonb_build_object('basis','provider_metrics_at_authorized_tariff','metrics',p_provider_usage->'metrics',
    'request_profile_id',audit_grant.request_profile_id,'evidence_sha256',audit_grant.approval->>'evidence_sha256');
  if audit_grant.request_profile_id='gemini31_av_24fps_v1' then
    if attempt.tariff_snapshot->>'model' is distinct from 'google/gemini-3.1-pro'
      or attempt.tariff_snapshot->>'operation' is distinct from 'av_observation'
      or coalesce(p_provider_usage#>>'{metrics,token_input_count}','') !~ '^[0-9]+$'
      or coalesce(p_provider_usage#>>'{metrics,token_output_count}','') !~ '^[0-9]+$'
      or jsonb_typeof(p_provider_usage#>'{metrics,token_input_count}') is distinct from 'number'
      or jsonb_typeof(p_provider_usage#>'{metrics,token_output_count}') is distinct from 'number' then
      raise exception 'av_inclusive_tokens_required'; end if;
    if (p_provider_usage#>>'{metrics,token_input_count}')::numeric>1048576
      or (p_provider_usage#>>'{metrics,token_output_count}')::numeric>65536 then raise exception 'av_token_bound_exceeded'; end if;
    inputs:=(p_provider_usage#>>'{metrics,token_input_count}')::integer;
    outputs:=(p_provider_usage#>>'{metrics,token_output_count}')::integer;
    input_rate:=case when inputs<=200000 then 2 else 4 end;
    output_rate:=case when inputs<=200000 then 12 else 18 end;
    actual:=inputs::bigint*input_rate+outputs::bigint*output_rate;
    expected_usage:=expected_usage||jsonb_build_object('input_tokens',inputs,'output_tokens',outputs,
      'input_micro_usd_per_token',input_rate,'output_micro_usd_per_token',output_rate);
  else
    if attempt.tariff_snapshot->>'model' is distinct from 'thomasmol/whisper-diarization'
      or attempt.tariff_snapshot->>'operation' is distinct from 'audio_observation'
      or jsonb_typeof(p_provider_usage#>'{metrics,predict_time}') is distinct from 'number'
      or coalesce(p_provider_usage#>>'{metrics,predict_time}','') !~ '^[0-9]+([.][0-9]+)?$'
      or jsonb_typeof(p_provider_usage->'compute_seconds') is distinct from 'string' then
      raise exception 'av_observed_compute_required'; end if;
    seconds:=(p_provider_usage#>>'{metrics,predict_time}')::numeric;
    if seconds<=0 or seconds>120 or coalesce(p_provider_usage->>'compute_seconds','') !~ '^[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$'
      or (p_provider_usage->>'compute_seconds')::numeric is distinct from seconds then
      raise exception 'av_compute_bound_exceeded'; end if;
    actual:=ceil(seconds*975)::bigint;
    expected_usage:=expected_usage||jsonb_build_object('compute_seconds',p_provider_usage->>'compute_seconds',
      'hardware','gpu-l40s','micro_usd_per_second',975);
  end if;
  expected_usage:=expected_usage||jsonb_build_object('actual_micro_usd',actual);
  if p_provider_usage is distinct from expected_usage or p_actual_micro_usd is distinct from actual then
    raise exception 'av_observed_cost_conflict'; end if;
  usage_metadata:=jsonb_build_object('production_run_id',p_run_id,'production_attempt_id',p_attempt_id,
    'target_id',attempt.target_id,'request_digest',attempt.request_digest,'response_manifest',attempt.response_manifest,
    'output_artifact_id',p_artifact_id,'cost_basis','provider_metrics_at_authorized_tariff',
    'provider_usage',p_provider_usage,'tariff_revision',attempt.tariff_snapshot->>'revision',
    'approval_reference',audit_grant.approval_reference,'source_reference',audit_grant.approval->'source_reference',
    'evidence_reference',audit_grant.approval->'evidence_reference','automatic_acceptance',false);
  select * into existing from public.morpheuswire_token_usage where id=p_attempt_id;
  if found then
    if existing.usage_job_id is distinct from attempt.usage_job_id or existing.project_id is distinct from budget.project_id
      or existing.user_id is distinct from p_owner_user_id or existing.team_id is distinct from usage_job.team_id
      or existing.provider is distinct from 'replicate' or existing.model is distinct from attempt.tariff_snapshot->>'model'
      or existing.request_kind is distinct from attempt.tariff_snapshot->>'operation'
      or existing.request_id is distinct from attempt.provider_request_id or existing.input_tokens is distinct from inputs
      or existing.output_tokens is distinct from outputs or existing.cached_input_tokens is distinct from 0
      or existing.reasoning_tokens is distinct from 0 or existing.provider_cost_ticks is not null
      or existing.provider_reported_cost_usd is not null or existing.billing_item_id is not null
      or existing.estimated_cost_usd is distinct from actual::numeric/1000000
      or existing.rate_card_estimate_usd is distinct from actual::numeric/1000000 or existing.metadata is distinct from usage_metadata then
      raise exception 'av_usage_identity_conflict'; end if;
  else
    insert into public.morpheuswire_token_usage(id,usage_job_id,project_id,team_id,user_id,provider,model,request_kind,
      request_id,input_tokens,output_tokens,cached_input_tokens,reasoning_tokens,
      estimated_cost_usd,rate_card_estimate_usd,provider_cost_ticks,provider_reported_cost_usd,metadata)
    values(p_attempt_id,attempt.usage_job_id,budget.project_id,usage_job.team_id,p_owner_user_id,'replicate',
      attempt.tariff_snapshot->>'model',attempt.tariff_snapshot->>'operation',attempt.provider_request_id,
      inputs,outputs,0,0,actual::numeric/1000000,actual::numeric/1000000,null,null,usage_metadata);
  end if;
  -- Usage and run settlement share a transaction; no invoice or wallet credit
  -- is fabricated. Existing postpaid wallet settlement consumes this rate card.
  return public.morpheuswire_settle_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,actual,
    0,'delivered',p_artifact_id,p_terminal_receipt);
end;
$$;

revoke all on function public.morpheuswire_av_authorization_immutable(),
  public.morpheuswire_av_require_reference(jsonb,text,text,text),
  public.morpheuswire_reserve_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,jsonb,text),
  public.morpheuswire_begin_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_av_require_reference(jsonb,text,text,text),
  public.morpheuswire_reserve_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,jsonb,text),
  public.morpheuswire_begin_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb) to service_role;
commit;
