-- Active generated-media lane registration. No review policy is accepted by
-- this contract; historical acceptance lanes are not consulted.
begin;

alter table public.morpheuswire_production_frame_lanes alter column review_policy drop not null;
alter table public.morpheuswire_production_clip_lanes alter column review_policy drop not null;

create or replace function public.morpheuswire_register_generated_frame_lane(
  p_run_id uuid,p_owner_user_id uuid,p_revision_stamp jsonb,p_coverage_reference jsonb,
  p_slots jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; existing jsonb; existing_slots jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_revision_stamp then raise exception 'production_revision_or_state_conflict'; end if;
  if jsonb_typeof(p_slots) is distinct from 'array' or jsonb_array_length(p_slots)<1 then raise exception 'generated_frame_lane_invalid'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_coverage_reference->>'artifact_id')::uuid and project_id=budget.project_id and checksum_sha256=p_coverage_reference->>'sha256' and asset_kind='ms_artifact' and metadata->>'role'='intent' and byte_size>0 and p_coverage_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_coverage_artifact_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id and status='held' and lease_token=p_fence_token and fence_version=p_fence_version and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  select jsonb_build_object('run_id',run_id,'coverage_reference',coverage_reference,'initial_revision_stamp',initial_revision_stamp) into existing from public.morpheuswire_production_frame_lanes where run_id=p_run_id;
  if existing is not null then
    select jsonb_agg(jsonb_build_object('frame_id',frame_id,'scene_id',scene_id,'intent_sha256',intent_sha256) order by position) into existing_slots
      from public.morpheuswire_production_frame_slots where run_id=p_run_id;
    if existing->'coverage_reference' is distinct from p_coverage_reference
       or existing->'initial_revision_stamp' is distinct from p_revision_stamp
       or existing_slots is distinct from p_slots then raise exception 'generated_frame_lane_identity_conflict'; end if;
    return existing;
  end if;
  insert into public.morpheuswire_production_frame_lanes(run_id,coverage_reference,initial_revision_stamp) values(p_run_id,p_coverage_reference,p_revision_stamp);
  insert into public.morpheuswire_production_frame_slots(run_id,frame_id,scene_id,intent_sha256,position) select p_run_id,s->>'frame_id',s->>'scene_id',s->>'intent_sha256',ordinality::integer from jsonb_array_elements(p_slots) with ordinality as source(s,ordinality);
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload) values(p_run_id,'frames','ms_generated_lane_registered',jsonb_build_object('project_id',budget.project_id,'slot_count',jsonb_array_length(p_slots)));
  return jsonb_build_object('run_id',p_run_id,'coverage_reference',p_coverage_reference,'initial_revision_stamp',p_revision_stamp);
end; $$;

create or replace function public.morpheuswire_register_generated_clip_lane(
  p_run_id uuid,p_owner_user_id uuid,p_revision_stamp jsonb,p_intent_reference jsonb,
  p_slots jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; existing jsonb; existing_slots jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_revision_stamp then raise exception 'production_revision_or_state_conflict'; end if;
  if jsonb_typeof(p_slots) is distinct from 'array' or jsonb_array_length(p_slots)<1 then raise exception 'generated_clip_lane_invalid'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_intent_reference->>'artifact_id')::uuid and project_id=budget.project_id and checksum_sha256=p_intent_reference->>'sha256' and asset_kind='ms_artifact' and metadata->>'role'='intent' and byte_size>0 and p_intent_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_intent_artifact_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id and status='held' and lease_token=p_fence_token and fence_version=p_fence_version and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  select jsonb_build_object('run_id',run_id,'intent_reference',intent_reference,'initial_revision_stamp',initial_revision_stamp) into existing from public.morpheuswire_production_clip_lanes where run_id=p_run_id;
  if existing is not null then
    select jsonb_agg(jsonb_build_object('clip_id',clip_id,'scene_id',scene_id,'intent_sha256',intent_sha256,'required_frame_ids',required_frame_ids) order by position) into existing_slots
      from public.morpheuswire_production_clip_slots where run_id=p_run_id;
    if existing->'intent_reference' is distinct from p_intent_reference
       or existing->'initial_revision_stamp' is distinct from p_revision_stamp
       or existing_slots is distinct from p_slots then raise exception 'generated_clip_lane_identity_conflict'; end if;
    return existing;
  end if;
  insert into public.morpheuswire_production_clip_lanes(run_id,intent_reference,initial_revision_stamp) values(p_run_id,p_intent_reference,p_revision_stamp);
  insert into public.morpheuswire_production_clip_slots(run_id,clip_id,scene_id,intent_sha256,required_frame_ids,position) select p_run_id,s->>'clip_id',s->>'scene_id',s->>'intent_sha256',s->'required_frame_ids',ordinality::integer from jsonb_array_elements(p_slots) with ordinality as source(s,ordinality);
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload) values(p_run_id,'clips','ms_generated_lane_registered',jsonb_build_object('project_id',budget.project_id,'slot_count',jsonb_array_length(p_slots)));
  return jsonb_build_object('run_id',p_run_id,'intent_reference',p_intent_reference,'initial_revision_stamp',p_revision_stamp);
end; $$;

revoke all on function public.morpheuswire_register_generated_frame_lane(uuid,uuid,jsonb,jsonb,jsonb,uuid,uuid,bigint), public.morpheuswire_register_generated_clip_lane(uuid,uuid,jsonb,jsonb,jsonb,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_register_generated_frame_lane(uuid,uuid,jsonb,jsonb,jsonb,uuid,uuid,bigint), public.morpheuswire_register_generated_clip_lane(uuid,uuid,jsonb,jsonb,jsonb,uuid,uuid,bigint) to service_role;
commit;
