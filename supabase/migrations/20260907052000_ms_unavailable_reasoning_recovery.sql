-- Explicit operator recovery for a lost provider response. No debt is forgiven.
-- Based on the current installed replacement function; its historical path stays intact.
begin;
CREATE OR REPLACE FUNCTION public.morpheuswire_authorize_unavailable_reasoning_replacement(p_project_id text, p_owner_user_id uuid, p_run_id uuid, p_expected_version bigint, p_original_attempt_id uuid, p_proof_canonical text, p_proof_reference jsonb, p_diagnostic_canonical text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  prior public.morpheuswire_reasoning_replacements%rowtype;
  proof jsonb; diagnostic jsonb; event jsonb; last_event jsonb; matched text[];
  body bytea; body_text text; identity_seen boolean:=false; terminal_seen boolean:=false;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id or budget.project_id is distinct from p_project_id
    then raise exception 'reasoning_replacement_forbidden'; end if;
  -- Locks the FK parent against new queue inserts. Lock existing queue/fence
  -- rows below so a concurrent status update cannot pass the idle check.
  perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id for update nowait;
  if not found then raise exception 'reasoning_replacement_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id for update;
  if not found or run.project_id is distinct from p_project_id or run.owner_user_id is distinct from p_owner_user_id
    then raise exception 'reasoning_replacement_forbidden'; end if;
  if octet_length(p_proof_canonical)>65536 or octet_length(p_diagnostic_canonical)>16777216
    or p_proof_canonical is null or p_diagnostic_canonical is null then raise exception 'reasoning_replacement_proof_invalid'; end if;
  proof:=p_proof_canonical::jsonb;
  diagnostic:=p_diagnostic_canonical::jsonb;
  perform public.morpheuswire_assert_production_artifact(p_project_id,p_proof_reference,'manifest');
  if encode(sha256(convert_to(p_proof_canonical,'UTF8')),'hex') is distinct from p_proof_reference->>'sha256'
    or proof->>'format' is distinct from 'ms.unavailable_reasoning_replacement_authorization/v1'
    or proof->>'project_id' is distinct from p_project_id or proof->>'owner_user_id' is distinct from p_owner_user_id::text
    or proof->>'run_id' is distinct from p_run_id::text or proof->>'original_attempt_id' is distinct from p_original_attempt_id::text
    or proof->'context_version' is distinct from to_jsonb(p_expected_version)
    or length(trim(coalesce(proof->>'reason',''))) not between 1 and 8000
    or proof->>'reason' is distinct from trim(proof->>'reason')
    or proof-array['format','authorization_id','replacement_attempt_id','original_attempt_id','run_id','project_id',
      'owner_user_id','context_version','revision_stamp','reason','diagnostic_reference','original_request_digest',
      'original_provider_request_id','original_usage_job_id','original_maximum_micro_usd','target_id'] <> '{}'::jsonb
    then raise exception 'reasoning_replacement_proof_invalid'; end if;
  select * into prior from public.morpheuswire_reasoning_replacements where original_attempt_id=p_original_attempt_id;
  if found then
    if prior.run_id=p_run_id and prior.owner_user_id=p_owner_user_id and prior.proof_reference=p_proof_reference
      and prior.context_version=p_expected_version then return to_jsonb(prior); end if;
    raise exception 'reasoning_replacement_identity_conflict';
  end if;
  if run.status='closed' or run.version is distinct from p_expected_version or budget.state<>'authorized'
    or budget.revision_stamp is distinct from proof->'revision_stamp'
    then raise exception 'reasoning_replacement_revision_conflict'; end if;
  perform 1 from public.morpheuswire_pipeline_jobs where project_id=p_project_id for update nowait;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id for update nowait;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=p_project_id and status in ('queued','running','cancel_requested')
      and not coalesce((status='queued' and id=(select job_id from public.morpheuswire_production_attempts where id=p_original_attempt_id)
        and payload#>>'{ms_director,run_id}'=p_run_id::text
        and payload#>>'{ms_director_result,status}'='awaiting_provider'),false))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id
      and status='held' and expires_at>clock_timestamp()) then raise exception 'reasoning_replacement_active_work'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_original_attempt_id and run_id=p_run_id for update;
  if not found or attempt.created_at>clock_timestamp()-interval '10 minutes'
    or run.context->>'review_policy' is distinct from 'automatic_clear'
    or attempt.category<>'agent' or attempt.status<>'submitted'
    or attempt.tariff_snapshot->>'provider' is distinct from 'xai' or attempt.tariff_snapshot->>'operation' is distinct from 'responses'
    or attempt.target_id !~ '^.+:(director|owner|observer)$'
    or attempt.revision_stamp is distinct from budget.revision_stamp
    or attempt.request_digest is distinct from proof->>'original_request_digest'
    or attempt.provider_request_id is null or attempt.provider_request_id is distinct from proof->>'original_provider_request_id'
    or attempt.usage_job_id is null or attempt.usage_job_id::text is distinct from proof->>'original_usage_job_id'
    or to_jsonb(attempt.maximum_micro_usd) is distinct from proof->'original_maximum_micro_usd'
    or attempt.target_id is distinct from proof->>'target_id'
    or attempt.actual_micro_usd is not null or attempt.actual_generated_ms is not null
    or attempt.response_manifest is not null or attempt.artifact_id is not null
    or attempt.terminal_receipt is not null or attempt.outcome is not null
    or attempt.receipt->>'request_id' is distinct from attempt.provider_request_id
    or attempt.receipt->>'provider' is distinct from 'xai'
    or attempt.receipt->>'operation' is distinct from 'responses'
    or attempt.receipt->>'model' is distinct from attempt.tariff_snapshot->>'model'
    then raise exception 'reasoning_replacement_attempt_conflict'; end if;
  perform 1 from public.morpheuswire_usage_jobs where id=attempt.usage_job_id
    and project_id=p_project_id and user_id=p_owner_user_id for share;
  if not found then raise exception 'reasoning_replacement_usage_conflict'; end if;
  if budget.held_micro_usd<attempt.maximum_micro_usd
    or (budget.plan->>'repair_hold_micro_usd')::bigint<=0
    or (budget.plan->>'authorized_micro_usd')::numeric<=budget.committed_micro_usd::numeric+budget.held_micro_usd
    or (budget.plan->>'agent_call_cap')::bigint<=coalesce((budget.counters->>'agent_call_cap')::bigint,0)
    or (budget.plan->>'contract_repair_call_cap')::bigint<1
    or (select count(*) from public.morpheuswire_production_attempts where run_id=p_run_id and target_id=attempt.target_id
      and category='agent' and purpose='contract_repair' and status<>'canceled') >= (budget.plan->>'contract_repair_call_cap')::bigint
    then raise exception 'reasoning_replacement_capacity_unavailable'; end if;
  if (proof->>'replacement_attempt_id')::uuid=p_original_attempt_id
    or exists(select 1 from public.morpheuswire_production_attempts where id=(proof->>'replacement_attempt_id')::uuid)
    then raise exception 'reasoning_replacement_identity_conflict'; end if;
  perform public.morpheuswire_assert_production_artifact(p_project_id,proof->'diagnostic_reference','observation');
  if not coalesce(attempt.diagnostic_manifests @> jsonb_build_array(proof->'diagnostic_reference'),false)
    or encode(sha256(convert_to(p_diagnostic_canonical,'UTF8')),'hex') is distinct from proof#>>'{diagnostic_reference,sha256}'
    or diagnostic->>'format' is distinct from 'morpheus.provider_http_failure/v1'
    or diagnostic->'status_code' is distinct from '404'::jsonb or diagnostic->'body_truncated' is distinct from 'false'::jsonb
    or diagnostic->>'request_digest' is distinct from attempt.request_digest
    or diagnostic->>'provider_request_id' is distinct from attempt.provider_request_id
    then raise exception 'reasoning_replacement_diagnostic_invalid'; end if;
  body:=decode(diagnostic->>'body_base64','base64');
  if body is null or encode(sha256(body),'hex') is distinct from diagnostic->>'body_sha256'
    then raise exception 'reasoning_replacement_diagnostic_invalid'; end if;
  body_text:=convert_from(body,'UTF8');
  -- A missing response is NOT proof of zero cost or provider cancellation.
  -- This operator-authorized mapping preserves the original unresolved hold.
  event:=body_text::jsonb;
  if event->>'code' is distinct from 'not-found'
    or event->>'error' is distinct from 'Response with id='||attempt.provider_request_id||' not found'
    then raise exception 'reasoning_replacement_diagnostic_invalid'; end if;
  insert into public.morpheuswire_reasoning_replacements(authorization_id,run_id,project_id,owner_user_id,
    original_attempt_id,replacement_attempt_id,context_version,revision_stamp,target_id,original_request_digest,
    original_provider_request_id,original_usage_job_id,original_maximum_micro_usd,reason,proof_reference,diagnostic_reference)
    values((proof->>'authorization_id')::uuid,p_run_id,p_project_id,p_owner_user_id,p_original_attempt_id,
      (proof->>'replacement_attempt_id')::uuid,p_expected_version,budget.revision_stamp,attempt.target_id,attempt.request_digest,
      attempt.provider_request_id,attempt.usage_job_id,attempt.maximum_micro_usd,proof->>'reason',p_proof_reference,proof->'diagnostic_reference')
    returning * into prior;
  return to_jsonb(prior);
end; $function$
;
revoke all on function public.morpheuswire_authorize_unavailable_reasoning_replacement(text,uuid,uuid,bigint,uuid,text,jsonb,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_authorize_unavailable_reasoning_replacement(text,uuid,uuid,bigint,uuid,text,jsonb,text) to service_role;
commit;
