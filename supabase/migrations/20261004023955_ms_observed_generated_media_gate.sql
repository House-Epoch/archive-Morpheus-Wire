-- An accepted generated fact now requires the exact settled observer request
-- and output. Historical facts remain readable; only new inserts are gated.
begin;

create table public.morpheuswire_generated_observation_proofs (
  generated_media_id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  target_kind text not null check (target_kind in ('frame','clip')),
  target_id text not null,
  record jsonb not null,
  observer_attempt_id uuid not null unique,
  observation_reference jsonb not null,
  decision text not null check (decision='accept'),
  created_at timestamptz not null default clock_timestamp()
);
alter table public.morpheuswire_generated_observation_proofs enable row level security;
revoke all on public.morpheuswire_generated_observation_proofs from public,anon,authenticated,service_role;
grant select on public.morpheuswire_generated_observation_proofs to service_role;
create policy service_read on public.morpheuswire_generated_observation_proofs
  for select to service_role using (true);

create or replace function public.morpheuswire_preflight_generated_observation(
  p_run_id uuid,p_owner_user_id uuid,p_stage text,p_target_id text,p_revision_stamp jsonb,
  p_media_attempt_id uuid,p_observer_attempt_id uuid,p_media_maximum_micro_usd bigint,
  p_observer_maximum_micro_usd bigint,p_av_maximum_micro_usd bigint,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
  r public.morpheuswire_production_runs%rowtype;
  future_cost numeric; future_calls bigint;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id for update;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id;
  if b.id is null or b.owner_user_id is distinct from p_owner_user_id
    or r.project_id is distinct from b.project_id or r.owner_user_id is distinct from p_owner_user_id
    or r.status='closed' or b.state<>'authorized' or b.revision_stamp is distinct from p_revision_stamp
    then raise exception 'production_observer_revision_or_owner'; end if;
  if r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director'
    or p_stage is null or p_stage not in ('frames','clips') or coalesce(p_target_id,'')=''
    or p_media_attempt_id is null or p_observer_attempt_id is null
    or p_media_attempt_id=p_observer_attempt_id
    or p_media_maximum_micro_usd is null or p_media_maximum_micro_usd<0
    or p_observer_maximum_micro_usd is null or p_observer_maximum_micro_usd<=0
    or p_av_maximum_micro_usd is null or p_av_maximum_micro_usd<0
    or (p_stage='frames' and p_av_maximum_micro_usd<>0)
    or (p_stage='clips' and p_av_maximum_micro_usd=0)
    then raise exception 'production_observer_preflight_invalid'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(
    p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and status='running'
    and job_key=case when p_stage='frames' then 'frame_generation' else 'video_generation' end
    and payload#>>'{ms_director,run_id}'=p_run_id::text
    and payload#>>'{ms_director,mode}'='ms.director' and not cancel_requested;
  if not found then raise exception 'production_observer_claim_required'; end if;
  if p_stage='frames' then
    perform 1 from public.morpheuswire_production_director_moments
      where run_id=p_run_id and decision_reference->>'decision_id'=p_target_id
      and generated_media_id is null;
  else
    perform 1 from public.morpheuswire_production_clip_slots
      where run_id=p_run_id and clip_id=p_target_id and generated_media_id is null;
  end if;
  if not found then raise exception 'production_observer_target_unavailable'; end if;
  -- The current worker calls this only before a new media reservation. A
  -- published output is recovered from its immutable paid ID without a second
  -- preflight and never billed again by this function.
  perform 1 from public.morpheuswire_production_attempts where id=p_media_attempt_id;
  if found then raise exception 'production_observer_preflight_existing_media'; end if;
  perform 1 from public.morpheuswire_production_attempts where id=p_observer_attempt_id;
  if found then raise exception 'production_observer_preflight_existing_observer'; end if;
  future_cost:=p_media_maximum_micro_usd::numeric+p_observer_maximum_micro_usd+p_av_maximum_micro_usd;
  future_calls:=1+case when p_stage='clips' then 1 else 0 end;
  if b.committed_micro_usd::numeric+b.held_micro_usd+future_cost>
      (b.plan->>'authorized_micro_usd')::numeric
    or b.normal_committed_micro_usd::numeric+b.normal_held_micro_usd+future_cost>
      (b.plan->>'authorized_micro_usd')::numeric-public.morpheuswire_plan_repair_hold(b.plan)
    then raise exception 'production_observer_funding_required'; end if;
  if (b.counters->>'agent_call_cap')::bigint+future_calls>
      public.morpheuswire_plan_category_fuse(b.plan,'agent_call_cap')
    then raise exception 'production_observer_call_capacity_required'; end if;
  return jsonb_build_object('run_id',p_run_id,'stage',p_stage,'target_id',p_target_id,
    'revision_stamp',p_revision_stamp,'future_cost_micro_usd',future_cost,
    'future_agent_calls',future_calls,'affordable',true);
end; $$;
revoke all on function public.morpheuswire_preflight_generated_observation(
  uuid,uuid,text,text,jsonb,uuid,uuid,bigint,bigint,bigint,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_preflight_generated_observation(
  uuid,uuid,text,text,jsonb,uuid,uuid,bigint,bigint,bigint,uuid,uuid,bigint)
  to service_role;

create or replace function public.morpheuswire_require_generated_observation()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare r public.morpheuswire_production_runs%rowtype;
  proof public.morpheuswire_generated_observation_proofs%rowtype;
begin
  select * into r from public.morpheuswire_production_runs where run_id=new.run_id;
  if not found then raise exception 'generated_media_run_missing'; end if;
  if r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director' then return new; end if;
  select * into proof from public.morpheuswire_generated_observation_proofs
    where generated_media_id=new.id for share;
  if not found or proof.run_id is distinct from new.run_id
    or proof.target_kind is distinct from new.target_kind
    or proof.target_id is distinct from new.target_id
    or proof.record is distinct from new.record
    or proof.observer_attempt_id::text is distinct from new.record#>>'{provider_receipt,observer_attempt_id}'
    or proof.observation_reference is distinct from new.observation_reference
    or proof.decision<>'accept'
    then raise exception 'generated_media_observer_acceptance_required'; end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_require_generated_observation()
  from public,anon,authenticated,service_role;
create trigger mw_generated_media_observer_required
  before insert on public.morpheuswire_production_generated_media
  for each row execute function public.morpheuswire_require_generated_observation();

-- A worker must verify the current lane pointers, not merely count generated
-- IDs. Historical facts remain readable, but an active legacy pointer without
-- an accepted proof cannot be promoted to current machine completion.
create or replace function public.morpheuswire_observed_generated_progress(
  p_run_id uuid,p_owner_user_id uuid,p_stage text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
  r public.morpheuswire_production_runs%rowtype;
  total_count bigint; accepted_count bigint;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id;
  if b.id is null or b.owner_user_id is distinct from p_owner_user_id
    or r.owner_user_id is distinct from p_owner_user_id
    or r.project_id is distinct from b.project_id
    or r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director'
    or p_stage is null or p_stage not in ('frames','clips')
    then raise exception 'production_observer_progress_forbidden'; end if;
  with current_ids as (
    select generated_media_id as id,decision_reference->>'decision_id' as target_id,
      id as moment_id from public.morpheuswire_production_director_moments
      where p_stage='frames' and run_id=p_run_id and generated_media_id is not null
    union all
    select generated_media_id as id,clip_id as target_id,null::uuid as moment_id
      from public.morpheuswire_production_clip_slots
      where p_stage='clips' and run_id=p_run_id and generated_media_id is not null
  )
  select count(*),count(distinct g.id) filter (where proof.generated_media_id is not null)
    into total_count,accepted_count from current_ids current_row
    left join public.morpheuswire_production_generated_media g
      on g.id=current_row.id and g.run_id=p_run_id
        and g.target_kind=case when p_stage='frames' then 'frame' else 'clip' end
        and g.target_id=current_row.target_id
        and (p_stage='clips' or g.director_moment_id=current_row.moment_id)
    left join public.morpheuswire_generated_observation_proofs proof
      on proof.generated_media_id=g.id and proof.run_id=g.run_id
        and proof.target_kind=g.target_kind and proof.target_id=g.target_id
        and proof.record=g.record and proof.observation_reference=g.observation_reference
        and proof.observer_attempt_id::text=g.record#>>'{provider_receipt,observer_attempt_id}'
        and proof.decision='accept';
  return jsonb_build_object('total',total_count,'accepted',accepted_count);
end; $$;
revoke all on function public.morpheuswire_observed_generated_progress(uuid,uuid,text)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_observed_generated_progress(uuid,uuid,text)
  to service_role;

create or replace function public.morpheuswire_commit_observed_generated_media(
  p_run_id uuid,p_owner_user_id uuid,p_generated_media_id uuid,p_stage text,p_target_id text,
  p_moment_id uuid,p_expected_revision_stamp jsonb,p_board_revision text,
  p_predecessor_id uuid,p_record jsonb,p_proof jsonb,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
  observer public.morpheuswire_production_attempts%rowtype;
  av public.morpheuswire_production_attempts%rowtype;
  media public.morpheuswire_production_attempts%rowtype;
  director public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  request jsonb; observer_input jsonb; observation jsonb; task jsonb;
  evidence jsonb; av_report jsonb; av_request jsonb;
  sample jsonb; claim_ids jsonb; sample_ids text[]:='{}'; sample_times bigint[]:='{}';
  final_ids text[]:='{}'; duration_ms bigint; observer_id uuid;
  result jsonb; existing public.morpheuswire_production_generated_media%rowtype;
  accepted_proof public.morpheuswire_generated_observation_proofs%rowtype;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or b.owner_user_id is distinct from p_owner_user_id
    or b.state<>'authorized'
    then raise exception 'production_observer_revision_or_owner'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(
    p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and status='running'
    and job_key=case when p_stage='frames' then 'frame_generation' else 'video_generation' end
    and payload#>>'{ms_director,run_id}'=p_run_id::text
    and payload#>>'{ms_director,mode}'='ms.director' and not cancel_requested;
  if not found then raise exception 'production_observer_claim_required'; end if;
  select * into existing from public.morpheuswire_production_generated_media
    where id=p_generated_media_id;
  if found then
    if existing.run_id is distinct from p_run_id or existing.record is distinct from p_record
      or existing.target_kind is distinct from
        (case when p_stage='frames' then 'frame' when p_stage='clips' then 'clip' end)
      or existing.target_id is distinct from p_target_id
      then raise exception 'generated_media_identity_conflict'; end if;
    select * into accepted_proof from public.morpheuswire_generated_observation_proofs
      where generated_media_id=existing.id for share;
    if not found or accepted_proof.run_id is distinct from existing.run_id
      or accepted_proof.target_kind is distinct from existing.target_kind
      or accepted_proof.target_id is distinct from existing.target_id
      or accepted_proof.record is distinct from existing.record
      or accepted_proof.observation_reference is distinct from existing.observation_reference
      or accepted_proof.observer_attempt_id::text is distinct from
        existing.record#>>'{provider_receipt,observer_attempt_id}'
      or accepted_proof.decision<>'accept'
      then raise exception 'generated_media_observer_acceptance_required'; end if;
    return jsonb_build_object('generated_media',to_jsonb(existing),'replayed',true);
  end if;
  if b.revision_stamp is distinct from p_expected_revision_stamp
    then raise exception 'production_observer_revision_or_owner'; end if;
  if p_stage is null or p_stage not in ('frames','clips') or coalesce(p_target_id,'')=''
    or p_record->>'format' is distinct from 'morpheus.generated_media/v1'
    or p_record->>'target_id' is distinct from p_target_id
    or jsonb_typeof(p_record->'provider_receipt') is distinct from 'object'
    or jsonb_typeof(p_record->'observation') is distinct from 'object'
    or jsonb_typeof(p_proof) is distinct from 'object'
    or p_record->'machine_acceptance' is distinct from jsonb_build_object(
      'format','morpheus.machine_generated_acceptance/v1','decision','accept',
      'actor','machine','reviewer_user_id',null,'observation_id',
      p_record->'machine_acceptance'->>'observation_id')
    then raise exception 'generated_media_observer_proof_invalid'; end if;
  observer_id:=(p_record#>>'{provider_receipt,observer_attempt_id}')::uuid;
  if observer_id is distinct from (p_proof->>'observer_attempt_id')::uuid
    then raise exception 'generated_media_observer_identity_changed'; end if;
  select * into observer from public.morpheuswire_production_attempts
    where id=observer_id and run_id=p_run_id for share;
  if not found or observer.category<>'agent' or observer.target_id is distinct from p_target_id||':observer'
    or observer.revision_stamp is distinct from p_expected_revision_stamp
    or observer.status<>'complete' or observer.outcome<>'delivered'
    or observer.actual_micro_usd is null or observer.provider_request_id is null
    or observer.response_manifest is null or observer.terminal_receipt is null
    or observer.terminal_receipt->>'response_digest' is distinct from observer.response_manifest->>'sha256'
    or observer.artifact_id::text is distinct from p_record#>>'{observation,artifact_id}'
    or not exists(select 1 from public.morpheuswire_token_usage u where u.id=observer.id
      and u.usage_job_id=observer.usage_job_id and u.user_id=p_owner_user_id
      and u.project_id=b.project_id and u.metadata->>'production_attempt_id'=observer.id::text)
    then raise exception 'generated_media_settled_observer_required'; end if;
  request:=public.morpheuswire_automatic_document(b.project_id,observer.input_manifest,
    p_proof->>'observer_request_canonical','manifest');
  observer_input:=public.morpheuswire_automatic_document(b.project_id,request->'input_reference',
    p_proof->>'observer_input_canonical','manifest');
  observation:=public.morpheuswire_automatic_document(b.project_id,p_record->'observation',
    p_proof->>'observation_canonical','observation');
  if request->>'format' is distinct from 'morpheus.paid_observer/v1'
    or request->>'request_digest' is distinct from observer.request_digest
    or request->>'target_id' is distinct from observer.target_id
    or request->'revision_stamp' is distinct from observer.revision_stamp
    or observer_input->>'format' is distinct from 'morpheus.observer_input/v1'
    or observation->>'artifact_id' is distinct from p_record#>>'{artifact,artifact_id}'
    or observation->>'intent_id' is distinct from p_target_id
    or observation->>'observation_id' is distinct from p_record#>>'{machine_acceptance,observation_id}'
    or jsonb_typeof(observation->'differences') is distinct from 'array'
    or jsonb_typeof(observation->'uncertainties') is distinct from 'array'
    or jsonb_typeof(observation->'evidence') is distinct from 'array'
    or coalesce(observation->>'recommendation','') not in ('accept','review')
    or jsonb_typeof(observation->'observed_state') is distinct from 'object'
    or exists(select 1 from jsonb_array_elements(observation->'differences') d
      where d->>'severity'='blocking')
    then raise exception 'generated_media_observation_rejected'; end if;
  task:=(observer_input->>'task_json')::jsonb;
  if task->'director_input_reference' is distinct from p_record->'input'
    or task#>'{TARGET,artifact}' is distinct from p_record->'artifact'
    or task#>>'{TARGET,intent_id}' is distinct from p_target_id
    or task#>>'{TARGET,observation_id}' is distinct from observation->>'observation_id'
    or task#>>'{CALL,context_manifest,context_manifest_id}' is distinct from observation->>'context_manifest_id'
    or not exists(select 1 from jsonb_array_elements(observation->'evidence') e
      where e->>'artifact_id'=p_record#>>'{artifact,artifact_id}'
        or (p_stage='clips' and exists(select 1 from
          jsonb_array_elements(task#>'{EVIDENCE,samples}') s
          where s#>>'{artifact,artifact_id}'=e->>'artifact_id')))
    then raise exception 'generated_media_observer_input_mismatch'; end if;
  for sample in select value from jsonb_array_elements(observation->'evidence') loop
    if sample->>'artifact_id' is distinct from p_record#>>'{artifact,artifact_id}'
      and not exists(select 1 from jsonb_array_elements(task#>'{MEDIA,artifacts}') a
        where a->>'artifact_id'=sample->>'artifact_id')
      then raise exception 'generated_media_observer_evidence_unsupplied'; end if;
  end loop;
  for claim_ids in select value from jsonb_path_query(
    observation->'observed_state','$.**.evidence_artifact_ids') as value loop
    if jsonb_typeof(claim_ids) is distinct from 'array'
      or exists(select 1 from jsonb_array_elements_text(claim_ids) c
        where not exists(select 1 from jsonb_array_elements(observation->'evidence') e
          where e->>'artifact_id'=c.value))
      then raise exception 'generated_media_observed_state_evidence_unsupplied'; end if;
  end loop;
  select * into media from public.morpheuswire_production_attempts
    where id=(p_record#>>'{provider_receipt,media_attempt_id}')::uuid and run_id=p_run_id for share;
  if not found or media.category is distinct from (case when p_stage='frames' then 'image' else 'video' end)
    or media.target_id is distinct from p_target_id
    or media.status<>'complete' or media.outcome<>'delivered'
    or media.actual_micro_usd is null or media.provider_request_id is null
    or media.response_manifest is null
    or media.artifact_id::text is distinct from p_record#>>'{artifact,artifact_id}'
    or media.input_manifest is distinct from p_record->'request_reference'
    then raise exception 'generated_media_renderer_receipt_invalid'; end if;
  select * into director from public.morpheuswire_production_attempts
    where id=(p_record#>>'{provider_receipt,director_attempt_id}')::uuid and run_id=p_run_id for share;
  if not found or director.category<>'agent' or director.target_id is distinct from
      (case when p_stage='frames' then (task#>>'{SOURCE_CONTEXT,TARGET_FRAME,turn_id}')||':director'
      else p_target_id||':director' end)
    or director.status<>'complete' or director.outcome<>'delivered'
    or director.artifact_id::text is distinct from p_record#>>'{direction,artifact_id}'
    or director.provider_request_id is null or director.response_manifest is null
    then raise exception 'generated_media_director_receipt_invalid'; end if;
  select * into wallet from public.morpheuswire_media_item_charges
    where id=(media.media_wallet->>'item_charge_id')::uuid for share;
  if media.media_wallet is null or not found or wallet.status<>'settled'
    or wallet.user_id is distinct from p_owner_user_id or wallet.project_id is distinct from b.project_id
    or wallet.item_id is distinct from media.target_id or wallet.input_hash is distinct from media.request_digest
    or wallet.provider_request_id is distinct from media.provider_request_id
    or wallet.artifact_content_hash is distinct from p_record#>>'{artifact,sha256}'
    then raise exception 'generated_media_wallet_receipt_invalid'; end if;
  if p_stage='frames' then
    if p_moment_id is null or observation->>'modality'<>'still'
      or observation#>>'{observed_state,kind}' is distinct from 'frame'
      or observation->>'recommendation' is distinct from 'accept'
      or task#>>'{TARGET,selected_moment,decision_id}' is distinct from p_target_id
      or task#>'{TARGET,selected_moment,chronology_context}' is null
      or p_record->'video_samples_reference' is not null
      then raise exception 'generated_media_frame_observation_mismatch'; end if;
  else
    if p_moment_id is not null or observation->>'modality'<>'sampled_video'
      or observation#>>'{observed_state,kind}' is distinct from 'clip_ending'
      or observation->>'recommendation' is distinct from 'review'
      or jsonb_array_length(observation->'uncertainties')=0
      or p_record->'video_samples_reference' is null
      then raise exception 'generated_media_clip_observation_mismatch'; end if;
    evidence:=public.morpheuswire_automatic_document(b.project_id,p_record->'video_samples_reference',
      p_proof->>'evidence_canonical','manifest');
    if evidence->>'format'<>'morpheus.video_samples/v1'
      or evidence->'source' is distinct from p_record->'artifact'
      or evidence->>'clip_id' is distinct from p_target_id
      or evidence->'audio_inspected' is distinct from 'false'::jsonb
      or task->'observation_evidence_reference' is distinct from p_record->'video_samples_reference'
      or task#>'{EVIDENCE,av_observation}' is distinct from evidence->'av_observation'
      or jsonb_typeof(evidence->'samples') is distinct from 'array'
      or jsonb_array_length(evidence->'samples')<>3
      then raise exception 'generated_media_temporal_evidence_invalid'; end if;
    duration_ms:=(evidence#>>'{measured_media,duration_ms}')::bigint;
    if duration_ms is null or duration_ms<200
      then raise exception 'generated_media_temporal_evidence_invalid'; end if;
    for sample in select value from jsonb_array_elements(evidence->'samples') loop
      if jsonb_typeof(sample->'artifact') is distinct from 'object'
        or (sample->'artifact')-array['artifact_id','sha256','media_type','durable_uri']<>'{}'::jsonb
        then raise exception 'generated_media_sample_artifact_invalid'; end if;
      perform 1 from public.morpheuswire_project_assets asset
        where asset.id=(sample#>>'{artifact,artifact_id}')::uuid
          and asset.project_id=b.project_id and asset.asset_kind='ms_artifact'
          and asset.metadata->>'role'='video_sample'
          and asset.content_type='image/png' and asset.byte_size>0
          and asset.checksum_sha256=sample#>>'{artifact,sha256}'
          and sample#>>'{artifact,media_type}'=asset.content_type
          and sample#>>'{artifact,durable_uri}'='supabase://'||asset.storage_bucket||'/'||asset.storage_object_path;
      if not found then raise exception 'generated_media_sample_artifact_invalid'; end if;
      sample_ids:=array_append(sample_ids,sample#>>'{artifact,artifact_id}');
      sample_times:=array_append(sample_times,(sample->>'timestamp_ms')::bigint);
    end loop;
    if sample_times is distinct from array[0::bigint,duration_ms/2,duration_ms-200]
      or array_length(array(select distinct unnest(sample_ids)),1)<>3
      then raise exception 'generated_media_temporal_evidence_invalid'; end if;
    if exists(select 1 from jsonb_array_elements(observation->'evidence') e
      where (e->>'artifact_id'=p_record#>>'{artifact,artifact_id}'
        and e->>'timestamp_ms' is not null
        and (e->>'timestamp_ms')::bigint<>all(sample_times))
      or exists(select 1 from jsonb_array_elements(evidence->'samples') s
        where s#>>'{artifact,artifact_id}'=e->>'artifact_id'
          and e->>'timestamp_ms' is not null
          and (e->>'timestamp_ms')::bigint is distinct from (s->>'timestamp_ms')::bigint))
      then raise exception 'generated_media_temporal_citation_invalid'; end if;
    select coalesce(array_agg(value),'{}') into final_ids
      from jsonb_array_elements_text(observation#>'{observed_state,ending_evidence_artifact_ids}');
    if cardinality(final_ids)=0
      or not final_ids <@ array[sample_ids[3],p_record#>>'{artifact,artifact_id}']
      or exists(select 1 from unnest(final_ids) ending_id
        where not exists(select 1 from jsonb_array_elements(observation->'evidence') e
          where e->>'artifact_id'=ending_id
            and (ending_id<>p_record#>>'{artifact,artifact_id}'
              or (e->>'timestamp_ms')::bigint=sample_times[3])))
      then raise exception 'generated_media_ending_evidence_required'; end if;
    av_report:=public.morpheuswire_automatic_document(b.project_id,
      evidence#>'{av_observation,report_reference}',p_proof->>'av_report_canonical','observation');
    select * into av from public.morpheuswire_production_attempts
      where id=(evidence#>>'{av_observation,attempt_id}')::uuid and run_id=p_run_id for share;
    if not found or av.category<>'agent'
      or av.target_id is distinct from p_record#>>'{artifact,artifact_id}'||':av_audit'
      or av.status<>'complete' or av.outcome<>'delivered'
      or av.actual_micro_usd is null or av.provider_request_id is null
      or (av.artifact_id::text is distinct from evidence#>>'{av_observation,report_reference,artifact_id}'
        and not exists(select 1 from public.morpheuswire_av_report_normalizations n
          where n.attempt_id=av.id and n.run_id=p_run_id
            and n.original_reference->>'artifact_id'=av.artifact_id::text
            and n.report_reference=evidence#>'{av_observation,report_reference}'
            and n.response_reference=av.response_manifest))
      or av.response_manifest is null or av.terminal_receipt is null
      or av.terminal_receipt->>'response_digest' is distinct from av.response_manifest->>'sha256'
      or av_report->'source_reference' is distinct from p_record->'artifact'
      or av_report->'contract_warnings' is distinct from '[]'::jsonb
      or task#>'{EVIDENCE,full_av_report}' is distinct from av_report
      then raise exception 'generated_media_full_av_required'; end if;
    av_request:=public.morpheuswire_automatic_document(b.project_id,av.input_manifest,
      p_proof->>'av_request_canonical','manifest');
    if av_request->>'format' is distinct from 'ms.paid_av_observation/v2'
      or av_request->>'request_digest' is distinct from av.request_digest
      or av_request->>'request_profile_id' is distinct from 'gemini31_av_24fps_v1'
      or av_request->>'run_id' is distinct from p_run_id::text
      or av_request->>'owner_user_id' is distinct from p_owner_user_id::text
      or av_request->'source_reference' is distinct from p_record->'artifact'
      or av_report->>'request_digest' is distinct from av.request_digest
      or av_report->>'provider_request_id' is distinct from av.provider_request_id
      or av_report->'provider_response_reference' is distinct from av.response_manifest
      or av_report->'input_reference' is distinct from av_request->'input_reference'
      then raise exception 'generated_media_full_av_lineage_invalid'; end if;
    perform public.morpheuswire_require_clip_av_evidence(p_run_id,p_owner_user_id,
      p_record->'artifact',evidence||jsonb_build_object(
        'full_av_report',av_report,'full_av_report_canonical',p_proof->>'av_report_canonical'));
  end if;
  insert into public.morpheuswire_generated_observation_proofs
    (generated_media_id,run_id,target_kind,target_id,record,observer_attempt_id,observation_reference,decision)
  values(p_generated_media_id,p_run_id,case when p_stage='frames' then 'frame' else 'clip' end,
    p_target_id,p_record,observer_id,p_record->'observation','accept');
  if p_stage='frames' then
    result:=public.morpheuswire_commit_selected_moment(p_run_id,p_owner_user_id,p_moment_id,
      p_generated_media_id,p_expected_revision_stamp,p_board_revision,p_record,
      p_job_id,p_fence_token,p_fence_version);
  else
    result:=public.morpheuswire_commit_generated_media(p_run_id,p_owner_user_id,p_generated_media_id,
      'clip',p_target_id,p_expected_revision_stamp,p_board_revision,p_predecessor_id,p_record,
      p_job_id,p_fence_token,p_fence_version);
  end if;
  return result;
end; $$;
revoke all on function public.morpheuswire_commit_observed_generated_media(
  uuid,uuid,uuid,text,text,uuid,jsonb,text,uuid,jsonb,jsonb,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_commit_observed_generated_media(
  uuid,uuid,uuid,text,text,uuid,jsonb,text,uuid,jsonb,jsonb,uuid,uuid,bigint)
  to service_role;

commit;
