-- Read-model only. Preserve the authoritative job result cause, with existing
-- owner scoping and grants. Never mutate run, job, recovery or financial state.
create or replace function public.morpheuswire_refresh_run_diagnostic(p_project_id text,p_owner_user_id uuid,p_run_id uuid)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare r jsonb; b jsonb; j jsonb; a jsonb; recovery jsonb; replacement jsonb; active jsonb;
  result jsonb; state text; stage text; reason text; last_success text; action text; snapshot jsonb;
  saved public.morpheuswire_run_diagnostics;
begin
  select to_jsonb(x) into r from public.morpheuswire_production_runs x
    where run_id=p_run_id and project_id=p_project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'execution_run_unavailable'; end if;
  select to_jsonb(x) into b from public.morpheuswire_production_budgets x where id=p_run_id;
  j:=public.morpheuswire_current_execution_job(p_project_id,p_owner_user_id,p_run_id);
  result:=coalesce(j#>'{payload,ms_director_result}',j->'result','{}'::jsonb);
  stage:=coalesce(result->>'stage',j#>>'{payload,ms_director,operation}','prepare');
  state:=case when r->>'status'='closed' then 'canceled' when j->>'status'='running' then 'running'
    when j->>'status'='queued' and result->>'status' in ('awaiting_provider','awaiting_reservation') then 'waiting'
    when j->>'status'='queued' then 'pending' when j->>'status'='error' then 'blocked'
    when j->>'status'='complete' then 'complete' else 'pending' end;
  reason:=coalesce(case when state in ('blocked','waiting') then coalesce(nullif(result->>'reason_code',''),nullif(result->>'reason','')) end,case state when 'blocked' then 'production_input_required'
    when 'waiting' then 'provider_wait' when 'canceled' then 'owner_stop' else 'execution_'||state end);
  select jsonb_build_object('span_id',span_id,'operation',operation,'actor_type',actor_type,'actor_name',actor_name,
      'status',status,'attempt_id',attempt_id,'provider_request_id',provider_request_id,'build_revision',build_revision,
      'wait_kind',wait_kind,'wait_target',wait_target,'next_action_at',next_action_at,'timeout_at',timeout_at)
    into active from public.morpheuswire_execution_spans where production_run_id=p_run_id
      and status in ('running','waiting','failed','blocked') and parent_span_id is not null
    order by updated_at desc,id desc limit 1;
  select operation into last_success from public.morpheuswire_execution_spans
    where production_run_id=p_run_id and status='complete' and output_reference is not null
    order by ended_at desc,id desc limit 1;
  select to_jsonb(x) into a from public.morpheuswire_production_attempts x where run_id=p_run_id
    order by (status in ('submitted','submitting','reconcile_required') and not exists(
      select 1 from public.morpheuswire_reasoning_replacements rr where rr.original_attempt_id=x.id)) desc,
      (job_id=(j->>'id')::uuid) desc nulls last,updated_at desc,id desc limit 1;
  if last_success is null then
    select case category when 'image' then 'image_generation' when 'video' then 'video_generation' else 'agent_response' end
      into last_success from public.morpheuswire_production_attempts where run_id=p_run_id and status='complete'
      order by updated_at desc,id desc limit 1;
  end if;
  if a is not null then
    select to_jsonb(x) into recovery from public.morpheuswire_provider_recovery x where attempt_id=(a->>'id')::uuid;
    select to_jsonb(x) into replacement from public.morpheuswire_reasoning_replacements x
      where run_id=p_run_id and original_attempt_id=(a->>'id')::uuid limit 1;
  end if;
  if state='blocked' and recovery->>'status'='response_unavailable'
    and recovery->>'provider_request_id'=a->>'provider_request_id'
    and a->>'status'='submitted' and a->>'actual_micro_usd' is null then
    reason:='provider_response_unavailable';
    if b->>'state'='authorized' and r#>>'{context,review_policy}'='automatic_clear' then
      action:=case when replacement is null then 'authorize_replacement' else 'resume_authorized_replacement' end;
    end if;
  end if;
  snapshot:=jsonb_build_object('status',state,'stage',stage,'reason_code',reason,
    'execution_state',state,
    'source_error',case when state in ('blocked','waiting') then jsonb_strip_nulls(jsonb_build_object(
      'system',result#>'{source_error,system}','code',result#>'{source_error,code}',
      'pointer',result#>'{source_error,pointer}')) end,
    'runtime_classification',case when state in ('blocked','waiting') then jsonb_strip_nulls(jsonb_build_object(
      'code',result#>'{runtime_classification,code}','class',result#>'{runtime_classification,class}',
      'repairability',result#>'{runtime_classification,repairability}',
      'requires_user_input',result#>'{runtime_classification,requires_user_input}')) end,
    'requires_user_input',case when state in ('blocked','waiting') then result->'requires_user_input' end,
    'repair_classification',case when state in ('blocked','waiting') then result->'repair_classification' end,
    'diagnostic_reference',case when state in ('blocked','waiting') then result->'diagnostic_reference' end,
    'last_successful_stage',last_success,'active_span',active,
    'attempt',case when a is null then null else jsonb_build_object('id',a->'id','provider_request_id',a->'provider_request_id',
      'status',a->'status','maximum_micro_usd',a->'maximum_micro_usd','actual_micro_usd',a->'actual_micro_usd',
      'financial_liability',case when a->>'actual_micro_usd' is not null then 'settled'
        when a->>'status' in ('submitted','submitting','reconcile_required') then 'unresolved' else 'reserved' end,
      'response_persisted',a->>'response_manifest' is not null,'artifact_id',a->'artifact_id') end,
    'recovery',jsonb_build_object('action_required',action,'window',recovery,
      'replacement_attempt_id',replacement->'replacement_attempt_id',
      'replacement_status',case when replacement is not null then 'authorized' when action='authorize_replacement' then 'required' end),
    'spend',jsonb_build_object('committed_micro_usd',b->'committed_micro_usd','held_micro_usd',b->'held_micro_usd','state',b->'state'),
    'job_updated_at',j->'updated_at',
    'builds',jsonb_build_object('dispatch_revision',j#>>'{payload,dispatch_revision}',
      'worker_build_revision',j#>>'{payload,worker_build_revision}',
      'web_build_revision',coalesce(j#>>'{payload,web_build_revision}',r#>>'{context,web_build_revision}')),
    'build_alignment',case
      when nullif(j#>>'{payload,dispatch_revision}','dev') is null
        or nullif(j#>>'{payload,worker_build_revision}','dev') is null then 'attribution_unknown'
      when j#>>'{payload,dispatch_revision}'<>j#>>'{payload,worker_build_revision}' then 'execution_revision_mismatch'
      when nullif(coalesce(j#>>'{payload,web_build_revision}',r#>>'{context,web_build_revision}'),'dev') is null then 'attribution_unknown'
      else 'aligned' end);
  insert into public.morpheuswire_run_diagnostics(production_run_id,trace_id,project_id,owner_user_id,pipeline_job_id,
    status,stage,reason_code,last_successful_stage,active_span_id,diagnostic_reference,snapshot)
  values(p_run_id,p_run_id,p_project_id,p_owner_user_id,(j->>'id')::uuid,state,stage,reason,last_success,
    (active->>'span_id')::uuid,case when state in ('blocked','waiting') then result->'diagnostic_reference' end,snapshot)
  on conflict(production_run_id) do update set pipeline_job_id=excluded.pipeline_job_id,status=excluded.status,stage=excluded.stage,
    reason_code=excluded.reason_code,last_successful_stage=excluded.last_successful_stage,active_span_id=excluded.active_span_id,
    diagnostic_reference=excluded.diagnostic_reference,snapshot=excluded.snapshot,updated_at=clock_timestamp()
  returning * into saved;
  return to_jsonb(saved);
end $$;
