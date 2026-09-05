-- MS run spending limits. These are micro-USD safety reservations, not wallet
-- credit holds. Existing per-item credit settlement remains the billing owner.
-- Forward-only: retain attempts, receipts and outbox facts on rollback.
begin;

create table if not exists public.morpheuswire_production_budgets (
  id uuid primary key,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  plan jsonb not null,
  revision_stamp jsonb not null,
  committed_micro_usd bigint not null default 0 check (committed_micro_usd >= 0),
  held_micro_usd bigint not null default 0 check (held_micro_usd >= 0),
  normal_committed_micro_usd bigint not null default 0 check (normal_committed_micro_usd >= 0),
  normal_held_micro_usd bigint not null default 0 check (normal_held_micro_usd >= 0),
  counters jsonb not null default '{"image_attempt_cap":0,"video_attempt_cap":0,"agent_call_cap":0,"generated_video_ms_cap":0}',
  state text not null default 'authorized' check (state in ('authorized','paused','billing_discrepancy')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.morpheuswire_production_attempts (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_budgets(id) on delete restrict,
  target_id text not null check (length(target_id) between 1 and 240),
  category text not null check (category in ('image','video','agent')),
  repair boolean not null,
  purpose text not null default 'normal' check (purpose in ('normal','contract_repair','semantic_replan')),
  request_digest text not null check (request_digest ~ '^[a-f0-9]{64}$'),
  tariff_snapshot jsonb not null,
  revision_stamp jsonb not null,
  maximum_micro_usd bigint not null check (maximum_micro_usd >= 0),
  generated_ms bigint not null check (generated_ms >= 0),
  status text not null default 'reserved' check (status in (
    'reserved','submitting','submitted','reconcile_required','complete','canceled')),
  job_id uuid references public.morpheuswire_pipeline_jobs(id) on delete restrict,
  fence_token uuid,
  fence_version bigint,
  provider_request_id text,
  receipt jsonb,
  terminal_receipt jsonb,
  actual_micro_usd bigint check (actual_micro_usd >= 0),
  actual_generated_ms bigint check (actual_generated_ms >= 0),
  artifact_id uuid references public.morpheuswire_project_assets(id) on delete restrict,
  outcome text check (outcome in ('delivered','provider_failed','canceled')),
  cancel_requested boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (run_id, id)
);

-- Authorizations are append-only history. A cap change never rewrites a paid
-- attempt's original tariff, request identity or revision stamp.
create table if not exists public.morpheuswire_production_budget_revisions (
  run_id uuid not null references public.morpheuswire_production_budgets(id) on delete restrict,
  budget_revision text not null,
  previous_revision_stamp jsonb,
  revision_stamp jsonb not null,
  plan jsonb not null,
  created_at timestamptz not null default now(),
  primary key (run_id, budget_revision)
);

create index if not exists mw_production_attempt_target
  on public.morpheuswire_production_attempts(run_id, category, target_id);
create index if not exists mw_production_budget_project
  on public.morpheuswire_production_budgets(project_id, created_at);
create unique index if not exists mw_production_provider_receipt_identity
  on public.morpheuswire_production_attempts((tariff_snapshot->>'provider'),provider_request_id)
  where provider_request_id is not null;

alter table public.morpheuswire_production_budgets enable row level security;
alter table public.morpheuswire_production_attempts enable row level security;
alter table public.morpheuswire_production_budget_revisions enable row level security;
revoke all on public.morpheuswire_production_budget_revisions from public, anon, authenticated;
grant select, insert on public.morpheuswire_production_budget_revisions to service_role;
drop policy if exists mw_production_budget_revision_service on public.morpheuswire_production_budget_revisions;
create policy mw_production_budget_revision_service on public.morpheuswire_production_budget_revisions
  for all to service_role using (true) with check (true);
revoke all on public.morpheuswire_production_budgets, public.morpheuswire_production_attempts from anon, authenticated;
grant select, insert, update on public.morpheuswire_production_budgets, public.morpheuswire_production_attempts to service_role;
drop policy if exists mw_production_budget_service on public.morpheuswire_production_budgets;
create policy mw_production_budget_service on public.morpheuswire_production_budgets
  for all to service_role using (true) with check (true);
drop policy if exists mw_production_attempt_service on public.morpheuswire_production_attempts;
create policy mw_production_attempt_service on public.morpheuswire_production_attempts
  for all to service_role using (true) with check (true);

create or replace function public.morpheuswire_create_production_budget(
  p_run_id uuid, p_project_id text, p_owner_user_id uuid, p_plan jsonb, p_revision_stamp jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  existing public.morpheuswire_production_budgets%rowtype;
  field text;
begin
  if p_run_id is null or p_owner_user_id is null or not exists (
    select 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id
  ) then raise exception 'production_project_forbidden'; end if;
  if jsonb_typeof(p_plan) is distinct from 'object' or
     jsonb_typeof(p_revision_stamp) is distinct from 'object' then
    raise exception 'production_plan_invalid';
  end if;
  foreach field in array array['authorized_micro_usd','repair_hold_micro_usd',
    'image_attempt_cap','video_attempt_cap','agent_call_cap','generated_video_ms_cap',
    'delivered_video_ms_cap','per_image_attempt_cap','per_clip_attempt_cap',
    'contract_repair_call_cap','semantic_replan_cap','upper_frames'] loop
    if coalesce(p_plan->>field,'') !~ '^[0-9]+$' or (p_plan->>field)::numeric > 9223372036854775807 then
      raise exception 'production_plan_invalid: %', field;
    end if;
  end loop;
  if coalesce(p_plan->>'budget_revision','') = '' or coalesce(p_plan->>'tariff_revision','') = ''
     or p_revision_stamp->>'budget_revision' is distinct from p_plan->>'budget_revision'
     or (p_plan->>'repair_hold_micro_usd')::bigint > (p_plan->>'authorized_micro_usd')::bigint then
    raise exception 'production_plan_invalid';
  end if;
  insert into public.morpheuswire_production_budgets(id,project_id,owner_user_id,plan,revision_stamp)
    values(p_run_id,p_project_id,p_owner_user_id,p_plan,p_revision_stamp) on conflict (id) do nothing;
  select * into existing from public.morpheuswire_production_budgets where id=p_run_id for update;
  if existing.project_id is distinct from p_project_id or existing.owner_user_id is distinct from p_owner_user_id
     or not ((existing.plan=p_plan and existing.revision_stamp=p_revision_stamp)
       or exists (select 1 from public.morpheuswire_production_budget_revisions
         where run_id=p_run_id and previous_revision_stamp is null
           and plan=p_plan and revision_stamp=p_revision_stamp)) then
    raise exception 'production_run_identity_conflict';
  end if;
  insert into public.morpheuswire_production_budget_revisions(run_id,budget_revision,revision_stamp,plan)
    values(p_run_id,p_plan->>'budget_revision',p_revision_stamp,p_plan)
    on conflict (run_id,budget_revision) do nothing;
  return to_jsonb(existing);
end;
$$;

create or replace function public.morpheuswire_revise_production_budget(
  p_run_id uuid,p_owner_user_id uuid,p_expected_revision_stamp jsonb,p_plan jsonb,p_revision_stamp jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  prior public.morpheuswire_production_budget_revisions%rowtype;
  field text;
  mutable_fields text[] := array['budget_revision','authorized_micro_usd','repair_hold_micro_usd',
    'image_attempt_cap','video_attempt_cap','agent_call_cap','generated_video_ms_cap',
    'delivered_video_ms_cap','per_image_attempt_cap','per_clip_attempt_cap',
    'contract_repair_call_cap','semantic_replan_cap'];
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then
    raise exception 'production_run_forbidden';
  end if;
  if jsonb_typeof(p_plan) is distinct from 'object' or jsonb_typeof(p_revision_stamp) is distinct from 'object'
     or jsonb_typeof(p_expected_revision_stamp) is distinct from 'object'
     or coalesce(p_plan->>'budget_revision','') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]*$'
     or p_revision_stamp->>'budget_revision' is distinct from p_plan->>'budget_revision'
     or p_plan->>'budget_revision' is not distinct from p_expected_revision_stamp->>'budget_revision'
     or p_revision_stamp-'budget_revision' is distinct from p_expected_revision_stamp-'budget_revision' then
    raise exception 'production_budget_revision_invalid';
  end if;
  select * into prior from public.morpheuswire_production_budget_revisions
    where run_id=p_run_id and budget_revision=p_plan->>'budget_revision';
  if found then
    if prior.plan is distinct from p_plan or prior.revision_stamp is distinct from p_revision_stamp
       or prior.previous_revision_stamp is distinct from p_expected_revision_stamp then
      raise exception 'production_budget_revision_identity_conflict';
    end if;
    -- A delayed replay acknowledges history; it cannot restore an old cap.
    return to_jsonb(budget);
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_expected_revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  if p_plan-mutable_fields is distinct from budget.plan-mutable_fields then
    raise exception 'production_budget_structure_change_requires_coverage_revision';
  end if;
  foreach field in array mutable_fields loop
    if field='budget_revision' then continue; end if;
    if coalesce(p_plan->>field,'') !~ '^[0-9]+$' or (p_plan->>field)::numeric > 9223372036854775807 then
      raise exception 'production_plan_invalid: %',field;
    end if;
  end loop;
  if (p_plan->>'per_image_attempt_cap')::bigint<1 or (p_plan->>'per_clip_attempt_cap')::bigint<1
     or (p_plan->>'repair_hold_micro_usd')::bigint>(p_plan->>'authorized_micro_usd')::bigint then
    raise exception 'production_plan_invalid';
  end if;
  if budget.committed_micro_usd::numeric+budget.held_micro_usd>(p_plan->>'authorized_micro_usd')::bigint
     or budget.normal_committed_micro_usd::numeric+budget.normal_held_micro_usd>
       (p_plan->>'authorized_micro_usd')::bigint-(p_plan->>'repair_hold_micro_usd')::bigint then
    raise exception 'production_budget_below_committed_and_held';
  end if;
  foreach field in array array['image_attempt_cap','video_attempt_cap','agent_call_cap','generated_video_ms_cap'] loop
    if (budget.counters->>field)::bigint>(p_plan->>field)::bigint then
      raise exception 'production_budget_below_consumed_capacity';
    end if;
  end loop;
  if exists (select 1 from public.morpheuswire_production_attempts
    where run_id=p_run_id and status<>'canceled' group by category,target_id,purpose
    having count(*) > case when category='image' then (p_plan->>'per_image_attempt_cap')::bigint
      when category='video' then (p_plan->>'per_clip_attempt_cap')::bigint
      when purpose='contract_repair' then (p_plan->>'contract_repair_call_cap')::bigint
      when purpose='semantic_replan' then (p_plan->>'semantic_replan_cap')::bigint
      else (p_plan->>'agent_call_cap')::bigint end) then
    raise exception 'production_budget_below_target_attempts';
  end if;
  insert into public.morpheuswire_production_budget_revisions(run_id,budget_revision,previous_revision_stamp,revision_stamp,plan)
    values(p_run_id,p_plan->>'budget_revision',p_expected_revision_stamp,p_revision_stamp,p_plan);
  update public.morpheuswire_production_budgets set plan=p_plan,revision_stamp=p_revision_stamp,updated_at=now()
    where id=p_run_id returning * into budget;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,'budget','ms_production_budget_revised',jsonb_build_object(
      'project_id',budget.project_id,'previous_revision_stamp',p_expected_revision_stamp,'revision_stamp',p_revision_stamp));
  return to_jsonb(budget);
end;
$$;

create or replace function public.morpheuswire_reserve_production_attempt(
  p_run_id uuid, p_owner_user_id uuid, p_attempt_id uuid, p_target_id text,
  p_category text, p_repair boolean, p_request_digest text, p_tariff_snapshot jsonb,
  p_revision_stamp jsonb, p_maximum_micro_usd bigint, p_generated_ms bigint,
  p_purpose text default 'normal'
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  counter_key text;
  target_limit bigint;
  target_count bigint;
  cap bigint;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then
    raise exception 'production_run_forbidden';
  end if;
  if p_attempt_id is null or p_category is null or p_category not in ('image','video','agent')
     or p_repair is null or p_maximum_micro_usd is null or p_maximum_micro_usd < 0
     or p_generated_ms is null or p_generated_ms < 0
     or (p_category = 'video' and p_generated_ms = 0)
     or (p_category <> 'video' and p_generated_ms <> 0)
     or coalesce(p_request_digest,'') !~ '^[a-f0-9]{64}$'
     or coalesce(p_target_id,'') = '' or length(p_target_id) > 240 then
    raise exception 'production_attempt_invalid';
  end if;
  if p_purpose is null or p_purpose not in ('normal','contract_repair','semantic_replan')
     or (p_purpose <> 'normal' and (p_category <> 'agent' or not p_repair)) then
    raise exception 'production_attempt_purpose_invalid';
  end if;
  if jsonb_typeof(p_tariff_snapshot) is distinct from 'object'
     or coalesce(p_tariff_snapshot->>'provider','') = ''
     or coalesce(p_tariff_snapshot->>'model','') = ''
     or coalesce(p_tariff_snapshot->>'operation','') = ''
     or jsonb_typeof(p_tariff_snapshot->'meters') is distinct from 'array'
     or jsonb_array_length(p_tariff_snapshot->'meters')=0
     or p_tariff_snapshot->>'revision' is distinct from budget.plan->>'tariff_revision'
     or p_tariff_snapshot->>'maximum_micro_usd' is distinct from p_maximum_micro_usd::text then
    raise exception 'production_tariff_unpriced';
  end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id;
  if found then
    if attempt.run_id is distinct from p_run_id or attempt.request_digest is distinct from p_request_digest
       or attempt.target_id is distinct from p_target_id or attempt.category is distinct from p_category
       or attempt.repair is distinct from p_repair or attempt.generated_ms is distinct from p_generated_ms
       or attempt.purpose is distinct from p_purpose
       or attempt.maximum_micro_usd is distinct from p_maximum_micro_usd
       or attempt.tariff_snapshot is distinct from p_tariff_snapshot
       or attempt.revision_stamp is distinct from p_revision_stamp then
      raise exception 'production_attempt_identity_conflict';
    end if;
    return to_jsonb(attempt);
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  if exists (select 1 from public.morpheuswire_production_attempts
    where run_id=p_run_id and target_id=p_target_id and category=p_category
      and status in ('reserved','submitting','submitted','reconcile_required')) then
    raise exception 'production_target_attempt_unresolved';
  end if;
  cap := (budget.plan->>'authorized_micro_usd')::bigint;
  if p_maximum_micro_usd::numeric + budget.committed_micro_usd + budget.held_micro_usd > cap then
    raise exception 'production_spending_limit';
  end if;
  if not p_repair and p_maximum_micro_usd::numeric + budget.normal_committed_micro_usd + budget.normal_held_micro_usd
      > cap - (budget.plan->>'repair_hold_micro_usd')::bigint then
    raise exception 'production_repair_allowance_reserved';
  end if;
  counter_key := case p_category when 'image' then 'image_attempt_cap' when 'video' then 'video_attempt_cap' else 'agent_call_cap' end;
  if (budget.counters->>counter_key)::numeric + 1 > (budget.plan->>counter_key)::bigint or
     (budget.counters->>'generated_video_ms_cap')::numeric + p_generated_ms > (budget.plan->>'generated_video_ms_cap')::bigint then
    raise exception 'production_attempt_or_duration_limit';
  end if;
  target_limit := case p_category when 'image' then (budget.plan->>'per_image_attempt_cap')::bigint
    when 'video' then (budget.plan->>'per_clip_attempt_cap')::bigint
    when 'agent' then case p_purpose when 'contract_repair' then (budget.plan->>'contract_repair_call_cap')::bigint
      when 'semantic_replan' then (budget.plan->>'semantic_replan_cap')::bigint
      else (budget.plan->>'agent_call_cap')::bigint end end;
  select count(*) into target_count from public.morpheuswire_production_attempts
    where run_id=p_run_id and category=p_category and target_id=p_target_id and status <> 'canceled'
      and (p_category <> 'agent' or purpose=p_purpose);
  if target_count >= target_limit then raise exception 'production_target_attempt_limit'; end if;
  insert into public.morpheuswire_production_attempts(
    id,run_id,target_id,category,repair,purpose,request_digest,tariff_snapshot,revision_stamp,maximum_micro_usd,generated_ms)
    values(p_attempt_id,p_run_id,p_target_id,p_category,p_repair,p_purpose,p_request_digest,p_tariff_snapshot,p_revision_stamp,p_maximum_micro_usd,p_generated_ms)
    returning * into attempt;
  update public.morpheuswire_production_budgets set
    held_micro_usd=held_micro_usd+p_maximum_micro_usd,
    normal_held_micro_usd=normal_held_micro_usd+case when p_repair then 0 else p_maximum_micro_usd end,
    counters=jsonb_set(jsonb_set(counters,array[counter_key],to_jsonb((counters->>counter_key)::bigint+1)),
      array['generated_video_ms_cap'],to_jsonb((counters->>'generated_video_ms_cap')::bigint+p_generated_ms)),
    updated_at=now() where id=p_run_id;
  -- The existing outbox is the transaction's dispatch fact. Consumers must
  -- bind the same attempt to the existing fenced job before submission.
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,p_target_id,'ms_production_attempt_reserved',jsonb_build_object(
      'project_id',budget.project_id,'attempt_id',p_attempt_id,'request_digest',p_request_digest));
  return to_jsonb(attempt);
end;
$$;

-- Submission is a one-way boundary. A recovered 'submitting' attempt is NOT
-- permission to submit again, even if its lease expires before the receipt.
create or replace function public.morpheuswire_begin_production_submission(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_request_digest text
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.request_digest is distinct from p_request_digest then raise exception 'production_attempt_identity_conflict'; end if;
  if attempt.status <> 'reserved' then
    return jsonb_build_object('may_submit',false,'attempt',to_jsonb(attempt));
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from attempt.revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  update public.morpheuswire_production_attempts set status='submitting',job_id=p_job_id,
    fence_token=p_fence_token,fence_version=p_fence_version,updated_at=now()
    where id=p_attempt_id returning * into attempt;
  return jsonb_build_object('may_submit',true,'attempt',to_jsonb(attempt));
end;
$$;

create or replace function public.morpheuswire_record_production_receipt(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_request_digest text,
  p_provider_request_id text,p_receipt jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.request_digest is distinct from p_request_digest then raise exception 'production_attempt_identity_conflict'; end if;
  if coalesce(p_provider_request_id,'') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,239}$'
     or jsonb_typeof(p_receipt) is distinct from 'object' then raise exception 'production_receipt_invalid'; end if;
  if p_receipt - array['provider','model','operation','request_id','status','received_at','idempotency_key','response_digest'] <> '{}'::jsonb
     or p_receipt->>'request_id' is distinct from p_provider_request_id
     or p_receipt->>'provider' is distinct from attempt.tariff_snapshot->>'provider'
     or coalesce(p_receipt->>'response_digest','') !~ '^[a-f0-9]{64}$' then
    raise exception 'production_receipt_invalid';
  end if;
  if attempt.provider_request_id is not null then
    if attempt.provider_request_id is distinct from p_provider_request_id or attempt.receipt is distinct from p_receipt then
      raise exception 'production_receipt_identity_conflict';
    end if;
    return to_jsonb(attempt);
  end if;
  if attempt.status not in ('submitting','reconcile_required') then raise exception 'production_receipt_state_conflict'; end if;
  -- A late receipt preserves purchased work even after a fence expires. It
  -- cannot update branch state or authorize a new provider submission.
  update public.morpheuswire_production_attempts set provider_request_id=p_provider_request_id,
    receipt=p_receipt,status='submitted',updated_at=now() where id=p_attempt_id returning * into attempt;
  return to_jsonb(attempt);
end;
$$;

create or replace function public.morpheuswire_recover_production_attempt(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found then raise exception 'production_attempt_missing'; end if;
  if attempt.status='submitting' and attempt.provider_request_id is null then
    update public.morpheuswire_production_attempts set status='reconcile_required',updated_at=now()
      where id=p_attempt_id returning * into attempt;
  end if;
  return jsonb_build_object('attempt',to_jsonb(attempt),'action',case
    when attempt.provider_request_id is not null and attempt.status <> 'complete' then 'recover_same_request'
    when attempt.status='reserved' and budget.revision_stamp is distinct from attempt.revision_stamp
      then 'cancel_stale_reservation'
    when attempt.status='reserved' then 'await_fenced_dispatch'
    when attempt.status='reconcile_required' then 'operator_reconciliation'
    else 'no_submission' end);
end;
$$;

create or replace function public.morpheuswire_cancel_production_attempt(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  counter_key text;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found then raise exception 'production_attempt_missing'; end if;
  if attempt.status='reserved' then
    counter_key := case attempt.category when 'image' then 'image_attempt_cap' when 'video' then 'video_attempt_cap' else 'agent_call_cap' end;
    update public.morpheuswire_production_budgets set
      held_micro_usd=held_micro_usd-attempt.maximum_micro_usd,
      normal_held_micro_usd=normal_held_micro_usd-case when attempt.repair then 0 else attempt.maximum_micro_usd end,
      counters=jsonb_set(jsonb_set(counters,array[counter_key],to_jsonb((counters->>counter_key)::bigint-1)),
        array['generated_video_ms_cap'],to_jsonb((counters->>'generated_video_ms_cap')::bigint-attempt.generated_ms)),
      updated_at=now() where id=p_run_id;
    update public.morpheuswire_production_attempts set status='canceled',cancel_requested=true,updated_at=now()
      where id=p_attempt_id returning * into attempt;
  elsif attempt.status not in ('complete','canceled') then
    -- Cancellation after the irreversible boundary never returns held funds.
    update public.morpheuswire_production_attempts set cancel_requested=true,updated_at=now()
      where id=p_attempt_id returning * into attempt;
  end if;
  return to_jsonb(attempt);
end;
$$;

create or replace function public.morpheuswire_settle_production_attempt(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_actual_micro_usd bigint,
  p_actual_generated_ms bigint,p_outcome text,p_artifact_id uuid,p_terminal_receipt jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  discrepancy boolean;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found then raise exception 'production_attempt_missing'; end if;
  if p_actual_micro_usd is null or p_actual_micro_usd<0 or p_actual_generated_ms is null or p_actual_generated_ms<0
     or (attempt.category<>'video' and p_actual_generated_ms<>0)
     or p_outcome is null or p_outcome not in ('delivered','provider_failed','canceled') then
    raise exception 'production_settlement_invalid';
  end if;
  if attempt.status='complete' then
    if attempt.actual_micro_usd is distinct from p_actual_micro_usd or attempt.actual_generated_ms is distinct from p_actual_generated_ms
       or attempt.outcome is distinct from p_outcome or attempt.artifact_id is distinct from p_artifact_id then
      raise exception 'production_settlement_identity_conflict';
    end if;
    if attempt.terminal_receipt is distinct from p_terminal_receipt then
      raise exception 'production_settlement_identity_conflict';
    end if;
    return to_jsonb(attempt);
  end if;
  if attempt.status<>'submitted' or attempt.provider_request_id is null or attempt.receipt is null then
    raise exception 'production_unreconciled_receipt';
  end if;
  if jsonb_typeof(p_terminal_receipt) is distinct from 'object'
     or p_terminal_receipt - array['request_id','status','response_digest','actual_micro_usd','actual_generated_ms'] <> '{}'::jsonb
     or p_terminal_receipt->>'request_id' is distinct from attempt.provider_request_id
     or coalesce(p_terminal_receipt->>'response_digest','') !~ '^[a-f0-9]{64}$'
     or coalesce(p_terminal_receipt->>'status','') not in ('succeeded','failed','canceled')
     or p_terminal_receipt->>'actual_micro_usd' is distinct from p_actual_micro_usd::text
     or p_terminal_receipt->>'actual_generated_ms' is distinct from p_actual_generated_ms::text then
    raise exception 'production_terminal_receipt_required';
  end if;
  if (p_outcome='delivered' and p_terminal_receipt->>'status'<>'succeeded')
     or (p_outcome='provider_failed' and p_terminal_receipt->>'status'<>'failed') then
    raise exception 'production_terminal_outcome_conflict';
  end if;
  if p_terminal_receipt->>'status'='succeeded' and p_artifact_id is null then
    raise exception 'production_artifact_required';
  end if;
  if p_outcome='delivered' and p_artifact_id is null then raise exception 'production_artifact_required'; end if;
  if p_artifact_id is not null and not exists (
    select 1 from public.morpheuswire_project_assets where id=p_artifact_id and project_id=budget.project_id
      and asset_kind='ms_artifact' and coalesce(checksum_sha256,'') ~ '^[a-f0-9]{64}$'
      and byte_size>0 and coalesce(storage_bucket,'')<>'' and coalesce(storage_object_path,'')<>''
  ) then raise exception 'production_artifact_unavailable'; end if;
  discrepancy := p_actual_micro_usd>attempt.maximum_micro_usd or p_actual_generated_ms>attempt.generated_ms;
  update public.morpheuswire_production_budgets set
    held_micro_usd=held_micro_usd-attempt.maximum_micro_usd,
    committed_micro_usd=committed_micro_usd+p_actual_micro_usd,
    normal_held_micro_usd=normal_held_micro_usd-case when attempt.repair then 0 else attempt.maximum_micro_usd end,
    normal_committed_micro_usd=normal_committed_micro_usd+case when attempt.repair then 0 else p_actual_micro_usd end,
    counters=jsonb_set(counters,array['generated_video_ms_cap'],
      to_jsonb((counters->>'generated_video_ms_cap')::bigint-attempt.generated_ms+p_actual_generated_ms)),
    state=case when discrepancy then 'billing_discrepancy' else state end,updated_at=now() where id=p_run_id;
  update public.morpheuswire_production_attempts set status='complete',actual_micro_usd=p_actual_micro_usd,
    actual_generated_ms=p_actual_generated_ms,outcome=p_outcome,artifact_id=p_artifact_id,
    terminal_receipt=p_terminal_receipt,updated_at=now()
    where id=p_attempt_id returning * into attempt;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,attempt.target_id,'ms_production_attempt_settled',jsonb_build_object(
      'project_id',budget.project_id,'attempt_id',p_attempt_id,'billing_discrepancy',discrepancy,
      'artifact_id',p_artifact_id,'actual_micro_usd',p_actual_micro_usd));
  return to_jsonb(attempt);
end;
$$;

revoke all on function public.morpheuswire_create_production_budget(uuid,text,uuid,jsonb,jsonb),
  public.morpheuswire_revise_production_budget(uuid,uuid,jsonb,jsonb,jsonb),
  public.morpheuswire_reserve_production_attempt(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text),
  public.morpheuswire_begin_production_submission(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_record_production_receipt(uuid,uuid,uuid,text,text,jsonb),
  public.morpheuswire_recover_production_attempt(uuid,uuid,uuid),
  public.morpheuswire_cancel_production_attempt(uuid,uuid,uuid),
  public.morpheuswire_settle_production_attempt(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_create_production_budget(uuid,text,uuid,jsonb,jsonb),
  public.morpheuswire_revise_production_budget(uuid,uuid,jsonb,jsonb,jsonb),
  public.morpheuswire_reserve_production_attempt(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text),
  public.morpheuswire_begin_production_submission(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_record_production_receipt(uuid,uuid,uuid,text,text,jsonb),
  public.morpheuswire_recover_production_attempt(uuid,uuid,uuid),
  public.morpheuswire_cancel_production_attempt(uuid,uuid,uuid),
  public.morpheuswire_settle_production_attempt(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb) to service_role;
commit;
