-- Only the exact official-model MIME preprocessing failure is nonbillable.
-- Unknown failures, cancellations and all historical unresolved costs stay held.
begin;
alter table public.morpheuswire_av_observation_authorizations
  add column predecessor_attempt_id uuid references public.morpheuswire_production_attempts(id);
drop index public.mw_production_av_source_once;
create unique index mw_production_av_source_once on public.morpheuswire_av_observation_authorizations
  (run_id,request_profile_id,(approval#>>'{source_reference,artifact_id}'),(approval#>>'{request_reference,artifact_id}'),
   coalesce(predecessor_attempt_id,'00000000-0000-0000-0000-000000000000'::uuid))
  where approval->>'format'='ms.production_av_authorization/v1';
create function public.morpheuswire_settle_av_input_failure(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_response_canonical text,
  p_proof_reference jsonb,p_proof_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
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
      or existing.request_kind is distinct from 'av_observation' or existing.team_id is distinct from usage_job.team_id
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
        'google/gemini-3.1-pro','av_observation',attempt.provider_request_id,0,0,metadata);
  end if;
  terminal:=jsonb_build_object('request_id',attempt.provider_request_id,'status','failed',
    'response_digest',attempt.response_manifest->>'sha256','actual_micro_usd',0,'actual_generated_ms',0);
  return public.morpheuswire_settle_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,0,0,'provider_failed',null,terminal);
end; $$;
revoke all on function public.morpheuswire_settle_av_input_failure(uuid,uuid,uuid,text,jsonb,text,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_settle_av_input_failure(uuid,uuid,uuid,text,jsonb,text,uuid,uuid,bigint) to service_role;
CREATE OR REPLACE FUNCTION public.morpheuswire_reserve_production_av_observation(p_run_id uuid, p_owner_user_id uuid, p_attempt_id uuid, p_target_id text, p_request_digest text, p_tariff_snapshot jsonb, p_revision_stamp jsonb, p_input_manifest jsonb, p_usage_job_id uuid, p_approval_reference jsonb, p_approval_canonical text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  previous public.morpheuswire_av_observation_authorizations%rowtype;
  approval_body jsonb;
  profile text;
  expected_tariff jsonb;
  maximum bigint;
  source_repair boolean;
  retry_parent uuid; request_purpose text:='normal';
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
      'actor','policy','reviewer_user_id','evidence_sha256','automatic_acceptance','recorded_at','director_input_reference','request_reference',
      'revision_stamp','evidence_reference'] <> '{}'::jsonb
    or approval_body->>'format' is distinct from 'ms.production_av_authorization/v1'
    or approval_body->>'project_id' is distinct from budget.project_id
    or approval_body->>'owner_user_id' is distinct from p_owner_user_id::text
    or approval_body->>'run_id' is distinct from p_run_id::text
    or approval_body->'revision_stamp' is distinct from p_revision_stamp
    or approval_body->'request_profile_ids' is distinct from '["gemini31_av_24fps_v1"]'::jsonb
    or approval_body->>'evidence_sha256' is distinct from 'dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8'
    or approval_body->'automatic_acceptance' is distinct from 'false'::jsonb
    or approval_body->>'actor' is distinct from 'machine'
    or approval_body->>'policy' is distinct from 'automatic_clear'
    or approval_body->'reviewer_user_id' is distinct from 'null'::jsonb then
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
  perform 1 from public.morpheuswire_production_runs where run_id=p_run_id and owner_user_id=p_owner_user_id
    and project_id=budget.project_id and status<>'closed' and context->>'review_policy'='automatic_clear';
  if not found then raise exception 'automatic_policy_required'; end if;
  select a.repair into source_repair from public.morpheuswire_production_attempts a where a.run_id=p_run_id
    and a.category='video' and a.status='complete' and a.outcome='delivered'
    and a.artifact_id=(approval_body#>>'{source_reference,artifact_id}')::uuid
    and a.input_manifest=approval_body->'request_reference' and a.revision_stamp=p_revision_stamp
    and a.actual_micro_usd is not null and a.provider_request_id is not null;
  if not found then raise exception 'production_av_paid_source_required'; end if;
  perform 1 from public.morpheuswire_usage_jobs where id=p_usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'av_usage_job_forbidden'; end if;
  select a.id into retry_parent from public.morpheuswire_av_observation_authorizations g
    join public.morpheuswire_production_attempts a on a.id=g.attempt_id
    join public.morpheuswire_token_usage u on u.id=a.id
    where g.run_id=p_run_id and g.request_profile_id=profile
      and g.approval->'source_reference'=approval_body->'source_reference'
      and g.approval->'request_reference'=approval_body->'request_reference'
      and a.status='complete' and a.outcome='provider_failed' and a.actual_micro_usd=0
      and a.revision_stamp=p_revision_stamp
      and u.metadata->>'cost_basis'='official_model_mime_failure_no_charge'
      and extensions.uuid_generate_v5(a.id,'av-input-repair/v1')=p_attempt_id;
  if found then source_repair:=true; request_purpose:='contract_repair'; end if;
  select * into previous from public.morpheuswire_av_observation_authorizations
    where run_id=p_run_id and request_profile_id=profile
      and approval->'source_reference'=approval_body->'source_reference'
      and approval->'request_reference'=approval_body->'request_reference'
    order by created_at desc,attempt_id desc limit 1;
  if found then
    if (previous.attempt_id is distinct from p_attempt_id and previous.attempt_id is distinct from retry_parent)
      or previous.approval_reference is distinct from p_approval_reference
      or previous.approval is distinct from approval_body then raise exception 'av_profile_already_authorized'; end if;
    if previous.attempt_id=retry_parent then previous.attempt_id:=null; end if;
  else
    if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id) then
      raise exception 'av_unbound_attempt_exists'; end if;
  end if;
  perform public.morpheuswire_reserve_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,
    'agent',source_repair,p_request_digest,p_tariff_snapshot,p_revision_stamp,maximum,0,request_purpose,p_input_manifest);
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if attempt.usage_job_id is not null then
    if attempt.usage_job_id is distinct from p_usage_job_id then raise exception 'av_usage_job_conflict'; end if;
  else
    if attempt.status <> 'reserved' then raise exception 'av_usage_job_too_late'; end if;
    update public.morpheuswire_production_attempts set usage_job_id=p_usage_job_id,updated_at=now()
      where id=p_attempt_id returning * into attempt;
  end if;
  if previous.attempt_id is null then
    insert into public.morpheuswire_av_observation_authorizations(attempt_id,run_id,request_profile_id,approval_reference,approval,predecessor_attempt_id)
      values(p_attempt_id,p_run_id,profile,p_approval_reference,approval_body,retry_parent);
  end if;
  return to_jsonb(attempt);
end;
$function$;

commit;
