-- Accounting commits independently of projection availability.
begin;
create table public.morpheuswire_execution_outbox (
  id uuid primary key default gen_random_uuid(),
  sequence bigint generated always as identity unique,
  production_run_id uuid not null,
  project_id text not null,
  owner_user_id uuid not null,
  entity_type text not null,
  entity_id text not null,
  from_state text,
  to_state text not null,
  reason_code text not null,
  reason_reference jsonb,
  facts jsonb not null default '{}'::jsonb,
  occurred_at timestamptz,
  created_at timestamptz not null default clock_timestamp(),
  projected_at timestamptz,
  projection_attempts integer not null default 0,
  next_attempt_at timestamptz not null default clock_timestamp(),
  error_code text,
  last_projection_error_at timestamptz,
  check(jsonb_typeof(facts)='object' and octet_length(facts::text)<8192)
);
create index execution_outbox_pending on public.morpheuswire_execution_outbox(next_attempt_at,created_at)
  where projected_at is null and projection_attempts<5;
create index execution_outbox_run on public.morpheuswire_execution_outbox(production_run_id,created_at,id);
alter table public.morpheuswire_execution_outbox enable row level security;
revoke all on public.morpheuswire_execution_outbox from public,anon,authenticated;
grant select,insert,update on public.morpheuswire_execution_outbox to service_role;
create policy service_all on public.morpheuswire_execution_outbox for all to service_role using(true) with check(true);

create function public.morpheuswire_execution_outbox_immutable() returns trigger
language plpgsql set search_path=pg_catalog,public as $$
begin
  if (to_jsonb(new)-array['projected_at','projection_attempts','next_attempt_at','error_code','last_projection_error_at'])
    is distinct from (to_jsonb(old)-array['projected_at','projection_attempts','next_attempt_at','error_code','last_projection_error_at']) then
    raise exception 'execution_outbox_evidence_immutable';
  end if;
  return new;
end $$;
create trigger execution_outbox_immutable before update on public.morpheuswire_execution_outbox
  for each row execute function public.morpheuswire_execution_outbox_immutable();
revoke all on function public.morpheuswire_execution_outbox_immutable() from public,anon,authenticated;

create function public.morpheuswire_enqueue_execution_projection() returns trigger
language plpgsql security definer set search_path=pg_catalog,public as $$
declare n jsonb:=to_jsonb(new); o jsonb:=case when tg_op='UPDATE' then to_jsonb(old) else '{}'::jsonb end;
  run uuid; project text; owner uuid; kind text; identity text; before_state text; after_state text;
  reason text; reference jsonb; facts jsonb; occurred timestamptz;
begin
  -- Tiny bounded facts only. No prompts, provider bodies, credentials or fences.
  if tg_table_name='morpheuswire_pipeline_jobs' then
    if n#>>'{payload,ms_director,run_id}' is null then return new; end if;
    run:=(n#>>'{payload,ms_director,run_id}')::uuid; kind:='pipeline_job'; identity:=n->>'id';
    before_state:=o->>'status'; after_state:=n->>'status';
    reference:=coalesce(n#>'{result,diagnostic_reference}',n#>'{payload,ms_director_result,diagnostic_reference}');
    facts:=jsonb_build_object('job_key',n->>'job_key','operation',n#>>'{payload,ms_director,operation}',
      'result_status',coalesce(n#>>'{result,status}',n#>>'{payload,ms_director_result,status}'),
      'dispatch_revision',n#>>'{payload,dispatch_revision}','worker_build_revision',n#>>'{payload,worker_build_revision}',
      'web_build_revision',n#>>'{payload,web_build_revision}');
    if tg_op='UPDATE' and n->'status' is not distinct from o->'status' and n->'result' is not distinct from o->'result'
      and n->'payload' is not distinct from o->'payload' then return new; end if;
  elsif tg_table_name='morpheuswire_provider_recovery' then
    run:=(n->>'trace_id')::uuid; kind:='provider_recovery'; identity:=n->>'attempt_id';
    before_state:=o->>'status'; after_state:=n->>'status'; reference:=n->'diagnostic_reference';
    facts:=jsonb_build_object('provider_request_id',n->>'provider_request_id','next_check_at',n->'next_check_at',
      'expires_at',n->'expires_at','check_count',n->'check_count');
  elsif tg_table_name='morpheuswire_reasoning_replacements' then
    run:=(n->>'run_id')::uuid; kind:='reasoning_replacement'; identity:=n->>'original_attempt_id';
    after_state:='authorized'; reference:=n->'proof_reference';
    facts:=jsonb_build_object('authorization_id',n->>'authorization_id','original_attempt_id',n->>'original_attempt_id',
      'replacement_attempt_id',n->>'replacement_attempt_id','original_provider_request_id',n->>'original_provider_request_id',
      'original_maximum_micro_usd',n->'original_maximum_micro_usd');
  elsif tg_table_name='morpheuswire_production_runs' then
    run:=(n->>'run_id')::uuid; kind:='production_run'; identity:=run::text;
    before_state:=o->>'status'; after_state:=n->>'status'; reference:=n->'context_reference';
    facts:=jsonb_build_object('version',n->'version','closed_at',n->'closed_at');
  elsif tg_table_name='morpheuswire_production_attempts' then
    run:=(n->>'run_id')::uuid; kind:='production_attempt'; identity:=n->>'id';
    before_state:=case when o->>'response_manifest' is not null and o->>'status'='submitted' then 'response_received' else o->>'status' end;
    after_state:=case when n->>'response_manifest' is not null and n->>'status'='submitted' then 'response_received' else n->>'status' end;
    reference:=n->'diagnostic_manifests'->-1;
    facts:=jsonb_build_object('provider_request_id',n->>'provider_request_id','job_id',n->>'job_id',
      'maximum_micro_usd',n->'maximum_micro_usd','actual_micro_usd',n->'actual_micro_usd',
      'response_reference',n->'response_manifest','artifact_id',n->>'artifact_id');
    if tg_op='UPDATE' and n is not distinct from o then return new; end if;
  else return new; end if;
  select project_id,owner_user_id into project,owner from public.morpheuswire_production_budgets where id=run;
  if project is null then return new; end if;
  reason:=case kind when 'reasoning_replacement' then 'provider_replacement_authorized'
    when 'provider_recovery' then case after_state when 'waiting' then 'provider_recovery_window_active'
      when 'response_unavailable' then 'provider_response_unavailable' when 'recovered' then 'provider_response_recovered'
      else 'provider_recovery_window_exhausted' end
    else kind||'_'||after_state end;
  -- Source occurrence and projector observation are separate facts. Unknown
  -- source time stays null; enqueue time never impersonates lifecycle time.
  occurred:=case kind
    when 'provider_recovery' then case when tg_op='INSERT' then (n->>'first_unavailable_at')::timestamptz
      when n->'check_count' is distinct from o->'check_count' or n->'status' is distinct from o->'status'
        then coalesce((n->>'last_checked_at')::timestamptz,(n->>'updated_at')::timestamptz)
      else (n->>'updated_at')::timestamptz end
    when 'reasoning_replacement' then (n->>'created_at')::timestamptz
    when 'pipeline_job' then case
      when after_state in ('complete','error','canceled','cancelled') then coalesce((n->>'completed_at')::timestamptz,(n->>'updated_at')::timestamptz)
      when after_state='running' and before_state is distinct from after_state then coalesce((n->>'started_at')::timestamptz,(n->>'updated_at')::timestamptz)
      else coalesce((n->>'updated_at')::timestamptz,(n->>'created_at')::timestamptz) end
    else coalesce((n->>'updated_at')::timestamptz,(n->>'created_at')::timestamptz) end;
  insert into public.morpheuswire_execution_outbox(production_run_id,project_id,owner_user_id,entity_type,entity_id,
    from_state,to_state,reason_code,reason_reference,facts,occurred_at)
  values(run,project,owner,kind,identity,before_state,after_state,reason,reference,facts,occurred);
  return new;
exception when others then
  -- Deliberately no SQLERRM: it may contain sensitive row data. A later
  -- reconciliation sweep repairs missing projections from canonical rows.
  raise warning 'execution_outbox_enqueue_failed sqlstate=%',SQLSTATE;
  return new;
end $$;

do $$ declare tab text; begin
  foreach tab in array array['morpheuswire_production_attempts','morpheuswire_provider_recovery',
    'morpheuswire_reasoning_replacements','morpheuswire_production_runs','morpheuswire_pipeline_jobs'] loop
    execute format('create trigger execution_projection_outbox after insert or update on public.%I for each row execute function public.morpheuswire_enqueue_execution_projection()',tab);
  end loop;
end $$;
revoke all on function public.morpheuswire_enqueue_execution_projection() from public,anon,authenticated;
commit;
