-- Canonical durable execution telemetry. Existing financial tables retain authority.
begin;

create table public.morpheuswire_execution_spans (
  id uuid primary key,
  trace_id uuid not null,
  span_id uuid not null unique,
  parent_span_id uuid,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  pipeline_job_id uuid,
  production_run_id uuid,
  stage text not null check (length(stage) between 1 and 100),
  operation text not null check (length(operation) between 1 and 160),
  actor_type text not null check (actor_type in ('agent','provider','worker','validator','database','storage','studio','system')),
  actor_name text,
  status text not null default 'pending' check (status in ('pending','running','waiting','complete','failed','blocked','canceled')),
  started_at timestamptz not null default clock_timestamp(),
  ended_at timestamptz,
  duration_ms bigint check (duration_ms >= 0),
  correlation_id text,
  build_revision text,
  project_revision text,
  source_revision text,
  dispatch_revision text,
  worker_build_revision text,
  web_build_revision text,
  attempt_id uuid,
  provider_request_id text,
  provider text,
  model text,
  input_reference jsonb,
  output_reference jsonb,
  diagnostic_reference jsonb,
  error_code text,
  error_class text,
  error_message text check (length(error_message) <= 4000),
  reason_code text not null default 'operation_pending',
  wait_kind text,
  wait_target text,
  next_action_at timestamptz,
  timeout_at timestamptz,
  time_accuracy text not null default 'exact' check(time_accuracy in ('exact','observed')),
  metadata jsonb not null default '{}'::jsonb check (jsonb_typeof(metadata)='object' and octet_length(metadata::text)<=32768),
  created_at timestamptz not null default clock_timestamp(),
  updated_at timestamptz not null default clock_timestamp(),
  check (id=span_id),
  check (production_run_id is null or trace_id=production_run_id),
  check (parent_span_id is distinct from span_id),
  unique (trace_id,span_id),
  foreign key (trace_id,parent_span_id) references public.morpheuswire_execution_spans(trace_id,span_id) deferrable initially deferred
);
create index execution_spans_project_run on public.morpheuswire_execution_spans(project_id,production_run_id,started_at,id);
create index execution_spans_parent on public.morpheuswire_execution_spans(trace_id,parent_span_id,started_at);
create index execution_spans_attempt on public.morpheuswire_execution_spans(attempt_id) where attempt_id is not null;
create index execution_spans_job on public.morpheuswire_execution_spans(pipeline_job_id) where pipeline_job_id is not null;
create index execution_spans_owner on public.morpheuswire_execution_spans(owner_user_id,created_at desc);

create table public.morpheuswire_state_transitions (
  id uuid primary key default gen_random_uuid(),
  sequence bigint generated always as identity,
  source_sequence bigint,
  occurred_at timestamptz,
  observed_at timestamptz not null default clock_timestamp(),
  trace_id uuid not null,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  production_run_id uuid,
  entity_type text not null,
  entity_id text not null,
  from_state text,
  to_state text not null,
  reason_code text not null check (length(reason_code) between 1 and 200),
  reason_reference jsonb,
  span_id uuid,
  created_at timestamptz not null default clock_timestamp()
);
create index state_transitions_trace on public.morpheuswire_state_transitions(trace_id,created_at,id);
create index state_transitions_entity on public.morpheuswire_state_transitions(entity_type,entity_id,created_at);
create index state_transitions_owner on public.morpheuswire_state_transitions(owner_user_id,project_id);

create table public.morpheuswire_run_diagnostics (
  production_run_id uuid primary key,
  trace_id uuid not null,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  pipeline_job_id uuid,
  status text not null,
  stage text,
  reason_code text not null,
  last_successful_stage text,
  active_span_id uuid,
  diagnostic_reference jsonb,
  snapshot jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default clock_timestamp(),
  check (trace_id=production_run_id)
);
create index run_diagnostics_project on public.morpheuswire_run_diagnostics(project_id,updated_at desc);
create index run_diagnostics_owner on public.morpheuswire_run_diagnostics(owner_user_id);

create table public.morpheuswire_observability_anomalies (
  id uuid primary key default gen_random_uuid(),
  trace_id uuid not null,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  production_run_id uuid,
  span_id uuid,
  entity_type text not null,
  entity_id text not null,
  reason_code text not null,
  severity text not null default 'error' check (severity in ('warning','error','critical')),
  details jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default clock_timestamp(),
  last_seen_at timestamptz not null default clock_timestamp(),
  resolved_at timestamptz,
  unique (trace_id,entity_type,entity_id,reason_code)
);
create index observability_anomalies_active on public.morpheuswire_observability_anomalies(project_id,trace_id) where resolved_at is null;
create index observability_anomalies_owner on public.morpheuswire_observability_anomalies(owner_user_id);

create table public.morpheuswire_provider_recovery (
  attempt_id uuid primary key references public.morpheuswire_production_attempts(id) on delete restrict,
  trace_id uuid not null,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  provider_request_id text not null,
  status text not null check (status in ('waiting','response_unavailable','recovered')),
  first_unavailable_at timestamptz not null,
  last_checked_at timestamptz not null,
  next_check_at timestamptz,
  expires_at timestamptz not null,
  check_count integer not null check (check_count >= 1),
  check_token uuid,
  check_lease_expires_at timestamptz,
  diagnostic_reference jsonb not null,
  updated_at timestamptz not null default clock_timestamp(),
  check (expires_at >= first_unavailable_at),
  check (last_checked_at >= first_unavailable_at)
);
create index provider_recovery_due on public.morpheuswire_provider_recovery(next_check_at) where status='waiting';
create index provider_recovery_trace on public.morpheuswire_provider_recovery(trace_id);
create index provider_recovery_owner on public.morpheuswire_provider_recovery(owner_user_id);

alter table public.morpheuswire_agent_runs
  add column if not exists trace_id uuid,
  add column if not exists span_id uuid,
  add column if not exists parent_span_id uuid,
  add column if not exists pipeline_job_id uuid,
  add column if not exists production_run_id uuid,
  add column if not exists attempt_id uuid,
  add column if not exists provider_request_id text,
  add column if not exists stage text,
  add column if not exists operation text,
  add column if not exists purpose text,
  add column if not exists target_id text,
  add column if not exists wave text,
  add column if not exists prompt_release text,
  add column if not exists prompt_sha256 text,
  add column if not exists context_sha256 text,
  add column if not exists response_sha256 text,
  add column if not exists input_tokens bigint,
  add column if not exists cached_input_tokens bigint,
  add column if not exists output_tokens bigint,
  add column if not exists error_code text,
  add column if not exists input_reference jsonb,
  add column if not exists prompt_reference jsonb,
  add column if not exists context_reference jsonb,
  add column if not exists response_reference jsonb,
  add column if not exists parsed_output_reference jsonb;
create unique index agent_runs_execution_span on public.morpheuswire_agent_runs(span_id) where span_id is not null;
create index agent_runs_trace on public.morpheuswire_agent_runs(trace_id,created_at);
create index agent_runs_attempt on public.morpheuswire_agent_runs(attempt_id) where attempt_id is not null;

-- Owner reads, service-only writes; no client can manufacture recovery proof.
do $$ declare name text; begin
  foreach name in array array['morpheuswire_execution_spans','morpheuswire_state_transitions',
    'morpheuswire_run_diagnostics','morpheuswire_observability_anomalies','morpheuswire_provider_recovery'] loop
    execute format('alter table public.%I enable row level security',name);
    execute format('create policy owner_read on public.%I for select to authenticated using (owner_user_id=(select auth.uid()))',name);
    execute format('create policy service_all on public.%I for all to service_role using (true) with check (true)',name);
    execute format('revoke all on public.%I from anon,authenticated',name);
    execute format('grant select on public.%I to authenticated',name);
    execute format('grant select,insert,update on public.%I to service_role',name);
  end loop;
end $$;
revoke update on public.morpheuswire_state_transitions from service_role;

create function public.morpheuswire_execution_span_transition() returns trigger
language plpgsql security definer set search_path=pg_catalog,public as $$
begin
  if coalesce(current_setting('morpheus.observability_projection',true),'')<>'true'
    and (tg_op='INSERT' or new.status is distinct from old.status) then
    insert into public.morpheuswire_state_transitions(trace_id,project_id,owner_user_id,production_run_id,
      entity_type,entity_id,from_state,to_state,reason_code,reason_reference,span_id)
    values(new.trace_id,new.project_id,new.owner_user_id,new.production_run_id,'execution_span',new.span_id::text,
      case when tg_op='UPDATE' then old.status end,new.status,new.reason_code,new.diagnostic_reference,new.span_id);
  end if;
  if new.worker_build_revision is not null and new.dispatch_revision is not null
     and new.worker_build_revision<>new.dispatch_revision then
    insert into public.morpheuswire_observability_anomalies(trace_id,project_id,owner_user_id,production_run_id,
      span_id,entity_type,entity_id,reason_code,details)
    values(new.trace_id,new.project_id,new.owner_user_id,new.production_run_id,new.span_id,'execution_span',new.span_id::text,
      'worker_build_revision_mismatch',jsonb_build_object('dispatch_revision',new.dispatch_revision,'worker_build_revision',new.worker_build_revision))
    on conflict(trace_id,entity_type,entity_id,reason_code) do update set last_seen_at=clock_timestamp(),resolved_at=null;
  end if;
  return new;
end $$;
create trigger execution_span_transition after insert or update on public.morpheuswire_execution_spans
  for each row execute function public.morpheuswire_execution_span_transition();

create function public.morpheuswire_start_execution_span(p_owner_user_id uuid,p_span jsonb)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare row public.morpheuswire_execution_spans; root uuid; parent uuid;
begin
  if not exists(select 1 from public.user_projects where id=p_span->>'project_id' and owner_user_id=p_owner_user_id)
     or p_span->>'owner_user_id' is distinct from p_owner_user_id::text then
    raise exception 'execution_trace_owner_mismatch';
  end if;
  if exists(select 1 from public.morpheuswire_production_budgets where id=(p_span->>'production_run_id')::uuid
      and (owner_user_id<>p_owner_user_id or project_id<>p_span->>'project_id')) then
    raise exception 'execution_trace_run_mismatch';
  end if;
  root:=extensions.uuid_generate_v5((p_span->>'trace_id')::uuid,'morpheus.execution.root/v1');
  parent:=coalesce((p_span->>'parent_span_id')::uuid,root);
  insert into public.morpheuswire_execution_spans(id,span_id,trace_id,project_id,owner_user_id,production_run_id,
    operation,stage,actor_type,actor_name,status,reason_code)
  values(root,root,(p_span->>'trace_id')::uuid,p_span->>'project_id',p_owner_user_id,(p_span->>'production_run_id')::uuid,
    'production_run','execution','system','morpheus','running','execution_started') on conflict(id) do nothing;
  if not exists(select 1 from public.morpheuswire_execution_spans where span_id=parent
      and trace_id=(p_span->>'trace_id')::uuid and project_id=p_span->>'project_id' and owner_user_id=p_owner_user_id) then
    raise exception 'execution_trace_parent_mismatch';
  end if;
  row:=jsonb_populate_record(null::public.morpheuswire_execution_spans,p_span);
  row.id:=row.span_id; row.parent_span_id:=parent; row.owner_user_id:=p_owner_user_id;
  row.status:='running'; row.reason_code:='operation_started'; row.started_at:=clock_timestamp();
  row.created_at:=row.started_at; row.updated_at:=row.started_at; row.ended_at:=null; row.duration_ms:=null;
  row.metadata:=coalesce(row.metadata,'{}'::jsonb);
  row.time_accuracy:=coalesce(row.time_accuracy,'exact');
  row.build_revision:=coalesce(row.worker_build_revision,row.web_build_revision);
  insert into public.morpheuswire_execution_spans select row.* on conflict(id) do nothing;
  if not exists(select 1 from public.morpheuswire_execution_spans s where s.id=row.id and s.trace_id=row.trace_id
    and s.project_id=row.project_id and s.owner_user_id=p_owner_user_id and s.parent_span_id=parent
    and s.operation=row.operation and s.actor_type=row.actor_type) then
    raise exception 'execution_span_identity_conflict';
  end if;
  return (select to_jsonb(s) from public.morpheuswire_execution_spans s where s.id=row.id);
end $$;

create function public.morpheuswire_finish_execution_span(p_owner_user_id uuid,p_span_id uuid,p_status text,
  p_reason_code text,p_outcome jsonb default '{}'::jsonb) returns jsonb
language plpgsql security definer set search_path=pg_catalog,public as $$
declare row public.morpheuswire_execution_spans;
begin
  if p_status not in ('waiting','complete','failed','blocked','canceled') or nullif(p_reason_code,'') is null then
    raise exception 'execution_span_outcome_invalid';
  end if;
  select * into row from public.morpheuswire_execution_spans where id=p_span_id and owner_user_id=p_owner_user_id for update;
  if not found then raise exception 'execution_span_unavailable'; end if;
  if row.ended_at is not null then
    if row.status=p_status and row.reason_code=p_reason_code
      and coalesce(p_outcome->'output_reference',row.output_reference) is not distinct from row.output_reference
      and coalesce(p_outcome->'diagnostic_reference',row.diagnostic_reference) is not distinct from row.diagnostic_reference
      and coalesce(p_outcome->>'provider_request_id',row.provider_request_id) is not distinct from row.provider_request_id then
      return to_jsonb(row);
    end if;
    raise exception 'execution_span_already_final';
  end if;
  update public.morpheuswire_execution_spans set status=p_status,reason_code=p_reason_code,
    ended_at=clock_timestamp(),duration_ms=greatest(0,extract(epoch from(clock_timestamp()-started_at))*1000)::bigint,
    output_reference=coalesce(p_outcome->'output_reference',output_reference),
    diagnostic_reference=coalesce(p_outcome->'diagnostic_reference',diagnostic_reference),
    provider_request_id=coalesce(p_outcome->>'provider_request_id',provider_request_id),
    attempt_id=coalesce((p_outcome->>'attempt_id')::uuid,attempt_id),
    error_code=p_outcome->>'error_code',error_class=p_outcome->>'error_class',error_message=p_outcome->>'error_message',
    metadata=metadata||coalesce(p_outcome->'metadata','{}'::jsonb),updated_at=clock_timestamp()
  where id=p_span_id returning * into row;
  update public.morpheuswire_agent_runs set status=p_status,completed_at=row.ended_at,
    latency_ms=least(row.duration_ms,2147483647)::integer,error_code=row.error_code,error_type=row.error_class,
    error_message=row.error_message where span_id=p_span_id;
  return to_jsonb(row);
end $$;

create function public.morpheuswire_record_traced_agent(p_owner_user_id uuid,p_agent jsonb) returns jsonb
language plpgsql security definer set search_path=pg_catalog,public as $$
declare s public.morpheuswire_execution_spans; a public.morpheuswire_agent_runs;
begin
  select * into s from public.morpheuswire_execution_spans where span_id=(p_agent->>'span_id')::uuid
    and owner_user_id=p_owner_user_id and actor_type='agent';
  if not found or s.trace_id::text is distinct from p_agent->>'trace_id'
    or s.project_id is distinct from p_agent->>'project_id' then raise exception 'agent_trace_identity_mismatch'; end if;
  a:=jsonb_populate_record(null::public.morpheuswire_agent_runs,p_agent);
  a.id:=s.span_id; a.user_id:=p_owner_user_id; a.project_id:=s.project_id;
  a.created_at:=s.started_at; a.status:='running'; a.metadata:=coalesce(a.metadata,'{}'::jsonb);
  a.prompt_version_hash:=coalesce(a.prompt_sha256,a.prompt_release,'reference-only');
  a.prompt_chars:=coalesce(a.prompt_chars,0); a.response_chars:=coalesce(a.response_chars,0); a.token_usage:=coalesce(a.token_usage,'{}'::jsonb);
  insert into public.morpheuswire_agent_runs select a.* on conflict(id) do nothing;
  return (select to_jsonb(r) from public.morpheuswire_agent_runs r where r.id=a.id);
end $$;

revoke all on function public.morpheuswire_start_execution_span(uuid,jsonb) from public,anon,authenticated;
revoke all on function public.morpheuswire_finish_execution_span(uuid,uuid,text,text,jsonb) from public,anon,authenticated;
revoke all on function public.morpheuswire_record_traced_agent(uuid,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_start_execution_span(uuid,jsonb) to service_role;
grant execute on function public.morpheuswire_finish_execution_span(uuid,uuid,text,text,jsonb) to service_role;
grant execute on function public.morpheuswire_record_traced_agent(uuid,jsonb) to service_role;
revoke all on function public.morpheuswire_execution_span_transition() from public,anon,authenticated;

create function public.morpheuswire_record_execution_transition(p_owner_user_id uuid,p_transition jsonb)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare s public.morpheuswire_execution_spans; result public.morpheuswire_state_transitions;
begin
  select * into s from public.morpheuswire_execution_spans where span_id=(p_transition->>'span_id')::uuid
    and owner_user_id=p_owner_user_id and trace_id=(p_transition->>'trace_id')::uuid;
  if not found or s.project_id is distinct from p_transition->>'project_id' then
    raise exception 'execution_transition_identity_mismatch';
  end if;
  insert into public.morpheuswire_state_transitions(id,trace_id,project_id,owner_user_id,production_run_id,
    entity_type,entity_id,from_state,to_state,reason_code,reason_reference,span_id)
  values((p_transition->>'id')::uuid,s.trace_id,s.project_id,p_owner_user_id,s.production_run_id,
    p_transition->>'entity_type',p_transition->>'entity_id',p_transition->>'from_state',p_transition->>'to_state',
    p_transition->>'reason_code',p_transition->'reason_reference',s.span_id) on conflict(id) do nothing;
  select * into result from public.morpheuswire_state_transitions where id=(p_transition->>'id')::uuid;
  if result.trace_id<>s.trace_id or result.owner_user_id<>p_owner_user_id or result.span_id<>s.span_id
    or result.entity_type is distinct from p_transition->>'entity_type'
    or result.entity_id is distinct from p_transition->>'entity_id'
    or result.from_state is distinct from p_transition->>'from_state'
    or result.to_state is distinct from p_transition->>'to_state'
    or result.reason_code is distinct from p_transition->>'reason_code'
    or result.reason_reference is distinct from p_transition->'reason_reference' then
    raise exception 'execution_transition_immutable';
  end if;
  return to_jsonb(result);
end $$;
revoke all on function public.morpheuswire_record_execution_transition(uuid,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_record_execution_transition(uuid,jsonb) to service_role;

-- Current execution excludes maintenance jobs and does not rank historical
-- heartbeat/update activity above the active production stage.
create function public.morpheuswire_current_execution_job(p_project_id text,p_owner_user_id uuid,p_run_id uuid)
returns jsonb language sql stable security definer set search_path=pg_catalog,public as $$
  select to_jsonb(x) from public.morpheuswire_pipeline_jobs x
  where project_id=p_project_id and owner_user_id=p_owner_user_id
    and payload#>>'{ms_director,run_id}'=p_run_id::text
    and payload#>>'{ms_director,operation}' in ('prepare','frames','clips')
    and job_key in ('production_prepare','frame_generation','video_generation')
  order by case status when 'running' then 0 when 'queued' then 1 else 2 end,
    case payload#>>'{ms_director,operation}' when 'clips' then 0 when 'frames' then 1 else 2 end,
    created_at desc,id desc limit 1
$$;
revoke all on function public.morpheuswire_current_execution_job(text,uuid,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_current_execution_job(text,uuid,uuid) to service_role;

create function public.morpheuswire_refresh_run_diagnostic(p_project_id text,p_owner_user_id uuid,p_run_id uuid)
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
  reason:=coalesce(case when state in ('blocked','waiting') then nullif(result->>'reason','') end,case state when 'blocked' then 'production_input_required'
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
    'job_updated_at',j->'updated_at');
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
revoke all on function public.morpheuswire_refresh_run_diagnostic(text,uuid,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_refresh_run_diagnostic(text,uuid,uuid) to service_role;

commit;
