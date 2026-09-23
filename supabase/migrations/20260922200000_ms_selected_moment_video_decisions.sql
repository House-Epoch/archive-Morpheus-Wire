-- Video decisions use the same durable selected moments as frame production.
-- Authored clip intents still own sequence, duration and creative constraints.
begin;

create table if not exists public.morpheuswire_production_video_decisions (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_budgets(id) on delete restrict,
  position bigint not null check (position > 0),
  clip_id text not null,
  intent_sha256 text not null check (intent_sha256 ~ '^[a-f0-9]{64}$'),
  turn_attempt_id uuid not null,
  input_reference jsonb not null check (jsonb_typeof(input_reference) = 'object'),
  decision_reference jsonb not null check (jsonb_typeof(decision_reference) = 'object'),
  selected_moments jsonb not null check (jsonb_typeof(selected_moments) = 'array'),
  created_at timestamptz not null default now(),
  unique (run_id, position), unique (run_id, clip_id),
  unique (run_id, turn_attempt_id), unique (run_id, decision_reference)
);
alter table public.morpheuswire_production_video_decisions enable row level security;
drop policy if exists video_decisions_owner_read on public.morpheuswire_production_video_decisions;
create policy video_decisions_owner_read on public.morpheuswire_production_video_decisions
  for select to authenticated using (exists (
    select 1 from public.morpheuswire_production_budgets b
    where b.id = run_id and b.owner_user_id = auth.uid()));
drop policy if exists video_decisions_service on public.morpheuswire_production_video_decisions;
create policy video_decisions_service on public.morpheuswire_production_video_decisions
  for all to service_role using (true) with check (true);
grant select,insert on public.morpheuswire_production_video_decisions to service_role;

create or replace function public.morpheuswire_append_director_video_decision(
  p_run_id uuid,p_owner_user_id uuid,p_clip_id text,p_position bigint,p_intent_sha256 text,
  p_decision_id uuid,p_turn_attempt_id uuid,p_input_reference jsonb,p_decision_reference jsonb,
  p_selected_moments jsonb,p_revision_stamp jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  clip_slot public.morpheuswire_production_clip_slots%rowtype;
  finish public.morpheuswire_production_director_finish%rowtype;
  prior public.morpheuswire_production_video_decisions%rowtype;
  selected jsonb; moment public.morpheuswire_production_director_moments%rowtype;
  generated public.morpheuswire_production_generated_media%rowtype;
  i bigint:=0; last_position bigint:=0; opening_count bigint:=0; closing_count bigint:=0;
begin
  if p_position is null or p_position<1 or p_clip_id is null or p_clip_id=''
     or p_intent_sha256 !~ '^[a-f0-9]{64}$' or p_decision_id is null or p_turn_attempt_id is null
     or jsonb_typeof(p_input_reference) is distinct from 'object'
     or jsonb_typeof(p_decision_reference) is distinct from 'object'
     or p_decision_reference->>'decision_id' is distinct from p_decision_id::text
     or jsonb_typeof(p_selected_moments) is distinct from 'array'
     or jsonb_array_length(p_selected_moments)<1 then raise exception 'director_video_decision_invalid'; end if;
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if budget.state<>'authorized' or budget.revision_stamp is distinct from p_revision_stamp then
    raise exception 'production_revision_or_state_conflict'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  select * into finish from public.morpheuswire_production_director_finish where run_id=p_run_id;
  if not found then raise exception 'director_frames_not_finished'; end if;
  select * into clip_slot from public.morpheuswire_production_clip_slots
    where run_id=p_run_id and clip_id=p_clip_id and position=p_position for update;
  if not found or clip_slot.intent_sha256 is distinct from p_intent_sha256 then
    raise exception 'director_video_clip_intent_changed'; end if;
  for selected in select value from jsonb_array_elements(p_selected_moments) loop
    i:=i+1;
    if jsonb_typeof(selected) is distinct from 'object'
       or selected->>'role' not in ('opening_anchor','closing_anchor','action_beat','montage_cut','context') then
      raise exception 'director_video_moment_selection_invalid'; end if;
    select * into moment from public.morpheuswire_production_director_moments
      where run_id=p_run_id and id=(selected->>'moment_id')::uuid for share;
    if not found or moment.generated_media_id is distinct from (selected->>'generated_media_id')::uuid
       or moment.decision_reference->>'decision_id' is distinct from selected->>'decision_id' then
      raise exception 'director_video_moment_changed'; end if;
    select * into generated from public.morpheuswire_production_generated_media
      where id=moment.generated_media_id and run_id=p_run_id and target_kind='frame';
    if not found or generated.artifact_reference is distinct from selected->'artifact_reference' then
      raise exception 'director_video_artifact_changed'; end if;
    if moment.position<=last_position then raise exception 'director_video_selection_order_invalid'; end if;
    last_position:=moment.position;
    if selected->>'role'='opening_anchor' then
      opening_count:=opening_count+1;
      if i<>1 then raise exception 'director_video_opening_anchor_order_invalid'; end if;
    end if;
    if selected->>'role'='closing_anchor' then
      closing_count:=closing_count+1;
      if i<>jsonb_array_length(p_selected_moments) then raise exception 'director_video_closing_anchor_order_invalid'; end if;
    end if;
  end loop;
  if opening_count>1 or closing_count>1 then raise exception 'director_video_anchor_ambiguous'; end if;
  select * into prior from public.morpheuswire_production_video_decisions
    where run_id=p_run_id and position=p_position;
  if found then
    if prior.clip_id is distinct from p_clip_id or prior.intent_sha256 is distinct from p_intent_sha256
       or prior.turn_attempt_id is distinct from p_turn_attempt_id
       or prior.input_reference is distinct from p_input_reference
       or prior.decision_reference is distinct from p_decision_reference
       or prior.selected_moments is distinct from p_selected_moments then
      raise exception 'director_video_decision_identity_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if exists(select 1 from public.morpheuswire_production_video_decisions where run_id=p_run_id and position<p_position
            and not exists(select 1 from public.morpheuswire_production_generated_media_current c
              where c.run_id=p_run_id and c.target_kind='clip' and c.target_id=morpheuswire_production_video_decisions.clip_id)) then
    raise exception 'director_video_prior_clip_incomplete';
  end if;
  insert into public.morpheuswire_production_video_decisions
    (id,run_id,position,clip_id,intent_sha256,turn_attempt_id,input_reference,decision_reference,selected_moments)
    values(p_decision_id,p_run_id,p_position,p_clip_id,p_intent_sha256,p_turn_attempt_id,
      p_input_reference,p_decision_reference,p_selected_moments) returning * into prior;
  return to_jsonb(prior);
end; $$;

create or replace function public.morpheuswire_director_video_decision_snapshot(
  p_run_id uuid,p_owner_user_id uuid
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; decisions jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select jsonb_agg(to_jsonb(d)||jsonb_build_object('generated_media',to_jsonb(g)) order by d.position)
    into decisions from public.morpheuswire_production_video_decisions d
    left join public.morpheuswire_production_generated_media_current c
      on c.run_id=d.run_id and c.target_kind='clip' and c.target_id=d.clip_id
    left join public.morpheuswire_production_generated_media g on g.id=c.generated_media_id and g.run_id=d.run_id
    where d.run_id=p_run_id;
  return jsonb_build_object('project_id',budget.project_id,'run_id',p_run_id,
    'revision_stamp',budget.revision_stamp,'state',budget.state,'decisions',coalesce(decisions,'[]'::jsonb));
end; $$;

create or replace function public.morpheuswire_validate_generated_clip_decision()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare decision public.morpheuswire_production_video_decisions%rowtype;
begin
  if new.target_kind<>'clip' then return new; end if;
  select * into decision from public.morpheuswire_production_video_decisions
    where run_id=new.run_id and clip_id=new.target_id;
  if not found or new.record->>'video_decision_id' is distinct from decision.id::text
     or new.record->'direction' is distinct from decision.decision_reference->'reference'
     or new.record->'input' is distinct from decision.input_reference
     or new.record->'selected_moments' is distinct from decision.selected_moments
     or new.provider_receipt->>'director_attempt_id' is distinct from decision.turn_attempt_id::text then
    raise exception 'generated_clip_decision_binding_invalid';
  end if;
  return new;
end; $$;
drop trigger if exists mw_generated_clip_requires_director_decision on public.morpheuswire_production_generated_media;
create trigger mw_generated_clip_requires_director_decision before insert on public.morpheuswire_production_generated_media
  for each row execute function public.morpheuswire_validate_generated_clip_decision();

revoke all on function public.morpheuswire_append_director_video_decision(uuid,uuid,text,bigint,text,uuid,uuid,jsonb,jsonb,jsonb,jsonb,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_append_director_video_decision(uuid,uuid,text,bigint,text,uuid,uuid,jsonb,jsonb,jsonb,jsonb,uuid,uuid,bigint) to service_role;
revoke all on function public.morpheuswire_director_video_decision_snapshot(uuid,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_director_video_decision_snapshot(uuid,uuid) to service_role;
revoke all on function public.morpheuswire_validate_generated_clip_decision() from public,anon,authenticated;
grant execute on function public.morpheuswire_validate_generated_clip_decision() to service_role;
commit;
