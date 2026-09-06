-- Derived from live pg_get_functiondef on 2026-09-06; accounting bodies retained.
begin;

alter table public.morpheuswire_av_observation_authorizations
  drop constraint morpheuswire_av_observation_autho_run_id_request_profile_id_key;
create unique index mw_operator_av_profile_once on public.morpheuswire_av_observation_authorizations(run_id,request_profile_id)
  where approval->>'format'='ms.operator_av_approval/v1';
create unique index mw_production_av_source_once on public.morpheuswire_av_observation_authorizations
  (run_id,request_profile_id,(approval#>>'{source_reference,artifact_id}'),(approval#>>'{request_reference,artifact_id}'))
  where approval->>'format'='ms.production_av_authorization/v1';

create function public.morpheuswire_require_clip_av_evidence(p_run_id uuid,p_owner_user_id uuid,p_source jsonb,p_evidence jsonb)
returns void language plpgsql security definer set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  report jsonb; proof jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_run_forbidden'; end if;
  proof:=p_evidence->'av_observation';
  if proof is null or p_evidence->'source' is distinct from p_source then raise exception 'machine_full_av_required'; end if;
  report:=public.morpheuswire_automatic_document(budget.project_id,proof->'report_reference',
    p_evidence->>'full_av_report_canonical','observation');
  select * into attempt from public.morpheuswire_production_attempts
    where id=(proof->>'attempt_id')::uuid and run_id=p_run_id for share;
  if not found or attempt.category is distinct from 'agent' or attempt.status is distinct from 'complete'
    or attempt.outcome is distinct from 'delivered' or attempt.actual_micro_usd is null
    or attempt.provider_request_id is null or attempt.terminal_receipt is null
    or attempt.artifact_id is distinct from (proof#>>'{report_reference,artifact_id}')::uuid
    or attempt.target_id is distinct from (p_source->>'artifact_id')||':av_audit'
    or report->>'format' is distinct from 'ms.operator_av_report/v1'
    or report->>'request_profile_id' is distinct from 'gemini31_av_24fps_v1'
    or report->'source_reference' is distinct from p_source or report->'contract_warnings' is distinct from '[]'::jsonb
    or report#>>'{findings,source_sha256}' is distinct from p_source->>'sha256'
    or report->>'request_digest' is distinct from attempt.request_digest
    or report->>'provider_request_id' is distinct from attempt.provider_request_id
    or report->'provider_response_reference' is distinct from attempt.response_manifest
    or report is distinct from p_evidence->'full_av_report'
    or not exists(select 1 from public.morpheuswire_av_observation_authorizations a
      where a.attempt_id=attempt.id and a.run_id=p_run_id and a.approval->'source_reference'=p_source)
    or not exists(select 1 from public.morpheuswire_token_usage u where u.id=attempt.id
      and u.usage_job_id=attempt.usage_job_id and u.user_id=p_owner_user_id and u.project_id=budget.project_id)
    then raise exception 'machine_full_av_settlement_mismatch'; end if;
end; $$;

create function public.morpheuswire_require_machine_clip_acceptance()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare proof public.morpheuswire_machine_take_verdicts%rowtype; body jsonb; policy text;
begin
  select review_policy into policy from public.morpheuswire_production_clip_lanes where run_id=new.run_id;
  if policy is distinct from 'automatic_clear' then return new; end if;
  select * into proof from public.morpheuswire_machine_take_verdicts where run_id=new.run_id
    and verdict_reference=new.record#>'{review,machine_verdict_reference}';
  if not found then raise exception 'machine_clip_verdict_required'; end if;
  body:=proof.candidate->'acceptance';
  if proof.stage is distinct from 'clips' or proof.target_id is distinct from new.clip_id
    or proof.revision_stamp is distinct from new.previous_revision_stamp or proof.verdict->>'decision' is distinct from 'accept'
    or new.record#>>'{review,mode}' is distinct from 'automatic' or new.record#>>'{review,actor}' is distinct from 'machine'
    or new.record#>'{review,reviewer_user_id}' is distinct from 'null'::jsonb
    or new.id::text is distinct from body->>'acceptance_id' or new.board_revision is distinct from body->>'board_revision'
    or new.predecessor_take_id::text is distinct from body->>'predecessor_take_id'
    or new.record->'artifact' is distinct from body->'artifact_reference'
    or new.record->'input' is distinct from body->'input_reference'
    or new.record->'direction' is distinct from body->'direction_reference'
    or new.record->'request' is distinct from body->'request_reference'
    or new.record->'observation' is distinct from body->'observation_reference'
    or new.record->'observation_evidence' is distinct from body->'observation_evidence_reference'
    or new.record->>'video_attempt_id' is distinct from body->>'video_attempt_id'
    or new.record->>'director_attempt_id' is distinct from body->>'director_attempt_id'
    or new.record->>'observer_attempt_id' is distinct from body->>'observer_attempt_id'
    or new.record#>'{delivery,start_ms}' is distinct from body->'delivered_start_ms'
    or new.record#>'{delivery,end_ms}' is distinct from body->'delivered_end_ms'
    then raise exception 'machine_clip_acceptance_mismatch'; end if;
  if exists(select 1 from public.morpheuswire_production_clip_slots s,
      jsonb_array_elements_text(s.required_frame_ids) required(frame_id)
      where s.run_id=new.run_id and s.clip_id=new.clip_id and not exists(
        select 1 from public.morpheuswire_production_frame_slots f where f.run_id=new.run_id
          and f.frame_id=required.frame_id and f.accepted_take_id is not null))
    or not exists(select 1 from jsonb_array_elements(new.record->'frame_takes'))
    or exists(select 1 from jsonb_array_elements(new.record->'frame_takes') t where not exists(
      select 1 from public.morpheuswire_production_frame_slots f
        join public.morpheuswire_production_frame_acceptances a on a.id=f.accepted_take_id and a.run_id=f.run_id
      where f.run_id=new.run_id and f.frame_id=t->>'frame_id' and a.id::text=t->>'acceptance_id'
        and a.record->'artifact'=t->'artifact'))
    then raise exception 'machine_clip_accepted_frames_required'; end if;
  return new;
end; $$;
create trigger mw_machine_clip_acceptance before insert on public.morpheuswire_production_clip_acceptances
  for each row execute function public.morpheuswire_require_machine_clip_acceptance();

-- New media lanes must share the run policy; old frame policy names map to the historical clip lane.
create function public.morpheuswire_clip_lane_policy()
returns trigger language plpgsql set search_path=public,pg_temp as $$
declare policy text;
begin
  select context->>'review_policy' into policy from public.morpheuswire_production_runs where run_id=new.run_id;
  if policy='automatic_clear' and new.review_policy is distinct from policy then raise exception 'production_lane_policy_mismatch'; end if;
  return new;
end; $$;
create trigger mw_clip_lane_policy before insert or update on public.morpheuswire_production_clip_lanes
  for each row execute function public.morpheuswire_clip_lane_policy();
create function public.morpheuswire_machine_repair_block_reason(p_run_id uuid,p_owner_user_id uuid,p_stage text,p_target_id text)
returns text language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype; category_name text; counter_name text; target_cap text; attempts bigint;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or b.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if p_stage is null or p_stage not in ('frames','clips') then raise exception 'machine_verdict_stage_or_revision'; end if;
  category_name:=case p_stage when 'frames' then 'image' else 'video' end;
  counter_name:=category_name||'_attempt_cap';
  target_cap:=case p_stage when 'frames' then 'per_image_attempt_cap' else 'per_clip_attempt_cap' end;
  if (b.plan->>'repair_hold_micro_usd')::bigint=0 then return 'Blocked: no authorized repair allowance remains'; end if;
  if b.committed_micro_usd+b.held_micro_usd >= (b.plan->>'authorized_micro_usd')::bigint
    then return 'Blocked: authorized spending limit exhausted'; end if;
  if (b.counters->>counter_name)::bigint >= (b.plan->>counter_name)::bigint
    then return 'Blocked: '||counter_name||' exhausted'; end if;
  if (b.counters->>'agent_call_cap')::bigint+2 > (b.plan->>'agent_call_cap')::bigint
    then return 'Blocked: direction and observation call allowance exhausted'; end if;
  select count(*) into attempts from public.morpheuswire_production_attempts
    where run_id=p_run_id and category=category_name and target_id=p_target_id and status<>'canceled';
  if attempts >= (b.plan->>target_cap)::bigint then return 'Blocked: '||target_cap||' exhausted'; end if;
  if p_stage='clips' and (b.counters->>'generated_video_ms_cap')::bigint >= (b.plan->>'generated_video_ms_cap')::bigint
    then return 'Blocked: generated video timing allowance exhausted'; end if;
  return null;
end; $$;
revoke all on function public.morpheuswire_machine_repair_block_reason(uuid,uuid,text,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_machine_repair_block_reason(uuid,uuid,text,text) to service_role;
CREATE OR REPLACE FUNCTION public.morpheuswire_record_machine_take_verdict(p_run_id uuid, p_owner_user_id uuid, p_verdict_id uuid, p_stage text, p_target_id text, p_revision_stamp jsonb, p_candidate_reference jsonb, p_candidate_canonical text, p_observation_canonical text, p_observer_request_canonical text, p_observer_input_canonical text, p_verdict_reference jsonb, p_verdict_canonical text, p_job_id uuid, p_fence_token uuid, p_fence_version bigint)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  result public.morpheuswire_machine_take_verdicts%rowtype;
  observer public.morpheuswire_production_attempts%rowtype;
  candidate jsonb; observation jsonb; verdict jsonb; acceptance jsonb; decision text; reason text;
  observer_request jsonb; observer_input jsonb; observer_task jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.owner_user_id is distinct from p_owner_user_id or run.project_id is distinct from budget.project_id
    or run.status='closed' or run.context->>'review_policy' is distinct from 'automatic_clear'
    then raise exception 'automatic_policy_required'; end if;
  candidate:=public.morpheuswire_automatic_document(budget.project_id,p_candidate_reference,p_candidate_canonical,'manifest');
  observation:=public.morpheuswire_automatic_document(budget.project_id,candidate->'observation_reference',p_observation_canonical,'observation');
  verdict:=public.morpheuswire_automatic_document(budget.project_id,p_verdict_reference,p_verdict_canonical,'observation');
  select * into result from public.morpheuswire_machine_take_verdicts where id=p_verdict_id
    or (run_id=p_run_id and candidate_reference=p_candidate_reference);
  if found then
    if result.id is distinct from p_verdict_id or result.run_id is distinct from p_run_id
      or result.owner_user_id is distinct from p_owner_user_id or result.stage is distinct from p_stage
      or result.target_id is distinct from p_target_id or result.revision_stamp is distinct from p_revision_stamp
      or result.candidate_reference is distinct from p_candidate_reference or result.candidate is distinct from candidate
      or result.observation is distinct from observation or result.verdict is distinct from verdict
      or result.verdict_reference is distinct from p_verdict_reference then raise exception 'machine_verdict_replay_conflict'; end if;
    return to_jsonb(result);
  end if;
  if budget.state<>'authorized' or budget.revision_stamp is distinct from p_revision_stamp
    or p_stage is null or p_stage not in ('frames','clips') then raise exception 'machine_verdict_stage_or_revision'; end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    run.context_reference,run.context->>'authoring_revision');
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and not cancel_requested
    and job_key=case p_stage when 'frames' then 'frame_generation' else 'video_generation' end and payload#>>'{ms_director,run_id}'=p_run_id::text;
  if not found then raise exception 'machine_verdict_claim_invalid'; end if;
  acceptance:=candidate->'acceptance';
  if candidate->>'format' is distinct from 'ms.director_review/v1' or candidate->>'stage' is distinct from p_stage
    or candidate->>'target_id' is distinct from p_target_id or candidate->'revision_stamp' is distinct from p_revision_stamp
    or acceptance->>(case p_stage when 'frames' then 'frame_id' else 'clip_id' end) is distinct from p_target_id or acceptance->'expected_revision_stamp' is distinct from p_revision_stamp
    or acceptance->'artifact_reference' is distinct from candidate->'artifact_reference'
    or acceptance->'observation_reference' is distinct from candidate->'observation_reference'
    or observation->>'modality' is distinct from (case p_stage when 'frames' then 'still' else 'sampled_video' end) or observation->>'intent_id' is distinct from p_target_id
    or observation->>'artifact_id' is distinct from candidate#>>'{artifact_reference,artifact_id}'
    or jsonb_typeof(observation->'differences') is distinct from 'array'
    or jsonb_typeof(observation->'uncertainties') is distinct from 'array'
    or jsonb_typeof(observation->'evidence') is distinct from 'array'
    or not exists(select 1 from jsonb_array_elements(observation->'evidence') e
      where e->>'artifact_id'=candidate#>>'{artifact_reference,artifact_id}')
    then raise exception 'machine_verdict_observation_mismatch'; end if;
  select * into observer from public.morpheuswire_production_attempts where id=(acceptance->>'observer_attempt_id')::uuid and run_id=p_run_id for share;
  if not found or observer.category is distinct from 'agent' or observer.target_id is distinct from p_target_id||':observer'
    or observer.status is distinct from 'complete' or observer.outcome is distinct from 'delivered'
    or observer.revision_stamp is distinct from p_revision_stamp
    or observer.artifact_id is distinct from (candidate#>>'{observation_reference,artifact_id}')::uuid
    or observer.actual_micro_usd is null or observer.terminal_receipt is null or observer.response_manifest is null
    or observer.terminal_receipt->>'response_digest' is distinct from observer.response_manifest->>'sha256'
    or not exists(select 1 from public.morpheuswire_token_usage where id=observer.id and usage_job_id=observer.usage_job_id
      and user_id=p_owner_user_id and project_id=budget.project_id
      and metadata->>'production_attempt_id'=observer.id::text)
    then raise exception 'machine_verdict_settled_observer_required'; end if;
  observer_request:=public.morpheuswire_automatic_document(budget.project_id,observer.input_manifest,p_observer_request_canonical,'manifest');
  observer_input:=public.morpheuswire_automatic_document(budget.project_id,observer_request->'input_reference',p_observer_input_canonical,'manifest');
  observer_task:=(observer_input->>'task_json')::jsonb;
  if observer_request->>'format' is distinct from 'morpheus.paid_observer/v1'
    or observer_request->>'request_digest' is distinct from observer.request_digest
    or observer_request->>'target_id' is distinct from observer.target_id
    or observer_request->'revision_stamp' is distinct from observer.revision_stamp
    or observer_input->>'format' is distinct from 'morpheus.observer_input/v1'
    or observer_task->'director_input_reference' is distinct from acceptance->'input_reference'
    or observer_task#>'{TARGET,artifact}' is distinct from candidate->'artifact_reference'
    or observer_task#>>'{TARGET,intent_id}' is distinct from p_target_id
    or observer_task#>>'{TARGET,observation_id}' is distinct from observation->>'observation_id'
    or observer_task#>>'{CALL,context_manifest,context_manifest_id}' is distinct from observation->>'context_manifest_id'
    then raise exception 'machine_verdict_input_mismatch'; end if;
  if p_stage='clips' then
    perform public.morpheuswire_require_clip_av_evidence(p_run_id,p_owner_user_id,
      candidate->'artifact_reference',observer_task->'EVIDENCE');
    if observer_task->'observation_evidence_reference' is distinct from acceptance->'observation_evidence_reference'
      then raise exception 'machine_clip_evidence_mismatch'; end if;
    if not exists(select 1 from public.morpheuswire_av_observation_authorizations a
      where a.attempt_id=(observer_task#>>'{EVIDENCE,av_observation,attempt_id}')::uuid and a.run_id=p_run_id
        and a.approval->'director_input_reference'=acceptance->'input_reference'
        and a.approval->'request_reference'=acceptance->'request_reference'
        and a.approval->'revision_stamp'=p_revision_stamp)
      then raise exception 'machine_clip_av_context_mismatch'; end if;
  end if;
  decision:=case when exists(select 1 from jsonb_array_elements(observation->'differences') d where d->>'severity'='blocking')
    then 'repair' else 'accept' end;
  reason:=case when decision='repair' then 'Blocking story, continuity or visual-contract differences require a bounded repair from the saved observation.'
    else 'No blocking differences were observed; retain the exact nonblocking details for subsequent direction.' end;
  if decision='repair' and public.morpheuswire_machine_repair_block_reason(p_run_id,p_owner_user_id,p_stage,p_target_id) is not null then
    decision:='blocked'; reason:=public.morpheuswire_machine_repair_block_reason(p_run_id,p_owner_user_id,p_stage,p_target_id);
  end if;
  if verdict is distinct from jsonb_build_object('format','ms.machine_take_verdict/v1','verdict_id',p_verdict_id,
      'run_id',p_run_id,'owner_user_id',p_owner_user_id,'project_id',budget.project_id,'stage',p_stage,'target_id',p_target_id,
      'revision_stamp',p_revision_stamp,'candidate_reference',p_candidate_reference,'observation_reference',candidate->'observation_reference',
      'observer_attempt_id',observer.id,'policy','automatic_clear','decision',decision,'actor','machine','reviewer_user_id',null,
      'reason',reason,'retained_differences',observation->'differences','retained_uncertainties',observation->'uncertainties')
    then raise exception 'machine_verdict_body_mismatch'; end if;
  insert into public.morpheuswire_machine_take_verdicts(id,run_id,project_id,owner_user_id,stage,target_id,revision_stamp,
    candidate_reference,candidate,observation_reference,observation,verdict_reference,verdict,job_id,fence_token,fence_version)
    values(p_verdict_id,p_run_id,budget.project_id,p_owner_user_id,p_stage,p_target_id,p_revision_stamp,p_candidate_reference,candidate,
      candidate->'observation_reference',observation,p_verdict_reference,verdict,p_job_id,p_fence_token,p_fence_version)
    returning * into result;
  return to_jsonb(result);
end; $function$;

CREATE OR REPLACE FUNCTION public.morpheuswire_commit_clip_acceptance(p_run_id uuid, p_owner_user_id uuid, p_acceptance_id uuid, p_clip_id text, p_expected_revision_stamp jsonb, p_board_revision text, p_predecessor_take_id uuid, p_record jsonb, p_job_id uuid, p_fence_token uuid, p_fence_version bigint)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  slot public.morpheuswire_production_clip_slots%rowtype;
  accepted public.morpheuswire_production_clip_acceptances%rowtype;
  prior_take uuid;
  invalidated jsonb;
  policy text;
  role_key text;
  attempt_key text;
  artifact_key text;
  delivered_total bigint;
  duration_ms bigint;
begin
  -- Same lock order as submission: budget then execution fence. A board
  -- replacement and paid dispatch therefore cannot both win from an old stamp.
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into accepted from public.morpheuswire_production_clip_acceptances where id=p_acceptance_id;
  if found then
    if accepted.run_id <> p_run_id or accepted.clip_id is distinct from p_clip_id
       or accepted.previous_revision_stamp is distinct from p_expected_revision_stamp
       or accepted.board_revision is distinct from p_board_revision or accepted.predecessor_take_id is distinct from p_predecessor_take_id
       or accepted.record is distinct from p_record then raise exception 'production_acceptance_identity_conflict'; end if;
    return jsonb_build_object('acceptance',to_jsonb(accepted),'current_revision_stamp',budget.revision_stamp,'replayed',true);
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_expected_revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  if coalesce(p_board_revision,'') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$'
     or p_board_revision=budget.revision_stamp->>'board_revision'
     or exists(select 1 from public.morpheuswire_production_clip_lanes where run_id=p_run_id
       and initial_revision_stamp->>'board_revision'=p_board_revision) then raise exception 'production_board_revision_reused'; end if;
  select * into slot from public.morpheuswire_production_clip_slots where run_id=p_run_id and clip_id=p_clip_id;
  if not found then raise exception 'production_clip_slot_unavailable'; end if;
  if exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id
     and position<slot.position and accepted_take_id is null) then raise exception 'production_clip_dependency_unaccepted'; end if;
  select accepted_take_id into prior_take from public.morpheuswire_production_clip_slots
    where run_id=p_run_id and position=slot.position-1;
  if prior_take is distinct from p_predecessor_take_id then raise exception 'production_clip_predecessor_changed'; end if;
  if jsonb_typeof(p_record) is distinct from 'object' or p_record->>'format' is distinct from 'morpheus.clip_acceptance/v1'
     or p_record->>'intent_sha256' is distinct from slot.intent_sha256
     or coalesce(p_record->>'operation','') not in ('image_to_video','reference_to_video','temporal_anchors','edit_video','extend')
     or jsonb_typeof(p_record->'review') is distinct from 'object'
     or coalesce(p_record#>>'{review,mode}','') not in ('human','automatic')
     or coalesce(p_record#>>'{review,reason}','') = '' then raise exception 'production_acceptance_invalid'; end if;
  select review_policy into policy from public.morpheuswire_production_clip_lanes where run_id=p_run_id;
  if p_record#>>'{review,mode}'='human' then
    if policy='automatic_clear' then raise exception 'production_machine_managed'; end if;
    if p_record#>>'{review,reviewer_user_id}' is distinct from p_owner_user_id::text then raise exception 'production_review_forbidden'; end if;
  elsif policy is distinct from 'automatic_clear'
    or p_record#>'{review,reviewer_user_id}' is distinct from 'null'::jsonb
    or p_record#>>'{review,actor}' is distinct from 'machine' then
    raise exception 'production_clip_machine_verdict_required';
  end if;
  -- Python has verified the exact cloud bytes and SDK evidence. SQL still
  -- enforces tenant identity and settled provenance for every paid operation.
  foreach artifact_key in array array['artifact','input','request','direction','observation','observation_evidence','director_request','observer_request'] loop
    role_key := case artifact_key when 'artifact' then 'clip' when 'direction' then 'observation' when 'observation' then 'observation' else 'manifest' end;
    perform 1 from public.morpheuswire_project_assets where id=(p_record->artifact_key->>'artifact_id')::uuid
      and project_id=budget.project_id and asset_kind='ms_artifact' and metadata->>'role'=role_key
      and checksum_sha256=p_record->artifact_key->>'sha256' and byte_size>0
      and content_type=p_record->artifact_key->>'media_type'
      and p_record->artifact_key->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
    if not found then raise exception 'production_acceptance_artifact_unavailable: %',artifact_key; end if;
  end loop;
  foreach attempt_key in array array['director','observer','video'] loop
    artifact_key := case attempt_key when 'director' then 'direction' when 'observer' then 'observation' else 'artifact' end;
    perform 1 from public.morpheuswire_production_attempts where id=(p_record->>(attempt_key||'_attempt_id'))::uuid
      and run_id=p_run_id and target_id=p_clip_id||case when attempt_key='video' then '' else ':'||attempt_key end
      and category=case when attempt_key='video' then 'video' else 'agent' end
      and status='complete' and outcome='delivered' and revision_stamp=p_expected_revision_stamp
      and artifact_id=(p_record->artifact_key->>'artifact_id')::uuid
      and (attempt_key<>'video' or (input_manifest=p_record->'request' and request_digest=p_record->>'request_digest'))
      and (attempt_key='video' or input_manifest=p_record->(attempt_key||'_request'));
    if not found then raise exception 'production_acceptance_attempt_unsettled: %',attempt_key; end if;
  end loop;
  if jsonb_typeof(p_record->'frame_takes') is distinct from 'array' or jsonb_array_length(p_record->'frame_takes')<1
     or (select count(distinct t->>'frame_id') from jsonb_array_elements(p_record->'frame_takes') t) <> jsonb_array_length(p_record->'frame_takes')
     or exists(select 1 from jsonb_array_elements_text(slot.required_frame_ids) f where not exists(
       select 1 from jsonb_array_elements(p_record->'frame_takes') t where t->>'frame_id'=f))
     or exists(select 1 from jsonb_array_elements(p_record->'frame_takes') t where not exists(
       select 1 from public.morpheuswire_production_frame_slots fs
       join public.morpheuswire_production_frame_acceptances fa on fa.id=fs.accepted_take_id and fa.run_id=fs.run_id
       where fs.run_id=p_run_id and fs.frame_id=t->>'frame_id' and fs.accepted_take_id::text=t->>'acceptance_id'
       and fa.record->'artifact'=t->'artifact')) then
    raise exception 'production_clip_required_frame_unaccepted';
  end if;
  if coalesce(p_record->>'request_digest','') !~ '^[a-f0-9]{64}$'
     or coalesce(p_record#>>'{delivery,start_ms}','') !~ '^[0-9]+$'
     or coalesce(p_record#>>'{delivery,end_ms}','') !~ '^[0-9]+$'
     or coalesce(p_record#>>'{timing,generated_duration_ms}','') !~ '^[0-9]+$'
     or coalesce(p_record#>>'{timing,returned_duration_ms}','') !~ '^[0-9]+$'
     or p_record#>>'{delivery,start_ms}' is distinct from p_record#>>'{timing,delivered_start_ms}'
     or p_record#>>'{delivery,end_ms}' is distinct from p_record#>>'{timing,delivered_end_ms}'
     or p_record#>>'{timing,returned_duration_ms}' is distinct from p_record#>>'{measured_media,duration_ms}' then
    raise exception 'production_clip_delivery_invalid';
  end if;
  duration_ms := (p_record#>>'{delivery,end_ms}')::bigint-(p_record#>>'{delivery,start_ms}')::bigint;
  if duration_ms<=0 or (p_record#>>'{delivery,end_ms}')::bigint>(p_record#>>'{timing,returned_duration_ms}')::bigint then
    raise exception 'production_clip_delivery_invalid';
  end if;
  if p_record->>'operation'='extend' then
    if coalesce(p_record#>>'{timing,source_duration_ms}','') !~ '^[0-9]+$'
       or (p_record#>>'{timing,source_duration_ms}')::bigint<=0
       or (p_record#>>'{delivery,start_ms}')::bigint<(p_record#>>'{timing,source_duration_ms}')::bigint
       or (p_record#>>'{timing,returned_duration_ms}')::bigint<>(p_record#>>'{timing,source_duration_ms}')::bigint+(p_record#>>'{timing,generated_duration_ms}')::bigint then
      raise exception 'production_clip_extension_source_duplicated';
    end if;
  elsif (p_record#>>'{delivery,start_ms}')::bigint<>0 then
    raise exception 'production_clip_unplanned_trim';
  end if;
  select coalesce(sum((a.record#>>'{delivery,end_ms}')::bigint-(a.record#>>'{delivery,start_ms}')::bigint),0)+duration_ms
    into delivered_total from public.morpheuswire_production_clip_slots s
    join public.morpheuswire_production_clip_acceptances a on a.id=s.accepted_take_id and a.run_id=s.run_id
    where s.run_id=p_run_id and s.position<slot.position;
  if delivered_total>(budget.plan->>'delivered_video_ms_cap')::bigint then
    raise exception 'production_clip_delivered_duration_cap_exceeded';
  end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  select coalesce(jsonb_agg(clip_id order by position),'[]'::jsonb) into invalidated
    from public.morpheuswire_production_clip_slots where run_id=p_run_id and position>slot.position and accepted_take_id is not null;
  insert into public.morpheuswire_production_clip_acceptances(id,run_id,clip_id,previous_revision_stamp,board_revision,
      predecessor_take_id,record,invalidated_clip_ids,job_id,fence_token,fence_version)
    values(p_acceptance_id,p_run_id,p_clip_id,p_expected_revision_stamp,p_board_revision,p_predecessor_take_id,
      p_record,invalidated,p_job_id,p_fence_token,p_fence_version) returning * into accepted;
  update public.morpheuswire_production_clip_slots set accepted_take_id=null where run_id=p_run_id and position>slot.position;
  update public.morpheuswire_production_clip_slots set accepted_take_id=p_acceptance_id where run_id=p_run_id and clip_id=p_clip_id;
  update public.morpheuswire_production_budgets set revision_stamp=jsonb_set(revision_stamp,'{board_revision}',to_jsonb(p_board_revision)),
    counters=jsonb_set(counters,'{delivered_video_ms_cap}',to_jsonb(delivered_total)),
    updated_at=now() where id=p_run_id returning * into budget;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,p_clip_id,'ms_clip_accepted',jsonb_build_object('project_id',budget.project_id,'acceptance_id',p_acceptance_id,
      'revision_stamp',budget.revision_stamp,'invalidated_clip_ids',invalidated));
  return jsonb_build_object('acceptance',to_jsonb(accepted),'current_revision_stamp',budget.revision_stamp,'replayed',false);
end;
$function$;

CREATE OR REPLACE FUNCTION public.morpheuswire_decide_production_review(p_run_id uuid, p_owner_user_id uuid, p_review_id uuid, p_revision_stamp jsonb, p_decision text, p_reason text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare budget public.morpheuswire_production_budgets%rowtype; result public.morpheuswire_production_reviews%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into result from public.morpheuswire_production_reviews where id=p_review_id and run_id=p_run_id for update;
  if not found then raise exception 'production_review_unavailable'; end if;
  if result.stage in ('frames','clips') and exists(select 1 from public.morpheuswire_production_runs
    where run_id=p_run_id and context->>'review_policy'='automatic_clear')
    then raise exception 'production_machine_managed'; end if;
  if p_decision is null or p_decision not in ('approved','rejected') or length(trim(coalesce(p_reason,''))) not between 1 and 8000
    then raise exception 'production_review_invalid'; end if;
  if result.decision<>'pending' then
    if result.decision=p_decision and result.reason=p_reason and result.reviewer_user_id=p_owner_user_id
      and result.revision_stamp=p_revision_stamp then return to_jsonb(result); end if;
    raise exception 'production_review_identity_conflict';
  end if;
  if budget.revision_stamp is distinct from p_revision_stamp or result.revision_stamp is distinct from p_revision_stamp
    then raise exception 'production_review_stale'; end if;
  update public.morpheuswire_production_reviews set decision=p_decision,reason=p_reason,
    reviewer_user_id=p_owner_user_id,decided_at=now() where id=p_review_id returning * into result;
  return to_jsonb(result);
end; $function$;

CREATE OR REPLACE FUNCTION public.morpheuswire_amend_automatic_policy(p_owner_user_id uuid, p_proposal_reference jsonb, p_proposal_canonical text, p_worker_revision text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  v_proposal jsonb; context jsonb; stage text; intent_id uuid; dispatched jsonb;
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  prior public.morpheuswire_production_policy_amendments%rowtype;
begin
  if p_proposal_canonical is null or octet_length(p_proposal_canonical)>16000000 then raise exception 'automatic_proposal_invalid'; end if;
  v_proposal:=p_proposal_canonical::jsonb;
  if p_worker_revision is null or p_worker_revision !~ '^[a-f0-9]{7,40}$' then raise exception 'automatic_cloud_revision_required'; end if;
  if v_proposal-array['format','amendment_id','run_id','project_id','owner_user_id','expected_version','old_context_reference',
      'new_context_reference','new_context_canonical','revision_stamp','plan','review_policy','reason']<>'{}'::jsonb
    or v_proposal->>'format' is distinct from 'ms.automatic_policy_amendment/v1'
    or v_proposal->>'owner_user_id' is distinct from p_owner_user_id::text
    or v_proposal->>'review_policy' is distinct from 'automatic_clear'
    or length(trim(coalesce(v_proposal->>'reason',''))) not between 1 and 8000
    then raise exception 'automatic_proposal_invalid'; end if;
  perform 1 from public.user_projects where id=v_proposal->>'project_id' and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  v_proposal:=public.morpheuswire_automatic_document(v_proposal->>'project_id',p_proposal_reference,p_proposal_canonical,'manifest');
  lock table public.morpheuswire_pipeline_jobs,public.morpheuswire_project_execution_fences in share row exclusive mode nowait;
  select * into budget from public.morpheuswire_production_budgets where id=(v_proposal->>'run_id')::uuid for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id or budget.project_id is distinct from v_proposal->>'project_id'
    then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=budget.id for update;
  if not found or run.owner_user_id is distinct from p_owner_user_id or run.project_id is distinct from budget.project_id
    then raise exception 'production_run_forbidden'; end if;
  select * into prior from public.morpheuswire_production_policy_amendments where id=(v_proposal->>'amendment_id')::uuid;
  if found then
    if prior.run_id is distinct from budget.id or prior.owner_user_id is distinct from p_owner_user_id
      or prior.proposal is distinct from v_proposal or prior.proposal_reference is distinct from p_proposal_reference
      then raise exception 'automatic_amendment_replay_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if run.status='closed' or budget.state<>'authorized' or run.context->>'review_policy' not in ('human_every_frame','automatic_clear_after_scene_opening')
    or run.version is distinct from (v_proposal->>'expected_version')::bigint
    or run.context_reference is distinct from v_proposal->'old_context_reference'
    or budget.revision_stamp is distinct from v_proposal->'revision_stamp' or budget.plan is distinct from v_proposal->'plan'
    then raise exception 'automatic_amendment_context_changed'; end if;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=budget.project_id and status in ('queued','running','cancel_requested','paused'))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id and status='held' and expires_at>clock_timestamp())
    then raise exception 'automatic_amendment_active_work'; end if;
  context:=public.morpheuswire_automatic_document(budget.project_id,v_proposal->'new_context_reference',v_proposal->>'new_context_canonical','manifest');
  if context is distinct from jsonb_set(run.context,'{review_policy}','"automatic_clear"'::jsonb)
    then raise exception 'automatic_amendment_context_changed'; end if;
  insert into public.morpheuswire_production_policy_amendments(id,run_id,project_id,owner_user_id,expected_version,resulting_version,
      proposal_reference,proposal,original_context,original_context_reference,resulting_context_reference,budget_before)
    values((v_proposal->>'amendment_id')::uuid,run.run_id,run.project_id,p_owner_user_id,run.version,run.version+1,
      p_proposal_reference,v_proposal,run.context,run.context_reference,v_proposal->'new_context_reference',to_jsonb(budget)) returning * into prior;
  update public.morpheuswire_production_runs set context=(v_proposal->>'new_context_canonical')::jsonb,
    context_reference=v_proposal->'new_context_reference',version=version+1,updated_at=now() where run_id=budget.id;
  update public.morpheuswire_production_frame_lanes set review_policy='automatic_clear' where run_id=budget.id;
  update public.morpheuswire_production_clip_lanes set review_policy='automatic_clear' where run_id=budget.id;
  stage:=case when run.status='pending_preparation' then 'prepare'
    when not exists(select 1 from public.morpheuswire_production_frame_slots where run_id=budget.id)
      or exists(select 1 from public.morpheuswire_production_frame_slots where run_id=budget.id and accepted_take_id is null)
      then 'frames' else 'clips' end;
  intent_id:=extensions.uuid_generate_v5(budget.id,'automatic-continuation:authorization');
  insert into public.morpheuswire_automatic_continuations(id,run_id,project_id,owner_user_id,from_stage,next_stage,revision_stamp,context_reference)
    values(intent_id,budget.id,budget.project_id,p_owner_user_id,'authorization',stage,budget.revision_stamp,v_proposal->'new_context_reference');
  dispatched:=public.morpheuswire_advance_automatic_continuation(intent_id,p_worker_revision);
  if dispatched->>'status'<>'queued' then raise exception 'automatic_start_unavailable'; end if;
  return to_jsonb(prior);
end; $function$;

CREATE OR REPLACE FUNCTION public.morpheuswire_advance_automatic_continuation(p_intent_id uuid, p_worker_revision text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  intent public.morpheuswire_automatic_continuations%rowtype;
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  source_job public.morpheuswire_pipeline_jobs%rowtype;
  target_job public.morpheuswire_pipeline_jobs%rowtype;
  prior public.morpheuswire_automatic_dispatches%rowtype;
  target_key text; phase integer; queue_id uuid; grant_id uuid; payload jsonb; before_row jsonb;
begin
  if p_worker_revision is null or p_worker_revision !~ '^[a-f0-9]{7,40}$' then raise exception 'automatic_cloud_revision_required'; end if;
  select * into intent from public.morpheuswire_automatic_continuations where id=p_intent_id;
  if not found then raise exception 'automatic_continuation_unavailable'; end if;
  -- Serialize the short admission with independent queue upsert/claim paths.
  -- NOWAIT avoids a reverse-order queue/fence holder waiting for our budget.
  lock table public.morpheuswire_pipeline_jobs,public.morpheuswire_project_execution_fences in share row exclusive mode nowait;
  select * into budget from public.morpheuswire_production_budgets where id=intent.run_id for update;
  select * into run from public.morpheuswire_production_runs where run_id=intent.run_id for update;
  if not found or budget.owner_user_id is distinct from intent.owner_user_id or budget.project_id is distinct from intent.project_id
    or run.owner_user_id is distinct from intent.owner_user_id or run.project_id is distinct from intent.project_id
    then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.user_projects where id=intent.project_id and owner_user_id=intent.owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  select * into prior from public.morpheuswire_automatic_dispatches where intent_id=p_intent_id;
  if found then return jsonb_build_object('status','queued','dispatch',to_jsonb(prior),'replayed',true); end if;
  if run.status='closed' or budget.state<>'authorized' or run.context->>'review_policy' is distinct from 'automatic_clear'
    or run.context_reference is distinct from intent.context_reference or budget.revision_stamp is distinct from intent.revision_stamp
    then raise exception 'automatic_continuation_context_changed'; end if;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=intent.project_id and status in ('queued','running','cancel_requested','paused'))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=intent.project_id
      and status='held' and expires_at>clock_timestamp()) then return jsonb_build_object('status','waiting','reason','active_work'); end if;
  if intent.source_job_id is not null then
    select * into source_job from public.morpheuswire_pipeline_jobs where id=intent.source_job_id;
    if source_job.status is distinct from 'complete' or source_job.cancel_requested
      or source_job.project_id is distinct from intent.project_id or source_job.owner_user_id is distinct from intent.owner_user_id
      or source_job.payload#>>'{ms_director,run_id}' is distinct from intent.run_id::text
      or source_job.payload#>>'{ms_director_result,status}' is distinct from 'complete'
      or source_job.payload#>>'{ms_director_result,stage}' is distinct from intent.from_stage
      then return jsonb_build_object('status','waiting','reason','source_not_complete'); end if;
    if not exists(select 1 from public.morpheuswire_usage_jobs where id=intent.source_usage_job_id
      and user_id=intent.owner_user_id and project_id=intent.project_id and pipeline_job_id=intent.source_job_id
      and status='succeeded' and completed_at is not null)
      then return jsonb_build_object('status','waiting','reason','usage_not_finalized'); end if;
  end if;
  if intent.next_stage='clips' and coalesce((budget.plan->>'video_attempt_cap')::bigint,0)=0 then
    return jsonb_build_object('status','complete','reason','video_not_authorized');
  end if;
  if intent.next_stage='export' then
    return jsonb_build_object('status','complete','reason','media_complete');
  end if;
  if intent.next_stage='frames' and (run.status<>'ready' or run.context->'prerequisites'<>'[]'::jsonb)
    then raise exception 'automatic_preparation_incomplete'; end if;
  target_key:=case intent.next_stage when 'prepare' then 'production_prepare' when 'frames' then 'frame_generation'
    when 'clips' then 'video_generation' else 'export' end;
  phase:=case intent.next_stage when 'prepare' then 4 when 'frames' then 5 when 'clips' then 6 else 7 end;
  select * into target_job from public.morpheuswire_pipeline_jobs where project_id=intent.project_id and job_key=target_key for update;
  if found then before_row:=to_jsonb(target_job); queue_id:=target_job.id;
  else queue_id:=extensions.uuid_generate_v5(p_intent_id,'automatic-queue'); end if;
  if intent.next_stage in ('frames','clips') then
    grant_id:=extensions.uuid_generate_v5(p_intent_id,'automatic-stage-grant');
    insert into public.morpheuswire_media_execution_authorizations(id,project_id,stage,authoring_revision,actor_id,
      estimated_max_usd,defer_authoring_binding,idempotency_key,status,metadata)
      values(grant_id,intent.project_id,intent.next_stage,run.context->>'authoring_revision',intent.owner_user_id,
        0,false,'ms:automatic:'||p_intent_id::text,'authorized',jsonb_build_object('mode','ms.director',
          'production_run_id',intent.run_id,'budget_revision',budget.revision_stamp->>'budget_revision','automatic_intent_id',p_intent_id));
  end if;
  payload:=jsonb_build_object('worker_origin','railway-prod','dispatch_revision',p_worker_revision,
    'authoring_revision',run.context->>'authoring_revision','authoringRevision',run.context->>'authoring_revision',
    'ms_director',jsonb_build_object('mode','ms.director','run_id',intent.run_id,'context_reference',run.context_reference,
      'context_version',run.version,'operation',intent.next_stage),'ms_director_usage_job_id',null,
    'automatic_continuation_id',p_intent_id,'mediaOnly',intent.next_stage='frames','media_only',intent.next_stage='frames',
    'skipAuthoringOnce',false,'skip_authoring_once',false);
  insert into public.morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,progress,target_phase,cancel_requested,payload)
    values(queue_id,intent.project_id,intent.owner_user_id,target_key,'queued',0,phase,false,payload)
    on conflict(project_id,job_key) do update set owner_user_id=excluded.owner_user_id,status='queued',progress=0,
      target_phase=excluded.target_phase,active_phase=null,cancel_requested=false,payload=excluded.payload,result='{}'::jsonb,
      message='Automatic production is queued within the approved budget.',worker_name=null,claimed_by=null,
      started_at=null,completed_at=null,updated_at=now(),claim_count=0,next_eligible_at=null,
      project_fence_token=null,project_fence_version=null;
  insert into public.morpheuswire_automatic_dispatches(intent_id,run_id,job_id,job_before,grant_id,dispatch_revision)
    values(p_intent_id,intent.run_id,queue_id,before_row,grant_id,p_worker_revision) returning * into prior;
  return jsonb_build_object('status','queued','dispatch',to_jsonb(prior),'replayed',false);
end; $function$;

-- Check after the renderer maximum and regular observer commitment are held,
-- but before the renderer POST. The project fence serializes this take.
create or replace function public.morpheuswire_require_production_av_capacity(
  p_run_id uuid,p_owner_user_id uuid,p_media_attempt_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns void language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; media public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  select * into media from public.morpheuswire_production_attempts where id=p_media_attempt_id and run_id=p_run_id;
  if not found or media.category<>'video' or media.status<>'reserved' then raise exception 'production_av_unsubmitted_source_required'; end if;
  if budget.committed_micro_usd+budget.held_micro_usd+5800000>(budget.plan->>'authorized_micro_usd')::bigint
    or (not media.repair and budget.normal_committed_micro_usd+budget.normal_held_micro_usd+5800000
      >(budget.plan->>'authorized_micro_usd')::bigint-(budget.plan->>'repair_hold_micro_usd')::bigint)
    then raise exception 'production_av_observation_funding_required'; end if;
  if (budget.counters->>'agent_call_cap')::bigint+1>(budget.plan->>'agent_call_cap')::bigint
    then raise exception 'production_av_observation_call_capacity_required'; end if;
end; $$;
revoke all on function public.morpheuswire_require_production_av_capacity(uuid,uuid,uuid,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_require_production_av_capacity(uuid,uuid,uuid,uuid,uuid,bigint) to service_role;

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
  select * into previous from public.morpheuswire_av_observation_authorizations
    where run_id=p_run_id and request_profile_id=profile
      and approval->'source_reference'=approval_body->'source_reference'
      and approval->'request_reference'=approval_body->'request_reference';
  if found then
    if previous.attempt_id is distinct from p_attempt_id or previous.approval_reference is distinct from p_approval_reference
      or previous.approval is distinct from approval_body then raise exception 'av_profile_already_authorized'; end if;
  else
    if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id) then
      raise exception 'av_unbound_attempt_exists'; end if;
  end if;
  perform public.morpheuswire_reserve_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,
    'agent',source_repair,p_request_digest,p_tariff_snapshot,p_revision_stamp,maximum,0,'normal',p_input_manifest);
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
$function$;

CREATE OR REPLACE FUNCTION public.morpheuswire_begin_av_observation(p_run_id uuid, p_owner_user_id uuid, p_attempt_id uuid, p_job_id uuid, p_fence_token uuid, p_fence_version bigint, p_request_digest text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'public', 'pg_temp'
AS $function$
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
  if attempt.status='reserved' and audit_grant.approval->>'format'='ms.operator_av_approval/v1' and ((audit_grant.approval->>'recorded_at')::timestamptz>now()
    or (audit_grant.approval->>'expires_at')::timestamptz<=now()) then raise exception 'av_approval_expired'; end if;
  if attempt.status='reserved' and audit_grant.approval->>'format'='ms.production_av_authorization/v1' then
    perform 1 from public.morpheuswire_production_runs where run_id=p_run_id and status<>'closed'
      and context->>'review_policy'='automatic_clear';
    if not found then raise exception 'automatic_policy_required'; end if;
  end if;
  if attempt.status='reserved' then
    perform public.morpheuswire_av_require_reference(audit_grant.approval_reference,budget.project_id,'manifest','application/json');
    perform public.morpheuswire_av_require_reference(audit_grant.approval->'source_reference',budget.project_id,'clip','video/mp4');
    perform public.morpheuswire_av_require_reference(audit_grant.approval->'evidence_reference',budget.project_id,'manifest','application/json');
  end if;
  return public.morpheuswire_begin_director_request(p_run_id,p_owner_user_id,p_attempt_id,p_job_id,
    p_fence_token,p_fence_version,p_request_digest);
end;
$function$;

revoke all on function public.morpheuswire_require_clip_av_evidence(uuid,uuid,jsonb,jsonb),
  public.morpheuswire_require_machine_clip_acceptance(),public.morpheuswire_clip_lane_policy(),
  public.morpheuswire_reserve_production_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,jsonb,text)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_production_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,jsonb,text)
  to service_role;
commit;
