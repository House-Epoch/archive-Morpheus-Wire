-- One committed coverage lane per run. Story Atom owns the immutable coverage
-- object; these rows index its slots and accepted media, never author story.
begin;

create table public.morpheuswire_production_frame_lanes (
  run_id uuid primary key references public.morpheuswire_production_budgets(id) on delete restrict,
  coverage_reference jsonb not null,
  initial_revision_stamp jsonb not null,
  review_policy text not null check (review_policy in ('human_every_frame','automatic_clear_after_scene_opening')),
  created_at timestamptz not null default now()
);
create table public.morpheuswire_production_frame_slots (
  run_id uuid not null references public.morpheuswire_production_frame_lanes(run_id) on delete restrict,
  frame_id text not null,
  position integer not null check (position > 0),
  scene_id text not null,
  intent_sha256 text not null check (intent_sha256 ~ '^[a-f0-9]{64}$'),
  accepted_take_id uuid,
  primary key (run_id,frame_id),
  unique (run_id,position)
);
create table public.morpheuswire_production_frame_acceptances (
  id uuid primary key,
  run_id uuid not null,
  frame_id text not null,
  previous_revision_stamp jsonb not null,
  board_revision text not null,
  predecessor_take_id uuid references public.morpheuswire_production_frame_acceptances(id) on delete restrict,
  record jsonb not null,
  invalidated_frame_ids jsonb not null,
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id) on delete restrict,
  fence_token uuid not null,
  fence_version bigint not null,
  created_at timestamptz not null default now(),
  foreign key (run_id,frame_id) references public.morpheuswire_production_frame_slots(run_id,frame_id) on delete restrict,
  unique (run_id,id),
  unique (run_id,board_revision)
);
alter table public.morpheuswire_production_frame_slots add constraint mw_frame_slot_accepted_take
  foreign key (run_id,accepted_take_id) references public.morpheuswire_production_frame_acceptances(run_id,id) on delete restrict;

alter table public.morpheuswire_production_frame_lanes enable row level security;
alter table public.morpheuswire_production_frame_slots enable row level security;
alter table public.morpheuswire_production_frame_acceptances enable row level security;
revoke all on public.morpheuswire_production_frame_lanes, public.morpheuswire_production_frame_slots,
  public.morpheuswire_production_frame_acceptances from public,anon,authenticated;
grant select,insert on public.morpheuswire_production_frame_lanes,public.morpheuswire_production_frame_acceptances to service_role;
grant select,insert,update on public.morpheuswire_production_frame_slots to service_role;
create policy mw_frame_lane_service on public.morpheuswire_production_frame_lanes
  for all to service_role using (true) with check (true);
create policy mw_frame_slot_service on public.morpheuswire_production_frame_slots
  for all to service_role using (true) with check (true);
create policy mw_frame_acceptance_service on public.morpheuswire_production_frame_acceptances
  for all to service_role using (true) with check (true);

create function public.morpheuswire_register_frame_lane(
  p_run_id uuid,p_owner_user_id uuid,p_revision_stamp jsonb,p_coverage_reference jsonb,
  p_slots jsonb,p_review_policy text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  lane public.morpheuswire_production_frame_lanes%rowtype;
  indexed_slots jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into lane from public.morpheuswire_production_frame_lanes where run_id=p_run_id;
  if found then
    select jsonb_agg(jsonb_build_object('frame_id',frame_id,'scene_id',scene_id,'intent_sha256',intent_sha256) order by position)
      into indexed_slots from public.morpheuswire_production_frame_slots where run_id=p_run_id;
    if lane.coverage_reference is distinct from p_coverage_reference or lane.initial_revision_stamp is distinct from p_revision_stamp
       or lane.review_policy is distinct from p_review_policy or indexed_slots is distinct from p_slots then
      raise exception 'production_frame_lane_identity_conflict';
    end if;
    return to_jsonb(lane);
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  if coalesce(p_revision_stamp->>'board_revision','') = '' or coalesce(p_revision_stamp->>'coverage_revision','') = ''
     or p_review_policy is null or p_review_policy not in ('human_every_frame','automatic_clear_after_scene_opening')
     or jsonb_typeof(p_slots) is distinct from 'array' then raise exception 'production_frame_lane_invalid'; end if;
  if jsonb_array_length(p_slots) < 1 or jsonb_array_length(p_slots) > (budget.plan->>'upper_frames')::bigint
     or exists(select 1 from jsonb_array_elements(p_slots) s where jsonb_typeof(s) <> 'object'
       or s - array['frame_id','scene_id','intent_sha256'] <> '{}'::jsonb
       or coalesce(s->>'frame_id','') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,219}$'
       or coalesce(s->>'scene_id','') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,239}$'
       or coalesce(s->>'intent_sha256','') !~ '^[a-f0-9]{64}$')
     or (select count(distinct s->>'frame_id') from jsonb_array_elements(p_slots) s) <> jsonb_array_length(p_slots) then
    raise exception 'production_frame_lane_invalid';
  end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_coverage_reference->>'artifact_id')::uuid
    and project_id=budget.project_id and checksum_sha256=p_coverage_reference->>'sha256'
    and asset_kind='ms_artifact' and metadata->>'role'='intent' and content_type='application/json'
    and byte_size>0 and p_coverage_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_coverage_artifact_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  insert into public.morpheuswire_production_frame_lanes(run_id,coverage_reference,initial_revision_stamp,review_policy)
    values(p_run_id,p_coverage_reference,p_revision_stamp,p_review_policy) returning * into lane;
  insert into public.morpheuswire_production_frame_slots(run_id,frame_id,scene_id,intent_sha256,position)
    select p_run_id,s->>'frame_id',s->>'scene_id',s->>'intent_sha256',ordinality::integer
    from jsonb_array_elements(p_slots) with ordinality as source(s,ordinality);
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,'frames','ms_frame_lane_registered',jsonb_build_object('project_id',budget.project_id,
      'coverage_reference',p_coverage_reference,'revision_stamp',p_revision_stamp,'slot_count',jsonb_array_length(p_slots)));
  return to_jsonb(lane);
end;
$$;

create function public.morpheuswire_commit_frame_acceptance(
  p_run_id uuid,p_owner_user_id uuid,p_acceptance_id uuid,p_frame_id text,p_expected_revision_stamp jsonb,
  p_board_revision text,p_predecessor_take_id uuid,p_record jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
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
  elsif policy='human_every_frame' or not exists(select 1 from public.morpheuswire_production_frame_slots
     where run_id=p_run_id and scene_id=slot.scene_id and position<slot.position and accepted_take_id is not null) then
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
$$;

create function public.morpheuswire_production_board_snapshot(p_run_id uuid,p_owner_user_id uuid)
returns jsonb language plpgsql stable security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  lane public.morpheuswire_production_frame_lanes%rowtype;
  slots jsonb;
  next_frame text;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into lane from public.morpheuswire_production_frame_lanes where run_id=p_run_id;
  if not found then raise exception 'production_frame_lane_unavailable'; end if;
  select jsonb_agg(to_jsonb(s)||jsonb_build_object('acceptance',to_jsonb(a)) order by s.position) into slots
    from public.morpheuswire_production_frame_slots s left join public.morpheuswire_production_frame_acceptances a
      on a.id=s.accepted_take_id where s.run_id=p_run_id;
  select frame_id into next_frame from public.morpheuswire_production_frame_slots
    where run_id=p_run_id and accepted_take_id is null order by position limit 1;
  return jsonb_build_object('run_id',p_run_id,'project_id',budget.project_id,'revision_stamp',budget.revision_stamp,
    'state',budget.state,'lane',to_jsonb(lane),'slots',slots,'next_frame_id',next_frame);
end;
$$;

revoke all on function public.morpheuswire_register_frame_lane(uuid,uuid,jsonb,jsonb,jsonb,text,uuid,uuid,bigint),
  public.morpheuswire_commit_frame_acceptance(uuid,uuid,uuid,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint),
  public.morpheuswire_production_board_snapshot(uuid,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_register_frame_lane(uuid,uuid,jsonb,jsonb,jsonb,text,uuid,uuid,bigint),
  public.morpheuswire_commit_frame_acceptance(uuid,uuid,uuid,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint),
  public.morpheuswire_production_board_snapshot(uuid,uuid) to service_role;
commit;
