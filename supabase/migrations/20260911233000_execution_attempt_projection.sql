-- Deferred read-model helpers. None may write authoritative production tables.
begin;

create function public.morpheuswire_attempt_trace_context(p_attempt_id uuid,p_historical boolean) returns jsonb
language plpgsql security definer set search_path=pg_catalog,public as $$
declare a jsonb; b jsonb; j jsonb; recovery jsonb; replacement jsonb; lineage jsonb;
  owner uuid; project text; run uuid; root uuid; parent uuid;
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
  return jsonb_build_object('attempt',a,'budget',b,'job',j,'recovery',recovery,
    'replacement',replacement,'lineage',lineage,'owner',owner,'project',project,'run',run,'root',root,
    'parent',parent,'state',state,'lifecycle',lifecycle,'stage',v_stage,'revisions',revisions,
    'historical',p_historical,'observed',observed);

end $$;
revoke all on function public.morpheuswire_attempt_trace_context(uuid,boolean) from public,anon,authenticated;

create function public.morpheuswire_ensure_trace_root(c jsonb) returns uuid
language plpgsql security definer set search_path=pg_catalog,public as $$
declare a jsonb:=c->'attempt'; b jsonb:=c->'budget'; j jsonb:=c->'job'; recovery jsonb:=c->'recovery';
  replacement jsonb:=c->'replacement'; lineage jsonb:=c->'lineage'; revisions jsonb:=c->'revisions';
  owner uuid:=(c->>'owner')::uuid; project text:=c->>'project'; run uuid:=(c->>'run')::uuid;
  root uuid:=(c->>'root')::uuid; parent uuid:=(c->>'parent')::uuid; agent uuid:=(c->>'agent')::uuid;
  p_attempt_id uuid:=(c#>>'{attempt,id}')::uuid; p_historical boolean:=(c->>'historical')::boolean;
  state text:=c->>'state'; lifecycle text:=c->>'lifecycle'; v_stage text:=c->>'stage';
  observed timestamptz:=(c->>'observed')::timestamptz;
begin
  insert into public.morpheuswire_execution_spans(id,span_id,trace_id,project_id,owner_user_id,production_run_id,
    operation,stage,actor_type,actor_name,status,reason_code,metadata)
  values(root,root,run,project,owner,run,'production_run','execution','system','morpheus','running','execution_observed',
    jsonb_build_object('historical_projection',p_historical)) on conflict(id) do nothing;
  return root;
end $$;
revoke all on function public.morpheuswire_ensure_trace_root(jsonb) from public,anon,authenticated;

create function public.morpheuswire_ensure_job_span(c jsonb) returns uuid
language plpgsql security definer set search_path=pg_catalog,public as $$
declare a jsonb:=c->'attempt'; b jsonb:=c->'budget'; j jsonb:=c->'job'; recovery jsonb:=c->'recovery';
  replacement jsonb:=c->'replacement'; lineage jsonb:=c->'lineage'; revisions jsonb:=c->'revisions';
  owner uuid:=(c->>'owner')::uuid; project text:=c->>'project'; run uuid:=(c->>'run')::uuid;
  root uuid:=(c->>'root')::uuid; parent uuid:=(c->>'parent')::uuid; agent uuid:=(c->>'agent')::uuid;
  p_attempt_id uuid:=(c#>>'{attempt,id}')::uuid; p_historical boolean:=(c->>'historical')::boolean;
  state text:=c->>'state'; lifecycle text:=c->>'lifecycle'; v_stage text:=c->>'stage';
  observed timestamptz:=(c->>'observed')::timestamptz;
begin
  if a->>'job_id' is not null then
    parent:=extensions.uuid_generate_v5((a->>'job_id')::uuid,'morpheus.execution.job/v1');
    perform public.morpheuswire_start_execution_span(owner,jsonb_build_object(
      'span_id',parent,'trace_id',run,'parent_span_id',root,'project_id',project,'owner_user_id',owner,
      'production_run_id',run,'pipeline_job_id',a->>'job_id','stage',v_stage,'operation',coalesce(j->>'job_key',v_stage),
      'actor_type','worker','actor_name','pipeline_worker')||revisions);
  end if;
  return parent;
end $$;
revoke all on function public.morpheuswire_ensure_job_span(jsonb) from public,anon,authenticated;

create function public.morpheuswire_logical_agent_attempt(p_attempt_id uuid,p_run_id uuid) returns uuid
language plpgsql security definer set search_path=pg_catalog,public as $$
declare current_id uuid:=p_attempt_id; original uuid; visited uuid[]:='{}';
begin
  loop
    if current_id=any(visited) or cardinality(visited)>=64 then raise exception 'execution_replacement_lineage_invalid'; end if;
    visited:=array_append(visited,current_id);
    select original_attempt_id into original from public.morpheuswire_reasoning_replacements
      where replacement_attempt_id=current_id and run_id=p_run_id;
    if not found then return current_id; end if;
    current_id:=original;
  end loop;
end $$;
revoke all on function public.morpheuswire_logical_agent_attempt(uuid,uuid) from public,anon,authenticated;

create function public.morpheuswire_project_agent_attempt(c jsonb) returns uuid
language plpgsql security definer set search_path=pg_catalog,public as $$
declare a jsonb:=c->'attempt'; b jsonb:=c->'budget'; j jsonb:=c->'job'; recovery jsonb:=c->'recovery';
  replacement jsonb:=c->'replacement'; lineage jsonb:=c->'lineage'; revisions jsonb:=c->'revisions';
  owner uuid:=(c->>'owner')::uuid; project text:=c->>'project'; run uuid:=(c->>'run')::uuid;
  root uuid:=(c->>'root')::uuid; parent uuid:=(c->>'parent')::uuid; agent uuid:=(c->>'agent')::uuid;
  p_attempt_id uuid:=(c#>>'{attempt,id}')::uuid; p_historical boolean:=(c->>'historical')::boolean;
  state text:=c->>'state'; lifecycle text:=c->>'lifecycle'; v_stage text:=c->>'stage';
  observed timestamptz:=(c->>'observed')::timestamptz;
  logical uuid; source jsonb; role_name text; agent_name text; target text;
begin
  logical:=public.morpheuswire_logical_agent_attempt(p_attempt_id,run);
  select to_jsonb(x) into source from public.morpheuswire_production_attempts x where id=logical and run_id=run;
  if source is null then raise exception 'execution_logical_agent_unavailable'; end if;
  agent:=extensions.uuid_generate_v5(logical,'morpheus.execution.agent/v1');
  role_name:=case split_part(source->>'target_id',':',-1)
    when 'observer' then 'observer' when 'director' then 'director' when 'owner' then 'story_owner'
    when 'av_audit' then 'observer' else 'agent' end;
  agent_name:=case when role_name in ('observer','director') then
    case when v_stage='clips' then 'clip_' else 'frame_' end||role_name else role_name end;
  target:=regexp_replace(source->>'target_id',':(observer|director|owner|av_audit)$','');
  if not exists(select 1 from public.morpheuswire_execution_spans where id=agent) then
    perform public.morpheuswire_start_execution_span(owner,jsonb_build_object(
      'span_id',agent,'trace_id',run,'parent_span_id',parent,'project_id',project,'owner_user_id',owner,
      'production_run_id',run,'pipeline_job_id',a->>'job_id','stage',v_stage,'operation',agent_name,
      'actor_type','agent','actor_name',agent_name,'attempt_id',logical,
      'input_reference',source->'input_manifest',
      'metadata',jsonb_build_object('logical_attempt_id',logical,'target_id',target,'purpose',source->>'purpose',
        'agent_role',role_name,'historical_projection',p_historical))||revisions);
  end if;
  perform public.morpheuswire_record_traced_agent(owner,jsonb_build_object(
    'span_id',agent,'trace_id',run,'project_id',project,'production_run_id',run,'pipeline_job_id',a->>'job_id',
    'parent_span_id',parent,'attempt_id',logical,'agent_name',agent_name,'agent_role',role_name,
    'target_id',target,'purpose',source->>'purpose','stage',v_stage,'operation',agent_name,
    'provider',source#>>'{tariff_snapshot,provider}','model',source#>>'{tariff_snapshot,model}',
    'input_reference',source->'input_manifest'));
  update public.morpheuswire_execution_spans set
    started_at=coalesce((source->>'created_at')::timestamptz,started_at),
    metadata=metadata||jsonb_build_object('source_created_at',source->'created_at') where id=agent;
  update public.morpheuswire_agent_runs set created_at=coalesce((source->>'created_at')::timestamptz,created_at)
    where span_id=agent;
  return agent;
end $$;
revoke all on function public.morpheuswire_project_agent_attempt(jsonb) from public,anon,authenticated;

create function public.morpheuswire_project_provider_attempt(c jsonb) returns void
language plpgsql security definer set search_path=pg_catalog,public as $$
declare a jsonb:=c->'attempt'; b jsonb:=c->'budget'; j jsonb:=c->'job'; recovery jsonb:=nullif(c->'recovery','null'::jsonb);
  replacement jsonb:=nullif(c->'replacement','null'::jsonb); lineage jsonb:=nullif(c->'lineage','null'::jsonb); revisions jsonb:=c->'revisions';
  owner uuid:=(c->>'owner')::uuid; project text:=c->>'project'; run uuid:=(c->>'run')::uuid;
  root uuid:=(c->>'root')::uuid; parent uuid:=(c->>'parent')::uuid; agent uuid:=(c->>'agent')::uuid;
  p_attempt_id uuid:=(c#>>'{attempt,id}')::uuid; p_historical boolean:=(c->>'historical')::boolean;
  state text:=c->>'state'; lifecycle text:=c->>'lifecycle'; v_stage text:=c->>'stage';
  observed timestamptz:=(c->>'observed')::timestamptz;
  prior public.morpheuswire_execution_spans;
  occurred timestamptz; started timestamptz; finished timestamptz; accuracy text;
begin
  select * into prior from public.morpheuswire_execution_spans where id=p_attempt_id for update;
  occurred:=case when replacement is not null then (replacement->>'created_at')::timestamptz
    when lifecycle in ('recovery_window_active','response_unavailable','recovery_window_exhausted')
      then (recovery->>'last_checked_at')::timestamptz else (a->>'updated_at')::timestamptz end;
  started:=coalesce(prior.started_at,case when not p_historical then (a->>'created_at')::timestamptz end,observed);
  accuracy:=case when prior.metadata->>'historical_projection'='true' then 'observed'
    when p_historical then coalesce(prior.time_accuracy,'observed')
    when a->>'created_at' is not null and occurred is not null then 'exact' else 'observed' end;
  finished:=case when state in ('complete','failed','canceled') then coalesce(prior.ended_at,
    case when accuracy='exact' then occurred end,observed) end;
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
  -- New events retain source time; historical observations never invent it.
  update public.morpheuswire_execution_spans set status=state,reason_code='provider_'||lifecycle,
    pipeline_job_id=(a->>'job_id')::uuid,stage=v_stage,parent_span_id=parent,
    provider_request_id=a->>'provider_request_id',input_reference=a->'input_manifest',
    output_reference=a->'response_manifest',diagnostic_reference=coalesce(recovery->'diagnostic_reference',a->'diagnostic_manifests'->-1),
    time_accuracy=accuracy,started_at=started,
    wait_kind=case when state='waiting' then 'provider_response' when lifecycle='response_unavailable' then 'replacement_authorization' end,
    wait_target=case when state in ('running','waiting','blocked') then a->>'provider_request_id' end,
    next_action_at=case when state='waiting' then (recovery->>'next_check_at')::timestamptz end,
    timeout_at=case when state='waiting' then (recovery->>'expires_at')::timestamptz end,
    build_revision=case when p_historical or prior.metadata->>'historical_projection'='true' then prior.build_revision else revisions->>'worker_build_revision' end,
    dispatch_revision=case when p_historical or prior.metadata->>'historical_projection'='true' then prior.dispatch_revision else revisions->>'dispatch_revision' end,
    worker_build_revision=case when p_historical or prior.metadata->>'historical_projection'='true' then prior.worker_build_revision else revisions->>'worker_build_revision' end,
    web_build_revision=case when p_historical or prior.metadata->>'historical_projection'='true' then prior.web_build_revision else revisions->>'web_build_revision' end,
    source_revision=revisions->>'source_revision',project_revision=revisions->>'project_revision',
    ended_at=finished,
    duration_ms=case when accuracy='exact' and finished>=started then (extract(epoch from finished-started)*1000)::bigint end,
    metadata=metadata||jsonb_build_object('lifecycle',lifecycle,'financial_state',
      case when a->>'actual_micro_usd' is not null then 'settled' when a->>'status'='reserved' then 'reserved'
      when a->>'status'='canceled' then 'released' else 'unresolved' end,
      'maximum_micro_usd',a->'maximum_micro_usd','actual_micro_usd',a->'actual_micro_usd',
      'request_sha256',a->>'request_digest','output_persisted',a->>'artifact_id' is not null,
      'response_persisted',a->>'response_manifest' is not null,'target_id',a->>'target_id','purpose',a->>'purpose',
      'replacement_status',case when replacement is not null then 'authorized' when lifecycle='response_unavailable' then 'replacement_required' end,
      'replacement_attempt_id',replacement->>'replacement_attempt_id','original_attempt_id',lineage->>'original_attempt_id',
      'superseded',replacement is not null,'observed_at',observed,'occurred_at',occurred,
      'source_created_at',a->'created_at','source_updated_at',a->'updated_at')
      ||case when not p_historical and (prior.metadata->>'lifecycle' is distinct from lifecycle)
        then jsonb_build_object(lifecycle||'_at',occurred) else '{}'::jsonb end,
    updated_at=observed where id=p_attempt_id;
  if coalesce(current_setting('morpheus.observability_projection',true),'')<>'true'
    and prior.metadata->>'lifecycle' is distinct from lifecycle then
    insert into public.morpheuswire_state_transitions(trace_id,project_id,owner_user_id,production_run_id,
      entity_type,entity_id,from_state,to_state,reason_code,reason_reference,span_id,occurred_at,observed_at)
    values(run,project,owner,run,'production_attempt',p_attempt_id::text,prior.metadata->>'lifecycle',lifecycle,
      case when p_historical then 'historical_state_observed' else 'provider_'||lifecycle end,a->'diagnostic_manifests'->-1,p_attempt_id,
      case when not p_historical then occurred end,observed);
  end if;

end $$;
revoke all on function public.morpheuswire_project_provider_attempt(jsonb) from public,anon,authenticated;

create function public.morpheuswire_refresh_logical_agent(c jsonb) returns void
language plpgsql security definer set search_path=pg_catalog,public as $$
declare a jsonb:=c->'attempt'; b jsonb:=c->'budget'; j jsonb:=c->'job'; recovery jsonb:=nullif(c->'recovery','null'::jsonb);
  replacement jsonb:=nullif(c->'replacement','null'::jsonb); lineage jsonb:=nullif(c->'lineage','null'::jsonb); revisions jsonb:=c->'revisions';
  owner uuid:=(c->>'owner')::uuid; project text:=c->>'project'; run uuid:=(c->>'run')::uuid;
  root uuid:=(c->>'root')::uuid; parent uuid:=(c->>'parent')::uuid; agent uuid:=(c->>'agent')::uuid;
  p_attempt_id uuid:=(c#>>'{attempt,id}')::uuid; p_historical boolean:=(c->>'historical')::boolean;
  state text:=c->>'state'; lifecycle text:=c->>'lifecycle'; v_stage text:=c->>'stage';
  observed timestamptz:=(c->>'observed')::timestamptz;
  leaf uuid; next_leaf uuid; visited uuid[]:='{}'; leaf_context jsonb;
begin
  leaf:=public.morpheuswire_logical_agent_attempt(p_attempt_id,run);
  loop
    if leaf=any(visited) or cardinality(visited)>=64 then raise exception 'execution_replacement_lineage_invalid'; end if;
    visited:=array_append(visited,leaf);
    select replacement_attempt_id into next_leaf from public.morpheuswire_reasoning_replacements
      where original_attempt_id=leaf and run_id=run;
    if not found then exit; end if;
    leaf:=next_leaf;
  end loop;
  if exists(select 1 from public.morpheuswire_production_attempts where id=leaf and run_id=run) then
    leaf_context:=public.morpheuswire_attempt_trace_context(leaf,p_historical);
    a:=leaf_context->'attempt'; recovery:=leaf_context->'recovery';
    state:=leaf_context->>'state'; lifecycle:=leaf_context->>'lifecycle';
  else
    -- Authorization can commit before the replacement reservation. Keep the
    -- logical agent open, while the original provider remains superseded.
    a:=jsonb_build_object('job_id',a->>'job_id'); recovery:=null;
    state:='waiting'; lifecycle:='replacement_authorized';
  end if;
    update public.morpheuswire_execution_spans set status=state,reason_code='provider_'||lifecycle,
      pipeline_job_id=(a->>'job_id')::uuid,stage=v_stage,
      parent_span_id=case when a->>'job_id' is not null then extensions.uuid_generate_v5((a->>'job_id')::uuid,'morpheus.execution.job/v1') else root end,
      provider_request_id=a->>'provider_request_id',output_reference=a->'response_manifest',
      diagnostic_reference=coalesce(recovery->'diagnostic_reference',a->'diagnostic_manifests'->-1),
      time_accuracy=case when not p_historical and metadata->>'historical_projection' is distinct from 'true'
        and metadata->>'source_created_at' is not null
        and a->>'updated_at' is not null then 'exact' else 'observed' end,
      wait_kind=case when state='waiting' then 'provider_response' when lifecycle='response_unavailable' then 'replacement_authorization' end,
      wait_target=case when state in ('running','waiting','blocked') then a->>'provider_request_id' end,
      next_action_at=case when state='waiting' then (recovery->>'next_check_at')::timestamptz end,
      timeout_at=case when state='waiting' then (recovery->>'expires_at')::timestamptz end,
      ended_at=case when state in ('complete','failed','canceled') then coalesce((a->>'updated_at')::timestamptz,ended_at,observed) end,
      updated_at=observed where id=agent;
    update public.morpheuswire_agent_runs set status=state,provider_request_id=a->>'provider_request_id',
      pipeline_job_id=(a->>'job_id')::uuid,stage=v_stage,response_reference=a->'response_manifest',
      response_sha256=a#>>'{response_manifest,sha256}',completed_at=case when state in ('complete','failed','canceled')
        then coalesce((a->>'updated_at')::timestamptz,completed_at,observed) end
      where span_id=agent;

  update public.morpheuswire_execution_spans set metadata=metadata||jsonb_build_object('active_attempt_id',leaf,
    'observed_at',observed),wait_kind=case when lifecycle='replacement_authorized' then 'replacement_submission' else wait_kind end
    where id=agent;
end $$;
revoke all on function public.morpheuswire_refresh_logical_agent(jsonb) from public,anon,authenticated;

create function public.morpheuswire_project_attempt_trace(p_attempt_id uuid,p_historical boolean default false) returns void
language plpgsql security definer set search_path=pg_catalog,public as $$
declare c jsonb; parent uuid; agent uuid;
begin
  c:=public.morpheuswire_attempt_trace_context(p_attempt_id,p_historical);
  perform public.morpheuswire_ensure_trace_root(c);
  parent:=public.morpheuswire_ensure_job_span(c);
  c:=c||jsonb_build_object('parent',parent);
  if c#>>'{attempt,category}'='agent' then
    agent:=public.morpheuswire_project_agent_attempt(c);
    c:=c||jsonb_build_object('parent',agent,'agent',agent);
  end if;
  perform public.morpheuswire_project_provider_attempt(c);
  if agent is not null then perform public.morpheuswire_refresh_logical_agent(c); end if;
end $$;
revoke all on function public.morpheuswire_project_attempt_trace(uuid,boolean) from public,anon,authenticated;

grant execute on function public.morpheuswire_project_attempt_trace(uuid,boolean) to service_role;
commit;
