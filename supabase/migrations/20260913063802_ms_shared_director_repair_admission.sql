-- Both named repair paths consume one durable allowance. Preserve paid rows,
-- immutable binding replay, and all existing authorization/fence checks.
begin;
create function public.morpheuswire_assert_director_repair_capacity(p_commitment_id uuid,p_plan jsonb)
returns void language plpgsql set search_path=public,pg_temp as $$
declare allowed bigint; used bigint;
begin
  -- Caller holds the run budget FOR UPDATE before counting and inserting.
  allowed:=case when p_plan->>'format'='ms.spend_authorization/v1' then 3
    else (p_plan->>'contract_repair_call_cap')::bigint end;
  select (select count(*) from public.morpheuswire_director_contract_repairs where commitment_id=p_commitment_id)
    +(select count(*) from public.morpheuswire_clip_director_rewrites where commitment_id=p_commitment_id) into used;
  if allowed is null or used>=allowed then raise exception 'production_rewrite_retry_limit'; end if;
end; $$;
revoke all on function public.morpheuswire_assert_director_repair_capacity(uuid,jsonb) from public,anon,authenticated,service_role;

create or replace function public.morpheuswire_bind_director_contract_repair(
  p_run_id uuid,p_owner_user_id uuid,p_predecessor_id uuid,p_attempt_id uuid,
  p_input_reference jsonb,p_input_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  paid public.morpheuswire_production_attempts%rowtype;
  commitment public.morpheuswire_observer_commitments%rowtype;
  prior public.morpheuswire_director_contract_repairs%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  input jsonb; task jsonb; feedback jsonb; stage_name text; rejected jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id or budget.state<>'authorized'
    then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.status='closed' or run.context->>'review_policy' is distinct from 'automatic_clear'
    then raise exception 'production_rewrite_policy_required'; end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    run.context_reference,run.context->>'authoring_revision');
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and status='running'
    and job_key in ('frame_generation','video_generation') and payload#>>'{ms_director,run_id}'=p_run_id::text
    and payload#>>'{ms_director,mode}'='ms.director' and not cancel_requested for share nowait;
  if not found then raise exception 'production_rewrite_claim_required'; end if;
  select * into paid from public.morpheuswire_production_attempts where id=p_predecessor_id and run_id=p_run_id;
  if not found or paid.category<>'agent' or right(paid.target_id,9)<>':director'
    or paid.status<>'complete' or paid.outcome<>'delivered' or paid.actual_micro_usd is null
    or paid.provider_request_id is null or paid.terminal_receipt is null or paid.artifact_id is null
    or paid.revision_stamp is distinct from budget.revision_stamp
    or not exists(select 1 from public.morpheuswire_token_usage where id=paid.id and usage_job_id=paid.usage_job_id
      and project_id=budget.project_id and user_id=p_owner_user_id)
    then raise exception 'production_rewrite_settled_predecessor_required'; end if;
  if p_attempt_id is distinct from extensions.uuid_generate_v5(p_predecessor_id,'director-contract-repair/v1')
    then raise exception 'production_rewrite_identity_conflict'; end if;
  stage_name:=case when exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id and frame_id=left(paid.target_id,length(paid.target_id)-9)) then 'frames' else 'clips' end;
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and job_key=case stage_name when 'frames' then 'frame_generation' else 'video_generation' end;
  if not found then raise exception 'production_rewrite_claim_required'; end if;
  select c.* into commitment from public.morpheuswire_observer_commitments c
    where c.run_id=p_run_id and c.owner_user_id=p_owner_user_id and c.project_id=budget.project_id
    and c.stage=stage_name and c.target_id=left(paid.target_id,length(paid.target_id)-9)
    and c.state='held' and c.revision_stamp=paid.revision_stamp
    and (c.director_attempt_id=paid.id or exists(select 1 from public.morpheuswire_director_contract_repairs r
      where r.attempt_id=paid.id and r.commitment_id=c.id) or exists(select 1 from public.morpheuswire_clip_director_rewrites r
      where r.attempt_id=paid.id and r.commitment_id=c.id));
  if not found or exists(select 1 from public.morpheuswire_production_attempts where id in
    (commitment.media_attempt_id,commitment.observer_attempt_id))
    or not ((stage_name='frames' and exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id and frame_id=commitment.target_id and accepted_take_id is null)) or (stage_name='clips' and exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id and clip_id=commitment.target_id and accepted_take_id is null)))
    then raise exception 'production_rewrite_unpurchased_take_required'; end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,p_input_reference,'manifest');
  if p_input_canonical is null or octet_length(p_input_canonical)>16000000
    or encode(sha256(convert_to(p_input_canonical,'UTF8')),'hex') is distinct from p_input_reference->>'sha256'
    then raise exception 'production_rewrite_input_hash'; end if;
  input:=p_input_canonical::jsonb; task:=(input->>'task_json')::jsonb;
  feedback:=task#>'{EXECUTION,contract_feedback}';
  if input->>'format' is distinct from (case stage_name when 'frames' then 'morpheus.director_input/v1' else 'morpheus.video_director_input/v2' end)
    or task#>>'{CALL,decision_id}' is distinct from 'direction_'||p_attempt_id::text
    or feedback->>'format' is distinct from 'ms.director_contract_repair/v1'
    or feedback->>'actor' is distinct from 'machine'
    or feedback->>'previous_attempt_id' is distinct from paid.id::text
    or feedback#>>'{previous_decision_reference,artifact_id}' is distinct from paid.artifact_id::text
    or feedback#>>'{source_error,code}' is distinct from 'STALE_CONTEXT'
    or feedback#>>'{source_error,pointer}' is distinct from '/decision_summary'
    or encode(sha256(convert_to(feedback->>'previous_decision_canonical','UTF8')),'hex') is distinct from feedback#>>'{previous_decision_reference,sha256}'
    then raise exception 'production_rewrite_evidence_conflict'; end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,feedback->'previous_decision_reference','observation');
  rejected:=(feedback->>'previous_decision_canonical')::jsonb;
  if stage_name='clips' then rejected:=rejected->'envelope'; end if;
  if jsonb_typeof(rejected->'decision_summary') is distinct from 'string'
    or jsonb_typeof(rejected#>'{result,decision_summary}') is distinct from 'string'
    or rejected->>'decision_summary' is not distinct from rejected#>>'{result,decision_summary}'
    then raise exception 'production_rewrite_summary_disagreement_required'; end if;
  select * into prior from public.morpheuswire_director_contract_repairs where attempt_id=p_attempt_id;
  if found then
    if prior.predecessor_id<>p_predecessor_id or prior.commitment_id<>commitment.id or prior.input_reference<>p_input_reference
      then raise exception 'production_rewrite_identity_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id)
    then raise exception 'production_rewrite_identity_conflict'; end if;
  perform public.morpheuswire_assert_director_repair_capacity(commitment.id,budget.plan);
  insert into public.morpheuswire_director_contract_repairs(attempt_id,predecessor_id,commitment_id,input_reference,
    creation_job_id,creation_fence_token,creation_fence_version)
    values(p_attempt_id,p_predecessor_id,commitment.id,p_input_reference,p_job_id,p_fence_token,p_fence_version)
    returning * into prior;
  return to_jsonb(prior);
end; $$;

create or replace function public.morpheuswire_bind_clip_director_rewrite(
  p_run_id uuid,p_owner_user_id uuid,p_predecessor_id uuid,p_attempt_id uuid,
  p_input_reference jsonb,p_input_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  paid public.morpheuswire_production_attempts%rowtype;
  commitment public.morpheuswire_observer_commitments%rowtype;
  prior public.morpheuswire_clip_director_rewrites%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  input jsonb; task jsonb; feedback jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id or budget.state<>'authorized'
    then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.status='closed' or run.context->>'review_policy' is distinct from 'automatic_clear'
    then raise exception 'production_rewrite_policy_required'; end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    run.context_reference,run.context->>'authoring_revision');
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and status='running'
    and job_key='video_generation' and payload#>>'{ms_director,run_id}'=p_run_id::text
    and payload#>>'{ms_director,mode}'='ms.director' and not cancel_requested for share nowait;
  if not found then raise exception 'production_rewrite_claim_required'; end if;
  select * into paid from public.morpheuswire_production_attempts where id=p_predecessor_id and run_id=p_run_id;
  if not found or paid.category<>'agent' or right(paid.target_id,9)<>':director'
    or paid.status<>'complete' or paid.outcome<>'delivered' or paid.actual_micro_usd is null
    or paid.provider_request_id is null or paid.terminal_receipt is null or paid.artifact_id is null
    or paid.revision_stamp is distinct from budget.revision_stamp
    or not exists(select 1 from public.morpheuswire_token_usage where id=paid.id and usage_job_id=paid.usage_job_id
      and project_id=budget.project_id and user_id=p_owner_user_id)
    then raise exception 'production_rewrite_settled_predecessor_required'; end if;
  if p_attempt_id is distinct from extensions.uuid_generate_v5(p_predecessor_id,'renderer-prompt-repair/v1')
    then raise exception 'production_rewrite_identity_conflict'; end if;
  select c.* into commitment from public.morpheuswire_observer_commitments c
    where c.run_id=p_run_id and c.owner_user_id=p_owner_user_id and c.project_id=budget.project_id
    and c.stage='clips' and c.target_id=left(paid.target_id,length(paid.target_id)-9)
    and c.state='held' and c.revision_stamp=paid.revision_stamp
    and (c.director_attempt_id=paid.id or exists(select 1 from public.morpheuswire_clip_director_rewrites r
      where r.attempt_id=paid.id and r.commitment_id=c.id) or exists(select 1 from public.morpheuswire_director_contract_repairs r where r.attempt_id=paid.id and r.commitment_id=c.id));
  if not found or exists(select 1 from public.morpheuswire_production_attempts where id in
    (commitment.media_attempt_id,commitment.observer_attempt_id))
    or not exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id
      and clip_id=commitment.target_id and accepted_take_id is null)
    then raise exception 'production_rewrite_unpurchased_take_required'; end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,p_input_reference,'manifest');
  if p_input_canonical is null or octet_length(p_input_canonical)>16000000
    or encode(sha256(convert_to(p_input_canonical,'UTF8')),'hex') is distinct from p_input_reference->>'sha256'
    then raise exception 'production_rewrite_input_hash'; end if;
  input:=p_input_canonical::jsonb; task:=(input->>'task_json')::jsonb;
  feedback:=task#>'{EXECUTION,compiler_feedback}';
  if input->>'format' is distinct from 'morpheus.video_director_input/v2'
    or task#>>'{CALL,decision_id}' is distinct from 'direction_'||p_attempt_id::text
    or feedback->>'format' is distinct from 'ms.renderer_prompt_repair/v1'
    or feedback->>'actor' is distinct from 'machine'
    or feedback->>'previous_attempt_id' is distinct from paid.id::text
    or feedback#>>'{previous_decision_reference,artifact_id}' is distinct from paid.artifact_id::text
    or coalesce(feedback->>'measurement','') not like 'Prompt has %'
    then raise exception 'production_rewrite_evidence_conflict'; end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,feedback->'previous_decision_reference','observation');
  select * into prior from public.morpheuswire_clip_director_rewrites where attempt_id=p_attempt_id;
  if found then
    if prior.predecessor_id<>p_predecessor_id or prior.commitment_id<>commitment.id or prior.input_reference<>p_input_reference
      then raise exception 'production_rewrite_identity_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id)
    then raise exception 'production_rewrite_identity_conflict'; end if;
  perform public.morpheuswire_assert_director_repair_capacity(commitment.id,budget.plan);
  insert into public.morpheuswire_clip_director_rewrites(attempt_id,predecessor_id,commitment_id,input_reference,
    creation_job_id,creation_fence_token,creation_fence_version)
    values(p_attempt_id,p_predecessor_id,commitment.id,p_input_reference,p_job_id,p_fence_token,p_fence_version)
    returning * into prior;
  return to_jsonb(prior);
end; $$;


create or replace function public.morpheuswire_guard_observer_commitment() returns trigger
language plpgsql security definer set search_path=public,pg_temp as $$
declare target text; stage_name text; commitment public.morpheuswire_observer_commitments%rowtype;
  budget public.morpheuswire_production_budgets%rowtype; used bigint; allowed bigint; rewrite boolean:=false;
begin
  if TG_OP='UPDATE' and not (OLD.status='reserved' and NEW.status='submitting') then return NEW; end if;
  if TG_OP='INSERT' then
    select * into budget from public.morpheuswire_production_budgets where id=NEW.run_id for update;
    -- Held observer/AV calls already live in these counters. The spend-format
    -- migration's broad runaway fuse must not erase a legacy category cap.
    if budget.plan->>'format' is distinct from 'ms.spend_authorization/v1' then
      target:=case NEW.category when 'agent' then 'agent_call_cap' when 'image' then 'image_attempt_cap' else 'video_attempt_cap' end;
      if (budget.plan->>target) is null or (budget.counters->>target)::bigint+1>(budget.plan->>target)::bigint
        then raise exception 'production_attempt_or_duration_limit'; end if;
    end if;
  end if;
  if NEW.category='agent' and NEW.purpose in ('contract_repair','semantic_replan') and TG_OP='INSERT' then
    select * into budget from public.morpheuswire_production_budgets where id=NEW.run_id for update;
    -- Current authorization has no legacy run-wide purpose allocation. Its
    -- reservation core enforces money/request fuses; both binding RPCs enforce
    -- the same three repairs per take before any paid successor is reserved.
    if budget.plan->>'format' is distinct from 'ms.spend_authorization/v1' then
    allowed:=(budget.plan->>case NEW.purpose when 'contract_repair' then 'contract_repair_call_cap' else 'semantic_replan_cap' end)::bigint;
    used:=(select count(*) from public.morpheuswire_production_attempts where run_id=NEW.run_id and category='agent' and purpose=NEW.purpose and status<>'canceled')
      +(select count(*) from public.morpheuswire_observer_commitments where run_id=NEW.run_id and state='held' and purpose=NEW.purpose);
    if allowed is null or used+1>allowed then raise exception 'production_observer_purpose_capacity_required'; end if;
    end if;
  end if;
  if NEW.category in ('image','video') then
    target:=NEW.target_id; stage_name:=case when NEW.category='image' then 'frames' else 'clips' end;
  elsif NEW.category='agent' and right(NEW.target_id,9)=':director' then
    target:=left(NEW.target_id,length(NEW.target_id)-9);
    stage_name:=case when exists(select 1 from public.morpheuswire_production_frame_slots where run_id=NEW.run_id and frame_id=target)
      then 'frames' else 'clips' end;
  else return NEW; end if;
  if not ((stage_name='frames' and exists(select 1 from public.morpheuswire_production_frame_slots where run_id=NEW.run_id and frame_id=target))
    or (stage_name='clips' and exists(select 1 from public.morpheuswire_production_clip_slots where run_id=NEW.run_id and clip_id=target))) then return NEW; end if;
  select * into commitment from public.morpheuswire_observer_commitments where run_id=NEW.run_id and stage=stage_name and target_id=target
    and state='held' and revision_stamp=NEW.revision_stamp
    and (case when NEW.category='agent' then director_attempt_id=NEW.id else media_attempt_id=NEW.id end);
  if not found and NEW.category='agent' and stage_name='clips' and NEW.repair and NEW.purpose='contract_repair' then
    select c.* into commitment from public.morpheuswire_observer_commitments c
      join public.morpheuswire_clip_director_rewrites r on r.commitment_id=c.id
      where r.attempt_id=NEW.id and c.run_id=NEW.run_id and c.stage='clips' and c.target_id=target
        and c.state='held' and c.revision_stamp=NEW.revision_stamp
        and not exists(select 1 from public.morpheuswire_production_attempts where id in(c.media_attempt_id,c.observer_attempt_id));
    rewrite:=found;
  end if;
  if commitment.id is null and NEW.category='agent' and NEW.repair and NEW.purpose='contract_repair' then
    select c.* into commitment from public.morpheuswire_observer_commitments c
      join public.morpheuswire_director_contract_repairs r on r.commitment_id=c.id
      where r.attempt_id=NEW.id and c.run_id=NEW.run_id and c.stage=stage_name and c.target_id=target
        and c.state='held' and c.revision_stamp=NEW.revision_stamp
        and not exists(select 1 from public.morpheuswire_production_attempts where id in(c.media_attempt_id,c.observer_attempt_id));
    rewrite:=found;
  end if;
  if commitment.id is null then raise exception 'production_observer_commitment_required'; end if;
  if NEW.category='agent' and (NEW.tariff_snapshot is distinct from commitment.tariff_snapshot
    or NEW.maximum_micro_usd is distinct from commitment.maximum_micro_usd
    or (not rewrite and (NEW.repair is distinct from commitment.director_repair or NEW.purpose is distinct from commitment.director_purpose)))
    then raise exception 'production_observer_commitment_conflict'; end if;
  return NEW;
end; $$;


commit;
