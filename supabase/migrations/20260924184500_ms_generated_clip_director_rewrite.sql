-- Generated-media clip runs have no observer commitment. Permit an exact
-- machine rewrite from one settled Director reply while retaining the legacy
-- commitment path, budget/fence/usage gates, and predecessor uniqueness.
begin;

alter table public.morpheuswire_clip_director_rewrites
  alter column commitment_id drop not null;

create or replace function public.morpheuswire_bind_clip_director_rewrite(
  p_run_id uuid,p_owner_user_id uuid,p_predecessor_id uuid,p_attempt_id uuid,
  p_input_reference jsonb,p_input_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  paid public.morpheuswire_production_attempts%rowtype;
  commitment public.morpheuswire_observer_commitments%rowtype;
  prior public.morpheuswire_clip_director_rewrites%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  input jsonb; task jsonb; feedback jsonb; target text;
  prompt_repair boolean; emit_repair boolean; generated_run boolean;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id or budget.state<>'authorized'
    then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.status='closed'
    then raise exception 'production_rewrite_policy_required'; end if;
  generated_run := run.context->>'format'='ms.director_runtime/v1'
    and run.context->>'mode'='ms.director' and not (run.context ? 'review_policy');
  if not generated_run and run.context->>'review_policy' is distinct from 'automatic_clear'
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
  target:=left(paid.target_id,length(paid.target_id)-9);
  if generated_run then
    if not exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id
        and clip_id=target and generated_media_id is null)
      or exists(select 1 from public.morpheuswire_production_attempts where run_id=p_run_id
        and target_id=target and category='video' and status<>'canceled')
      or exists(select 1 from public.morpheuswire_production_video_decisions where run_id=p_run_id
        and clip_id=target)
      then raise exception 'production_rewrite_unpurchased_take_required'; end if;
  else
    select c.* into commitment from public.morpheuswire_observer_commitments c
      where c.run_id=p_run_id and c.owner_user_id=p_owner_user_id and c.project_id=budget.project_id
      and c.stage='clips' and c.target_id=target
      and c.state='held' and c.revision_stamp=paid.revision_stamp
      and (c.director_attempt_id=paid.id or exists(select 1 from public.morpheuswire_clip_director_rewrites r
        where r.attempt_id=paid.id and r.commitment_id=c.id));
    if not found or exists(select 1 from public.morpheuswire_production_attempts where id in
      (commitment.media_attempt_id,commitment.observer_attempt_id))
      or not exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id
        and clip_id=target and generated_media_id is null)
      then raise exception 'production_rewrite_unpurchased_take_required'; end if;
  end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,p_input_reference,'manifest');
  if p_input_canonical is null or octet_length(p_input_canonical)>16000000
    or encode(sha256(convert_to(p_input_canonical,'UTF8')),'hex') is distinct from p_input_reference->>'sha256'
    then raise exception 'production_rewrite_input_hash'; end if;
  input:=p_input_canonical::jsonb; task:=(input->>'task_json')::jsonb;
  feedback:=task#>'{EXECUTION,compiler_feedback}';
  prompt_repair := p_attempt_id = extensions.uuid_generate_v5(p_predecessor_id,'renderer-prompt-repair/v1');
  emit_repair := feedback->>'format' = 'ms.director_contract_repair/v1'
    and coalesce(feedback->>'instruction_sha256','') ~ '^[a-f0-9]{64}$'
    and p_attempt_id = extensions.uuid_generate_v5(p_predecessor_id, 'live-emit-repair/v1:' || (feedback->>'instruction_sha256'));
  if not prompt_repair and not emit_repair then raise exception 'production_rewrite_identity_conflict'; end if;
  if input->>'format' is distinct from 'morpheus.video_director_input/v2'
    or task#>>'{CALL,decision_id}' is distinct from 'direction_'||p_attempt_id::text
    or feedback->>'actor' is distinct from 'machine'
    or feedback->>'previous_attempt_id' is distinct from paid.id::text
    or feedback#>>'{previous_decision_reference,artifact_id}' is distinct from paid.artifact_id::text
    then raise exception 'production_rewrite_evidence_conflict'; end if;
  if prompt_repair and (
      feedback->>'format' is distinct from 'ms.renderer_prompt_repair/v1'
      or coalesce(feedback->>'measurement','') not like 'Prompt has %')
    then raise exception 'production_rewrite_evidence_conflict'; end if;
  if emit_repair and (
      input->>'instruction_sha256' is distinct from feedback->>'instruction_sha256'
      or coalesce(feedback->>'upstream_code','') !~ '^[A-Z][A-Z0-9_]+$'
      or coalesce(feedback->>'field_path','') !~ '^/([A-Za-z0-9_./~-]+)?$')
    then raise exception 'production_rewrite_evidence_conflict'; end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,feedback->'previous_decision_reference','observation');
  select * into prior from public.morpheuswire_clip_director_rewrites where attempt_id=p_attempt_id;
  if found then
    if prior.predecessor_id<>p_predecessor_id or prior.commitment_id is distinct from commitment.id
      or prior.input_reference<>p_input_reference
      then raise exception 'production_rewrite_identity_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id)
    then raise exception 'production_rewrite_identity_conflict'; end if;
  insert into public.morpheuswire_clip_director_rewrites(attempt_id,predecessor_id,commitment_id,input_reference,
    creation_job_id,creation_fence_token,creation_fence_version)
    values(p_attempt_id,p_predecessor_id,commitment.id,p_input_reference,p_job_id,p_fence_token,p_fence_version)
    returning * into prior;
  return to_jsonb(prior);
end; $$;

revoke all on function public.morpheuswire_bind_clip_director_rewrite(uuid,uuid,uuid,uuid,jsonb,text,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_bind_clip_director_rewrite(uuid,uuid,uuid,uuid,jsonb,text,uuid,uuid,bigint) to service_role;

commit;
