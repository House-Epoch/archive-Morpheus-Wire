-- Modern generated media uses the run budget as the single liability owner.
-- The observer and full AV commitments earmark future calls before a renderer
-- can be reserved. Legacy automatic_clear rows retain their existing path.
begin;

alter table public.morpheuswire_observer_commitments
  add column if not exists media_maximum_micro_usd bigint,
  add column if not exists request_reference jsonb,
  add column if not exists request_digest text,
  add column if not exists source_authority jsonb;

-- A modern run may grow its board, but it cannot switch to the retired
-- automatic-clear route after admission by a direct service-role UPDATE.
create function public.morpheuswire_guard_modern_run_context()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if old.context->>'format'='ms.director_runtime/v1'
    and old.context->>'mode'='ms.director'
    and not (old.context ? 'review_policy')
    and (new.context->>'format' is distinct from 'ms.director_runtime/v1'
      or new.context->>'mode' is distinct from 'ms.director'
      or new.context#>'{refs,executor_config}' is distinct from
        old.context#>'{refs,executor_config}'
      or new.context ? 'review_policy')
    then raise exception 'generated_av_modern_context_immutable'; end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_modern_run_context()
  from public,anon,authenticated,service_role;
create trigger generated_av_modern_run_context_guard
  before update of context on public.morpheuswire_production_runs
  for each row execute function public.morpheuswire_guard_modern_run_context();

create function public.morpheuswire_guard_modern_budget_identity()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare r public.morpheuswire_production_runs%rowtype;
begin
  select * into r from public.morpheuswire_production_runs where run_id=old.id;
  if not found or r.context->>'format'<>'ms.director_runtime/v1'
    or r.context->>'mode'<>'ms.director' or r.context ? 'review_policy' then return new; end if;
  if old.id is distinct from new.id or old.project_id is distinct from new.project_id
    or old.owner_user_id is distinct from new.owner_user_id
    or old.plan is distinct from new.plan
    or (old.revision_stamp) - 'board_revision'::text is distinct from
      (new.revision_stamp) - 'board_revision'::text
    then raise exception 'generated_av_budget_identity_immutable'; end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_modern_budget_identity()
  from public,anon,authenticated,service_role;
create trigger generated_av_modern_budget_identity_guard
  before update on public.morpheuswire_production_budgets
  for each row execute function public.morpheuswire_guard_modern_budget_identity();

-- Check conservation at commit because the existing reserve/settle RPCs edit
-- budget and attempt rows in opposite orders. Conservative surplus is safe.
create function public.morpheuswire_check_modern_budget_conservation()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare r public.morpheuswire_production_runs%rowtype;
  b public.morpheuswire_production_budgets%rowtype;
  check_run_id uuid;
  active_total numeric; active_normal numeric; settled_total numeric;
  settled_normal numeric; image_calls bigint; video_calls bigint;
  agent_calls bigint; video_ms numeric;
begin
  if tg_table_name='morpheuswire_production_budgets' then
    check_run_id:=new.id;
  elsif tg_op='DELETE' then
    check_run_id:=old.run_id;
  else
    check_run_id:=new.run_id;
  end if;
  select * into r from public.morpheuswire_production_runs where run_id=check_run_id;
  if not found or r.context->>'format'<>'ms.director_runtime/v1'
    or r.context->>'mode'<>'ms.director' or r.context ? 'review_policy' then return null; end if;
  select * into b from public.morpheuswire_production_budgets
    where id=check_run_id for update;
  select coalesce(sum(maximum_micro_usd) filter(where status in
      ('reserved','submitting','submitted','reconcile_required')),0),
    coalesce(sum(maximum_micro_usd) filter(where not repair and status in
      ('reserved','submitting','submitted','reconcile_required')),0),
    coalesce(sum(actual_micro_usd) filter(where status='complete'),0),
    coalesce(sum(actual_micro_usd) filter(where not repair and status='complete'),0),
    count(*) filter(where category='image' and status<>'canceled'),
    count(*) filter(where category='video' and status<>'canceled'),
    count(*) filter(where category='agent' and status<>'canceled'),
    coalesce(sum(case when status='complete' then actual_generated_ms
      else generated_ms end) filter(where category='video' and status<>'canceled'),0)
    into active_total,active_normal,settled_total,settled_normal,
      image_calls,video_calls,agent_calls,video_ms
    from public.morpheuswire_production_attempts where run_id=check_run_id;
  select active_total+coalesce(sum(maximum_micro_usd),0),
    active_normal+coalesce(sum(maximum_micro_usd) filter(where not repair),0),
    agent_calls+count(*) into active_total,active_normal,agent_calls
    from public.morpheuswire_observer_commitments
    where run_id=check_run_id and state='held';
  select active_total+coalesce(sum(maximum_micro_usd),0),
    active_normal+coalesce(sum(maximum_micro_usd) filter(where not repair),0),
    agent_calls+count(*) into active_total,active_normal,agent_calls
    from public.morpheuswire_av_commitments
    where run_id=check_run_id and state='held';
  if coalesce(b.counters->>'image_attempt_cap','') !~ '^[0-9]+$'
    or coalesce(b.counters->>'video_attempt_cap','') !~ '^[0-9]+$'
    or coalesce(b.counters->>'agent_call_cap','') !~ '^[0-9]+$'
    or coalesce(b.counters->>'generated_video_ms_cap','') !~ '^[0-9]+$'
    then raise exception 'generated_av_budget_conservation_failed'; end if;
  if b.held_micro_usd<active_total or b.normal_held_micro_usd<active_normal
    or b.committed_micro_usd<settled_total
    or b.normal_committed_micro_usd<settled_normal
    or (b.counters->>'image_attempt_cap')::bigint<image_calls
    or (b.counters->>'video_attempt_cap')::bigint<video_calls
    or (b.counters->>'agent_call_cap')::bigint<agent_calls
    or (b.counters->>'generated_video_ms_cap')::numeric<video_ms
    then raise exception 'generated_av_budget_conservation_failed'; end if;
  return null;
end; $$;
revoke all on function public.morpheuswire_check_modern_budget_conservation()
  from public,anon,authenticated,service_role;
create constraint trigger generated_av_budget_conservation
  after update on public.morpheuswire_production_budgets
  deferrable initially deferred for each row
  execute function public.morpheuswire_check_modern_budget_conservation();
create constraint trigger generated_av_attempt_conservation
  after insert or update or delete on public.morpheuswire_production_attempts
  deferrable initially deferred for each row
  execute function public.morpheuswire_check_modern_budget_conservation();
create constraint trigger generated_av_observer_conservation
  after insert or update or delete on public.morpheuswire_observer_commitments
  deferrable initially deferred for each row
  execute function public.morpheuswire_check_modern_budget_conservation();
create constraint trigger generated_av_full_audit_conservation
  after insert or update or delete on public.morpheuswire_av_commitments
  deferrable initially deferred for each row
  execute function public.morpheuswire_check_modern_budget_conservation();

-- Compiled video can contain a complete renderer projection over 16 MB. This
-- bound applies only to the exact execution manifest, never to general docs.
create function public.morpheuswire_exact_execution_document(
  p_project_id text,p_reference jsonb,p_canonical text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if p_canonical is null or octet_length(p_canonical)>32000000
    or jsonb_typeof(p_reference) is distinct from 'object'
    or p_reference-array['artifact_id','sha256','media_type','durable_uri']<>'{}'::jsonb
    or encode(sha256(convert_to(p_canonical,'UTF8')),'hex') is distinct from p_reference->>'sha256'
    then raise exception 'generated_execution_document_hash_mismatch'; end if;
  perform public.morpheuswire_assert_production_artifact(p_project_id,p_reference,'manifest');
  perform 1 from public.morpheuswire_project_assets
    where id=(p_reference->>'artifact_id')::uuid and project_id=p_project_id
      and metadata->>'namespace'='production' and byte_size=octet_length(p_canonical);
  if not found then raise exception 'generated_execution_document_unavailable'; end if;
  if jsonb_typeof(p_canonical::jsonb) is distinct from 'object'
    then raise exception 'generated_execution_document_invalid'; end if;
  return p_canonical::jsonb;
end; $$;
revoke all on function public.morpheuswire_exact_execution_document(text,jsonb,text)
  from public,anon,authenticated,service_role;

-- This reader verifies live project approval and the SQL-owned selected
-- decision against the bytes that will become the renderer's durable input.
-- It deliberately permits an already-purchased source for exact AV recovery;
-- the commitment writer separately requires an unused media identity.
create function public.morpheuswire_assert_modern_media_authority(
  p_run_id uuid,p_owner_user_id uuid,p_stage text,p_target_id text,
  p_director_attempt_id uuid,p_media_attempt_id uuid,p_request_reference jsonb,
  p_request_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,
  p_projection_canonical text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
  r public.morpheuswire_production_runs%rowtype;
  j public.morpheuswire_pipeline_jobs%rowtype;
  d public.morpheuswire_production_attempts%rowtype;
  v public.morpheuswire_production_video_decisions%rowtype;
  m public.morpheuswire_production_director_moments%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  request jsonb; authority jsonb; projection jsonb; renderer_bindings jsonb;
  chosen jsonb; ref jsonb; ids text[]:='{}';
  ref_ids text[]:='{}';
  selected_count integer:=0; reference_count integer:=0; gate_name text;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id for update;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id for share;
  if b.id is null or b.owner_user_id is distinct from p_owner_user_id
    or b.state<>'authorized' or r.owner_user_id is distinct from p_owner_user_id
    or r.project_id is distinct from b.project_id or r.status<>'ready'
    or r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director'
    or r.context ? 'review_policy'
    or (r.context->'revision_stamp') - 'board_revision'::text is distinct from
      (b.revision_stamp) - 'board_revision'::text
    then raise exception 'generated_av_modern_run_required'; end if;
  if p_stage is null or p_stage not in ('frames','clips') or coalesce(p_target_id,'')=''
    or p_director_attempt_id is null or p_media_attempt_id is null
    or p_director_attempt_id=p_media_attempt_id
    then raise exception 'generated_av_identity_invalid'; end if;
  gate_name:=case when p_stage='frames' then 'script' else 'timeline' end;
  if not pg_try_advisory_xact_lock(hashtextextended(b.project_id,0))
    then raise exception 'approval_authority_busy' using errcode='40001'; end if;
  perform 1 from public.user_projects where id=b.project_id
    and owner_user_id=p_owner_user_id for share;
  if not found then raise exception 'generated_av_owner_forbidden'; end if;
  select * into j from public.morpheuswire_pipeline_jobs where id=p_job_id for share nowait;
  if not found or j.project_id is distinct from b.project_id
    or j.owner_user_id is distinct from p_owner_user_id or j.status<>'running'
    or j.cancel_requested or j.job_key is distinct from
      (case when p_stage='frames' then 'frame_generation' else 'video_generation' end)
    or j.payload#>>'{ms_director,run_id}' is distinct from p_run_id::text
    or j.payload#>>'{ms_director,mode}' is distinct from 'ms.director'
    or j.payload#>'{ms_director,context_reference}' is distinct from r.context_reference
    or j.payload#>>'{ms_director,context_version}' is distinct from r.version::text
    or j.expected_authoring_revision is distinct from r.context->>'authoring_revision'
    then raise exception 'generated_av_job_forbidden'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(
    p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  perform 1 from public.morpheuswire_project_execution_fences
    where project_id=b.project_id and status='held' and owner_job_id=p_job_id
      and lease_token=p_fence_token and fence_version=p_fence_version
      and expires_at>clock_timestamp() for share nowait;
  if not found then raise exception 'generated_av_stale_fence'; end if;
  authority:=j.payload->'approval_authority';
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=b.project_id and gate=gate_name for share;
  if not found or authority->>'required_gate' is distinct from gate_name
    or authority->>'command_id' is distinct from binding.command_id::text
    or authority->>'revision' is distinct from binding.approval_revision::text
    then raise exception 'generated_av_approval_stale'; end if;
  perform public.morpheuswire_checkpoint_assert_source(
    b.project_id,p_owner_user_id,binding.source_assets,binding.source_context);
  perform public.morpheuswire_approval_validate_assets(b.project_id,binding.review_assets);
  perform public.morpheuswire_assert_native_publication(
    b.project_id,p_owner_user_id,binding.command_id,gate_name,
    binding.approval_revision,r.context->>'authoring_revision');
  request:=public.morpheuswire_exact_execution_document(
    b.project_id,p_request_reference,p_request_canonical);
  if coalesce(request->>'request_digest','') !~ '^[a-f0-9]{64}$'
    or (p_stage='frames' and (request->>'format' is distinct from 'ms.compiled-image/1.0.0'
       or request->'revision' is distinct from b.revision_stamp))
    or (p_stage='clips' and (coalesce(request->>'request_profile_id','')=''
       or request->>'format' is null or request->>'format' not in
      ('ms.compiled-video/2.0.0','ms.compiled-video/3.0.0',
       'ms.compiled-video/4.0.0','ms.compiled-video/5.0.0')
       or request->'branch_revision' is distinct from b.revision_stamp))
    then raise exception 'generated_av_execution_request_invalid'; end if;
  select * into d from public.morpheuswire_production_attempts
    where id=p_director_attempt_id and run_id=p_run_id for share;
  if not found or d.category<>'agent' or d.status<>'complete'
    or d.outcome<>'delivered'
    or d.revision_stamp is distinct from b.revision_stamp
    or d.provider_request_id is null or d.terminal_receipt is null
    or d.actual_micro_usd is null
    then raise exception 'generated_av_director_required'; end if;
  if p_stage='frames' then
    select * into m from public.morpheuswire_production_director_moments
      where run_id=p_run_id and decision_reference->>'decision_id'=p_target_id for share;
    if not found or m.turn_attempt_id is distinct from d.id
      or m.generated_media_id is not null
      or d.target_id is distinct from
        'turn_'||lpad(m.position::text,5,'0')||':director'
      or m.decision_reference#>>'{reference,artifact_id}' is distinct from d.artifact_id::text
      then raise exception 'generated_av_frame_decision_stale'; end if;
    return jsonb_build_object('stage',p_stage,'target_id',p_target_id,
      'director_attempt_id',d.id,'revision_stamp',b.revision_stamp,
      'request_reference',p_request_reference,'request_digest',request->>'request_digest',
      'approval_command_id',binding.command_id,'approval_revision',binding.approval_revision);
  end if;
  select * into v from public.morpheuswire_production_video_decisions
    where run_id=p_run_id and clip_id=p_target_id for share;
  if not found or v.turn_attempt_id is distinct from d.id
    or d.target_id is distinct from p_target_id||':director'
    or not exists(select 1 from public.morpheuswire_production_clip_slots s
      where s.run_id=p_run_id and s.clip_id=p_target_id
        and s.position=v.position and s.intent_sha256=v.intent_sha256)
    then raise exception 'generated_av_video_decision_stale'; end if;
  if v.id is distinct from extensions.uuid_generate_v5(
      p_run_id,'video-decision/v1:'||(v.decision_reference#>>'{reference,artifact_id}'))
    or (v.decision_reference->'source_output_reference' is null and
      (v.decision_reference#>>'{reference,artifact_id}' is distinct from d.artifact_id::text
       or v.decision_reference ? 'projection_reference'))
    or (v.decision_reference->'source_output_reference' is not null and
      (v.decision_reference#>>'{source_output_reference,artifact_id}'
        is distinct from d.artifact_id::text
       or v.decision_reference#>>'{reference,artifact_id}'=d.artifact_id::text
       or v.decision_reference->'projection_reference' is null))
    then raise exception 'generated_av_video_projection_lineage_invalid'; end if;
  perform public.morpheuswire_av_require_reference(
    v.decision_reference->'reference',b.project_id,'observation','application/json');
  if v.decision_reference ? 'projection_reference' then
    perform public.morpheuswire_av_require_reference(
      v.decision_reference->'source_output_reference',b.project_id,'observation','application/json');
    perform public.morpheuswire_av_require_reference(
      v.decision_reference->'projection_reference',b.project_id,'manifest','application/json');
    projection:=public.morpheuswire_automatic_document(
      b.project_id,v.decision_reference->'projection_reference',p_projection_canonical,'manifest');
    if projection-array['format','run_id','attempt_id','input_reference',
        'source_reference','projected_reference','changed_paths']<>'{}'::jsonb
      or projection->>'format' is distinct from 'ms.video_decision_projection/v1'
      or projection->>'run_id' is distinct from p_run_id::text
      or projection->>'attempt_id' is distinct from d.id::text
      or projection->'input_reference' is distinct from d.input_manifest
      or projection->'source_reference' is distinct from
        v.decision_reference->'source_output_reference'
      or projection->'projected_reference' is distinct from
        v.decision_reference->'reference'
      or jsonb_typeof(projection->'changed_paths') is distinct from 'array'
      or jsonb_array_length(projection->'changed_paths')<1
      or exists(select 1 from jsonb_array_elements_text(projection->'changed_paths') path
        where path not in ('/envelope/result/chr_ids','/envelope/result/transition'))
      then raise exception 'generated_av_video_projection_lineage_invalid'; end if;
  elsif p_projection_canonical is not null then
    raise exception 'generated_av_unexpected_projection_document';
  end if;
  if jsonb_typeof(request->'selected_frame_ids') is distinct from 'array'
    or jsonb_array_length(request->'selected_frame_ids')<1
    or jsonb_array_length(request->'selected_frame_ids')>10
    or jsonb_typeof(request->'references') is distinct from 'array'
    or jsonb_array_length(request->'references')<1
    then raise exception 'generated_av_selected_moments_invalid'; end if;
  for chosen in select value from jsonb_array_elements(v.selected_moments) loop
    selected_count:=selected_count+1;
    if chosen->>'decision_id' is null
      or chosen->>'decision_id'=any(ids)
      or chosen->>'decision_id' is distinct from
        request->'selected_frame_ids'->>(selected_count-1)
      or not exists(select 1 from public.morpheuswire_production_director_moments mm
        join public.morpheuswire_production_generated_media g
          on g.id=mm.generated_media_id and g.run_id=mm.run_id
        join public.morpheuswire_production_generated_media_current current_media
          on current_media.generated_media_id=g.id and current_media.run_id=g.run_id
            and current_media.target_kind='frame' and current_media.target_id=g.target_id
        join public.morpheuswire_generated_observation_proofs proof
          on proof.generated_media_id=g.id and proof.run_id=g.run_id
            and proof.decision='accept'
        join public.morpheuswire_project_assets asset
          on asset.id=(g.artifact_reference->>'artifact_id')::uuid
            and asset.project_id=b.project_id and asset.asset_kind='ms_artifact'
            and asset.metadata->>'role'='frame' and asset.byte_size between 1 and 7000000
            and asset.checksum_sha256=g.artifact_reference->>'sha256'
        where mm.id=(chosen->>'moment_id')::uuid and mm.run_id=p_run_id
          and mm.generated_media_id=(chosen->>'generated_media_id')::uuid
          and mm.decision_reference->>'decision_id'=chosen->>'decision_id'
          and g.target_kind='frame' and g.artifact_reference=chosen->'artifact_reference')
      then raise exception 'generated_av_selected_moments_stale'; end if;
    ids:=array_append(ids,chosen->>'decision_id');
  end loop;
  if selected_count<>jsonb_array_length(request->'selected_frame_ids')
    then raise exception 'generated_av_selected_moments_changed'; end if;
  for ref in select value from jsonb_array_elements(request->'references') loop
    reference_count:=reference_count+1;
    if ref->>'artifact_id' is null or ref->>'artifact_id'=any(ref_ids)
      or coalesce(ref->>'role','')='' or coalesce(ref->>'uri','')=''
      or (select count(*) from jsonb_array_elements(v.selected_moments) selected
        where selected->'artifact_reference'->>'artifact_id'=ref->>'artifact_id')<>1
      or not exists(select 1 from jsonb_array_elements(v.selected_moments) selected
      where selected->'artifact_reference'->>'artifact_id'=ref->>'artifact_id'
        and selected->'artifact_reference'->>'sha256'=ref->>'sha256'
        and selected->'artifact_reference'->>'media_type'=ref->>'media_type'
        and selected->'artifact_reference'->>'durable_uri'=ref->>'durable_uri')
      then raise exception 'generated_av_renderer_reference_stale'; end if;
    ref_ids:=array_append(ref_ids,ref->>'artifact_id');
  end loop;
  if reference_count<1 then raise exception 'generated_av_renderer_reference_missing'; end if;
  select jsonb_agg(jsonb_build_object(
      'entity_id',selected.moment->>'decision_id',
      'role',source.value->>'role',
      'asset_id',source.value->>'artifact_id',
      'checksum_sha256',source.value->>'sha256')
      order by source.ordinality) into renderer_bindings
    from jsonb_array_elements(request->'references') with ordinality source(value,ordinality)
    join lateral (select moment from jsonb_array_elements(v.selected_moments) moments(moment)
      where moment->'artifact_reference'->>'artifact_id'=source.value->>'artifact_id') selected on true;
  if jsonb_array_length(coalesce(renderer_bindings,'[]'::jsonb))<>reference_count
    then raise exception 'generated_av_renderer_reference_stale'; end if;
  return jsonb_build_object('stage',p_stage,'target_id',p_target_id,
    'video_decision_id',v.id,'director_attempt_id',d.id,
    'request_profile_id',request->>'request_profile_id',
    'renderer_input_bindings',renderer_bindings,
    'director_input_reference',v.input_reference,'revision_stamp',b.revision_stamp,
    'request_reference',p_request_reference,'request_digest',request->>'request_digest',
    'projection_reference',v.decision_reference->'projection_reference',
    'approval_command_id',binding.command_id,'approval_revision',binding.approval_revision);
end; $$;
revoke all on function public.morpheuswire_assert_modern_media_authority(
  uuid,uuid,text,text,uuid,uuid,jsonb,text,uuid,uuid,bigint,text)
  from public,anon,authenticated,service_role;

commit;

begin;

create function public.morpheuswire_ensure_generated_observation_commitment(
  p_run_id uuid,p_owner_user_id uuid,p_stage text,p_target_id text,
  p_director_attempt_id uuid,p_media_attempt_id uuid,p_observer_attempt_id uuid,
  p_revision_stamp jsonb,p_observer_tariff_snapshot jsonb,
  p_media_maximum_micro_usd bigint,p_repair boolean,p_observer_purpose text,
  p_request_reference jsonb,
  p_request_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,
  p_projection_canonical text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
  director public.morpheuswire_production_attempts%rowtype;
  c public.morpheuswire_observer_commitments%rowtype;
  av public.morpheuswire_av_commitments%rowtype;
  source jsonb; request jsonb; meter jsonb; names text[]:='{}';
  maximum bigint; av_maximum bigint; computed numeric; surcharge numeric;
  future_cost numeric; future_calls bigint;
begin
  -- The helper takes the same budget lock and project checkpoint lock used by
  -- the canonical authoring and purchase path.
  source:=public.morpheuswire_assert_modern_media_authority(
    p_run_id,p_owner_user_id,p_stage,p_target_id,p_director_attempt_id,
    p_media_attempt_id,p_request_reference,p_request_canonical,
    p_job_id,p_fence_token,p_fence_version,p_projection_canonical);
  select * into b from public.morpheuswire_production_budgets where id=p_run_id for update;
  select * into director from public.morpheuswire_production_attempts
    where id=p_director_attempt_id and run_id=p_run_id;
  if b.revision_stamp is distinct from p_revision_stamp
    or b.plan->>'format' is distinct from 'ms.spend_authorization/v1'
    or p_observer_attempt_id is null or p_observer_attempt_id=p_director_attempt_id
    or p_observer_attempt_id=p_media_attempt_id
    or p_observer_attempt_id is distinct from extensions.uuid_generate_v5(
      p_media_attempt_id,'generated-media-observer/v1')
    or p_media_maximum_micro_usd is null or p_media_maximum_micro_usd<=0
    or p_repair is null or p_repair
    or p_observer_purpose is null
    or p_observer_purpose not in ('normal','contract_repair','semantic_replan')
    or (p_observer_purpose<>'normal' and not p_repair)
    then raise exception 'generated_av_commitment_invalid'; end if;
  request:=p_request_canonical::jsonb;
  if p_stage='clips' then
    if p_media_attempt_id is distinct from extensions.uuid_generate_v5(
      (source->>'video_decision_id')::uuid,'video-render/v1')
      then raise exception 'generated_av_media_identity_changed'; end if;
    perform 1 from public.morpheuswire_production_clip_slots
      where run_id=p_run_id and clip_id=p_target_id and generated_media_id is null;
  else
    if p_media_attempt_id is distinct from extensions.uuid_generate_v5(
      p_target_id::uuid,'frame-render/v1')
      then raise exception 'generated_av_media_identity_changed'; end if;
    perform 1 from public.morpheuswire_production_director_moments
      where run_id=p_run_id and decision_reference->>'decision_id'=p_target_id
        and generated_media_id is null;
  end if;
  if not found then raise exception 'generated_av_target_already_accepted'; end if;
  if exists(select 1 from public.morpheuswire_production_attempts
    where id=p_observer_attempt_id)
    then raise exception 'generated_av_observer_already_reserved'; end if;
  select * into c from public.morpheuswire_observer_commitments
    where observer_attempt_id=p_observer_attempt_id and state<>'canceled' for update;
  if found then
    if c.run_id is distinct from p_run_id or c.owner_user_id is distinct from p_owner_user_id
      or c.project_id is distinct from b.project_id or c.stage is distinct from p_stage
      or c.target_id is distinct from p_target_id
      or c.director_attempt_id is distinct from p_director_attempt_id
      or c.media_attempt_id is distinct from p_media_attempt_id
      or c.revision_stamp is distinct from p_revision_stamp
      or c.tariff_snapshot is distinct from p_observer_tariff_snapshot
      or c.media_maximum_micro_usd is distinct from p_media_maximum_micro_usd
      or c.request_reference is distinct from p_request_reference
      or c.request_digest is distinct from request->>'request_digest'
      or c.source_authority is distinct from source
      or c.repair is distinct from p_repair
      or c.purpose is distinct from p_observer_purpose
      or c.state<>'held'
      then raise exception 'generated_av_commitment_conflict'; end if;
    if p_stage='clips' then
      perform 1 from public.morpheuswire_av_commitments
        where media_attempt_id=p_media_attempt_id and run_id=p_run_id
          and observer_commitment_id=c.id and revision_stamp=p_revision_stamp
          and repair=p_repair and maximum_micro_usd=5800000 and state='held';
      if not found then raise exception 'generated_av_full_audit_commitment_missing'; end if;
    end if;
    return to_jsonb(c);
  end if;
  if exists(select 1 from public.morpheuswire_production_attempts
    where id=p_media_attempt_id)
    or exists(select 1 from public.morpheuswire_observer_commitments
      where media_attempt_id=p_media_attempt_id and state<>'canceled')
    or exists(select 1 from public.morpheuswire_av_commitments
      where media_attempt_id=p_media_attempt_id)
    then raise exception 'generated_av_existing_media_requires_recovery'; end if;
  if jsonb_typeof(p_observer_tariff_snapshot) is distinct from 'object'
    or p_observer_tariff_snapshot->>'provider' is distinct from 'xai'
    or p_observer_tariff_snapshot->>'operation' is distinct from 'responses'
    or coalesce(p_observer_tariff_snapshot->>'model','')=''
    or p_observer_tariff_snapshot->>'revision' is distinct from b.plan->>'tariff_revision'
    or jsonb_typeof(p_observer_tariff_snapshot->'meters') is distinct from 'array'
    or jsonb_array_length(p_observer_tariff_snapshot->'meters')<>2
    or coalesce(p_observer_tariff_snapshot->>'maximum_micro_usd','') !~ '^[0-9]+$'
    then raise exception 'generated_av_observer_tariff_invalid'; end if;
  maximum:=(p_observer_tariff_snapshot->>'maximum_micro_usd')::bigint;
  if maximum<=0
    or jsonb_typeof(p_observer_tariff_snapshot->'fees_and_taxes_included') is distinct from 'boolean'
    or (p_observer_tariff_snapshot->>'fees_and_taxes_included'='false'
      and p_observer_tariff_snapshot->>'additional_max_micro_usd' is null)
    or coalesce(p_observer_tariff_snapshot->>'fixed_micro_usd','') !~ '^[0-9]+$'
    or coalesce(p_observer_tariff_snapshot->>'surcharge_basis_points','') !~ '^[0-9]+$'
    or coalesce(p_observer_tariff_snapshot->>'additional_max_micro_usd','0') !~ '^[0-9]+$'
    then raise exception 'generated_av_observer_tariff_invalid'; end if;
  computed:=(p_observer_tariff_snapshot->>'fixed_micro_usd')::numeric;
  for meter in select value from jsonb_array_elements(p_observer_tariff_snapshot->'meters') loop
    if meter->>'name' is null or meter->>'name' not in ('input_tokens','output_tokens')
      or meter->>'name'=any(names)
      or coalesce(meter->>'maximum_quantity','') !~ '^[1-9][0-9]*$'
      or coalesce(meter->>'micro_usd_per_unit','') !~ '^[0-9]+$'
      or coalesce(meter->>'units_per_price','') !~ '^[1-9][0-9]*$'
      then raise exception 'generated_av_observer_tariff_invalid'; end if;
    names:=array_append(names,meter->>'name');
    computed:=computed+ceil((meter->>'maximum_quantity')::numeric*
      (meter->>'micro_usd_per_unit')::numeric/(meter->>'units_per_price')::numeric);
  end loop;
  if not ('input_tokens'=any(names) and 'output_tokens'=any(names))
    then raise exception 'generated_av_observer_tariff_invalid'; end if;
  surcharge:=ceil(computed*(p_observer_tariff_snapshot->>'surcharge_basis_points')::numeric/10000);
  computed:=computed+surcharge+coalesce((p_observer_tariff_snapshot->>'additional_max_micro_usd')::numeric,0);
  if computed<>maximum then raise exception 'generated_av_observer_tariff_invalid'; end if;
  av_maximum:=case when p_stage='clips' then 5800000 else 0 end;
  future_cost:=p_media_maximum_micro_usd::numeric+maximum+av_maximum;
  future_calls:=1+case when p_stage='clips' then 1 else 0 end;
  if b.committed_micro_usd::numeric+b.held_micro_usd+future_cost>
      (b.plan->>'authorized_micro_usd')::numeric
    or b.normal_committed_micro_usd::numeric+b.normal_held_micro_usd+
      (case when p_repair then 0 else future_cost end)>
      (b.plan->>'authorized_micro_usd')::numeric-public.morpheuswire_plan_repair_hold(b.plan)
    then raise exception 'production_observer_funding_required'; end if;
  if (b.counters->>'agent_call_cap')::bigint+future_calls>
      public.morpheuswire_plan_category_fuse(b.plan,'agent_call_cap')
    then raise exception 'production_observer_call_capacity_required'; end if;
  insert into public.morpheuswire_observer_commitments(
    run_id,owner_user_id,project_id,stage,target_id,director_attempt_id,
    media_attempt_id,observer_attempt_id,revision_stamp,tariff_snapshot,
    maximum_micro_usd,repair,purpose,director_repair,director_purpose,state,
    creation_job_id,creation_fence_token,creation_fence_version,
    media_maximum_micro_usd,request_reference,request_digest,source_authority)
  values(p_run_id,p_owner_user_id,b.project_id,p_stage,p_target_id,p_director_attempt_id,
    p_media_attempt_id,p_observer_attempt_id,p_revision_stamp,p_observer_tariff_snapshot,
    maximum,p_repair,p_observer_purpose,director.repair,director.purpose,'held',
    p_job_id,p_fence_token,p_fence_version,p_media_maximum_micro_usd,
    p_request_reference,request->>'request_digest',source)
  returning * into c;
  if p_stage='clips' then
    insert into public.morpheuswire_av_commitments(
      media_attempt_id,run_id,observer_commitment_id,revision_stamp,
      repair,maximum_micro_usd,state)
    values(p_media_attempt_id,p_run_id,c.id,p_revision_stamp,p_repair,5800000,'held')
    returning * into av;
  end if;
  update public.morpheuswire_production_budgets set
    held_micro_usd=held_micro_usd+maximum+av_maximum,
    normal_held_micro_usd=normal_held_micro_usd+case when p_repair then 0 else maximum+av_maximum end,
    counters=jsonb_set(counters,'{agent_call_cap}',
      to_jsonb((counters->>'agent_call_cap')::bigint+future_calls)),
    updated_at=now() where id=p_run_id;
  return to_jsonb(c);
end; $$;
revoke all on function public.morpheuswire_ensure_generated_observation_commitment(
  uuid,uuid,text,text,uuid,uuid,uuid,jsonb,jsonb,bigint,boolean,text,jsonb,text,uuid,uuid,bigint,text)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_ensure_generated_observation_commitment(
  uuid,uuid,text,text,uuid,uuid,uuid,jsonb,jsonb,bigint,boolean,text,jsonb,text,uuid,uuid,bigint,text)
  to service_role;

-- Every route into the production attempts table must present the same
-- earmark. The input manifest arrives as a follow-up UPDATE in the legacy
-- reservation RPC, so compare it there and again at submission.
create function public.morpheuswire_guard_generated_commitment()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare r public.morpheuswire_production_runs%rowtype;
  c public.morpheuswire_observer_commitments%rowtype;
  av public.morpheuswire_av_commitments%rowtype;
  stage_name text;
begin
  if tg_op='UPDATE' and old.category in ('image','video')
    and (old.run_id is distinct from new.run_id
    or old.id is distinct from new.id or old.category is distinct from new.category
    or old.target_id is distinct from new.target_id
    or old.request_digest is distinct from new.request_digest
    or old.tariff_snapshot is distinct from new.tariff_snapshot
    or old.revision_stamp is distinct from new.revision_stamp
    or old.maximum_micro_usd is distinct from new.maximum_micro_usd
    or old.repair is distinct from new.repair
    or (old.input_manifest is not null
      and old.input_manifest is distinct from new.input_manifest)
    or (old.status='complete' and (
      old.status is distinct from new.status
      or old.provider_request_id is distinct from new.provider_request_id
      or old.receipt is distinct from new.receipt
      or old.response_manifest is distinct from new.response_manifest
      or old.terminal_receipt is distinct from new.terminal_receipt
      or old.artifact_id is distinct from new.artifact_id
      or old.actual_micro_usd is distinct from new.actual_micro_usd
      or old.outcome is distinct from new.outcome
      or old.media_wallet is distinct from new.media_wallet)))
    then raise exception 'generated_media_paid_identity_immutable'; end if;
  if new.category not in ('image','video') then return new; end if;
  select * into r from public.morpheuswire_production_runs where run_id=new.run_id;
  if not found or r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director' then return new; end if;
  if r.context ? 'review_policy' then return new; end if;
  if tg_op='INSERT' and new.status<>'reserved'
    then raise exception 'generated_media_state_transition_invalid'; end if;
  if tg_op='UPDATE' and old.status is distinct from new.status and not (
       (old.status='reserved' and new.status in ('submitting','canceled'))
    or (old.status='submitting' and new.status in ('submitted','reconcile_required'))
    or (old.status='reconcile_required' and new.status='submitted')
    or (old.status='submitted' and new.status='complete'))
    then raise exception 'generated_media_state_transition_invalid'; end if;
  if tg_op='UPDATE' and old.status not in ('reserved','submitting')
    and new.status not in ('reserved','submitting') then return new; end if;
  stage_name:=case when new.category='image' then 'frames' else 'clips' end;
  select * into c from public.morpheuswire_observer_commitments
    where media_attempt_id=new.id and run_id=new.run_id
      and stage=stage_name and target_id=new.target_id and state='held' for share;
  if not found or c.revision_stamp is distinct from new.revision_stamp
    or c.repair is distinct from new.repair
    or c.request_digest is distinct from new.request_digest
    or c.media_maximum_micro_usd is distinct from new.maximum_micro_usd
    or (new.input_manifest is not null and c.request_reference is distinct from new.input_manifest)
    then raise exception 'generated_observation_commitment_required'; end if;
  if new.category='video' then
    select * into av from public.morpheuswire_av_commitments
      where media_attempt_id=new.id and run_id=new.run_id
        and observer_commitment_id=c.id and state='held' for share;
    if not found or av.revision_stamp is distinct from new.revision_stamp
      or av.repair is distinct from new.repair or av.maximum_micro_usd<>5800000
      then raise exception 'generated_full_av_commitment_required'; end if;
  end if;
  if tg_op='UPDATE' and old.status='reserved' and new.status='submitting'
    and new.input_manifest is distinct from c.request_reference
    then raise exception 'generated_execution_request_changed'; end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_generated_commitment()
  from public,anon,authenticated,service_role;
create trigger generated_commitment_media_guard
  before insert or update on public.morpheuswire_production_attempts
  for each row execute function public.morpheuswire_guard_generated_commitment();

commit;

begin;

-- Freeze exact already-purchased sources at installation. The snapshot only
-- selects compatibility eligibility; original attempt/wallet rows remain the
-- authoritative paid lineage and are rechecked on each reservation.
create table public.morpheuswire_generated_av_recovery_sources (
  source_attempt_id uuid primary key references public.morpheuswire_production_attempts(id),
  run_id uuid not null,
  request_digest text not null,
  provider_request_id text not null,
  artifact_id uuid not null,
  item_charge_id uuid not null,
  terminal_receipt jsonb not null
);
insert into public.morpheuswire_generated_av_recovery_sources(
  source_attempt_id,run_id,request_digest,provider_request_id,artifact_id,
  item_charge_id,terminal_receipt)
select a.id,a.run_id,a.request_digest,a.provider_request_id,a.artifact_id,
  w.id,a.terminal_receipt
from public.morpheuswire_production_attempts a
join public.morpheuswire_production_runs r on r.run_id=a.run_id
join public.morpheuswire_media_item_charges w
  on w.id=(a.media_wallet->>'item_charge_id')::uuid
where a.category='video' and a.status='complete' and a.outcome='delivered'
  and a.provider_request_id is not null and a.artifact_id is not null
  and a.terminal_receipt is not null and w.status='settled'
  and w.provider_request_id=a.provider_request_id
  and r.context->>'format'='ms.director_runtime/v1'
  and r.context->>'mode'='ms.director' and not (r.context ? 'review_policy')
  and not exists(select 1 from public.morpheuswire_av_commitments c
    where c.media_attempt_id=a.id);
alter table public.morpheuswire_generated_av_recovery_sources enable row level security;
revoke all on public.morpheuswire_generated_av_recovery_sources
  from public,anon,authenticated,service_role;
grant select on public.morpheuswire_generated_av_recovery_sources to service_role;
create policy generated_av_recovery_read on public.morpheuswire_generated_av_recovery_sources
  for select to service_role using(true);

alter table public.morpheuswire_av_observation_authorizations
  add column if not exists request_manifest_reference jsonb;

-- A modern AV authorization is usable only with this verified reservation
-- receipt. Legacy service-role INSERT permission cannot mint one directly.
create table public.morpheuswire_generated_av_reservation_receipts (
  attempt_id uuid primary key references public.morpheuswire_production_attempts(id),
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  source_attempt_id uuid not null references public.morpheuswire_production_attempts(id),
  approval_reference jsonb not null,
  approval jsonb not null,
  request_manifest_reference jsonb not null,
  request_digest text not null,
  lineage_case text not null check(lineage_case in ('committed','historical_paid_recovery')),
  created_at timestamptz not null default clock_timestamp()
);
alter table public.morpheuswire_generated_av_reservation_receipts enable row level security;
revoke all on public.morpheuswire_generated_av_reservation_receipts
  from public,anon,authenticated,service_role;
grant select on public.morpheuswire_generated_av_reservation_receipts to service_role;
create policy generated_av_reservation_receipts_read
  on public.morpheuswire_generated_av_reservation_receipts
  for select to service_role using(true);

create function public.morpheuswire_guard_modern_av_authorization_insert()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare receipt public.morpheuswire_generated_av_reservation_receipts%rowtype;
begin
  if new.approval->>'format'<>'ms.generated_media_av_authorization/v1'
    then return new; end if;
  select * into receipt from public.morpheuswire_generated_av_reservation_receipts
    where attempt_id=new.attempt_id and run_id=new.run_id for share;
  if not found or receipt.approval is distinct from new.approval
    or receipt.approval_reference is distinct from new.approval_reference
    or receipt.request_manifest_reference is distinct from new.request_manifest_reference
    or receipt.lineage_case is distinct from new.approval->>'lineage_case'
    then raise exception 'generated_av_verified_reservation_required'; end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_modern_av_authorization_insert()
  from public,anon,authenticated,service_role;
create trigger generated_av_authorization_insert_guard
  before insert on public.morpheuswire_av_observation_authorizations
  for each row execute function public.morpheuswire_guard_modern_av_authorization_insert();

create unique index mw_modern_av_source_once
  on public.morpheuswire_av_observation_authorizations
  (run_id,request_profile_id,(approval#>>'{source_reference,artifact_id}'),
   (approval#>>'{request_reference,artifact_id}'),
   coalesce(predecessor_attempt_id,'00000000-0000-0000-0000-000000000000'::uuid))
  where approval->>'format'='ms.generated_media_av_authorization/v1';

create function public.morpheuswire_reserve_generated_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_target_id text,
  p_request_digest text,p_tariff_snapshot jsonb,p_revision_stamp jsonb,
  p_input_manifest jsonb,p_input_canonical text,p_usage_job_id uuid,p_approval_reference jsonb,
  p_approval_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
  r public.morpheuswire_production_runs%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  source public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  decision public.morpheuswire_production_video_decisions%rowtype;
  commitment public.morpheuswire_observer_commitments%rowtype;
  av public.morpheuswire_av_commitments%rowtype;
  previous public.morpheuswire_av_observation_authorizations%rowtype;
  parent public.morpheuswire_production_attempts%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  reservation public.morpheuswire_generated_av_reservation_receipts%rowtype;
  approval_document jsonb; av_request jsonb; tariff jsonb; projection jsonb;
  expected_images jsonb; request_images jsonb;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  retry_parent uuid; recovery boolean; purpose_name text:='normal';
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id for update;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id for share;
  if b.id is null or b.owner_user_id is distinct from p_owner_user_id
    or b.state<>'authorized' or r.project_id is distinct from b.project_id
    or r.owner_user_id is distinct from p_owner_user_id or r.status<>'ready'
    or r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director'
    or r.context ? 'review_policy'
    or b.revision_stamp is distinct from p_revision_stamp
    or b.plan->>'format' is distinct from 'ms.spend_authorization/v1'
    then raise exception 'generated_av_modern_run_required'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(b.project_id,0))
    then raise exception 'approval_authority_busy' using errcode='40001'; end if;
  perform 1 from public.user_projects where id=b.project_id
    and owner_user_id=p_owner_user_id for share;
  if not found then raise exception 'generated_av_owner_forbidden'; end if;
  select * into job from public.morpheuswire_pipeline_jobs where id=p_job_id for share nowait;
  if not found or job.project_id is distinct from b.project_id
    or job.owner_user_id is distinct from p_owner_user_id
    or job.job_key<>'video_generation' or job.status<>'running'
    or job.cancel_requested or job.payload#>>'{ms_director,run_id}' is distinct from p_run_id::text
    or job.payload#>>'{ms_director,mode}' is distinct from 'ms.director'
    then raise exception 'generated_av_job_forbidden'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(
    p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  perform 1 from public.morpheuswire_project_execution_fences
    where project_id=b.project_id and status='held' and owner_job_id=p_job_id
      and lease_token=p_fence_token and fence_version=p_fence_version
      and expires_at>clock_timestamp() for share nowait;
  if not found then raise exception 'generated_av_stale_fence'; end if;
  approval_document:=public.morpheuswire_automatic_document(
    b.project_id,p_approval_reference,p_approval_canonical,'manifest');
  if approval_document-array['format','project_id','owner_user_id','run_id','media_attempt_id',
       'video_decision_id','source_reference','request_reference','director_input_reference',
       'request_profile_ids','actor','reviewer_user_id','automatic_acceptance',
       'evidence_sha256','evidence_reference','revision_stamp','recorded_at','lineage_case',
       'decision_projection_canonical']
       <> '{}'::jsonb
    or approval_document->>'format' is distinct from 'ms.generated_media_av_authorization/v1'
    or approval_document->>'project_id' is distinct from b.project_id
    or approval_document->>'owner_user_id' is distinct from p_owner_user_id::text
    or approval_document->>'run_id' is distinct from p_run_id::text
    or approval_document->'revision_stamp' is distinct from p_revision_stamp
    or approval_document->'request_profile_ids' is distinct from '["gemini31_av_24fps_v1"]'::jsonb
    or approval_document->>'actor' is distinct from 'machine'
    or approval_document->'reviewer_user_id' is distinct from 'null'::jsonb
    or approval_document->'automatic_acceptance' is distinct from 'false'::jsonb
    or approval_document->>'evidence_sha256' is distinct from
      'dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8'
    or approval_document->>'lineage_case' is null
    or approval_document->>'lineage_case' not in ('committed','historical_paid_recovery')
    or coalesce(approval_document->>'recorded_at','')=''
    then raise exception 'generated_av_authorization_invalid'; end if;
  perform public.morpheuswire_av_require_reference(
    approval_document->'source_reference',b.project_id,'clip','video/mp4');
  perform public.morpheuswire_av_require_reference(
    approval_document->'request_reference',b.project_id,'manifest','application/json');
  perform public.morpheuswire_av_require_reference(
    approval_document->'director_input_reference',b.project_id,'manifest','application/json');
  perform public.morpheuswire_av_require_reference(
    approval_document->'evidence_reference',b.project_id,'manifest','application/json');
  if approval_document#>>'{evidence_reference,sha256}' is distinct from approval_document->>'evidence_sha256'
    or p_target_id is distinct from
      (approval_document#>>'{source_reference,artifact_id}')||':av_audit'
    then raise exception 'generated_av_exact_source_required'; end if;
  tariff:=jsonb_build_object(
    'provider','replicate','model','google/gemini-3.1-pro','operation','av_observation',
    'meters','[{"name":"input_tokens","micro_usd_per_unit":4,"units_per_price":1,"maximum_quantity":1048576},
      {"name":"output_tokens","micro_usd_per_unit":18,"units_per_price":1,"maximum_quantity":65536}]'::jsonb,
    'additional_max_micro_usd',426048,'revision',b.plan->>'tariff_revision',
    'recorded_at',p_tariff_snapshot->>'recorded_at','fixed_micro_usd',0,
    'surcharge_basis_points',0,'fees_and_taxes_included',false,
    'maximum_micro_usd',5800000);
  if p_tariff_snapshot is distinct from tariff
    or coalesce(p_tariff_snapshot->>'recorded_at','')=''
    then raise exception 'generated_av_finite_tariff_required'; end if;
  av_request:=public.morpheuswire_automatic_document(
    b.project_id,p_input_manifest,p_input_canonical,'manifest');
  if av_request->>'format' is distinct from 'ms.paid_av_observation/v2'
    or av_request->>'project_id' is distinct from b.project_id
    or av_request->>'owner_user_id' is distinct from p_owner_user_id::text
    or av_request->>'run_id' is distinct from p_run_id::text
    or av_request->>'request_profile_id' is distinct from 'gemini31_av_24fps_v1'
    or av_request->>'request_digest' is distinct from p_request_digest
    or av_request->'tariff_snapshot' is distinct from p_tariff_snapshot
    or av_request->'revision_stamp' is distinct from p_revision_stamp
    or av_request->'approval_reference' is distinct from p_approval_reference
    or av_request->'source_reference' is distinct from approval_document->'source_reference'
    or av_request->'automatic_acceptance' is distinct from 'false'::jsonb
    or av_request#>'{source_evidence,source_reference}' is distinct from
      approval_document->'source_reference'
    or jsonb_typeof(av_request->'media_urls') is distinct from 'array'
    or jsonb_array_length(av_request->'media_urls')<1
    or jsonb_array_length(av_request->'media_urls')>11
    or av_request#>'{media_urls,0,reference}' is distinct from
      approval_document->'source_reference'
    then raise exception 'generated_av_request_invalid'; end if;
  select * into source from public.morpheuswire_production_attempts
    where id=(approval_document->>'media_attempt_id')::uuid and run_id=p_run_id for share;
  if not found or source.category<>'video' or source.status<>'complete'
    or source.outcome<>'delivered' or source.target_id is null
    or source.artifact_id::text is distinct from
       approval_document#>>'{source_reference,artifact_id}'
    or source.input_manifest is distinct from approval_document->'request_reference'
    or source.revision_stamp is distinct from p_revision_stamp
    or source.actual_micro_usd is null or source.provider_request_id is null
    or source.response_manifest is null or source.terminal_receipt is null
    or source.media_wallet is null
    then raise exception 'generated_av_paid_source_required'; end if;
  if p_attempt_id is distinct from extensions.uuid_generate_v5(
    p_run_id,'production-av:'||source.artifact_id::text||':'||
      (approval_document#>>'{request_reference,artifact_id}'))
    and not exists(select 1 from public.morpheuswire_av_observation_authorizations g
      join public.morpheuswire_production_attempts a on a.id=g.attempt_id
      where g.run_id=p_run_id and g.approval->'source_reference'=approval_document->'source_reference'
        and g.approval->'request_reference'=approval_document->'request_reference'
        and extensions.uuid_generate_v5(a.id,'av-input-repair/v1')=p_attempt_id)
    then raise exception 'generated_av_attempt_identity_changed'; end if;
  select * into wallet from public.morpheuswire_media_item_charges
    where id=(source.media_wallet->>'item_charge_id')::uuid for share;
  if not found or wallet.status<>'settled' or wallet.project_id is distinct from b.project_id
    or wallet.user_id is distinct from p_owner_user_id
    or wallet.provider_request_id is distinct from source.provider_request_id
    or wallet.actual_cost_usd*1000000 is distinct from source.actual_micro_usd::numeric
    then raise exception 'generated_av_paid_wallet_required'; end if;
  select * into decision from public.morpheuswire_production_video_decisions
    where id=(approval_document->>'video_decision_id')::uuid and run_id=p_run_id
      and clip_id=source.target_id for share;
  if not found or decision.input_reference is distinct from
      approval_document->'director_input_reference'
    or source.id is distinct from extensions.uuid_generate_v5(decision.id,'video-render/v1')
    or not exists(select 1 from public.morpheuswire_production_clip_slots slot
      where slot.run_id=p_run_id and slot.clip_id=source.target_id
        and slot.generated_media_id is null)
    then raise exception 'generated_av_video_decision_required'; end if;
  if decision.decision_reference ? 'projection_reference' then
    if jsonb_typeof(approval_document->'decision_projection_canonical') is distinct from 'string'
      then raise exception 'generated_av_video_projection_lineage_invalid'; end if;
    projection:=public.morpheuswire_automatic_document(
      b.project_id,decision.decision_reference->'projection_reference',
      approval_document->>'decision_projection_canonical','manifest');
    if projection-array['format','run_id','attempt_id','input_reference',
        'source_reference','projected_reference','changed_paths']<>'{}'::jsonb
      or projection->>'format' is distinct from 'ms.video_decision_projection/v1'
      or projection->>'run_id' is distinct from p_run_id::text
      or projection->>'attempt_id' is distinct from decision.turn_attempt_id::text
      or projection->'input_reference' is distinct from decision.input_reference
      or projection->'source_reference' is distinct from
        decision.decision_reference->'source_output_reference'
      or projection->'projected_reference' is distinct from
        decision.decision_reference->'reference'
      or jsonb_typeof(projection->'changed_paths') is distinct from 'array'
      or jsonb_array_length(projection->'changed_paths')<1
      or exists(select 1 from jsonb_array_elements_text(projection->'changed_paths') path
        where path not in ('/envelope/result/chr_ids','/envelope/result/transition'))
      or not exists(select 1 from public.morpheuswire_production_attempts d
        where d.id=decision.turn_attempt_id and d.run_id=p_run_id
          and d.category='agent' and d.status='complete' and d.outcome='delivered'
          and d.artifact_id::text=decision.decision_reference#>>'{source_output_reference,artifact_id}')
      then raise exception 'generated_av_video_projection_lineage_invalid'; end if;
  elsif approval_document->'decision_projection_canonical' is distinct from 'null'::jsonb
    then raise exception 'generated_av_unexpected_projection_document';
  end if;
  -- The selected original pixels are SQL-owned by the video decision. The
  -- provider request must preserve that exact order, without substitutions.
  select coalesce(jsonb_agg(x.reference order by x.first_position),'[]'::jsonb)
    into expected_images from (
      select distinct on (selected.value#>>'{artifact_reference,artifact_id}')
        jsonb_build_object(
          'artifact_id',selected.value#>>'{artifact_reference,artifact_id}',
          'sha256',selected.value#>>'{artifact_reference,sha256}',
          'media_type',selected.value#>>'{artifact_reference,media_type}',
          'durable_uri',selected.value#>>'{artifact_reference,durable_uri}') as reference,
        selected.position as first_position
      from jsonb_array_elements(decision.selected_moments)
        with ordinality as selected(value,position)
      order by selected.value#>>'{artifact_reference,artifact_id}',selected.position
    ) x;
  select coalesce(jsonb_agg(item.value->'reference' order by item.position),'[]'::jsonb)
    into request_images from jsonb_array_elements(av_request->'media_urls')
      with ordinality as item(value,position) where item.position>1;
  if jsonb_array_length(expected_images)<1 or jsonb_array_length(expected_images)>10
    or av_request#>'{source_evidence,image_references}' is distinct from expected_images
    or request_images is distinct from expected_images
    or av_request#>>'{source_evidence,format}' is distinct from 'ms.full_av_evidence/v1'
    or av_request#>'{source_evidence,context_reference}' is null
    or av_request->'input_reference' is null
    then raise exception 'generated_av_selected_images_changed'; end if;
  perform public.morpheuswire_av_require_reference(
    av_request->'input_reference',b.project_id,'manifest','application/json');
  perform public.morpheuswire_av_require_reference(
    av_request#>'{source_evidence,context_reference}',b.project_id,'manifest','application/json');
  select * into commitment from public.morpheuswire_observer_commitments
    where media_attempt_id=source.id and run_id=p_run_id and stage='clips'
      and target_id=source.target_id and state<>'canceled' for share;
  select * into av from public.morpheuswire_av_commitments
    where media_attempt_id=source.id and run_id=p_run_id for update;
  recovery:=commitment.id is null and av.media_attempt_id is null;
  if recovery then
    if approval_document->>'lineage_case'<>'historical_paid_recovery'
      or not exists(select 1 from public.morpheuswire_generated_av_recovery_sources h
        where h.source_attempt_id=source.id and h.run_id=source.run_id
          and h.request_digest=source.request_digest
          and h.provider_request_id=source.provider_request_id
          and h.artifact_id=source.artifact_id
          and h.item_charge_id=wallet.id
          and h.terminal_receipt=source.terminal_receipt)
      then raise exception 'generated_av_upfront_commitment_required'; end if;
  else
    if commitment.id is null or av.media_attempt_id is null
      or approval_document->>'lineage_case'<>'committed'
      or commitment.request_reference is distinct from source.input_manifest
      or commitment.request_digest is distinct from source.request_digest
      or commitment.source_authority->>'video_decision_id' is distinct from decision.id::text
      or av.observer_commitment_id is distinct from commitment.id
      or av.revision_stamp is distinct from source.revision_stamp
      or av.repair is distinct from source.repair or av.maximum_micro_usd<>5800000
      or av.state='canceled'
      then raise exception 'generated_av_commitment_conflict'; end if;
  end if;
  -- An AV inspection can resume under a replacement worker fence, but that
  -- worker must still own the same active reviewed timeline source.
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=b.project_id and gate='timeline' for share;
  if not recovery then
    if not found or job.payload#>>'{approval_authority,command_id}' is distinct from
        binding.command_id::text
      or job.payload#>>'{approval_authority,revision}' is distinct from
        binding.approval_revision::text
      then raise exception 'generated_av_approval_stale'; end if;
    perform public.morpheuswire_checkpoint_assert_source(
      b.project_id,p_owner_user_id,binding.source_assets,binding.source_context);
    perform public.morpheuswire_assert_native_publication(
      b.project_id,p_owner_user_id,binding.command_id,'timeline',
      binding.approval_revision,r.context->>'authoring_revision');
  end if;
  perform 1 from public.morpheuswire_usage_jobs
    where id=p_usage_job_id and project_id=b.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'generated_av_usage_job_forbidden'; end if;
  select g.* into previous from public.morpheuswire_av_observation_authorizations g
    where g.run_id=p_run_id and g.request_profile_id='gemini31_av_24fps_v1'
      and g.approval->>'format'='ms.generated_media_av_authorization/v1'
      and g.approval->'source_reference'=approval_document->'source_reference'
      and g.approval->'request_reference'=approval_document->'request_reference'
    order by g.created_at desc,g.attempt_id desc limit 1;
  if found then
    if previous.attempt_id=p_attempt_id then
      if previous.approval_reference is distinct from p_approval_reference
        or previous.approval is distinct from approval_document
        or previous.request_manifest_reference is distinct from p_input_manifest
        then raise exception 'generated_av_authorization_conflict'; end if;
    else
      select * into parent from public.morpheuswire_production_attempts
        where id=previous.attempt_id and run_id=p_run_id;
      if parent.status<>'complete' or parent.outcome<>'provider_failed'
        or parent.actual_micro_usd<>0
        or extensions.uuid_generate_v5(parent.id,'av-input-repair/v1') is distinct from p_attempt_id
        or not exists(select 1 from public.morpheuswire_token_usage u
          where u.id=parent.id and u.metadata->>'cost_basis'=
            'official_model_mime_failure_no_charge')
        then raise exception 'generated_av_profile_already_authorized'; end if;
      retry_parent:=parent.id;
      purpose_name:='contract_repair';
    end if;
  elsif exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id) then
    raise exception 'generated_av_unbound_attempt_exists';
  end if;
  if not recovery and retry_parent is null then
    if av.state='held' then
      update public.morpheuswire_production_budgets set
        held_micro_usd=held_micro_usd-5800000,
        normal_held_micro_usd=normal_held_micro_usd-
          case when source.repair then 0 else 5800000 end,
        counters=jsonb_set(counters,'{agent_call_cap}',
          to_jsonb((counters->>'agent_call_cap')::bigint-1))
        where id=p_run_id;
    elsif av.state<>'redeemed' or av.attempt_id is distinct from p_attempt_id then
      raise exception 'generated_av_commitment_conflict'; end if;
  end if;
  perform public.morpheuswire_reserve_production_request(
    p_run_id,p_owner_user_id,p_attempt_id,p_target_id,'agent',
    source.repair or retry_parent is not null,p_request_digest,p_tariff_snapshot,
    p_revision_stamp,5800000,0,purpose_name,p_input_manifest);
  select * into attempt from public.morpheuswire_production_attempts
    where id=p_attempt_id and run_id=p_run_id for update;
  if attempt.usage_job_id is not null then
    if attempt.usage_job_id is distinct from p_usage_job_id
      then raise exception 'generated_av_usage_job_conflict'; end if;
  else
    if attempt.status<>'reserved' then raise exception 'generated_av_usage_job_too_late'; end if;
    update public.morpheuswire_production_attempts
      set usage_job_id=p_usage_job_id,updated_at=now()
      where id=p_attempt_id returning * into attempt;
  end if;
  select * into reservation from public.morpheuswire_generated_av_reservation_receipts
    where attempt_id=p_attempt_id for update;
  if found then
    if reservation.run_id is distinct from p_run_id
      or reservation.source_attempt_id is distinct from source.id
      or reservation.approval_reference is distinct from p_approval_reference
      or reservation.approval is distinct from approval_document
      or reservation.request_manifest_reference is distinct from p_input_manifest
      or reservation.request_digest is distinct from p_request_digest
      or reservation.lineage_case is distinct from approval_document->>'lineage_case'
      then raise exception 'generated_av_reservation_identity_conflict'; end if;
  else
    insert into public.morpheuswire_generated_av_reservation_receipts(
      attempt_id,run_id,source_attempt_id,approval_reference,
      approval,request_manifest_reference,request_digest,lineage_case)
    values(p_attempt_id,p_run_id,source.id,p_approval_reference,approval_document,
      p_input_manifest,p_request_digest,approval_document->>'lineage_case');
  end if;
  if previous.attempt_id is null or retry_parent is not null then
    insert into public.morpheuswire_av_observation_authorizations(
      attempt_id,run_id,request_profile_id,approval_reference,approval,
      predecessor_attempt_id,request_manifest_reference)
    values(p_attempt_id,p_run_id,'gemini31_av_24fps_v1',p_approval_reference,
      approval_document,retry_parent,p_input_manifest);
  end if;
  if not recovery and retry_parent is null and av.state='held' then
    update public.morpheuswire_av_commitments
      set state='redeemed',attempt_id=p_attempt_id,updated_at=now()
      where media_attempt_id=source.id;
  end if;
  return to_jsonb(attempt);
end; $$;
revoke all on function public.morpheuswire_reserve_generated_av_observation(
  uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,text,uuid,jsonb,text,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_generated_av_observation(
  uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,text,uuid,jsonb,text,uuid,uuid,bigint)
  to service_role;

-- The generic begin RPC and direct attempt updates both pass through here.
-- Recheck the exact paid source and current authority immediately before the
-- first AV provider submission. A settled same-ID replay does not transition.
create function public.morpheuswire_guard_generated_av_submission()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare r public.morpheuswire_production_runs%rowtype;
  b public.morpheuswire_production_budgets%rowtype;
  g public.morpheuswire_av_observation_authorizations%rowtype;
  reservation public.morpheuswire_generated_av_reservation_receipts%rowtype;
  source public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  j public.morpheuswire_pipeline_jobs%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  recovery public.morpheuswire_generated_av_recovery_sources%rowtype;
begin
  if tg_op='UPDATE' and old.category='agent'
    and right(old.target_id,9)=':av_audit'
    and (old.run_id is distinct from new.run_id
      or old.id is distinct from new.id
      or old.category is distinct from new.category
      or old.target_id is distinct from new.target_id)
    then raise exception 'generated_av_attempt_identity_immutable'; end if;
  if new.category<>'agent' or right(new.target_id,9)<>':av_audit' then return new; end if;
  select * into r from public.morpheuswire_production_runs where run_id=new.run_id;
  if not found or r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director' then return new; end if;
  if r.context ? 'review_policy' then
    if tg_op='UPDATE' and old.status='reserved' and new.status='submitting'
      and r.context->>'review_policy'='automatic_clear' and r.status<>'ready'
      then raise exception 'legacy_automatic_av_run_not_ready'; end if;
    return new;
  end if;
  if tg_op='INSERT' then
    if new.status<>'reserved' then raise exception 'generated_av_state_transition_invalid'; end if;
    return new;
  end if;
  if old.run_id is distinct from new.run_id or old.id is distinct from new.id
    or old.category is distinct from new.category
    or old.target_id is distinct from new.target_id
    or old.request_digest is distinct from new.request_digest
    or old.tariff_snapshot is distinct from new.tariff_snapshot
    or old.revision_stamp is distinct from new.revision_stamp
    or old.maximum_micro_usd is distinct from new.maximum_micro_usd
    or old.repair is distinct from new.repair
    or old.purpose is distinct from new.purpose
    or (old.input_manifest is distinct from new.input_manifest
      and not (old.input_manifest is null and new.input_manifest is not null
        and old.status='reserved' and new.status='reserved'))
    or (old.status='complete' and (
      old.provider_request_id is distinct from new.provider_request_id
      or old.receipt is distinct from new.receipt
      or old.response_manifest is distinct from new.response_manifest
      or old.terminal_receipt is distinct from new.terminal_receipt
      or old.artifact_id is distinct from new.artifact_id
      or old.actual_micro_usd is distinct from new.actual_micro_usd
      or old.outcome is distinct from new.outcome))
    then raise exception 'generated_av_attempt_identity_immutable'; end if;
  if old.status is distinct from new.status and not (
       (old.status='reserved' and new.status in ('submitting','canceled'))
    or (old.status='submitting' and new.status in ('submitted','reconcile_required'))
    or (old.status='reconcile_required' and new.status='submitted')
    or (old.status='submitted' and new.status='complete'))
    then raise exception 'generated_av_state_transition_invalid'; end if;
  if old.status='reserved' and new.status='reserved'
    and old.input_manifest is null and new.input_manifest is not null
    then return new; end if;
  if old.status<>'reserved' or new.status<>'submitting' then return new; end if;
  select * into b from public.morpheuswire_production_budgets where id=new.run_id for update;
  select * into g from public.morpheuswire_av_observation_authorizations
    where attempt_id=new.id and run_id=new.run_id for share;
  if not found or g.approval->>'format' is distinct from
      'ms.generated_media_av_authorization/v1'
    or g.approval->'revision_stamp' is distinct from new.revision_stamp
    or g.approval_reference is null
    or g.request_manifest_reference is distinct from new.input_manifest
    or (g.approval#>>'{source_reference,artifact_id}')||':av_audit' is distinct from new.target_id
    then raise exception 'generated_av_authorization_required'; end if;
  select * into reservation from public.morpheuswire_generated_av_reservation_receipts
    where attempt_id=new.id and run_id=new.run_id for share;
  if not found or reservation.approval_reference is distinct from g.approval_reference
    or reservation.request_manifest_reference is distinct from new.input_manifest
    or reservation.approval is distinct from g.approval
    or reservation.request_digest is distinct from new.request_digest
    or reservation.source_attempt_id::text is distinct from g.approval->>'media_attempt_id'
    or reservation.lineage_case is distinct from g.approval->>'lineage_case'
    then raise exception 'generated_av_verified_reservation_required'; end if;
  perform public.morpheuswire_av_require_reference(
    g.approval_reference,b.project_id,'manifest','application/json');
  select * into source from public.morpheuswire_production_attempts
    where id=(g.approval->>'media_attempt_id')::uuid and run_id=new.run_id for share;
  if not found or source.category<>'video' or source.status<>'complete'
    or source.outcome<>'delivered' or source.artifact_id::text is distinct from
      g.approval#>>'{source_reference,artifact_id}'
    or source.input_manifest is distinct from g.approval->'request_reference'
    or source.provider_request_id is null or source.terminal_receipt is null
    then raise exception 'generated_av_paid_source_required'; end if;
  select * into wallet from public.morpheuswire_media_item_charges
    where id=(source.media_wallet->>'item_charge_id')::uuid for share;
  if not found or wallet.status<>'settled'
    or wallet.provider_request_id is distinct from source.provider_request_id
    then raise exception 'generated_av_paid_wallet_required'; end if;
  select * into j from public.morpheuswire_pipeline_jobs where id=new.job_id for share nowait;
  if not found or j.status<>'running' or j.cancel_requested
    or j.project_id is distinct from b.project_id
    or j.owner_user_id is distinct from b.owner_user_id
    or j.job_key<>'video_generation'
    or j.payload#>>'{ms_director,run_id}' is distinct from new.run_id::text
    or j.payload#>>'{ms_director,mode}' is distinct from 'ms.director'
    then raise exception 'generated_av_job_forbidden'; end if;
  perform 1 from public.morpheuswire_project_execution_fences
    where project_id=b.project_id and status='held' and owner_job_id=j.id
      and lease_token=new.fence_token and fence_version=new.fence_version
      and expires_at>clock_timestamp() for share nowait;
  if not found then raise exception 'generated_av_stale_fence'; end if;
  if g.approval->>'lineage_case'='committed' then
    select * into binding from public.morpheuswire_checkpoint_bindings
      where project_id=b.project_id and gate='timeline' for share;
    if not found or j.payload#>>'{approval_authority,command_id}' is distinct from
        binding.command_id::text
      or j.payload#>>'{approval_authority,revision}' is distinct from
        binding.approval_revision::text
      then raise exception 'generated_av_approval_stale'; end if;
    perform public.morpheuswire_checkpoint_assert_source(
      b.project_id,b.owner_user_id,binding.source_assets,binding.source_context);
    perform public.morpheuswire_assert_native_publication(
      b.project_id,b.owner_user_id,binding.command_id,'timeline',
      binding.approval_revision,r.context->>'authoring_revision');
  else
    select * into recovery from public.morpheuswire_generated_av_recovery_sources
      where source_attempt_id=source.id;
    if not found or recovery.run_id is distinct from source.run_id
      or recovery.request_digest is distinct from source.request_digest
      or recovery.provider_request_id is distinct from source.provider_request_id
      or recovery.artifact_id is distinct from source.artifact_id
      or recovery.item_charge_id is distinct from wallet.id
      or recovery.terminal_receipt is distinct from source.terminal_receipt
      then raise exception 'generated_av_recovery_lineage_changed'; end if;
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_generated_av_submission()
  from public,anon,authenticated,service_role;
create trigger generated_av_submitting_guard
  before update
  on public.morpheuswire_production_attempts
  for each row execute function public.morpheuswire_guard_generated_av_submission();

-- The installed AV settlement implementation already prices inclusive
-- provider metrics. Extend only its repair admission predicate to the new
-- authorization family; retain its legacy tariff and usage calculations.
do $modern_av_settle_retry$
declare definition text; needle text; replacement text;
begin
  select pg_get_functiondef(
    'public.morpheuswire_settle_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb)'::regprocedure)
    into definition;
  needle:=$needle$and audit_grant.approval->>'format'='ms.production_av_authorization/v1'$needle$;
  replacement:=$replacement$and (
        audit_grant.approval->>'format'='ms.production_av_authorization/v1'
        or (audit_grant.approval->>'format'='ms.generated_media_av_authorization/v1'
          and attempt.purpose='contract_repair'
          and audit_grant.predecessor_attempt_id is not null
          and exists(select 1 from public.morpheuswire_generated_av_reservation_receipts receipt
            where receipt.attempt_id=attempt.id and receipt.run_id=p_run_id
              and receipt.approval=audit_grant.approval
              and receipt.lineage_case=audit_grant.approval->>'lineage_case')
          and exists(select 1 from public.morpheuswire_production_attempts parent
            join public.morpheuswire_token_usage usage on usage.id=parent.id
            where parent.id=audit_grant.predecessor_attempt_id and parent.run_id=p_run_id
              and parent.status='complete' and parent.outcome='provider_failed'
              and parent.actual_micro_usd=0
              and usage.metadata->>'cost_basis'='official_model_mime_failure_no_charge'))
      )$replacement$;
  if definition is null or position(needle in definition)=0
    or position(needle in substr(definition,position(needle in definition)+length(needle)))>0
    then raise exception 'generated_av_settlement_baseline_changed'; end if;
  execute replace(definition,needle,replacement);
end; $modern_av_settle_retry$;

-- Only the canonical settlement RPC may authorize a terminal row write.
-- Its existing pricing, receipt-shape, and ledger body remains unchanged.
create table public.morpheuswire_generated_terminal_admissions (
  attempt_id uuid primary key references public.morpheuswire_production_attempts(id),
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  actual_micro_usd bigint not null,
  actual_generated_ms bigint not null,
  outcome text not null,
  artifact_id uuid,
  terminal_receipt jsonb not null,
  settlement_job_id uuid not null,
  settlement_fence_token uuid not null,
  settlement_fence_version bigint not null,
  created_at timestamptz not null default clock_timestamp()
);
alter table public.morpheuswire_generated_terminal_admissions enable row level security;
revoke all on public.morpheuswire_generated_terminal_admissions
  from public,anon,authenticated,service_role;
grant select on public.morpheuswire_generated_terminal_admissions to service_role;
create policy generated_terminal_admission_read
  on public.morpheuswire_generated_terminal_admissions
  for select to service_role using(true);

create function public.morpheuswire_guard_generated_terminal_write()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare r public.morpheuswire_production_runs%rowtype;
  admission public.morpheuswire_generated_terminal_admissions%rowtype;
begin
  if tg_op<>'UPDATE' or old.status<>'submitted' or new.status<>'complete'
    or not (new.category in ('image','video')
      or (new.category='agent' and right(new.target_id,9)=':av_audit'))
    then return new; end if;
  select * into r from public.morpheuswire_production_runs where run_id=new.run_id;
  if not found or r.context->>'format'<>'ms.director_runtime/v1'
    or r.context->>'mode'<>'ms.director' or r.context ? 'review_policy'
    then return new; end if;
  select * into admission from public.morpheuswire_generated_terminal_admissions
    where attempt_id=new.id and run_id=new.run_id for share;
  if not found or admission.actual_micro_usd is distinct from new.actual_micro_usd
    or admission.actual_generated_ms is distinct from new.actual_generated_ms
    or admission.outcome is distinct from new.outcome
    or admission.artifact_id is distinct from new.artifact_id
    or admission.terminal_receipt is distinct from new.terminal_receipt
    then raise exception 'generated_av_canonical_settlement_required'; end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_generated_terminal_write()
  from public,anon,authenticated,service_role;
create trigger generated_av_terminal_write_guard
  before update on public.morpheuswire_production_attempts
  for each row execute function public.morpheuswire_guard_generated_terminal_write();

alter function public.morpheuswire_settle_production_attempt(
  uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb)
  rename to morpheuswire_settle_production_attempt_base;
revoke all on function public.morpheuswire_settle_production_attempt_base(
  uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb)
  from public,anon,authenticated,service_role;

create function public.morpheuswire_settle_production_attempt(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_actual_micro_usd bigint,
  p_actual_generated_ms bigint,p_outcome text,p_artifact_id uuid,p_terminal_receipt jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
  r public.morpheuswire_production_runs%rowtype;
  a public.morpheuswire_production_attempts%rowtype;
  c public.morpheuswire_observer_commitments%rowtype;
  g public.morpheuswire_av_observation_authorizations%rowtype;
  av_receipt public.morpheuswire_generated_av_reservation_receipts%rowtype;
  source public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  usage public.morpheuswire_token_usage%rowtype;
  admission public.morpheuswire_generated_terminal_admissions%rowtype;
  modern boolean;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or b.owner_user_id is distinct from p_owner_user_id
    then raise exception 'production_run_forbidden'; end if;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id for share;
  modern:=found and r.context->>'format'='ms.director_runtime/v1'
    and r.context->>'mode'='ms.director' and not (r.context ? 'review_policy');
  select * into a from public.morpheuswire_production_attempts
    where id=p_attempt_id and run_id=p_run_id for update;
  if not found then raise exception 'production_attempt_missing'; end if;
  if not modern or not (a.category in ('image','video')
    or (a.category='agent' and right(a.target_id,9)=':av_audit')) then
    return public.morpheuswire_settle_production_attempt_base(
      p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
      p_actual_generated_ms,p_outcome,p_artifact_id,p_terminal_receipt);
  end if;
  if a.status='complete' then
    return public.morpheuswire_settle_production_attempt_base(
      p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
      p_actual_generated_ms,p_outcome,p_artifact_id,p_terminal_receipt);
  end if;
  if a.status<>'submitted' or a.provider_request_id is null or a.receipt is null
    or a.response_manifest is null or a.job_id is null or a.fence_token is null
    or a.fence_version is null
    or p_terminal_receipt->>'request_id' is distinct from a.provider_request_id
    or p_terminal_receipt->>'response_digest' is distinct from
      a.response_manifest->>'sha256'
    then raise exception 'generated_av_canonical_settlement_required'; end if;
  if a.category in ('image','video') then
    select * into c from public.morpheuswire_observer_commitments
      where media_attempt_id=a.id and run_id=p_run_id and state='held' for share;
    if not found or c.request_reference is distinct from a.input_manifest
      or c.request_digest is distinct from a.request_digest
      or c.media_maximum_micro_usd is distinct from a.maximum_micro_usd
      then raise exception 'generated_av_canonical_settlement_required'; end if;
    if p_outcome='delivered' then
      select * into wallet from public.morpheuswire_media_item_charges
        where id=(a.media_wallet->>'item_charge_id')::uuid for share;
      select * into usage from public.morpheuswire_token_usage where id=a.id for share;
      if wallet.id is null or wallet.status<>'settled'
        or wallet.project_id is distinct from b.project_id
        or wallet.user_id is distinct from p_owner_user_id
        or wallet.provider_request_id is distinct from a.provider_request_id
        or wallet.actual_cost_usd*1000000 is distinct from p_actual_micro_usd::numeric
        or usage.id is null or usage.billing_item_id is distinct from wallet.id
        or usage.request_id is distinct from a.provider_request_id
        or usage.metadata->>'request_digest' is distinct from a.request_digest
        or usage.estimated_cost_usd*1000000 is distinct from p_actual_micro_usd::numeric
        then raise exception 'generated_av_settled_media_lineage_required'; end if;
    elsif p_outcome<>'provider_failed' or p_actual_micro_usd<>0
      then raise exception 'generated_av_settled_media_lineage_required'; end if;
  else
    select * into g from public.morpheuswire_av_observation_authorizations
      where attempt_id=a.id and run_id=p_run_id for share;
    select * into av_receipt from public.morpheuswire_generated_av_reservation_receipts
      where attempt_id=a.id and run_id=p_run_id for share;
    if g.attempt_id is null or av_receipt.attempt_id is null
      or g.approval is distinct from av_receipt.approval
      or g.request_manifest_reference is distinct from a.input_manifest
      or av_receipt.request_digest is distinct from a.request_digest
      then raise exception 'generated_av_verified_reservation_required'; end if;
    select * into source from public.morpheuswire_production_attempts
      where id=av_receipt.source_attempt_id and run_id=p_run_id for share;
    select * into wallet from public.morpheuswire_media_item_charges
      where id=(source.media_wallet->>'item_charge_id')::uuid for share;
    select * into usage from public.morpheuswire_token_usage where id=a.id for share;
    if source.id is null or source.status<>'complete' or source.outcome<>'delivered'
      or wallet.id is null or wallet.status<>'settled'
      or wallet.provider_request_id is distinct from source.provider_request_id
      or usage.id is null or usage.request_id is distinct from a.provider_request_id
      or usage.metadata->>'request_digest' is distinct from a.request_digest
      or usage.estimated_cost_usd*1000000 is distinct from p_actual_micro_usd::numeric
      then raise exception 'generated_av_paid_source_usage_required'; end if;
    if p_outcome='provider_failed' and
      (p_actual_micro_usd<>0 or usage.metadata->>'cost_basis'<>
        'official_model_mime_failure_no_charge')
      then raise exception 'generated_av_paid_source_usage_required'; end if;
  end if;
  select * into admission from public.morpheuswire_generated_terminal_admissions
    where attempt_id=p_attempt_id for update;
  if not found or admission.run_id is distinct from p_run_id
      or admission.actual_micro_usd is distinct from p_actual_micro_usd
      or admission.actual_generated_ms is distinct from p_actual_generated_ms
      or admission.outcome is distinct from p_outcome
      or admission.artifact_id is distinct from p_artifact_id
      or admission.terminal_receipt is distinct from p_terminal_receipt
      then raise exception 'generated_av_canonical_settlement_required'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(
    p_run_id,p_owner_user_id,admission.settlement_job_id,
    admission.settlement_fence_token,admission.settlement_fence_version);
  return public.morpheuswire_settle_production_attempt_base(
    p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
    p_actual_generated_ms,p_outcome,p_artifact_id,p_terminal_receipt);
end; $$;
revoke all on function public.morpheuswire_settle_production_attempt(
  uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_settle_production_attempt(
  uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb)
  to service_role;

-- Outer settlement RPCs carry a fresh replacement-worker claim. This private
-- admission is never callable as a standalone service-role mint.
create function public.morpheuswire_admit_generated_terminal(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,
  p_actual_micro_usd bigint,p_actual_generated_ms bigint,p_outcome text,
  p_artifact_id uuid,p_terminal_receipt jsonb,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns void language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
  r public.morpheuswire_production_runs%rowtype;
  a public.morpheuswire_production_attempts%rowtype;
  j public.morpheuswire_pipeline_jobs%rowtype;
  prior public.morpheuswire_generated_terminal_admissions%rowtype;
  expected_job_key text;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id for update;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id for share;
  select * into a from public.morpheuswire_production_attempts
    where id=p_attempt_id and run_id=p_run_id for update;
  if b.id is null or b.owner_user_id is distinct from p_owner_user_id
    or r.project_id is distinct from b.project_id
    or r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director'
    or r.context ? 'review_policy' or a.status<>'submitted'
    then raise exception 'generated_av_terminal_admission_invalid'; end if;
  expected_job_key:=case when a.category='image' then 'frame_generation'
    when a.category='video' then 'video_generation'
    when a.category='agent' and right(a.target_id,9)=':av_audit'
      then 'video_generation' end;
  if expected_job_key is null then raise exception 'generated_av_terminal_admission_invalid'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(
    p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  select * into j from public.morpheuswire_pipeline_jobs where id=p_job_id for share;
  if not found or j.job_key is distinct from expected_job_key
    or j.payload#>>'{ms_director,run_id}' is distinct from p_run_id::text
    or j.payload#>>'{ms_director,mode}' is distinct from 'ms.director'
    then raise exception 'generated_av_terminal_job_invalid'; end if;
  select * into prior from public.morpheuswire_generated_terminal_admissions
    where attempt_id=p_attempt_id for update;
  if found then
    if prior.run_id is distinct from p_run_id
      or prior.actual_micro_usd is distinct from p_actual_micro_usd
      or prior.actual_generated_ms is distinct from p_actual_generated_ms
      or prior.outcome is distinct from p_outcome
      or prior.artifact_id is distinct from p_artifact_id
      or prior.terminal_receipt is distinct from p_terminal_receipt
      or prior.settlement_job_id is distinct from p_job_id
      or prior.settlement_fence_token is distinct from p_fence_token
      or prior.settlement_fence_version is distinct from p_fence_version
      then raise exception 'generated_av_settlement_identity_conflict'; end if;
  else
    insert into public.morpheuswire_generated_terminal_admissions(
      attempt_id,run_id,actual_micro_usd,actual_generated_ms,outcome,
      artifact_id,terminal_receipt,settlement_job_id,
      settlement_fence_token,settlement_fence_version)
    values(p_attempt_id,p_run_id,p_actual_micro_usd,p_actual_generated_ms,
      p_outcome,p_artifact_id,p_terminal_receipt,p_job_id,
      p_fence_token,p_fence_version);
  end if;
end; $$;
revoke all on function public.morpheuswire_admit_generated_terminal(
  uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,uuid,uuid,bigint)
  from public,anon,authenticated,service_role;

create function public.morpheuswire_settle_media_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,
  p_actual_micro_usd bigint,p_actual_generated_ms bigint,
  p_artifact_id uuid,p_terminal_receipt jsonb,p_cost_basis text,
  p_provider_cost_ticks bigint,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare a public.morpheuswire_production_attempts%rowtype;
  r public.morpheuswire_production_runs%rowtype;
begin
  select * into a from public.morpheuswire_production_attempts
    where id=p_attempt_id and run_id=p_run_id;
  if not found then raise exception 'production_attempt_missing'; end if;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id;
  if a.status<>'complete' and r.context->>'format'='ms.director_runtime/v1'
    and r.context->>'mode'='ms.director' and not (r.context ? 'review_policy') then
    perform public.morpheuswire_admit_generated_terminal(
      p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
      p_actual_generated_ms,'delivered',p_artifact_id,p_terminal_receipt,
      p_job_id,p_fence_token,p_fence_version);
  end if;
  return public.morpheuswire_settle_media_request(
    p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
    p_actual_generated_ms,p_artifact_id,p_terminal_receipt,
    p_cost_basis,p_provider_cost_ticks);
end; $$;
revoke all on function public.morpheuswire_settle_media_request(
  uuid,uuid,uuid,bigint,bigint,uuid,jsonb,text,bigint,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_settle_media_request(
  uuid,uuid,uuid,bigint,bigint,uuid,jsonb,text,bigint,uuid,uuid,bigint)
  to service_role;

create function public.morpheuswire_settle_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,
  p_actual_micro_usd bigint,p_actual_generated_ms bigint,p_outcome text,
  p_artifact_id uuid,p_terminal_receipt jsonb,p_provider_usage jsonb,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare a public.morpheuswire_production_attempts%rowtype;
  r public.morpheuswire_production_runs%rowtype;
begin
  select * into a from public.morpheuswire_production_attempts
    where id=p_attempt_id and run_id=p_run_id;
  if not found then raise exception 'production_attempt_missing'; end if;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id;
  if a.status<>'complete' and r.context->>'format'='ms.director_runtime/v1'
    and r.context->>'mode'='ms.director' and not (r.context ? 'review_policy') then
    perform public.morpheuswire_admit_generated_terminal(
      p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
      p_actual_generated_ms,p_outcome,p_artifact_id,p_terminal_receipt,
      p_job_id,p_fence_token,p_fence_version);
  end if;
  return public.morpheuswire_settle_av_observation(
    p_run_id,p_owner_user_id,p_attempt_id,p_actual_micro_usd,
    p_actual_generated_ms,p_outcome,p_artifact_id,p_terminal_receipt,
    p_provider_usage);
end; $$;
revoke all on function public.morpheuswire_settle_av_observation(
  uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_settle_av_observation(
  uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb,uuid,uuid,bigint)
  to service_role;

alter function public.morpheuswire_settle_av_input_failure(
  uuid,uuid,uuid,text,jsonb,text,uuid,uuid,bigint)
  rename to morpheuswire_settle_av_input_failure_base;
revoke all on function public.morpheuswire_settle_av_input_failure_base(
  uuid,uuid,uuid,text,jsonb,text,uuid,uuid,bigint)
  from public,anon,authenticated,service_role;
create function public.morpheuswire_settle_av_input_failure(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_response_canonical text,
  p_proof_reference jsonb,p_proof_canonical text,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare a public.morpheuswire_production_attempts%rowtype;
  r public.morpheuswire_production_runs%rowtype;
  terminal jsonb;
begin
  select * into a from public.morpheuswire_production_attempts
    where id=p_attempt_id and run_id=p_run_id;
  if not found then raise exception 'production_attempt_missing'; end if;
  select * into r from public.morpheuswire_production_runs where run_id=p_run_id;
  if a.status<>'complete' and r.context->>'format'='ms.director_runtime/v1'
    and r.context->>'mode'='ms.director' and not (r.context ? 'review_policy') then
    terminal:=jsonb_build_object('request_id',a.provider_request_id,'status','failed',
      'response_digest',a.response_manifest->>'sha256',
      'actual_micro_usd',0,'actual_generated_ms',0);
    perform public.morpheuswire_admit_generated_terminal(
      p_run_id,p_owner_user_id,p_attempt_id,0,0,'provider_failed',null,terminal,
      p_job_id,p_fence_token,p_fence_version);
  end if;
  return public.morpheuswire_settle_av_input_failure_base(
    p_run_id,p_owner_user_id,p_attempt_id,p_response_canonical,
    p_proof_reference,p_proof_canonical,p_job_id,p_fence_token,p_fence_version);
end; $$;
revoke all on function public.morpheuswire_settle_av_input_failure(
  uuid,uuid,uuid,text,jsonb,text,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_settle_av_input_failure(
  uuid,uuid,uuid,text,jsonb,text,uuid,uuid,bigint)
  to service_role;

-- Called only by the later intent register/replay RPC. It is a pure gate over
-- one already-reserved request: no new attempt, wallet, hold, or fee is made.
create function public.morpheuswire_assert_renderer_replay_authority(
  p_attempt_id uuid,p_owner_user_id uuid,p_project_id text,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_expected_intent jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare a public.morpheuswire_production_attempts%rowtype;
  b public.morpheuswire_production_budgets%rowtype;
  r public.morpheuswire_production_runs%rowtype;
  j public.morpheuswire_pipeline_jobs%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  c public.morpheuswire_observer_commitments%rowtype;
  av public.morpheuswire_av_commitments%rowtype;
  decision public.morpheuswire_production_video_decisions%rowtype;
  executor public.morpheuswire_director_executor_configs%rowtype;
  input_row jsonb; selected jsonb; body_text text; bound_input jsonb;
  selected_executor jsonb; selected_executors jsonb;
  original_meters jsonb;
  executor_count integer;
  v_run_id uuid;
  input_ids text[]:='{}'; input_count integer:=0; body_index integer;
begin
  -- Resolve run without locking the attempt first; all writers serialize on
  -- the canonical budget row before the source/claim recheck.
  select run_id into v_run_id from public.morpheuswire_production_attempts
    where id=p_attempt_id;
  if v_run_id is null then raise exception 'renderer_replay_attempt_missing'; end if;
  select * into b from public.morpheuswire_production_budgets
    where id=v_run_id for update;
  select * into a from public.morpheuswire_production_attempts
    where id=p_attempt_id and run_id=b.id for update;
  select * into r from public.morpheuswire_production_runs
    where run_id=b.id for share;
  if b.id is null or b.project_id is distinct from p_project_id
    or b.owner_user_id is distinct from p_owner_user_id
    or b.state<>'authorized' or r.status<>'ready'
    or r.project_id is distinct from p_project_id
    or r.owner_user_id is distinct from p_owner_user_id
    or r.context->>'format' is distinct from 'ms.director_runtime/v1'
    or r.context->>'mode' is distinct from 'ms.director'
    or r.context ? 'review_policy'
    or (r.context->'revision_stamp') - 'board_revision'::text is distinct from
      (b.revision_stamp) - 'board_revision'::text
    or a.category<>'video' or a.status not in ('submitting','reconcile_required')
    or a.provider_request_id is not null or a.revision_stamp is distinct from b.revision_stamp
    or a.repair or a.input_manifest is null or a.media_wallet is null
    or b.plan->>'format' is distinct from 'ms.spend_authorization/v1'
    or b.plan->'video_enabled' is distinct from 'true'::jsonb
    or b.plan->>'tariff_revision' is distinct from a.tariff_snapshot->>'revision'
    then raise exception 'renderer_replay_original_authority_stale'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(
    b.id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  select * into j from public.morpheuswire_pipeline_jobs where id=p_job_id for share nowait;
  if not found or j.project_id is distinct from p_project_id
    or j.owner_user_id is distinct from p_owner_user_id
    or j.job_key<>'video_generation' or j.status<>'running' or j.cancel_requested
    or j.payload#>>'{ms_director,run_id}' is distinct from b.id::text
    or j.payload#>>'{ms_director,mode}' is distinct from 'ms.director'
    or j.payload#>'{ms_director,context_reference}' is distinct from r.context_reference
    or j.payload#>>'{ms_director,context_version}' is distinct from r.version::text
    or j.expected_authoring_revision is distinct from r.context->>'authoring_revision'
    then raise exception 'renderer_replay_current_job_required'; end if;
  if p_expected_intent is distinct from a.receipt->'submission_intent'
    or jsonb_typeof(p_expected_intent) is distinct from 'object'
    or p_expected_intent-array['schema','provider','model','operation',
       'idempotency_key','endpoint','body_sha256','request_body',
       'compiled_request_sha256','ordered_inputs']<>'{}'::jsonb
    or p_expected_intent->>'schema' is distinct from
      'morpheus.higgsfield_submission_intent/v1'
    or p_expected_intent->>'provider' is distinct from 'higgsfield'
    or p_expected_intent->>'provider' is distinct from a.tariff_snapshot->>'provider'
    or p_expected_intent->>'model' is distinct from a.tariff_snapshot->>'model'
    or p_expected_intent->>'operation' is distinct from
      (case a.tariff_snapshot->>'operation'
        when 'image_to_video' then 'image-to-video'
        when 'reference_to_video' then 'reference-to-video'
        else null end)
    or p_expected_intent->>'operation' not in ('image-to-video','reference-to-video')
    or p_expected_intent->>'endpoint' is distinct from
      'https://api.higgsfield.ai/'||(p_expected_intent->>'model')
    or coalesce(p_expected_intent->>'idempotency_key','')=''
    or p_expected_intent->>'compiled_request_sha256' is distinct from
      a.input_manifest->>'sha256'
    or p_expected_intent->>'body_sha256' !~ '^[a-f0-9]{64}$'
    or jsonb_typeof(p_expected_intent->'request_body') is distinct from 'object'
    or jsonb_typeof(p_expected_intent->'ordered_inputs') is distinct from 'array'
    or jsonb_array_length(p_expected_intent->'ordered_inputs') not between 1 and 10
    then raise exception 'renderer_replay_intent_changed'; end if;
  body_text:=a.receipt->>'submission_body_text';
  if body_text is null or octet_length(body_text)>32000000
    or encode(sha256(convert_to(body_text,'UTF8')),'hex') is distinct from
      p_expected_intent->>'body_sha256'
    or body_text::jsonb is distinct from p_expected_intent->'request_body'
    then raise exception 'renderer_replay_body_changed'; end if;
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=p_project_id and gate='timeline' for share;
  if not found or j.payload#>>'{approval_authority,command_id}' is distinct from
      binding.command_id::text
    or j.payload#>>'{approval_authority,revision}' is distinct from
      binding.approval_revision::text
    then raise exception 'renderer_replay_approval_stale'; end if;
  perform public.morpheuswire_checkpoint_assert_source(
    p_project_id,p_owner_user_id,binding.source_assets,binding.source_context);
  perform public.morpheuswire_approval_validate_assets(
    p_project_id,binding.review_assets);
  perform public.morpheuswire_assert_native_publication(
    p_project_id,p_owner_user_id,binding.command_id,'timeline',
    binding.approval_revision,r.context->>'authoring_revision');
  select * into c from public.morpheuswire_observer_commitments
    where media_attempt_id=a.id and run_id=b.id and stage='clips'
      and target_id=a.target_id and state='held' for share;
  select * into av from public.morpheuswire_av_commitments
    where media_attempt_id=a.id and run_id=b.id and state='held' for share;
  if c.id is null or av.media_attempt_id is null
    or av.observer_commitment_id is distinct from c.id
    or c.request_reference is distinct from a.input_manifest
    or c.request_digest is distinct from a.request_digest
    or c.media_maximum_micro_usd is distinct from a.maximum_micro_usd
    or c.source_authority->>'approval_command_id' is distinct from binding.command_id::text
    or c.source_authority->>'approval_revision' is distinct from binding.approval_revision::text
    then raise exception 'renderer_replay_upfront_commitment_required'; end if;
  -- A bought attempt is not permission to POST through a disabled or expired
  -- route. Re-read the operator's active executor record and match the exact
  -- profile selected in the original, hash-bound compiled request.
  select count(*) into executor_count
    from public.morpheuswire_director_executor_configs
    where sha256=r.context#>>'{refs,executor_config,sha256}' and active;
  if executor_count<>1 then raise exception 'renderer_replay_executor_stale'; end if;
  select * into executor from public.morpheuswire_director_executor_configs
    where sha256=r.context#>>'{refs,executor_config,sha256}'
      and active for share;
  if not found or executor.sha256 is distinct from
      r.context#>>'{refs,executor_config,sha256}'
    or executor.config->>'format' is distinct from 'ms.executor_config/v1'
    or executor.config->>'revision' is distinct from executor.revision
    or executor.config->>'capability_revision' is distinct from
      b.revision_stamp->>'capability_revision'
    or executor.config->>'tariff_revision' is distinct from
      b.plan->>'tariff_revision'
    or coalesce(executor.config->>'recorded_at','') !~
      '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]+)?(Z|[-+][0-9]{2}:[0-9]{2})$'
    or coalesce(executor.config->>'expires_at','') !~
      '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]+)?(Z|[-+][0-9]{2}:[0-9]{2})$'
    or jsonb_typeof(executor.config->'videos') is distinct from 'array'
    then raise exception 'renderer_replay_executor_stale'; end if;
  if (executor.config->>'recorded_at')::timestamptz>clock_timestamp()
    or (executor.config->>'expires_at')::timestamptz<=clock_timestamp()
    then raise exception 'renderer_replay_executor_expired'; end if;
  select jsonb_agg(value) into selected_executors
    from jsonb_array_elements(executor.config->'videos')
    where value->>'request_profile_id'=c.source_authority->>'request_profile_id';
  if jsonb_array_length(coalesce(selected_executors,'[]'::jsonb))<>1
    then raise exception 'renderer_replay_profile_unavailable'; end if;
  selected_executor:=selected_executors->0;
  select jsonb_agg(value-'maximum_quantity' order by ordinality)
    into original_meters
    from jsonb_array_elements(a.tariff_snapshot->'meters') with ordinality;
  if selected_executor->'account_access' is distinct from 'true'::jsonb
    or selected_executor->'capability_verified' is distinct from 'true'::jsonb
    or selected_executor->'transport_canary_passed' is distinct from 'true'::jsonb
    or selected_executor->'tariff'->>'revision' is distinct from a.tariff_snapshot->>'revision'
    or selected_executor->'tariff'->>'provider' is distinct from a.tariff_snapshot->>'provider'
    or selected_executor->'tariff'->>'model' is distinct from a.tariff_snapshot->>'model'
    or selected_executor->'tariff'->>'operation' is distinct from a.tariff_snapshot->>'operation'
    or selected_executor->'tariff'->>'recorded_at' is distinct from a.tariff_snapshot->>'recorded_at'
    or coalesce(selected_executor->'tariff'->'fixed_micro_usd','0'::jsonb)
      is distinct from a.tariff_snapshot->'fixed_micro_usd'
    or coalesce(selected_executor->'tariff'->'surcharge_basis_points','0'::jsonb)
      is distinct from a.tariff_snapshot->'surcharge_basis_points'
    or selected_executor->'tariff'->'fees_and_taxes_included'
      is distinct from a.tariff_snapshot->'fees_and_taxes_included'
    or coalesce(selected_executor->'tariff'->'additional_max_micro_usd','null'::jsonb)
      is distinct from a.tariff_snapshot->'additional_max_micro_usd'
    or selected_executor->'tariff'->'meters' is distinct from original_meters
    then raise exception 'renderer_replay_tariff_stale'; end if;
  select * into decision from public.morpheuswire_production_video_decisions
    where id=(c.source_authority->>'video_decision_id')::uuid
      and run_id=b.id and clip_id=a.target_id for share;
  if not found or a.id is distinct from extensions.uuid_generate_v5(
      decision.id,'video-render/v1')
    or not exists(select 1 from public.morpheuswire_production_clip_slots slot
      where slot.run_id=b.id and slot.clip_id=a.target_id
        and slot.position=decision.position
        and slot.intent_sha256=decision.intent_sha256
        and slot.generated_media_id is null)
    then raise exception 'renderer_replay_decision_stale'; end if;
  for input_row in select value from jsonb_array_elements(
      p_expected_intent->'ordered_inputs') loop
    input_count:=input_count+1;
    bound_input:=c.source_authority->'renderer_input_bindings'->(input_count-1);
    if bound_input is null
      or input_row->>'entity_id' is distinct from bound_input->>'entity_id'
      or input_row->>'role' is distinct from bound_input->>'role'
      or input_row->>'asset_id' is distinct from bound_input->>'asset_id'
      or input_row->>'checksum_sha256' is distinct from bound_input->>'checksum_sha256'
      or input_row->>'entity_id' is null
      or input_row->>'entity_id'=any(input_ids)
      or coalesce(input_row->>'role','')=''
      or coalesce(input_row->>'url','')=''
      or (p_expected_intent->>'operation'='image-to-video'
        and input_row->>'role' is distinct from
          (case input_count when 1 then 'opening_anchor' else 'closing_anchor' end))
      or (p_expected_intent->>'operation'='reference-to-video'
        and input_row->>'role' not in ('identity','state','place','look',
          'previous_frame','action_beat','storyboard','opening_anchor','closing_anchor'))
      or not exists(select 1 from jsonb_array_elements(decision.selected_moments) selected
        join public.morpheuswire_production_director_moments moment
          on moment.run_id=b.id and moment.id=(selected->>'moment_id')::uuid
        join public.morpheuswire_production_generated_media generated
          on generated.id=moment.generated_media_id and generated.run_id=b.id
        join public.morpheuswire_production_generated_media_current current_media
          on current_media.generated_media_id=generated.id
            and current_media.run_id=b.id and current_media.target_kind='frame'
            and current_media.target_id=generated.target_id
        join public.morpheuswire_generated_observation_proofs proof
          on proof.generated_media_id=generated.id and proof.run_id=b.id
            and proof.decision='accept'
        where selected->>'decision_id'=input_row->>'entity_id'
          and selected->>'generated_media_id'=moment.generated_media_id::text
          and generated.artifact_reference=selected->'artifact_reference'
          and selected#>>'{artifact_reference,artifact_id}'=input_row->>'asset_id'
          and selected#>>'{artifact_reference,sha256}'=
            input_row->>'checksum_sha256')
      then raise exception 'renderer_replay_ordered_input_stale'; end if;
    input_ids:=array_append(input_ids,input_row->>'entity_id');
  end loop;
  if input_count<>jsonb_array_length(c.source_authority->'renderer_input_bindings')
    or (p_expected_intent->>'operation'='image-to-video' and input_count not between 1 and 2)
    then raise exception 'renderer_replay_ordered_input_stale'; end if;
  if p_expected_intent->>'operation'='image-to-video' then
    if p_expected_intent#>>'{request_body,image_url}' is distinct from
        p_expected_intent#>>'{ordered_inputs,0,url}'
      or (input_count=2 and p_expected_intent#>>'{request_body,end_image_url}'
        is distinct from p_expected_intent#>>'{ordered_inputs,1,url}')
      or (input_count=1 and p_expected_intent#>>'{request_body,end_image_url}' is not null)
      then raise exception 'renderer_replay_body_inputs_changed'; end if;
  else
    if jsonb_typeof(p_expected_intent#>'{request_body,image_urls}') is distinct from 'array'
      then raise exception 'renderer_replay_body_inputs_changed'; end if;
    if jsonb_array_length(p_expected_intent#>'{request_body,image_urls}')<>input_count
      then raise exception 'renderer_replay_body_inputs_changed'; end if;
    for body_index in 1..jsonb_array_length(p_expected_intent->'ordered_inputs') loop
      if p_expected_intent#>>array['request_body','image_urls',(body_index-1)::text]
        is distinct from p_expected_intent#>>array['ordered_inputs',(body_index-1)::text,'url']
        then raise exception 'renderer_replay_body_inputs_changed'; end if;
    end loop;
  end if;
  select * into wallet from public.morpheuswire_media_item_charges
    where id=(a.media_wallet->>'item_charge_id')::uuid for share;
  if not found or wallet.status<>'reserved'
    or wallet.lease_token::text is distinct from a.media_wallet->>'lease_token'
    or wallet.project_id is distinct from p_project_id
    or wallet.user_id is distinct from p_owner_user_id
    or wallet.item_id is distinct from a.target_id
    or wallet.input_hash is distinct from a.request_digest
    or wallet.provider is distinct from a.tariff_snapshot->>'provider'
    or wallet.model is distinct from a.tariff_snapshot->>'model'
    or wallet.max_cost_usd*1000000<a.maximum_micro_usd
    or wallet.metadata->>'production_attempt_id' is distinct from a.id::text
    or not exists(select 1 from public.morpheuswire_media_execution_authorizations auth
      where auth.id=wallet.authorization_id and auth.status='authorized'
        and auth.actor_id=p_owner_user_id and auth.project_id=p_project_id
        and auth.stage='clips'
        and auth.authoring_revision=wallet.metadata->>'authoring_revision'
        and auth.authoring_revision=b.revision_stamp->>'story_revision'
        and auth.metadata->>'mode'='ms.director'
        and auth.metadata->>'production_run_id'=b.id::text)
    then raise exception 'renderer_replay_wallet_authority_stale'; end if;
  perform 1 from public.morpheuswire_usage_jobs
    where id=a.usage_job_id and project_id=p_project_id and user_id=p_owner_user_id;
  if not found or wallet.usage_job_id is distinct from a.usage_job_id
    then raise exception 'renderer_replay_usage_attribution_required'; end if;
  if b.committed_micro_usd::numeric+b.held_micro_usd>
      (b.plan->>'authorized_micro_usd')::numeric
    then raise exception 'renderer_replay_budget_authority_stale'; end if;
  return jsonb_build_object('valid',true,'attempt_id',a.id,'run_id',b.id,
    'project_id',p_project_id,'owner_user_id',p_owner_user_id,
    'request_digest',a.request_digest,
    'compiled_request_sha256',a.input_manifest->>'sha256',
    'job_id',p_job_id,'fence_version',p_fence_version);
end; $$;
revoke all on function public.morpheuswire_assert_renderer_replay_authority(
  uuid,uuid,text,uuid,uuid,bigint,jsonb)
  from public,anon,authenticated,service_role;

commit;
