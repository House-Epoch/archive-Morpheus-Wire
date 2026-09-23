-- Frame Director decisions and completion are Morpheus production facts.
-- Story Atom chronology remains immutable context and does not create slots.
begin;

drop function if exists public.morpheuswire_append_director_moment(uuid,uuid,jsonb,bigint,jsonb,jsonb,uuid,uuid,bigint);

alter table public.morpheuswire_production_director_moments
  add column if not exists turn_attempt_id uuid;
create unique index if not exists mw_director_moment_turn_attempt_unique
  on public.morpheuswire_production_director_moments(run_id,turn_attempt_id)
  where turn_attempt_id is not null;

create table if not exists public.morpheuswire_production_director_finish (
  run_id uuid primary key references public.morpheuswire_production_budgets(id) on delete restrict,
  decision_reference jsonb not null check (jsonb_typeof(decision_reference) = 'object'),
  selected_count bigint not null check (selected_count >= 0),
  frame_budget bigint not null check (frame_budget >= 0),
  created_at timestamptz not null default now()
);
alter table public.morpheuswire_production_director_finish enable row level security;
drop policy if exists director_finish_owner_read on public.morpheuswire_production_director_finish;
create policy director_finish_owner_read on public.morpheuswire_production_director_finish
  for select to authenticated using (exists (
    select 1 from public.morpheuswire_production_budgets b
    where b.id = run_id and b.owner_user_id = auth.uid()));
drop policy if exists director_finish_service on public.morpheuswire_production_director_finish;
create policy director_finish_service on public.morpheuswire_production_director_finish
  for all to service_role using (true) with check (true);

create or replace function public.morpheuswire_append_director_moment(
  p_run_id uuid, p_owner_user_id uuid, p_revision_stamp jsonb,
  p_position bigint, p_frame_budget bigint, p_chronology_context jsonb,
  p_decision_reference jsonb, p_turn_attempt_id uuid,
  p_job_id uuid, p_fence_token uuid, p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  run_context public.morpheuswire_production_runs%rowtype; run_frame_ceiling bigint;
  row public.morpheuswire_production_director_moments%rowtype;
  prior_count bigint; existing public.morpheuswire_production_director_moments%rowtype;
begin
  if p_position is null or p_position < 1 or p_frame_budget is null or p_frame_budget < 0
     or p_position > p_frame_budget or p_turn_attempt_id is null
     or jsonb_typeof(p_chronology_context) is distinct from 'object'
     or jsonb_typeof(p_decision_reference) is distinct from 'object'
     or coalesce(p_decision_reference->>'decision_id','') = '' then
    raise exception 'director_moment_invalid';
  end if;
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into run_context from public.morpheuswire_production_runs where run_id=p_run_id;
  run_frame_ceiling:=case when nullif(budget.plan->>'runaway_request_fuse','') is not null
    then (budget.plan->>'runaway_request_fuse')::bigint/2
    else coalesce(nullif(budget.plan->>'upper_frames','')::bigint,nullif(budget.plan->>'image_attempt_cap','')::bigint) end;
  run_frame_ceiling:=least(run_frame_ceiling,coalesce(
    nullif(run_context.context->'production_guidance'->>'desired_frame_count','')::bigint,run_frame_ceiling));
  if run_frame_ceiling is null or p_frame_budget is distinct from run_frame_ceiling then
    raise exception 'director_frame_budget_not_authorized';
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_revision_stamp then raise exception 'production_revision_or_state_conflict'; end if;
  perform 1 from public.morpheuswire_project_execution_fences
    where project_id=budget.project_id and status='held' and lease_token=p_fence_token
      and fence_version=p_fence_version and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  if exists (select 1 from public.morpheuswire_production_director_finish where run_id=p_run_id) then
    raise exception 'director_already_finished';
  end if;
  select count(*) into prior_count from public.morpheuswire_production_director_moments where run_id=p_run_id;
  if p_position > prior_count + 1 then raise exception 'director_moment_position_gap'; end if;
  select * into existing from public.morpheuswire_production_director_moments
    where run_id=p_run_id and position=p_position;
  if found then
    if existing.turn_attempt_id is distinct from p_turn_attempt_id
       or existing.chronology_context is distinct from p_chronology_context
       or existing.decision_reference is distinct from p_decision_reference then
      raise exception 'director_moment_identity_conflict';
    end if;
    row := existing;
  else
    if p_position <> prior_count + 1 or prior_count >= p_frame_budget then
      raise exception 'director_frame_budget_exhausted';
    end if;
    if exists (select 1 from public.morpheuswire_production_director_moments
      where run_id=p_run_id and generated_media_id is null) then
      raise exception 'director_prior_moment_uncommitted';
    end if;
    insert into public.morpheuswire_production_director_moments
      (id,run_id,position,turn_attempt_id,chronology_context,decision_reference)
      values (extensions.uuid_generate_v4(),p_run_id,p_position,p_turn_attempt_id,p_chronology_context,p_decision_reference)
      returning * into row;
  end if;
  return jsonb_build_object('id',row.id,'run_id',row.run_id,'position',row.position,
    'turn_attempt_id',row.turn_attempt_id,'chronology_context',row.chronology_context,
    'decision_reference',row.decision_reference,'generated_media_id',row.generated_media_id);
end; $$;

create or replace function public.morpheuswire_finish_director_turn(
  p_run_id uuid,p_owner_user_id uuid,p_revision_stamp jsonb,p_frame_budget bigint,
  p_decision_reference jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; run_context public.morpheuswire_production_runs%rowtype;
  run_frame_ceiling bigint; count_selected bigint; row public.morpheuswire_production_director_finish%rowtype;
begin
  if p_frame_budget is null or p_frame_budget<0 or jsonb_typeof(p_decision_reference) is distinct from 'object'
     or coalesce(p_decision_reference->>'decision_id','')='' then raise exception 'director_finish_invalid'; end if;
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into run_context from public.morpheuswire_production_runs where run_id=p_run_id;
  run_frame_ceiling:=case when nullif(budget.plan->>'runaway_request_fuse','') is not null
    then (budget.plan->>'runaway_request_fuse')::bigint/2
    else coalesce(nullif(budget.plan->>'upper_frames','')::bigint,nullif(budget.plan->>'image_attempt_cap','')::bigint) end;
  run_frame_ceiling:=least(run_frame_ceiling,coalesce(
    nullif(run_context.context->'production_guidance'->>'desired_frame_count','')::bigint,run_frame_ceiling));
  if run_frame_ceiling is null or p_frame_budget is distinct from run_frame_ceiling then
    raise exception 'director_frame_budget_not_authorized';
  end if;
  if budget.state<>'authorized' or budget.revision_stamp is distinct from p_revision_stamp then raise exception 'production_revision_or_state_conflict'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  select count(*) into count_selected from public.morpheuswire_production_director_moments where run_id=p_run_id;
  if exists(select 1 from public.morpheuswire_production_director_moments where run_id=p_run_id and generated_media_id is null) then
    raise exception 'director_prior_moment_uncommitted';
  end if;
  if count_selected>p_frame_budget then raise exception 'director_frame_budget_exhausted'; end if;
  insert into public.morpheuswire_production_director_finish(run_id,decision_reference,selected_count,frame_budget)
    values(p_run_id,p_decision_reference,count_selected,p_frame_budget)
    on conflict(run_id) do nothing;
  select * into row from public.morpheuswire_production_director_finish where run_id=p_run_id;
  if row.decision_reference is distinct from p_decision_reference or row.selected_count<>count_selected
     or row.frame_budget<>p_frame_budget then raise exception 'director_finish_identity_conflict'; end if;
  return jsonb_build_object('run_id',row.run_id,'decision_reference',row.decision_reference,
    'selected_count',row.selected_count,'frame_budget',row.frame_budget,'finished',true);
end; $$;

create or replace function public.morpheuswire_director_moment_snapshot(
  p_run_id uuid,p_owner_user_id uuid
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; moments jsonb; finish jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select jsonb_agg(to_jsonb(m)||jsonb_build_object('generated_media',to_jsonb(g)) order by m.position)
    into moments from public.morpheuswire_production_director_moments m
    left join public.morpheuswire_production_generated_media g on g.id=m.generated_media_id and g.run_id=m.run_id
    where m.run_id=p_run_id;
  select to_jsonb(f) into finish from public.morpheuswire_production_director_finish f where f.run_id=p_run_id;
  return jsonb_build_object('project_id',budget.project_id,'run_id',p_run_id,
    'revision_stamp',budget.revision_stamp,'state',budget.state,'moments',coalesce(moments,'[]'::jsonb),
    'finished',coalesce(finish,'null'::jsonb));
end; $$;

-- Tighten the moment-native commit against settled director and renderer
-- attempts plus the original wallet artifact. The worker's receipt alone is
-- never sufficient evidence for durable output.
create or replace function public.morpheuswire_commit_selected_moment(
  p_run_id uuid,p_owner_user_id uuid,p_moment_id uuid,p_generated_media_id uuid,
  p_expected_revision_stamp jsonb,p_board_revision text,p_record jsonb,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  moment public.morpheuswire_production_director_moments%rowtype;
  prior uuid; existing public.morpheuswire_production_generated_media%rowtype;
  image_attempt public.morpheuswire_production_attempts%rowtype;
  director_attempt public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into moment from public.morpheuswire_production_director_moments where id=p_moment_id and run_id=p_run_id for update;
  if not found then raise exception 'director_moment_unavailable'; end if;
  if budget.state<>'authorized' then raise exception 'production_revision_or_state_conflict'; end if;
  if jsonb_typeof(p_record) is distinct from 'object' or p_record->>'format' is distinct from 'morpheus.generated_media/v1'
     or jsonb_typeof(p_record->'artifact') is distinct from 'object' or jsonb_typeof(p_record->'provider_receipt') is distinct from 'object'
     or jsonb_typeof(p_record->'input') is distinct from 'object' or jsonb_typeof(p_record->'direction') is distinct from 'object'
     then raise exception 'generated_media_record_invalid'; end if;
  if p_record->>'target_id' is distinct from moment.decision_reference->>'decision_id'
     or p_record->'direction' is distinct from moment.decision_reference->'reference'
     or p_record->'input' is distinct from moment.decision_reference->'input_reference'
     then raise exception 'generated_media_decision_binding_invalid'; end if;
  select generated_media_id into prior from public.morpheuswire_production_director_moments
    where run_id=p_run_id and position < moment.position and generated_media_id is not null
    order by position desc limit 1;
  if p_record->>'predecessor_id' is distinct from prior::text then raise exception 'generated_media_predecessor_changed'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  select * into existing from public.morpheuswire_production_generated_media where id=p_generated_media_id;
  if found then
    if existing.run_id<>p_run_id or existing.director_moment_id<>p_moment_id or existing.record is distinct from p_record then raise exception 'generated_media_identity_conflict'; end if;
    return jsonb_build_object('generated_media',to_jsonb(existing),'replayed',true);
  end if;
  if budget.revision_stamp is distinct from p_expected_revision_stamp then raise exception 'production_revision_or_state_conflict'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_record->'artifact'->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact' and metadata->>'role'='frame'
    and checksum_sha256=p_record->'artifact'->>'sha256' and byte_size>0
    and p_record->'artifact'->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'generated_media_artifact_unavailable'; end if;
  select * into image_attempt from public.morpheuswire_production_attempts
    where id=(p_record->'provider_receipt'->>'media_attempt_id')::uuid and run_id=p_run_id for share;
  if not found or image_attempt.category<>'image' or image_attempt.target_id is distinct from moment.decision_reference->>'decision_id'
     or image_attempt.status<>'complete' or image_attempt.outcome<>'delivered' or image_attempt.actual_micro_usd is null
     or image_attempt.provider_request_id is null or image_attempt.response_manifest is null
     or image_attempt.artifact_id is distinct from (p_record->'artifact'->>'artifact_id')::uuid
     or image_attempt.input_manifest->>'artifact_id' is null
     or image_attempt.input_manifest->>'artifact_id' is distinct from p_record->'request_reference'->>'artifact_id'
     then raise exception 'generated_media_renderer_receipt_invalid'; end if;
  select * into director_attempt from public.morpheuswire_production_attempts
    where id=(p_record->'provider_receipt'->>'director_attempt_id')::uuid and run_id=p_run_id for share;
  if not found or director_attempt.category<>'agent' or director_attempt.status<>'complete'
     or director_attempt.provider_request_id is null or director_attempt.response_manifest is null
     or director_attempt.artifact_id is distinct from (p_record->'direction'->>'artifact_id')::uuid
     or right(director_attempt.target_id,9)<>':director' then raise exception 'generated_media_decision_receipt_invalid'; end if;
  select * into wallet from public.morpheuswire_media_item_charges
    where id=(image_attempt.media_wallet->>'item_charge_id')::uuid for share;
  if image_attempt.media_wallet is null or not found or wallet.status<>'settled'
     or wallet.user_id is distinct from p_owner_user_id or wallet.project_id is distinct from budget.project_id
     or wallet.item_id is distinct from image_attempt.target_id or wallet.input_hash is distinct from image_attempt.request_digest
     or wallet.provider_request_id is distinct from image_attempt.provider_request_id
     or wallet.artifact_content_hash is distinct from p_record->'artifact'->>'sha256'
     then raise exception 'generated_media_wallet_receipt_invalid'; end if;
  if moment.generated_media_id is not null then raise exception 'director_moment_already_committed'; end if;
  insert into public.morpheuswire_production_generated_media
    (id,run_id,target_kind,target_id,director_moment_id,predecessor_id,intent_sha256,operation,input_reference,direction_reference,artifact_reference,provider_receipt,observation_reference,record,job_id,fence_token,fence_version)
  values(p_generated_media_id,p_run_id,'frame',moment.decision_reference->>'decision_id',p_moment_id,prior,
    p_record->>'intent_sha256',p_record->>'operation',p_record->'input',p_record->'direction',p_record->'artifact',p_record->'provider_receipt',p_record->'observation',p_record,p_job_id,p_fence_token,p_fence_version);
  update public.morpheuswire_production_director_moments set generated_media_id=p_generated_media_id where id=p_moment_id;
  update public.morpheuswire_production_budgets set revision_stamp=jsonb_set(revision_stamp,'{board_revision}',to_jsonb(p_board_revision)),updated_at=now() where id=p_run_id returning * into budget;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload) values(p_run_id,'frames','ms_generated_media_recorded',jsonb_build_object('project_id',budget.project_id,'moment_id',p_moment_id,'generated_media_id',p_generated_media_id,'revision_stamp',budget.revision_stamp));
  select * into existing from public.morpheuswire_production_generated_media where id=p_generated_media_id;
  return jsonb_build_object('generated_media',to_jsonb(existing),'current_revision_stamp',budget.revision_stamp,'replayed',false);
end; $$;

revoke all on function public.morpheuswire_append_director_moment(uuid,uuid,jsonb,bigint,bigint,jsonb,jsonb,uuid,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_append_director_moment(uuid,uuid,jsonb,bigint,bigint,jsonb,jsonb,uuid,uuid,uuid,bigint) to service_role;
revoke all on function public.morpheuswire_finish_director_turn(uuid,uuid,jsonb,bigint,jsonb,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_finish_director_turn(uuid,uuid,jsonb,bigint,jsonb,uuid,uuid,bigint) to service_role;
revoke all on function public.morpheuswire_director_moment_snapshot(uuid,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_director_moment_snapshot(uuid,uuid) to service_role;
revoke all on function public.morpheuswire_commit_selected_moment(uuid,uuid,uuid,uuid,jsonb,text,jsonb,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_commit_selected_moment(uuid,uuid,uuid,uuid,jsonb,text,jsonb,uuid,uuid,bigint) to service_role;
commit;
