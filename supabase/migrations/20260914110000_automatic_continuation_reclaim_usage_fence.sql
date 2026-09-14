-- Reclaim after complete: same source_job_id + revision/context must refresh
-- usage/fence on the existing automatic-continuation intent so Python exact-match
-- (and later advance usage finalization) bind to the live claim, not a stale one.
-- Without this, SQL replay matched source_job_id only and returned stale fence/usage
-- → DirectorInputError → false needs_input after frames already complete.

create or replace function public.morpheuswire_request_automatic_continuation(
  p_run_id uuid,p_owner_user_id uuid,p_stage text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  result public.morpheuswire_automatic_continuations%rowtype;
  next_stage text; usage_id uuid;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.status='closed' or run.context->>'review_policy' is distinct from 'automatic_clear'
    or budget.state<>'authorized' then raise exception 'automatic_policy_required'; end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    run.context_reference,run.context->>'authoring_revision');
  select * into job from public.morpheuswire_pipeline_jobs where id=p_job_id and not cancel_requested
    and payload#>>'{ms_director,run_id}'=p_run_id::text
    and job_key=(case p_stage when 'prepare' then 'production_prepare' when 'frames' then 'frame_generation' when 'clips' then 'video_generation' end);
  if not found then raise exception 'automatic_continuation_claim_invalid'; end if;
  usage_id:=(job.payload->>'ms_director_usage_job_id')::uuid;
  perform 1 from public.morpheuswire_usage_jobs where id=usage_id and pipeline_job_id=p_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id and status='running';
  if not found then raise exception 'automatic_continuation_usage_required'; end if;
  if p_stage='prepare' then
    if run.status<>'ready' or run.context->'prerequisites'<>'[]'::jsonb then raise exception 'automatic_preparation_incomplete'; end if;
    next_stage:='frames';
  elsif p_stage='frames' then
    if not exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id)
      or exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id and accepted_take_id is null)
      then raise exception 'automatic_frames_incomplete'; end if;
    next_stage:='clips';
  elsif p_stage='clips' then
    if not exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id)
      or exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id and accepted_take_id is null)
      then raise exception 'automatic_clips_incomplete'; end if;
    next_stage:='export';
  else raise exception 'automatic_continuation_stage_invalid'; end if;
  select * into result from public.morpheuswire_automatic_continuations
    where run_id=p_run_id and from_stage=p_stage for update;
  if found then
    if result.source_job_id is distinct from p_job_id or result.revision_stamp is distinct from budget.revision_stamp
      or result.context_reference is distinct from run.context_reference or result.next_stage is distinct from next_stage
      then raise exception 'automatic_continuation_replay_conflict'; end if;
    -- Idempotent reclaim: bind the existing intent to the live claim's usage+fence.
    update public.morpheuswire_automatic_continuations
      set source_usage_job_id=usage_id,
          source_fence_token=p_fence_token,
          source_fence_version=p_fence_version
      where id=result.id
      returning * into result;
    return to_jsonb(result);
  end if;
  insert into public.morpheuswire_automatic_continuations(id,run_id,project_id,owner_user_id,from_stage,next_stage,
    revision_stamp,context_reference,source_job_id,source_usage_job_id,source_fence_token,source_fence_version)
    values(extensions.uuid_generate_v5(p_run_id,'automatic-continuation:'||p_stage),p_run_id,budget.project_id,p_owner_user_id,
      p_stage,next_stage,budget.revision_stamp,run.context_reference,p_job_id,usage_id,p_fence_token,p_fence_version)
    returning * into result;
  return to_jsonb(result);
end; $$;
