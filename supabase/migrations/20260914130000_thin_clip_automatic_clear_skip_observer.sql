-- Thin automatic_clear clips commit from local sampled evidence without a
-- paid observer or machine verdict. Human and historical machine-reviewed clip
-- acceptances retain their prior validation.

CREATE OR REPLACE FUNCTION public.morpheuswire_require_machine_clip_acceptance()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare proof public.morpheuswire_machine_take_verdicts%rowtype; body jsonb; policy text;
begin
  select review_policy into policy from public.morpheuswire_production_clip_lanes where run_id=new.run_id;
  if policy is distinct from 'automatic_clear' then return new; end if;
  if new.record#>>'{review,mode}'='automatic'
     and new.record->>'observer_attempt_id' is null
     and new.record#>'{review,machine_verdict_reference}' is null
     and new.record#>>'{review,actor}' is null then
    return new;
  end if;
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
  held_observer_id uuid;
  observer_maximum bigint;
  observer_repair boolean;
  av_maximum bigint;
  av_repair boolean;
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
    or p_record#>'{review,reviewer_user_id}' is distinct from 'null'::jsonb then
    raise exception 'production_clip_machine_verdict_required';
  elsif p_record->>'observer_attempt_id' is null then
    -- Thin automatic_clear clips are accepted from their deterministic sampled
    -- observation. They must not smuggle a legacy machine-verdict claim.
    if p_record#>>'{review,actor}' is not null
       or p_record#>'{review,machine_verdict_reference}' is not null then
      raise exception 'production_clip_machine_verdict_invalid';
    end if;
  elsif p_record#>>'{review,actor}' is distinct from 'machine'
     or p_record#>'{review,machine_verdict_reference}' is null then
    raise exception 'production_clip_machine_verdict_required';
  end if;
  -- Python has verified the exact cloud bytes and SDK evidence. SQL still
  -- enforces tenant identity and settled provenance for every paid operation.
  foreach artifact_key in array array['artifact','input','request','direction','observation','observation_evidence','director_request','observer_request'] loop
    if artifact_key='observer_request' and p_record->>'observer_attempt_id' is null
       and policy='automatic_clear' and p_record#>>'{review,mode}'='automatic' then
      continue;
    end if;
    role_key := case artifact_key when 'artifact' then 'clip' when 'direction' then 'observation' when 'observation' then 'observation' else 'manifest' end;
    perform 1 from public.morpheuswire_project_assets where id=(p_record->artifact_key->>'artifact_id')::uuid
      and project_id=budget.project_id and asset_kind='ms_artifact' and metadata->>'role'=role_key
      and checksum_sha256=p_record->artifact_key->>'sha256' and byte_size>0
      and content_type=p_record->artifact_key->>'media_type'
      and p_record->artifact_key->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
    if not found then raise exception 'production_acceptance_artifact_unavailable: %',artifact_key; end if;
  end loop;
  foreach attempt_key in array array['director','observer','video'] loop
    -- Keep the observer budget commitment used by the paid-attempt guard, but
    -- omit the observer dispatch/settlement itself on the thin clear path.
    if attempt_key='observer' and p_record->>'observer_attempt_id' is null
       and policy='automatic_clear' and p_record#>>'{review,mode}'='automatic' then
      continue;
    end if;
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
  if p_record->>'observer_attempt_id' is null and policy='automatic_clear'
     and p_record#>>'{review,mode}'='automatic' then
    -- The existing paid-attempt guard requires these allocations before the
    -- director/render can start. Direct clear acceptance proves neither call
    -- was dispatched, so release both holds atomically with the acceptance.
    select id,maximum_micro_usd,repair into held_observer_id,observer_maximum,observer_repair
      from public.morpheuswire_observer_commitments where run_id=p_run_id and stage='clips'
      and target_id=p_clip_id and media_attempt_id=(p_record->>'video_attempt_id')::uuid and state='held' for update;
    if not found then raise exception 'production_observer_commitment_required'; end if;
    select maximum_micro_usd,repair into av_maximum,av_repair
      from public.morpheuswire_av_commitments where run_id=p_run_id
      and media_attempt_id=(p_record->>'video_attempt_id')::uuid
      and observer_commitment_id=held_observer_id and state='held' for update;
    if not found then raise exception 'production_av_commitment_required'; end if;
    update public.morpheuswire_observer_commitments set state='canceled',canceled_at=clock_timestamp(),
      cancellation=jsonb_build_object('reason','automatic_clear_clip_acceptance','acceptance_id',p_acceptance_id,
        'job_id',p_job_id,'fence_token',p_fence_token,'fence_version',p_fence_version)
      where id=held_observer_id;
    update public.morpheuswire_av_commitments set state='canceled',updated_at=now()
      where media_attempt_id=(p_record->>'video_attempt_id')::uuid;
    update public.morpheuswire_production_budgets set
      held_micro_usd=held_micro_usd-observer_maximum-av_maximum,
      normal_held_micro_usd=normal_held_micro_usd
        -case when observer_repair then 0 else observer_maximum end
        -case when av_repair then 0 else av_maximum end,
      counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-2))
      where id=p_run_id;
  end if;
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
