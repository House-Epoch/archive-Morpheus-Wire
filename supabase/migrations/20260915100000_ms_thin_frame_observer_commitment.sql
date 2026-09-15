-- automatic_clear frames never dispatch a paid observer (20260914070000 skips
-- the observer attempt at commit), yet morpheuswire_guard_observer_commitment
-- still refused the director and image reservations without a held observer
-- commitment. Every accepted thin frame therefore retained one director-route
-- maximum against held_micro_usd and +1 on agent_call_cap forever: clips
-- release theirs at commit (20260914130000), frames had no release at all, so
-- a long frames lane walked itself into production_spending_limit /
-- production_attempt_or_duration_limit.
--
-- Causal fix: stop requiring the commitment on a thin frames lane so nothing
-- mints it (pipeline/directing/runtime.py stops calling
-- ensure_observer_affordability for that lane). Frame commit additionally
-- cancels and releases a still-held commitment so runs that already minted one
-- drain back instead of leaking. The clips path is untouched: it keeps minting
-- and keeps releasing at morpheuswire_commit_clip_acceptance.
begin;

-- morpheuswire_observer_commitments grants service_role SELECT only, and
-- morpheuswire_commit_frame_acceptance is deliberately SECURITY INVOKER. Keep
-- it that way and put the single write in this narrow definer helper, which
-- authorizes itself from the durable acceptance row the caller just inserted:
-- automatic thin acceptance of this exact frame, on an automatic_clear lane,
-- with no observer attempt of its own.
create or replace function public.morpheuswire_release_frame_observer_commitment(
  p_run_id uuid, p_frame_id text, p_director_attempt_id uuid, p_acceptance_id uuid,
  p_job_id uuid, p_fence_token uuid, p_fence_version bigint)
returns uuid language plpgsql security definer set search_path=public,pg_temp as $$
declare commitment public.morpheuswire_observer_commitments%rowtype;
begin
  perform 1 from public.morpheuswire_production_frame_acceptances a
    join public.morpheuswire_production_frame_lanes l on l.run_id=a.run_id
    where a.id=p_acceptance_id and a.run_id=p_run_id and a.frame_id=p_frame_id
      and l.review_policy='automatic_clear' and a.record#>>'{review,mode}'='automatic'
      and a.record->>'observer_attempt_id' is null
      and a.record->>'director_attempt_id'=p_director_attempt_id::text;
  if not found then raise exception 'production_frame_release_acceptance_required'; end if;
  select * into commitment from public.morpheuswire_observer_commitments
    where run_id=p_run_id and stage='frames' and target_id=p_frame_id
      and director_attempt_id=p_director_attempt_id and state='held' for update;
  -- Nothing to release is the normal case once the reservation gate stops
  -- demanding one. A commitment whose observer call was actually reserved is
  -- owned by that attempt's own redeem path and is never touched here.
  if not found or exists(select 1 from public.morpheuswire_production_attempts
    where id=commitment.observer_attempt_id) then return null; end if;
  update public.morpheuswire_production_budgets set
    held_micro_usd=held_micro_usd-commitment.maximum_micro_usd,
    normal_held_micro_usd=normal_held_micro_usd
      -case when commitment.repair then 0 else commitment.maximum_micro_usd end,
    counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-1)),
    updated_at=now() where id=p_run_id;
  update public.morpheuswire_observer_commitments set state='canceled',canceled_at=clock_timestamp(),
    cancellation=jsonb_build_object('reason','automatic_clear_frame_acceptance','acceptance_id',p_acceptance_id,
      'job_id',p_job_id,'fence_token',p_fence_token,'fence_version',p_fence_version)
    where id=commitment.id;
  return commitment.id;
end; $$;
revoke all on function public.morpheuswire_release_frame_observer_commitment(uuid,text,uuid,uuid,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_release_frame_observer_commitment(uuid,text,uuid,uuid,uuid,uuid,bigint)
  to service_role;

-- Exact current guard from 20260907058000, with one added exemption. Every
-- other branch, including the clip rewrite lineage and the purpose accounting,
-- is unchanged.
create or replace function public.morpheuswire_guard_observer_commitment() returns trigger
language plpgsql security definer set search_path=public,pg_temp as $$
declare target text; stage_name text; commitment public.morpheuswire_observer_commitments%rowtype;
  budget public.morpheuswire_production_budgets%rowtype; used bigint; allowed bigint; rewrite boolean:=false;
begin
  if TG_OP='UPDATE' and not (OLD.status='reserved' and NEW.status='submitting') then return NEW; end if;
  if NEW.category='agent' and NEW.purpose in ('contract_repair','semantic_replan') and TG_OP='INSERT' then
    select * into budget from public.morpheuswire_production_budgets where id=NEW.run_id for update;
    allowed:=(budget.plan->>case NEW.purpose when 'contract_repair' then 'contract_repair_call_cap' else 'semantic_replan_cap' end)::bigint;
    used:=(select count(*) from public.morpheuswire_production_attempts where run_id=NEW.run_id and category='agent' and purpose=NEW.purpose and status<>'canceled')
      +(select count(*) from public.morpheuswire_observer_commitments where run_id=NEW.run_id and state='held' and purpose=NEW.purpose);
    if used+1>allowed then raise exception 'production_observer_purpose_capacity_required'; end if;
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
  if commitment.id is null then
    -- A thin automatic_clear frames lane never dispatches a paid observer, so
    -- nothing mints an observer commitment for its director or image attempt.
    -- Demanding one here minted a per-frame hold that no settle path released:
    -- held_micro_usd and agent_call_cap drained monotonically across the lane.
    if stage_name='frames' and exists(select 1 from public.morpheuswire_production_frame_lanes
      where run_id=NEW.run_id and review_policy='automatic_clear') then return NEW; end if;
    raise exception 'production_observer_commitment_required';
  end if;
  if NEW.category='agent' and (NEW.tariff_snapshot is distinct from commitment.tariff_snapshot
    or NEW.maximum_micro_usd is distinct from commitment.maximum_micro_usd
    or (not rewrite and (NEW.repair is distinct from commitment.director_repair or NEW.purpose is distinct from commitment.director_purpose)))
    then raise exception 'production_observer_commitment_conflict'; end if;
  return NEW;
end; $$;

-- Exact current body from 20260914070000 plus the thin-lane release. The
-- security mode is now declared inline: this RPC has always been invoker and a
-- later CREATE OR REPLACE must not silently change that (the clip sibling
-- carries its SECURITY DEFINER only through a detached ALTER).
CREATE OR REPLACE FUNCTION public.morpheuswire_commit_frame_acceptance(p_run_id uuid, p_owner_user_id uuid, p_acceptance_id uuid, p_frame_id text, p_expected_revision_stamp jsonb, p_board_revision text, p_predecessor_take_id uuid, p_record jsonb, p_job_id uuid, p_fence_token uuid, p_fence_version bigint)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY INVOKER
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
  if p_record->>'observer_attempt_id' is null and policy='automatic_clear'
     and p_record#>>'{review,mode}'='automatic' then
    -- New thin runs mint no observer commitment at all. A run that reserved
    -- under the older gate still holds one for this frame; release it with the
    -- acceptance rather than retaining funding for a call that never happens.
    perform public.morpheuswire_release_frame_observer_commitment(p_run_id,p_frame_id,
      (p_record->>'director_attempt_id')::uuid,p_acceptance_id,p_job_id,p_fence_token,p_fence_version);
  end if;
  update public.morpheuswire_production_frame_slots set accepted_take_id=null where run_id=p_run_id and position>slot.position;
  update public.morpheuswire_production_frame_slots set accepted_take_id=p_acceptance_id where run_id=p_run_id and frame_id=p_frame_id;
  update public.morpheuswire_production_budgets set revision_stamp=jsonb_set(revision_stamp,'{board_revision}',to_jsonb(p_board_revision)),
    updated_at=now() where id=p_run_id returning * into budget;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,p_frame_id,'ms_frame_accepted',jsonb_build_object('project_id',budget.project_id,'acceptance_id',p_acceptance_id,
      'revision_stamp',budget.revision_stamp,'invalidated_frame_ids',invalidated));
  return jsonb_build_object('acceptance',to_jsonb(accepted),'current_revision_stamp',budget.revision_stamp,'replayed',false);
end;
$function$;

commit;
