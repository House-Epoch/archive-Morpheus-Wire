-- Forward, data-preserving transition from historical review rows to
-- Morpheus-owned generated-media facts.  Historical rows are retained for
-- recovery until all deployed readers have crossed the cutover.
begin;

create table if not exists public.morpheuswire_production_generated_media (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_budgets(id) on delete restrict,
  target_kind text not null check (target_kind in ('frame','clip')),
  target_id text not null,
  predecessor_id uuid,
  intent_sha256 text not null check (intent_sha256 ~ '^[a-f0-9]{64}$'),
  operation text not null,
  input_reference jsonb not null,
  direction_reference jsonb not null,
  artifact_reference jsonb not null,
  provider_receipt jsonb not null,
  observation_reference jsonb,
  record jsonb not null,
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id) on delete restrict,
  fence_token uuid not null,
  fence_version bigint not null,
  created_at timestamptz not null default now(),
  unique (run_id, target_kind, target_id, id)
);

create table if not exists public.morpheuswire_production_generated_media_current (
  run_id uuid not null references public.morpheuswire_production_budgets(id) on delete restrict,
  target_kind text not null check (target_kind in ('frame','clip')),
  target_id text not null,
  generated_media_id uuid not null references public.morpheuswire_production_generated_media(id) on delete restrict,
  updated_at timestamptz not null default now(),
  primary key (run_id,target_kind,target_id)
);

alter table public.morpheuswire_production_frame_slots
  add column if not exists generated_media_id uuid;
alter table public.morpheuswire_production_clip_slots
  add column if not exists generated_media_id uuid;

insert into public.morpheuswire_production_generated_media
  (id,run_id,target_kind,target_id,predecessor_id,intent_sha256,operation,
   input_reference,direction_reference,artifact_reference,provider_receipt,
   observation_reference,record,job_id,fence_token,fence_version,created_at)
select a.id,a.run_id,'frame',a.frame_id,a.predecessor_take_id,
  coalesce(a.record->>'intent_sha256',s.intent_sha256),coalesce(a.record->>'operation','generate'),
  a.record->'input',a.record->'direction',a.record->'artifact',
  jsonb_build_object('director_attempt_id',a.record->'director_attempt_id',
                     'image_attempt_id',a.record->'image_attempt_id'),
  a.record->'observation',
  jsonb_build_object('format','morpheus.generated_media/v1','target_id',a.frame_id,
                     'operation',coalesce(a.record->>'operation','generate'),
                     'input',a.record->'input','direction',a.record->'direction',
                     'artifact',a.record->'artifact','observation',a.record->'observation',
                     'intent_sha256',coalesce(a.record->>'intent_sha256',s.intent_sha256)),
  a.job_id,a.fence_token,a.fence_version,a.created_at
from public.morpheuswire_production_frame_acceptances a
join public.morpheuswire_production_frame_slots s on s.run_id=a.run_id and s.frame_id=a.frame_id
on conflict (id) do nothing;

insert into public.morpheuswire_production_generated_media
  (id,run_id,target_kind,target_id,predecessor_id,intent_sha256,operation,
   input_reference,direction_reference,artifact_reference,provider_receipt,
   observation_reference,record,job_id,fence_token,fence_version,created_at)
select a.id,a.run_id,'clip',a.clip_id,a.predecessor_take_id,
  coalesce(a.record->>'intent_sha256',s.intent_sha256),coalesce(a.record->>'operation','image_to_video'),
  a.record->'input',a.record->'direction',a.record->'artifact',
  jsonb_build_object('director_attempt_id',a.record->'director_attempt_id',
                     'video_attempt_id',a.record->'video_attempt_id'),
  a.record->'observation',
  jsonb_build_object('format','morpheus.generated_media/v1','target_id',a.clip_id,
                     'operation',coalesce(a.record->>'operation','image_to_video'),
                     'input',a.record->'input','direction',a.record->'direction',
                     'artifact',a.record->'artifact','observation',a.record->'observation',
                     'intent_sha256',coalesce(a.record->>'intent_sha256',s.intent_sha256),
                     'frame_takes',coalesce(a.record->'frame_takes','[]'::jsonb),
                     'timing',coalesce(a.record->'timing','{}'::jsonb)),
  a.job_id,a.fence_token,a.fence_version,a.created_at
from public.morpheuswire_production_clip_acceptances a
join public.morpheuswire_production_clip_slots s on s.run_id=a.run_id and s.clip_id=a.clip_id
on conflict (id) do nothing;

update public.morpheuswire_production_frame_slots s
set generated_media_id = s.accepted_take_id
where s.generated_media_id is null and s.accepted_take_id is not null;
update public.morpheuswire_production_clip_slots s
set generated_media_id = s.accepted_take_id
where s.generated_media_id is null and s.accepted_take_id is not null;

insert into public.morpheuswire_production_generated_media_current(run_id,target_kind,target_id,generated_media_id)
select run_id,'frame',frame_id,generated_media_id from public.morpheuswire_production_frame_slots
where generated_media_id is not null on conflict (run_id,target_kind,target_id) do update set generated_media_id=excluded.generated_media_id,updated_at=now();
insert into public.morpheuswire_production_generated_media_current(run_id,target_kind,target_id,generated_media_id)
select run_id,'clip',clip_id,generated_media_id from public.morpheuswire_production_clip_slots
where generated_media_id is not null on conflict (run_id,target_kind,target_id) do update set generated_media_id=excluded.generated_media_id,updated_at=now();

alter table public.morpheuswire_production_generated_media enable row level security;
revoke all on public.morpheuswire_production_generated_media from public,anon,authenticated;
grant select,insert on public.morpheuswire_production_generated_media to service_role;
grant select,insert,update on public.morpheuswire_production_generated_media_current to service_role;
create policy mw_generated_media_service on public.morpheuswire_production_generated_media
  for all to service_role using (true) with check (true);
alter table public.morpheuswire_production_generated_media_current enable row level security;
create policy mw_generated_media_current_service on public.morpheuswire_production_generated_media_current
  for all to service_role using (true) with check (true);

create or replace function public.morpheuswire_generated_media_snapshot(
  p_run_id uuid,p_owner_user_id uuid,p_target_kind text
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; slots jsonb; lane jsonb; next_target text;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then
    raise exception 'production_run_forbidden';
  end if;
  if p_target_kind='frame' then
    select (to_jsonb(l) - 'review_policy') into lane from public.morpheuswire_production_frame_lanes l where l.run_id=p_run_id;
    select jsonb_agg((to_jsonb(s) - 'accepted_take_id')||jsonb_build_object('generated_media',to_jsonb(g)) order by s.position)
      into slots from public.morpheuswire_production_frame_slots s
      left join public.morpheuswire_production_generated_media g on g.id=s.generated_media_id
        and g.run_id=s.run_id and g.target_kind='frame'
      where s.run_id=p_run_id;
    select frame_id into next_target from public.morpheuswire_production_frame_slots
      where run_id=p_run_id and generated_media_id is null order by position limit 1;
  elsif p_target_kind='clip' then
    select (to_jsonb(l) - 'review_policy') into lane from public.morpheuswire_production_clip_lanes l where l.run_id=p_run_id;
    select jsonb_agg((to_jsonb(s) - 'accepted_take_id')||jsonb_build_object('generated_media',to_jsonb(g)) order by s.position)
      into slots from public.morpheuswire_production_clip_slots s
      left join public.morpheuswire_production_generated_media g on g.id=s.generated_media_id
        and g.run_id=s.run_id and g.target_kind='clip'
      where s.run_id=p_run_id;
    select clip_id into next_target from public.morpheuswire_production_clip_slots
      where run_id=p_run_id and generated_media_id is null order by position limit 1;
  else raise exception 'production_target_kind_invalid'; end if;
  return jsonb_build_object('run_id',p_run_id,'project_id',budget.project_id,
    'revision_stamp',budget.revision_stamp,'state',budget.state,
    'lane',lane,'slots',coalesce(slots,'[]'::jsonb),
    'next_target_id',next_target);
end; $$;

revoke all on function public.morpheuswire_generated_media_snapshot(uuid,uuid,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_generated_media_snapshot(uuid,uuid,text) to service_role;

create or replace function public.morpheuswire_commit_generated_media(
  p_run_id uuid,p_owner_user_id uuid,p_generated_media_id uuid,p_target_kind text,p_target_id text,
  p_expected_revision_stamp jsonb,p_board_revision text,p_predecessor_id uuid,p_record jsonb,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; slot_position integer;
  prior_id uuid; existing public.morpheuswire_production_generated_media%rowtype; artifact_key text;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into existing from public.morpheuswire_production_generated_media where id=p_generated_media_id;
  if found then
    if existing.run_id<>p_run_id or existing.target_kind<>p_target_kind or existing.target_id<>p_target_id
       or existing.record is distinct from p_record then raise exception 'generated_media_identity_conflict'; end if;
    insert into public.morpheuswire_production_generated_media_current(run_id,target_kind,target_id,generated_media_id)
      values(existing.run_id,existing.target_kind,existing.target_id,existing.id)
      on conflict (run_id,target_kind,target_id) do update set generated_media_id=excluded.generated_media_id,updated_at=now();
    return jsonb_build_object('generated_media',to_jsonb(existing),'current_revision_stamp',budget.revision_stamp,'replayed',true);
  end if;
  if budget.state<>'authorized' or budget.revision_stamp is distinct from p_expected_revision_stamp then
    raise exception 'production_revision_or_state_conflict'; end if;
  if p_target_kind not in ('frame','clip') or jsonb_typeof(p_record) is distinct from 'object'
     or p_record->>'format' is distinct from 'morpheus.generated_media/v1'
     or p_record->'artifact' is null or p_record->'provider_receipt' is null then
    raise exception 'generated_media_record_invalid'; end if;
  if p_target_kind='frame' then
    select position,generated_media_id into slot_position,prior_id
      from public.morpheuswire_production_frame_slots where run_id=p_run_id and frame_id=p_target_id;
  else
    select position,generated_media_id into slot_position,prior_id
      from public.morpheuswire_production_clip_slots where run_id=p_run_id and clip_id=p_target_id;
  end if;
  if slot_position is null then raise exception 'production_target_unavailable'; end if;
  if p_record->>'intent_sha256' is distinct from (case when p_target_kind='frame'
      then (select intent_sha256 from public.morpheuswire_production_frame_slots where run_id=p_run_id and frame_id=p_target_id)
      else (select intent_sha256 from public.morpheuswire_production_clip_slots where run_id=p_run_id and clip_id=p_target_id) end)
     or jsonb_typeof(p_record->'input') is distinct from 'object'
     or jsonb_typeof(p_record->'direction') is distinct from 'object'
     or jsonb_typeof(p_record->'artifact') is distinct from 'object'
     or jsonb_typeof(p_record->'provider_receipt') is distinct from 'object' then
    raise exception 'generated_media_provenance_invalid';
  end if;
  if p_target_kind='frame' then
    select generated_media_id into prior_id from public.morpheuswire_production_frame_slots
      where run_id=p_run_id and position=slot_position-1;
    if exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id and position<slot_position and generated_media_id is null)
      then raise exception 'generated_media_predecessor_missing'; end if;
  else
    select generated_media_id into prior_id from public.morpheuswire_production_clip_slots
      where run_id=p_run_id and position=slot_position-1;
    if exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id and position<slot_position and generated_media_id is null)
      then raise exception 'generated_media_predecessor_missing'; end if;
  end if;
  if prior_id is distinct from p_predecessor_id then raise exception 'generated_media_predecessor_changed'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  artifact_key:=case when p_target_kind='frame' then 'frame' else 'clip' end;
  perform 1 from public.morpheuswire_project_assets where id=(p_record->'artifact'->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact' and metadata->>'role'=artifact_key
    and checksum_sha256=p_record->'artifact'->>'sha256' and byte_size>0
    and p_record->'artifact'->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'generated_media_artifact_unavailable'; end if;
  insert into public.morpheuswire_production_generated_media
    (id,run_id,target_kind,target_id,predecessor_id,intent_sha256,operation,input_reference,
     direction_reference,artifact_reference,provider_receipt,observation_reference,record,job_id,fence_token,fence_version)
  values(p_generated_media_id,p_run_id,p_target_kind,p_target_id,p_predecessor_id,
    p_record->>'intent_sha256',p_record->>'operation',p_record->'input',p_record->'direction',
    p_record->'artifact',p_record->'provider_receipt',p_record->'observation',p_record,p_job_id,p_fence_token,p_fence_version);
  if p_target_kind='frame' then
    update public.morpheuswire_production_frame_slots set generated_media_id=p_generated_media_id where run_id=p_run_id and frame_id=p_target_id;
  else
    update public.morpheuswire_production_clip_slots set generated_media_id=p_generated_media_id where run_id=p_run_id and clip_id=p_target_id;
  end if;
  insert into public.morpheuswire_production_generated_media_current(run_id,target_kind,target_id,generated_media_id)
    values(p_run_id,p_target_kind,p_target_id,p_generated_media_id)
    on conflict (run_id,target_kind,target_id) do update set generated_media_id=excluded.generated_media_id,updated_at=now();
  update public.morpheuswire_production_budgets set revision_stamp=jsonb_set(revision_stamp,'{board_revision}',to_jsonb(p_board_revision)),updated_at=now()
    where id=p_run_id returning * into budget;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,p_target_id,'ms_generated_media_recorded',jsonb_build_object('project_id',budget.project_id,
      'target_kind',p_target_kind,'target_id',p_target_id,'generated_media_id',p_generated_media_id,'revision_stamp',budget.revision_stamp));
  select * into existing from public.morpheuswire_production_generated_media where id=p_generated_media_id;
  return jsonb_build_object('generated_media',to_jsonb(existing),'current_revision_stamp',budget.revision_stamp,'replayed',false);
end; $$;

revoke all on function public.morpheuswire_commit_generated_media(uuid,uuid,uuid,text,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_commit_generated_media(uuid,uuid,uuid,text,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint) to service_role;

commit;
