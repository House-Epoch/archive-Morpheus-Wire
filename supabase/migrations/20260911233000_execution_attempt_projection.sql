-- Deferred read-model projection. Never run this inside financial transactions.
-- The durable outbox schedules it after the authoritative transaction commits.
begin;

create function public.morpheuswire_project_attempt_trace(p_attempt_id uuid,p_historical boolean default false)
returns void language plpgsql security definer set search_path=pg_catalog,public as $$
declare a jsonb; b jsonb; j jsonb; recovery jsonb; replacement jsonb; lineage jsonb; prior public.morpheuswire_execution_spans;
  owner uuid; project text; run uuid; root uuid; parent uuid; agent uuid;
  state text; lifecycle text; v_stage text; revisions jsonb; observed timestamptz:=clock_timestamp();
begin
  select to_jsonb(x) into a from public.morpheuswire_production_attempts x where id=p_attempt_id;
  if a is null then raise exception 'execution_attempt_unavailable'; end if;
  run:=(a->>'run_id')::uuid;
  select to_jsonb(x) into recovery from public.morpheuswire_provider_recovery x where attempt_id=p_attempt_id;
  select to_jsonb(x) into replacement from public.morpheuswire_reasoning_replacements x where original_attempt_id=p_attempt_id;
  select to_jsonb(x) into lineage from public.morpheuswire_reasoning_replacements x where replacement_attempt_id=p_attempt_id;
  select to_jsonb(x) into b from public.morpheuswire_production_budgets x where id=run;
  project:=b->>'project_id'; owner:=(b->>'owner_user_id')::uuid;
  select to_jsonb(x) into j from public.morpheuswire_pipeline_jobs x where id=(a->>'job_id')::uuid;
  if j is not null and (j->>'project_id'<>project or j->>'owner_user_id'<>owner::text) then
    raise exception 'execution_attempt_job_mismatch';
  end if;
  v_stage:=coalesce(j#>>'{payload,ms_director,operation}',case a->>'category' when 'image' then 'frames' when 'video' then 'clips' else 'prepare' end);
  root:=extensions.uuid_generate_v5(run,'morpheus.execution.root/v1'); parent:=root;
  revisions:=jsonb_strip_nulls(jsonb_build_object('project_revision',a#>>'{revision_stamp,board_revision}',
    'source_revision',coalesce(j->>'expected_authoring_revision',j#>>'{payload,expected_authoring_revision}'),
    'dispatch_revision',j#>>'{payload,dispatch_revision}',
    'worker_build_revision',j#>>'{payload,worker_build_revision}',
    'web_build_revision',j#>>'{payload,web_build_revision}'));
  insert into public.morpheuswire_execution_spans(id,span_id,trace_id,project_id,owner_user_id,production_run_id,
    operation,stage,actor_type,actor_name,status,reason_code,metadata)
  values(root,root,run,project,owner,run,'production_run','execution','system','morpheus','running','execution_observed',
    jsonb_build_object('historical_projection',p_historical)) on conflict(id) do nothing;
  if a->>'job_id' is not null then
    parent:=extensions.uuid_generate_v5((a->>'job_id')::uuid,'morpheus.execution.job/v1');
    perform public.morpheuswire_start_execution_span(owner,jsonb_build_object(
      'span_id',parent,'trace_id',run,'parent_span_id',root,'project_id',project,'owner_user_id',owner,
      'production_run_id',run,'pipeline_job_id',a->>'job_id','stage',v_stage,'operation',coalesce(j->>'job_key',v_stage),
      'actor_type','worker','actor_name','pipeline_worker')||revisions);
  end if;
  lifecycle:=case when a->>'status'='reconcile_required' then 'settlement_required'
    when a->>'status'='submitted' and a->'response_manifest' not in ('null'::jsonb) then 'response_received'
    else a->>'status' end;
  state:=case a->>'status' when 'reserved' then 'pending' when 'complete' then
    case a->>'outcome' when 'provider_failed' then 'failed' else 'complete' end
    when 'canceled' then 'canceled' when 'reconcile_required' then 'blocked' else 'running' end;
  if a->>'status' not in ('complete','canceled') then
    if replacement is not null then
      state:='complete'; lifecycle:='replaced_pending_reconciliation';
    elsif recovery->>'status'='waiting' then
      state:='waiting'; lifecycle:='recovery_window_active';
    elsif recovery->>'status'='response_unavailable' then
      state:='blocked'; lifecycle:='response_unavailable';
    elsif recovery->>'status'='reconciliation_required' then
      state:='blocked'; lifecycle:='recovery_window_exhausted';
    end if;
  end if;
  agent:=extensions.uuid_generate_v5(p_attempt_id,'morpheus.execution.agent/v1');
  if a->>'category'='agent' then
    if not exists(select 1 from public.morpheuswire_execution_spans where id=agent) then
    perform public.morpheuswire_start_execution_span(owner,jsonb_build_object(
      'span_id',agent,'trace_id',run,'parent_span_id',parent,'project_id',project,'owner_user_id',owner,
      'production_run_id',run,'pipeline_job_id',a->>'job_id','stage',v_stage,'operation','agent_'||split_part(a->>'target_id',':',-1),
      'actor_type','agent','actor_name',a->>'target_id','attempt_id',p_attempt_id,
      'provider',a#>>'{tariff_snapshot,provider}','model',a#>>'{tariff_snapshot,model}',
      'input_reference',a->'input_manifest')||revisions);
    end if;
    perform public.morpheuswire_record_traced_agent(owner,jsonb_build_object(
      'span_id',agent,'trace_id',run,'project_id',project,'production_run_id',run,'pipeline_job_id',a->>'job_id',
      'parent_span_id',parent,'attempt_id',p_attempt_id,'agent_name',a->>'target_id','agent_role',a->>'purpose',
      'stage',v_stage,'operation',a->>'target_id','provider',a#>>'{tariff_snapshot,provider}',
      'model',a#>>'{tariff_snapshot,model}','input_reference',a->'input_manifest'));
    parent:=agent;
  end if;
  select * into prior from public.morpheuswire_execution_spans where id=p_attempt_id for update;
  if not found then
    perform public.morpheuswire_start_execution_span(owner,jsonb_build_object(
      'span_id',p_attempt_id,'trace_id',run,'parent_span_id',parent,'project_id',project,'owner_user_id',owner,
      'production_run_id',run,'pipeline_job_id',a->>'job_id','stage',v_stage,
      'operation',coalesce(a#>>'{tariff_snapshot,operation}',a->>'category'),
      'actor_type','provider','actor_name',a#>>'{tariff_snapshot,provider}','attempt_id',p_attempt_id,
      'provider',a#>>'{tariff_snapshot,provider}','model',a#>>'{tariff_snapshot,model}',
      'input_reference',a->'input_manifest',
      'metadata',jsonb_build_object('historical_projection',p_historical,'observed_at',observed))||revisions);
  end if;
  -- Lifecycle times record observed transactions, never invented historic times.
  update public.morpheuswire_execution_spans set status=state,reason_code='provider_'||lifecycle,
    pipeline_job_id=(a->>'job_id')::uuid,stage=v_stage,parent_span_id=parent,
    provider_request_id=a->>'provider_request_id',input_reference=a->'input_manifest',
    output_reference=a->'response_manifest',diagnostic_reference=coalesce(recovery->'diagnostic_reference',a->'diagnostic_manifests'->-1),
    time_accuracy='observed',
    wait_kind=case when state='waiting' then 'provider_response' when lifecycle='response_unavailable' then 'replacement_authorization' end,
    wait_target=case when state in ('running','waiting','blocked') then a->>'provider_request_id' end,
    next_action_at=case when state='waiting' then (recovery->>'next_check_at')::timestamptz end,
    timeout_at=case when state='waiting' then (recovery->>'expires_at')::timestamptz end,
    build_revision=revisions->>'worker_build_revision',dispatch_revision=revisions->>'dispatch_revision',
    worker_build_revision=revisions->>'worker_build_revision',web_build_revision=revisions->>'web_build_revision',
    source_revision=revisions->>'source_revision',project_revision=revisions->>'project_revision',
    ended_at=case when state in ('complete','failed','canceled') then coalesce(ended_at,observed) end,
    duration_ms=null,
    metadata=metadata||jsonb_build_object('lifecycle',lifecycle,'financial_state',
      case when a->>'actual_micro_usd' is not null then 'settled' when a->>'status'='reserved' then 'reserved'
      when a->>'status'='canceled' then 'released' else 'unresolved' end,
      'maximum_micro_usd',a->'maximum_micro_usd','actual_micro_usd',a->'actual_micro_usd',
      'request_sha256',a->>'request_digest','output_persisted',a->>'artifact_id' is not null,
      'response_persisted',a->>'response_manifest' is not null,'target_id',a->>'target_id','purpose',a->>'purpose',
      'replacement_status',case when replacement is not null then 'authorized' when lifecycle='response_unavailable' then 'replacement_required' end,
      'replacement_attempt_id',replacement->>'replacement_attempt_id','original_attempt_id',lineage->>'original_attempt_id',
      'superseded',replacement is not null,'observed_at',observed)
      ||case when not p_historical and (prior.metadata->>'lifecycle' is distinct from lifecycle)
        then jsonb_build_object(lifecycle||'_at',observed) else '{}'::jsonb end,
    updated_at=observed where id=p_attempt_id;
  if coalesce(current_setting('morpheus.observability_projection',true),'')<>'true'
    and prior.metadata->>'lifecycle' is distinct from lifecycle then
    insert into public.morpheuswire_state_transitions(trace_id,project_id,owner_user_id,production_run_id,
      entity_type,entity_id,from_state,to_state,reason_code,reason_reference,span_id)
    values(run,project,owner,run,'production_attempt',p_attempt_id::text,prior.metadata->>'lifecycle',lifecycle,
      case when p_historical then 'historical_state_observed' else 'provider_'||lifecycle end,a->'diagnostic_manifests'->-1,p_attempt_id);
  end if;
  if a->>'category'='agent' then
    update public.morpheuswire_execution_spans set status=state,reason_code='provider_'||lifecycle,
      pipeline_job_id=(a->>'job_id')::uuid,stage=v_stage,
      parent_span_id=case when a->>'job_id' is not null then extensions.uuid_generate_v5((a->>'job_id')::uuid,'morpheus.execution.job/v1') else root end,
      provider_request_id=a->>'provider_request_id',output_reference=a->'response_manifest',
      diagnostic_reference=coalesce(recovery->'diagnostic_reference',a->'diagnostic_manifests'->-1),time_accuracy='observed',
      wait_kind=case when state='waiting' then 'provider_response' when lifecycle='response_unavailable' then 'replacement_authorization' end,
      wait_target=case when state in ('running','waiting','blocked') then a->>'provider_request_id' end,
      next_action_at=case when state='waiting' then (recovery->>'next_check_at')::timestamptz end,
      timeout_at=case when state='waiting' then (recovery->>'expires_at')::timestamptz end,
      ended_at=case when state in ('complete','failed','canceled') then coalesce(ended_at,observed) end,
      updated_at=observed where id=agent;
    update public.morpheuswire_agent_runs set status=state,provider_request_id=a->>'provider_request_id',
      pipeline_job_id=(a->>'job_id')::uuid,stage=v_stage,response_reference=a->'response_manifest',
      response_sha256=a#>>'{response_manifest,sha256}',completed_at=case when state in ('complete','failed','canceled') then coalesce(completed_at,observed) end
      where span_id=agent;
  end if;
end $$;

revoke all on function public.morpheuswire_project_attempt_trace(uuid,boolean) from public,anon,authenticated;
grant execute on function public.morpheuswire_project_attempt_trace(uuid,boolean) to service_role;
commit;
