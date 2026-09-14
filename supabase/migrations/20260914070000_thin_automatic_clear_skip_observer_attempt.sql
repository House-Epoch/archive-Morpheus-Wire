-- automatic_clear frame commits may omit paid observer attempts (thin loop).
-- Observation artifact remains required; only the agent attempt settle is skipped.

CREATE OR REPLACE FUNCTION public.morpheuswire_commit_frame_acceptance(p_run_id uuid, p_owner_user_id uuid, p_acceptance_id uuid, p_frame_id text, p_expected_revision_stamp jsonb, p_board_revision text, p_predecessor_take_id uuid, p_record jsonb, p_job_id uuid, p_fence_token uuid, p_fence_version bigint)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  slot public.morpheuswire_production_frame_slots%rowtype;
  accepted public.morpheuswire_production_frame_acceptances%rowtype;
  prior_take uuid;
  invalidated jsonb;
  policy text;
  role_key text;
  attempt_key text;
  artifact_key text;
begin
  -- Same lock order as submission: budget then execution fence. A board
  -- replacement and paid dispatch therefore cannot both win from an old stamp.
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into accepted from public.morpheuswire_production_frame_acceptances where id=p_acceptance_id;
  if found then
    if accepted.run_id <> p_run_id or accepted.frame_id is distinct from p_frame_id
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
     or exists(select 1 from public.morpheuswire_production_frame_lanes where run_id=p_run_id
       and initial_revision_stamp->>'board_revision'=p_board_revision) then raise exception 'production_board_revision_reused'; end if;
  select * into slot from public.morpheuswire_production_frame_slots where run_id=p_run_id and frame_id=p_frame_id;
  if not found then raise exception 'production_frame_slot_unavailable'; end if;
  if exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id
     and position<slot.position and accepted_take_id is null) then raise exception 'production_frame_dependency_unaccepted'; end if;
  select accepted_take_id into prior_take from public.morpheuswire_production_frame_slots
    where run_id=p_run_id and position=slot.position-1;
  if prior_take is distinct from p_predecessor_take_id then raise exception 'production_frame_predecessor_changed'; end if;
  if jsonb_typeof(p_record) is distinct from 'object' or p_record->>'format' is distinct from 'morpheus.frame_acceptance/v1'
     or p_record->>'intent_sha256' is distinct from slot.intent_sha256
     or coalesce(p_record->>'operation','') not in ('generate','edit','reuse')
     or jsonb_typeof(p_record->'review') is distinct from 'object'
     or coalesce(p_record#>>'{review,mode}','') not in ('human','automatic')
     or coalesce(p_record#>>'{review,reason}','') = '' then raise exception 'production_acceptance_invalid'; end if;
  select review_policy into policy from public.morpheuswire_production_frame_lanes where run_id=p_run_id;
  if p_record#>>'{review,mode}'='human' then
    if p_record#>>'{review,reviewer_user_id}' is distinct from p_owner_user_id::text then raise exception 'production_review_forbidden'; end if;
  elsif p_record#>'{review,reviewer_user_id}' is distinct from 'null'::jsonb then
    raise exception 'production_machine_reviewer_invalid';
  elsif policy='human_every_frame' or (policy='automatic_clear_after_scene_opening' and not exists(select 1 from public.morpheuswire_production_frame_slots
     where run_id=p_run_id and scene_id=slot.scene_id and position<slot.position and accepted_take_id is not null)) then
    raise exception 'production_frame_human_review_required';
  end if;
  -- Python has verified the exact cloud bytes and SDK evidence. SQL still
  -- enforces tenant identity and settled provenance for every paid operation.
  foreach artifact_key in array array['artifact','input','direction','observation'] loop
    role_key := case artifact_key when 'artifact' then 'frame' when 'input' then 'manifest' else 'observation' end;
    perform 1 from public.morpheuswire_project_assets where id=(p_record->artifact_key->>'artifact_id')::uuid
      and project_id=budget.project_id and asset_kind='ms_artifact' and metadata->>'role'=role_key
      and checksum_sha256=p_record->artifact_key->>'sha256' and byte_size>0
      and content_type=p_record->artifact_key->>'media_type'
      and p_record->artifact_key->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
    if not found then raise exception 'production_acceptance_artifact_unavailable: %',artifact_key; end if;
  end loop;
  foreach attempt_key in array array['director','observer','image'] loop
    -- Thin automatic_clear frames may omit a paid observer attempt; observation
    -- artifact provenance still runs in the artifact loop above.
    if attempt_key='observer' and coalesce(p_record#>>'{review,mode}','')='automatic'
       and policy='automatic_clear' and p_record->>'observer_attempt_id' is null then
      continue;
    end if;
    if attempt_key='image' and p_record->>'operation'='reuse' then
      if p_record->>'image_attempt_id' is not null or not exists(
        select 1 from public.morpheuswire_production_frame_slots s join public.morpheuswire_production_frame_acceptances a
        on a.id=s.accepted_take_id where s.run_id=p_run_id and s.position<slot.position
        and a.record->'artifact'=p_record->'artifact') then raise exception 'production_reuse_not_accepted'; end if;
      continue;
    end if;
    artifact_key := case attempt_key when 'director' then 'direction' when 'observer' then 'observation' else 'artifact' end;
    perform 1 from public.morpheuswire_production_attempts where id=(p_record->>(attempt_key||'_attempt_id'))::uuid
      and run_id=p_run_id and target_id=p_frame_id||case when attempt_key='image' then '' else ':'||attempt_key end
      and category=case when attempt_key='image' then 'image' else 'agent' end
      and status='complete' and outcome='delivered' and revision_stamp=p_expected_revision_stamp
      and artifact_id=(p_record->artifact_key->>'artifact_id')::uuid;
    if not found then raise exception 'production_acceptance_attempt_unsettled: %',attempt_key; end if;
  end loop;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  select coalesce(jsonb_agg(frame_id order by position),'[]'::jsonb) into invalidated
    from public.morpheuswire_production_frame_slots where run_id=p_run_id and position>slot.position and accepted_take_id is not null;
  insert into public.morpheuswire_production_frame_acceptances(id,run_id,frame_id,previous_revision_stamp,board_revision,
      predecessor_take_id,record,invalidated_frame_ids,job_id,fence_token,fence_version)
    values(p_acceptance_id,p_run_id,p_frame_id,p_expected_revision_stamp,p_board_revision,p_predecessor_take_id,
      p_record,invalidated,p_job_id,p_fence_token,p_fence_version) returning * into accepted;
  update public.morpheuswire_production_frame_slots set accepted_take_id=null where run_id=p_run_id and position>slot.position;
  update public.morpheuswire_production_frame_slots set accepted_take_id=p_acceptance_id where run_id=p_run_id and frame_id=p_frame_id;
  update public.morpheuswire_production_budgets set revision_stamp=jsonb_set(revision_stamp,'{board_revision}',to_jsonb(p_board_revision)),
    updated_at=now() where id=p_run_id returning * into budget;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,p_frame_id,'ms_frame_accepted',jsonb_build_object('project_id',budget.project_id,'acceptance_id',p_acceptance_id,
      'revision_stamp',budget.revision_stamp,'invalidated_frame_ids',invalidated));
  return jsonb_build_object('acceptance',to_jsonb(accepted),'current_revision_stamp',budget.revision_stamp,'replayed',false);
end;
$function$
