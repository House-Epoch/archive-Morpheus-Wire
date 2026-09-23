-- Moment-native frame commit. This path never reads or mutates Story Atom
-- frame slots; the selected-moment relation is the production authority.
begin;
alter table public.morpheuswire_production_generated_media
  add column if not exists director_moment_id uuid references public.morpheuswire_production_director_moments(id) on delete restrict;

create or replace function public.morpheuswire_commit_selected_moment(
  p_run_id uuid,p_owner_user_id uuid,p_moment_id uuid,p_generated_media_id uuid,
  p_expected_revision_stamp jsonb,p_board_revision text,p_record jsonb,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; moment public.morpheuswire_production_director_moments%rowtype;
  prior uuid; existing public.morpheuswire_production_generated_media%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into moment from public.morpheuswire_production_director_moments where id=p_moment_id and run_id=p_run_id for update;
  if not found then raise exception 'director_moment_unavailable'; end if;
  if budget.state<>'authorized' or budget.revision_stamp is distinct from p_expected_revision_stamp then raise exception 'production_revision_or_state_conflict'; end if;
  if jsonb_typeof(p_record) is distinct from 'object' or p_record->>'format' is distinct from 'morpheus.generated_media/v1'
     or jsonb_typeof(p_record->'artifact') is distinct from 'object' or jsonb_typeof(p_record->'provider_receipt') is distinct from 'object'
     or jsonb_typeof(p_record->'input') is distinct from 'object' or jsonb_typeof(p_record->'direction') is distinct from 'object'
     then raise exception 'generated_media_record_invalid'; end if;
  select generated_media_id into prior from public.morpheuswire_production_director_moments
    where run_id=p_run_id and position < moment.position and generated_media_id is not null
    order by position desc limit 1;
  if p_record->>'predecessor_id' is distinct from coalesce(prior::text,'') then
    raise exception 'generated_media_predecessor_changed';
  end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_record->'artifact'->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact' and metadata->>'role'='frame'
    and checksum_sha256=p_record->'artifact'->>'sha256' and byte_size>0
    and p_record->'artifact'->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'generated_media_artifact_unavailable'; end if;
  select * into existing from public.morpheuswire_production_generated_media where id=p_generated_media_id;
  if found then
    if existing.run_id<>p_run_id or existing.director_moment_id<>p_moment_id or existing.record is distinct from p_record then raise exception 'generated_media_identity_conflict'; end if;
    return jsonb_build_object('generated_media',to_jsonb(existing),'replayed',true);
  end if;
  insert into public.morpheuswire_production_generated_media
    (id,run_id,target_kind,target_id,director_moment_id,predecessor_id,intent_sha256,operation,input_reference,direction_reference,artifact_reference,provider_receipt,observation_reference,record,job_id,fence_token,fence_version)
  values(p_generated_media_id,p_run_id,'frame',moment.decision_reference->>'decision_id',p_moment_id,prior,
    coalesce(p_record->>'intent_sha256',repeat('0',64)),coalesce(p_record->>'operation','generate'),p_record->'input',p_record->'direction',p_record->'artifact',p_record->'provider_receipt',p_record->'observation',p_record,p_job_id,p_fence_token,p_fence_version);
  update public.morpheuswire_production_director_moments set generated_media_id=p_generated_media_id where id=p_moment_id;
  update public.morpheuswire_production_budgets set revision_stamp=jsonb_set(revision_stamp,'{board_revision}',to_jsonb(p_board_revision)),updated_at=now() where id=p_run_id returning * into budget;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload) values(p_run_id,'frames','ms_generated_media_recorded',jsonb_build_object('project_id',budget.project_id,'moment_id',p_moment_id,'generated_media_id',p_generated_media_id,'revision_stamp',budget.revision_stamp));
  select * into existing from public.morpheuswire_production_generated_media where id=p_generated_media_id;
  return jsonb_build_object('generated_media',to_jsonb(existing),'current_revision_stamp',budget.revision_stamp,'replayed',false);
end; $$;
revoke all on function public.morpheuswire_commit_selected_moment(uuid,uuid,uuid,uuid,jsonb,text,jsonb,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_commit_selected_moment(uuid,uuid,uuid,uuid,jsonb,text,jsonb,uuid,uuid,bigint) to service_role;
commit;
