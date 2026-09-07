-- Align AV accounting with the existing shared usage categories.
-- Preserve exact operation identity in the immutable tariff and usage metadata.
begin;
CREATE OR REPLACE FUNCTION public.morpheuswire_settle_av_input_failure(p_run_id uuid, p_owner_user_id uuid, p_attempt_id uuid, p_response_canonical text, p_proof_reference jsonb, p_proof_canonical text, p_job_id uuid, p_fence_token uuid, p_fence_version bigint)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  usage_job public.morpheuswire_usage_jobs%rowtype;
  existing public.morpheuswire_token_usage%rowtype;
  response jsonb; proof jsonb; metadata jsonb; terminal jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.category<>'agent' or attempt.tariff_snapshot->>'provider' is distinct from 'replicate'
    or attempt.tariff_snapshot->>'model' is distinct from 'google/gemini-3.1-pro'
    or attempt.tariff_snapshot->>'operation' is distinct from 'av_observation'
    or attempt.provider_request_id is null or attempt.response_manifest is null
    or not exists(select 1 from public.morpheuswire_av_observation_authorizations where attempt_id=p_attempt_id
      and run_id=p_run_id and request_profile_id='gemini31_av_24fps_v1')
    then raise exception 'av_failed_input_attempt_required'; end if;
  if p_response_canonical is null or octet_length(p_response_canonical)>4000000
    or encode(sha256(convert_to(p_response_canonical,'UTF8')),'hex') is distinct from attempt.response_manifest->>'sha256'
    or p_proof_canonical is null or octet_length(p_proof_canonical)>65536
    or encode(sha256(convert_to(p_proof_canonical,'UTF8')),'hex') is distinct from p_proof_reference->>'sha256'
    then raise exception 'av_failed_input_evidence_hash'; end if;
  perform public.morpheuswire_av_require_reference(attempt.response_manifest,budget.project_id,'observation','application/json');
  perform public.morpheuswire_av_require_reference(p_proof_reference,budget.project_id,'observation','application/json');
  response:=p_response_canonical::jsonb; proof:=p_proof_canonical::jsonb;
  if response->>'id' is distinct from attempt.provider_request_id or response->>'model' is distinct from 'google/gemini-3.1-pro'
    or response->>'status' is distinct from 'failed' or response->'output' is distinct from 'null'::jsonb
    or response->>'error' is distinct from E'Prediction failed: Async prediction failed: ValueError: Unknown mime type: Could not determine the mimetype for your file\n    please set the `mime_type` argument'
    or jsonb_typeof(response->'metrics') is distinct from 'object'
    or (response->'metrics')-array['predict_time','total_time'] <> '{}'::jsonb
    or exists(select 1 from jsonb_each(response) kv where kv.key ~* 'cost|bill|invoice|price|usage' and kv.value<>'null'::jsonb)
    then raise exception 'av_exact_nonbillable_input_failure_required'; end if;
  if proof is distinct from jsonb_build_object('format','ms.av_failed_input_receipt/v1','actor','machine',
    'request_digest',attempt.request_digest,'provider_request_id',attempt.provider_request_id,
    'response_reference',attempt.response_manifest,'actual_micro_usd',0,'policy',jsonb_build_object(
      'format','ms.replicate_failed_input_policy/v1',
      'source_url','https://replicate.com/docs/topics/billing#failed-and-canceled-runs',
      'verified_at','2026-09-07','scope','official_google_gemini_mime_preprocessing_failure',
      'quote','For all models, if a run fails, we don’t charge you.'))
    or not coalesce(attempt.diagnostic_manifests @> jsonb_build_array(p_proof_reference),false)
    then raise exception 'av_failed_input_policy_evidence_required'; end if;
  select * into usage_job from public.morpheuswire_usage_jobs where id=attempt.usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'av_usage_job_forbidden'; end if;
  metadata:=jsonb_build_object('production_run_id',p_run_id,'production_attempt_id',p_attempt_id,
    'request_digest',attempt.request_digest,'response_manifest',attempt.response_manifest,
    'cost_basis','official_model_mime_failure_no_charge','proof_reference',p_proof_reference,'token_counts_observed',false);
  select * into existing from public.morpheuswire_token_usage where id=p_attempt_id;
  if found then
    if existing.usage_job_id is distinct from attempt.usage_job_id or existing.project_id is distinct from budget.project_id
      or existing.user_id is distinct from p_owner_user_id or existing.request_id is distinct from attempt.provider_request_id
      or existing.provider is distinct from 'replicate' or existing.model is distinct from 'google/gemini-3.1-pro'
      or existing.request_kind is distinct from 'other' or existing.team_id is distinct from usage_job.team_id
      or existing.input_tokens<>0 or existing.output_tokens<>0 or existing.cached_input_tokens<>0 or existing.reasoning_tokens<>0
      or existing.provider_cost_ticks is not null or existing.provider_reported_cost_usd is not null
      or existing.estimated_cost_usd is distinct from 0::numeric or existing.rate_card_estimate_usd is distinct from 0::numeric
      or existing.metadata is distinct from metadata then raise exception 'av_usage_identity_conflict'; end if;
  else
    -- Token columns have required zero defaults in the shared usage schema.
    -- They are explicitly marked unobserved; they are not this cost basis.
    insert into public.morpheuswire_token_usage(id,usage_job_id,project_id,team_id,user_id,provider,model,request_kind,
      request_id,estimated_cost_usd,rate_card_estimate_usd,metadata)
      values(p_attempt_id,attempt.usage_job_id,budget.project_id,usage_job.team_id,p_owner_user_id,'replicate',
        'google/gemini-3.1-pro','other',attempt.provider_request_id,0,0,metadata);
  end if;
  terminal:=jsonb_build_object('request_id',attempt.provider_request_id,'status','failed',
    'response_digest',attempt.response_manifest->>'sha256','actual_micro_usd',0,'actual_generated_ms',0);
  return public.morpheuswire_settle_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,0,0,'provider_failed',null,terminal);
end; $function$;
CREATE OR REPLACE FUNCTION public.morpheuswire_settle_av_observation(p_run_id uuid, p_owner_user_id uuid, p_attempt_id uuid, p_actual_micro_usd bigint, p_actual_generated_ms bigint, p_outcome text, p_artifact_id uuid, p_terminal_receipt jsonb, p_provider_usage jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'public', 'pg_temp'
AS $function$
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
  if attempt.category is distinct from 'agent' or not ((not attempt.repair and attempt.purpose='normal')
    or (attempt.repair and attempt.purpose in ('normal','contract_repair')
      and audit_grant.approval->>'format'='ms.production_av_authorization/v1'
      and (attempt.purpose='normal' or audit_grant.predecessor_attempt_id is not null)))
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
      or existing.request_kind is distinct from (case when audit_grant.request_profile_id='gemini31_av_24fps_v1' then 'other' else 'audio' end)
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
      attempt.tariff_snapshot->>'model',case when audit_grant.request_profile_id='gemini31_av_24fps_v1' then 'other' else 'audio' end,attempt.provider_request_id,
      inputs,outputs,0,0,actual::numeric/1000000,actual::numeric/1000000,null,null,usage_metadata);
  end if;
  -- Usage and run settlement share a transaction; no invoice or wallet credit
  -- is fabricated. Existing postpaid wallet settlement consumes this rate card.
  return public.morpheuswire_settle_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,actual,
    0,'delivered',p_artifact_id,p_terminal_receipt);
end;
$function$;
commit;
