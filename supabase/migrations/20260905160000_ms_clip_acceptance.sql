-- One committed clip lane per run. Story Atom owns the immutable clip intents
-- object; these rows index its slots and accepted media, never author story.
begin;

create table public.morpheuswire_production_clip_lanes (
  run_id uuid primary key references public.morpheuswire_production_budgets(id) on delete restrict,
  intent_reference jsonb not null,
  initial_revision_stamp jsonb not null,
  review_policy text not null check (review_policy in ('human_every_clip','automatic_clear')),
  created_at timestamptz not null default now()
);
create table public.morpheuswire_production_clip_slots (
  run_id uuid not null references public.morpheuswire_production_clip_lanes(run_id) on delete restrict,
  clip_id text not null,
  position integer not null check (position > 0),
  scene_id text not null,
  intent_sha256 text not null check (intent_sha256 ~ '^[a-f0-9]{64}$'),
  required_frame_ids jsonb not null,
  accepted_take_id uuid,
  primary key (run_id,clip_id),
  unique (run_id,position)
);
create table public.morpheuswire_production_clip_acceptances (
  id uuid primary key,
  run_id uuid not null,
  clip_id text not null,
  previous_revision_stamp jsonb not null,
  board_revision text not null,
  predecessor_take_id uuid references public.morpheuswire_production_clip_acceptances(id) on delete restrict,
  record jsonb not null,
  invalidated_clip_ids jsonb not null,
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id) on delete restrict,
  fence_token uuid not null,
  fence_version bigint not null,
  created_at timestamptz not null default now(),
  foreign key (run_id,clip_id) references public.morpheuswire_production_clip_slots(run_id,clip_id) on delete restrict,
  unique (run_id,id),
  unique (run_id,board_revision)
);
alter table public.morpheuswire_production_clip_slots add constraint mw_clip_slot_accepted_take
  foreign key (run_id,accepted_take_id) references public.morpheuswire_production_clip_acceptances(run_id,id) on delete restrict;

alter table public.morpheuswire_production_clip_lanes enable row level security;
alter table public.morpheuswire_production_clip_slots enable row level security;
alter table public.morpheuswire_production_clip_acceptances enable row level security;
revoke all on public.morpheuswire_production_clip_lanes, public.morpheuswire_production_clip_slots,
  public.morpheuswire_production_clip_acceptances from public,anon,authenticated;
grant select,insert on public.morpheuswire_production_clip_lanes,public.morpheuswire_production_clip_acceptances to service_role;
grant select,insert,update on public.morpheuswire_production_clip_slots to service_role;
create policy mw_clip_lane_service on public.morpheuswire_production_clip_lanes
  for all to service_role using (true) with check (true);
create policy mw_clip_slot_service on public.morpheuswire_production_clip_slots
  for all to service_role using (true) with check (true);
create policy mw_clip_acceptance_service on public.morpheuswire_production_clip_acceptances
  for all to service_role using (true) with check (true);

create function public.morpheuswire_register_clip_lane(
  p_run_id uuid,p_owner_user_id uuid,p_revision_stamp jsonb,p_intent_reference jsonb,
  p_slots jsonb,p_review_policy text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  lane public.morpheuswire_production_clip_lanes%rowtype;
  indexed_slots jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into lane from public.morpheuswire_production_clip_lanes where run_id=p_run_id;
  if found then
    select jsonb_agg(jsonb_build_object('clip_id',clip_id,'scene_id',scene_id,'intent_sha256',intent_sha256,'required_frame_ids',required_frame_ids) order by position)
      into indexed_slots from public.morpheuswire_production_clip_slots where run_id=p_run_id;
    if lane.intent_reference is distinct from p_intent_reference or lane.initial_revision_stamp is distinct from p_revision_stamp
       or lane.review_policy is distinct from p_review_policy or indexed_slots is distinct from p_slots then
      raise exception 'production_clip_lane_identity_conflict';
    end if;
    return to_jsonb(lane);
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  if coalesce(p_revision_stamp->>'board_revision','') = '' or coalesce(p_revision_stamp->>'coverage_revision','') = ''
     or p_review_policy is null or p_review_policy not in ('human_every_clip','automatic_clear')
     or jsonb_typeof(p_slots) is distinct from 'array' then raise exception 'production_clip_lane_invalid'; end if;
  if jsonb_array_length(p_slots) < 1 or jsonb_array_length(p_slots) > (budget.plan->>'video_attempt_cap')::bigint
     or exists(select 1 from jsonb_array_elements(p_slots) s where jsonb_typeof(s) <> 'object'
       or s - array['clip_id','scene_id','intent_sha256','required_frame_ids'] <> '{}'::jsonb
       or coalesce(s->>'clip_id','') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,219}$'
       or coalesce(s->>'scene_id','') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,239}$'
       or coalesce(s->>'intent_sha256','') !~ '^[a-f0-9]{64}$'
       or jsonb_typeof(s->'required_frame_ids') is distinct from 'array' or jsonb_array_length(s->'required_frame_ids')<1)
     or (select count(distinct s->>'clip_id') from jsonb_array_elements(p_slots) s) <> jsonb_array_length(p_slots) then
    raise exception 'production_clip_lane_invalid';
  end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_intent_reference->>'artifact_id')::uuid
    and project_id=budget.project_id and checksum_sha256=p_intent_reference->>'sha256'
    and asset_kind='ms_artifact' and metadata->>'role'='intent' and content_type='application/json'
    and byte_size>0 and p_intent_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_coverage_artifact_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  insert into public.morpheuswire_production_clip_lanes(run_id,intent_reference,initial_revision_stamp,review_policy)
    values(p_run_id,p_intent_reference,p_revision_stamp,p_review_policy) returning * into lane;
  insert into public.morpheuswire_production_clip_slots(run_id,clip_id,scene_id,intent_sha256,required_frame_ids,position)
    select p_run_id,s->>'clip_id',s->>'scene_id',s->>'intent_sha256',s->'required_frame_ids',ordinality::integer
    from jsonb_array_elements(p_slots) with ordinality as source(s,ordinality);
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,'clips','ms_clip_lane_registered',jsonb_build_object('project_id',budget.project_id,
      'intent_reference',p_intent_reference,'revision_stamp',p_revision_stamp,'slot_count',jsonb_array_length(p_slots)));
  return to_jsonb(lane);
end;
$$;

create function public.morpheuswire_commit_clip_acceptance(
  p_run_id uuid,p_owner_user_id uuid,p_acceptance_id uuid,p_clip_id text,p_expected_revision_stamp jsonb,
  p_board_revision text,p_predecessor_take_id uuid,p_record jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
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
    if p_record#>>'{review,reviewer_user_id}' is distinct from p_owner_user_id::text then raise exception 'production_review_forbidden'; end if;
  elsif true then -- No full-video/audio observation transport is installed yet.
    raise exception 'production_clip_human_review_required';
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
$$;

create function public.morpheuswire_production_clip_snapshot(p_run_id uuid,p_owner_user_id uuid)
returns jsonb language plpgsql stable security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  lane public.morpheuswire_production_clip_lanes%rowtype;
  slots jsonb;
  next_clip text;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into lane from public.morpheuswire_production_clip_lanes where run_id=p_run_id;
  select jsonb_agg(to_jsonb(s)||jsonb_build_object('acceptance',to_jsonb(a)) order by s.position) into slots
    from public.morpheuswire_production_clip_slots s left join public.morpheuswire_production_clip_acceptances a
      on a.id=s.accepted_take_id where s.run_id=p_run_id;
  select clip_id into next_clip from public.morpheuswire_production_clip_slots
    where run_id=p_run_id and accepted_take_id is null order by position limit 1;
  return jsonb_build_object('run_id',p_run_id,'project_id',budget.project_id,'revision_stamp',budget.revision_stamp,
    'state',budget.state,'lane',case when lane.run_id is null then null else to_jsonb(lane) end,
    'slots',coalesce(slots,'[]'::jsonb),'next_clip_id',next_clip);
end;
$$;

revoke all on function public.morpheuswire_register_clip_lane(uuid,uuid,jsonb,jsonb,jsonb,text,uuid,uuid,bigint),
  public.morpheuswire_commit_clip_acceptance(uuid,uuid,uuid,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint),
  public.morpheuswire_production_clip_snapshot(uuid,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_register_clip_lane(uuid,uuid,jsonb,jsonb,jsonb,text,uuid,uuid,bigint),
  public.morpheuswire_commit_clip_acceptance(uuid,uuid,uuid,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint),
  public.morpheuswire_production_clip_snapshot(uuid,uuid) to service_role;

-- A replacement still invalidates dependent clips and their successors even
-- if the caller is the older frame-acceptance service. Paid artifacts remain.
create function public.morpheuswire_invalidate_clips_for_frame() returns trigger
language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  earliest integer;
  invalidated jsonb;
  delivered_total bigint;
begin
  if old.accepted_take_id is not distinct from new.accepted_take_id then return new; end if;
  select min(s.position) into earliest from public.morpheuswire_production_clip_slots s
    left join public.morpheuswire_production_clip_acceptances a on a.id=s.accepted_take_id
    where s.run_id=new.run_id and (s.required_frame_ids ? new.frame_id or exists(
      select 1 from jsonb_array_elements(coalesce(a.record->'frame_takes','[]'::jsonb)) t where t->>'frame_id'=new.frame_id));
  if earliest is null then return new; end if;
  select coalesce(jsonb_agg(clip_id order by position),'[]'::jsonb) into invalidated
    from public.morpheuswire_production_clip_slots where run_id=new.run_id and position>=earliest and accepted_take_id is not null;
  update public.morpheuswire_production_clip_slots set accepted_take_id=null where run_id=new.run_id and position>=earliest;
  select coalesce(sum((a.record#>>'{delivery,end_ms}')::bigint-(a.record#>>'{delivery,start_ms}')::bigint),0)
    into delivered_total from public.morpheuswire_production_clip_slots s
    join public.morpheuswire_production_clip_acceptances a on a.id=s.accepted_take_id where s.run_id=new.run_id;
  update public.morpheuswire_production_budgets set counters=jsonb_set(counters,'{delivered_video_ms_cap}',to_jsonb(delivered_total)),
    updated_at=now() where id=new.run_id;
  if jsonb_array_length(invalidated)>0 then
    insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
      values(new.run_id,new.frame_id,'ms_clip_frame_dependency_changed',jsonb_build_object('frame_id',new.frame_id,
        'invalidated_clip_ids',invalidated,'delivered_video_ms',delivered_total));
  end if;
  return new;
end;
$$;
create trigger mw_clip_frame_dependency_changed after update of accepted_take_id
  on public.morpheuswire_production_frame_slots for each row
  execute function public.morpheuswire_invalidate_clips_for_frame();
revoke all on function public.morpheuswire_invalidate_clips_for_frame() from public,anon,authenticated;
grant execute on function public.morpheuswire_invalidate_clips_for_frame() to service_role;
commit;
