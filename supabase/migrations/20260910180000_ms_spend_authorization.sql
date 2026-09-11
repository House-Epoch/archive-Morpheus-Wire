-- Spend authorization replaces creative BudgetPlan fields on new runs.
-- Legacy BudgetPlan JSON remains readable for in-flight rows.
-- Table names stay morpheuswire_production_budgets (financial rename is P1).
begin;

create or replace function public.morpheuswire_authorization_scene_ids(p_plan jsonb)
returns jsonb language sql immutable as $$
  select case
    when jsonb_typeof(p_plan->'scene_ids') = 'array' then (
      select coalesce(jsonb_agg(value order by value), '[]'::jsonb)
      from jsonb_array_elements_text(p_plan->'scene_ids') as t(value)
    )
    else coalesce((
      select jsonb_agg(a->>'scene_id' order by a->>'scene_id')
      from jsonb_array_elements(coalesce(p_plan->'scene_allocations', '[]'::jsonb)) a
    ), '[]'::jsonb)
  end;
$$;

create or replace function public.morpheuswire_plan_max_attempts(p_plan jsonb, p_category text, p_purpose text)
returns bigint language plpgsql immutable as $$
begin
  if p_plan->>'format' = 'ms.spend_authorization/v1' then
    return greatest(coalesce((p_plan->>'max_attempts')::bigint, 4), 1);
  end if;
  return case p_category
    when 'image' then (p_plan->>'per_image_attempt_cap')::bigint
    when 'video' then (p_plan->>'per_clip_attempt_cap')::bigint
    when 'agent' then case p_purpose
      when 'contract_repair' then (p_plan->>'contract_repair_call_cap')::bigint
      when 'semantic_replan' then (p_plan->>'semantic_replan_cap')::bigint
      else (p_plan->>'agent_call_cap')::bigint end
  end;
end;
$$;

create or replace function public.morpheuswire_plan_runaway_fuse(p_plan jsonb)
returns bigint language sql immutable as $$
  select coalesce(
    (p_plan->>'runaway_request_fuse')::bigint,
    greatest(
      coalesce((p_plan->>'image_attempt_cap')::bigint, 0),
      coalesce((p_plan->>'video_attempt_cap')::bigint, 0),
      coalesce((p_plan->>'agent_call_cap')::bigint, 0)
    )
  );
$$;

create or replace function public.morpheuswire_plan_video_ms_fuse(p_plan jsonb)
returns bigint language sql immutable as $$
  select coalesce((p_plan->>'generated_video_ms_fuse')::bigint, (p_plan->>'generated_video_ms_cap')::bigint, 0);
$$;

create or replace function public.morpheuswire_plan_repair_hold(p_plan jsonb)
returns bigint language sql immutable as $$
  select case
    when p_plan->>'format' = 'ms.spend_authorization/v1' then 0
    else coalesce((p_plan->>'repair_hold_micro_usd')::bigint, 0)
  end;
$$;

create or replace function public.morpheuswire_assert_production_plan(p_plan jsonb, p_revision_stamp jsonb)
returns void language plpgsql as $$
declare
  field text;
begin
  if jsonb_typeof(p_plan) is distinct from 'object' or jsonb_typeof(p_revision_stamp) is distinct from 'object' then
    raise exception 'production_plan_invalid';
  end if;
  if p_plan->>'format' = 'ms.spend_authorization/v1' then
    if coalesce(p_plan->>'budget_revision','') = '' or coalesce(p_plan->>'tariff_revision','') = ''
       or p_revision_stamp->>'budget_revision' is distinct from p_plan->>'budget_revision'
       or coalesce(p_plan->>'authorized_micro_usd','') !~ '^[0-9]+$'
       or (p_plan->>'authorized_micro_usd')::bigint < 1
       or coalesce(p_plan->>'max_attempts','') !~ '^[0-9]+$'
       or (p_plan->>'max_attempts')::bigint < 1
       or coalesce(p_plan->>'runaway_request_fuse','') !~ '^[0-9]+$'
       or jsonb_typeof(p_plan->'scene_ids') is distinct from 'array'
       or jsonb_array_length(p_plan->'scene_ids') < 1
       or p_plan ? 'scene_allocations' or p_plan ? 'image_attempt_cap' or p_plan ? 'per_image_attempt_cap'
       then raise exception 'production_plan_invalid'; end if;
    return;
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
end;
$$;

create or replace function public.morpheuswire_create_production_budget(
  p_run_id uuid, p_project_id text, p_owner_user_id uuid, p_plan jsonb, p_revision_stamp jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  existing public.morpheuswire_production_budgets%rowtype;
begin
  if p_run_id is null or p_owner_user_id is null or not exists (
    select 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id
  ) then raise exception 'production_project_forbidden'; end if;
  perform public.morpheuswire_assert_production_plan(p_plan, p_revision_stamp);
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

create or replace function public.morpheuswire_machine_repair_block_reason(p_run_id uuid,p_owner_user_id uuid,p_stage text,p_target_id text)
returns text language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype; category_name text; counter_name text; attempts bigint;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or b.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if p_stage is null or p_stage not in ('frames','clips') then raise exception 'machine_verdict_stage_or_revision'; end if;
  category_name:=case p_stage when 'frames' then 'image' else 'video' end;
  counter_name:=category_name||'_attempt_cap';
  if b.plan->>'format' is distinct from 'ms.spend_authorization/v1'
     and (b.plan->>'repair_hold_micro_usd')::bigint=0 then
    return 'Blocked: the retry limit for this media target has been reached.';
  end if;
  if b.committed_micro_usd+b.held_micro_usd >= (b.plan->>'authorized_micro_usd')::bigint
    then return 'Blocked: authorized spending limit exhausted'; end if;
  if (b.counters->>counter_name)::bigint >= public.morpheuswire_plan_runaway_fuse(b.plan)
    then return 'Blocked: the retry limit for this media target has been reached.'; end if;
  if (b.counters->>'agent_call_cap')::bigint+2 > public.morpheuswire_plan_runaway_fuse(b.plan)
    then return 'Blocked: the retry limit for this media target has been reached.'; end if;
  select count(*) into attempts from public.morpheuswire_production_attempts
    where run_id=p_run_id and category=category_name and target_id=p_target_id and status<>'canceled';
  if attempts >= public.morpheuswire_plan_max_attempts(b.plan, category_name, 'normal')
    then return 'Blocked: the retry limit for this media target has been reached.'; end if;
  if p_stage='clips' and (b.counters->>'generated_video_ms_cap')::bigint >= public.morpheuswire_plan_video_ms_fuse(b.plan)
    then return 'Blocked: generated video duration capability exhausted'; end if;
  return null;
end; $$;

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
  replacement public.morpheuswire_reasoning_replacements%rowtype;
  original_attempt public.morpheuswire_production_attempts%rowtype;
  replacement_cursor uuid := p_attempt_id;
  replacement_path uuid[] := '{}';
  authorized_ancestors uuid[] := '{}';
  unresolved_ancestors uuid[] := '{}';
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
  -- A separately owner-authorized storage-limit replacement may coexist only
  -- with its exact still-uncertain ancestors. The original rows, usage and
  -- holds are not changed. An unrelated unresolved sibling still blocks it.
  if p_category='agent' then
    replacement_path:=public.morpheuswire_reasoning_replacement_path(
      p_run_id,p_owner_user_id,budget.project_id,p_target_id,p_revision_stamp,p_attempt_id);
  elsif exists(select 1 from public.morpheuswire_reasoning_replacements where replacement_attempt_id=p_attempt_id) then
    raise exception 'reasoning_replacement_reservation_conflict';
  end if;
  foreach replacement_cursor in array replacement_path loop
    select * into replacement from public.morpheuswire_reasoning_replacements
      where replacement_attempt_id=replacement_cursor;
    if not found then raise exception 'reasoning_replacement_chain_invalid'; end if;
    if cardinality(authorized_ancestors)>=128
       or replacement.original_attempt_id=any(authorized_ancestors)
       or replacement.original_attempt_id=p_attempt_id then
      raise exception 'reasoning_replacement_chain_invalid';
    end if;
    if p_category <> 'agent' or not p_repair or p_purpose <> 'contract_repair'
       or replacement.run_id is distinct from p_run_id
       or replacement.owner_user_id is distinct from p_owner_user_id
       or replacement.project_id is distinct from budget.project_id
       or replacement.target_id is distinct from p_target_id
       or replacement.revision_stamp is distinct from p_revision_stamp then
      raise exception 'reasoning_replacement_reservation_conflict';
    end if;
    perform 1 from public.morpheuswire_production_runs where run_id=p_run_id
      and owner_user_id=p_owner_user_id and project_id=budget.project_id and status<>'closed'
      and (replacement_cursor<>replacement_path[cardinality(replacement_path)] or version=replacement.context_version) for share;
    if not found then raise exception 'reasoning_replacement_context_conflict'; end if;
    select * into original_attempt from public.morpheuswire_production_attempts
      where id=replacement.original_attempt_id for update;
    if not found or original_attempt.run_id is distinct from p_run_id
       or original_attempt.target_id is distinct from p_target_id
       or original_attempt.category is distinct from 'agent'
       or original_attempt.status not in ('submitted','complete')
       or original_attempt.request_digest is distinct from replacement.original_request_digest
       or original_attempt.provider_request_id is distinct from replacement.original_provider_request_id
       or original_attempt.usage_job_id is distinct from replacement.original_usage_job_id
       or original_attempt.maximum_micro_usd is distinct from replacement.original_maximum_micro_usd
       or original_attempt.revision_stamp is distinct from p_revision_stamp
       or (original_attempt.status='submitted' and
         (original_attempt.actual_micro_usd is not null or original_attempt.artifact_id is not null
          or original_attempt.response_manifest is not null or original_attempt.terminal_receipt is not null
          or original_attempt.outcome is not null))
       or (original_attempt.status='complete' and
         (original_attempt.actual_micro_usd is null or original_attempt.actual_micro_usd<0
          or original_attempt.outcome is null or original_attempt.terminal_receipt is null
          or original_attempt.terminal_receipt->>'request_id' is distinct from replacement.original_provider_request_id
          or original_attempt.terminal_receipt->>'actual_micro_usd' is distinct from original_attempt.actual_micro_usd::text))
       or not coalesce(original_attempt.diagnostic_manifests @> jsonb_build_array(replacement.diagnostic_reference),false)
       or p_tariff_snapshot->>'provider' is distinct from 'xai'
       or p_tariff_snapshot->>'operation' is distinct from 'responses'
       or p_tariff_snapshot->>'model' is distinct from original_attempt.tariff_snapshot->>'model'
       or original_attempt.tariff_snapshot->>'provider' is distinct from 'xai'
       or original_attempt.tariff_snapshot->>'operation' is distinct from 'responses'
       or original_attempt.receipt->>'request_id' is distinct from replacement.original_provider_request_id then
      raise exception 'reasoning_replacement_original_conflict';
    end if;
    authorized_ancestors := array_append(authorized_ancestors,original_attempt.id);
    -- Reconciliation may have completed after permission. Its immutable
    -- lineage still authorizes this repair, but no longer bypasses a hold gate.
    if original_attempt.status='submitted' then
      unresolved_ancestors := array_append(unresolved_ancestors,original_attempt.id);
    end if;
  end loop;
  if exists (select 1 from public.morpheuswire_production_attempts
    where run_id=p_run_id and target_id=p_target_id and category=p_category
      and status in ('reserved','submitting','submitted','reconcile_required')
      and not (id=any(unresolved_ancestors))) then
    raise exception 'production_target_attempt_unresolved';
  end if;
  -- The plan's response-repair and replan caps apply to the whole run.
  -- Distinct author-request IDs must not create fresh purpose allowances.
  -- The budget lock serializes this count with all reservations; immutable
  -- identity replay returned above before consuming capacity a second time.
  if p_category='agent' and p_purpose in ('contract_repair','semantic_replan') then
    target_limit := public.morpheuswire_plan_max_attempts(budget.plan, p_category, p_purpose);
    select count(*) into target_count from public.morpheuswire_production_attempts
      where run_id=p_run_id and category='agent' and purpose=p_purpose and status<>'canceled';
    if target_count >= target_limit then raise exception 'production_run_purpose_limit'; end if;
  end if;
  cap := (budget.plan->>'authorized_micro_usd')::bigint;
  if p_maximum_micro_usd::numeric + budget.committed_micro_usd + budget.held_micro_usd > cap then
    raise exception 'production_spending_limit';
  end if;
  if not p_repair and p_maximum_micro_usd::numeric + budget.normal_committed_micro_usd + budget.normal_held_micro_usd
      > cap - public.morpheuswire_plan_repair_hold(budget.plan) then
    raise exception 'production_repair_allowance_reserved';
  end if;
  counter_key := case p_category when 'image' then 'image_attempt_cap' when 'video' then 'video_attempt_cap' else 'agent_call_cap' end;
  if (budget.counters->>counter_key)::numeric + 1 > public.morpheuswire_plan_runaway_fuse(budget.plan) or
     (budget.counters->>'generated_video_ms_cap')::numeric + p_generated_ms > public.morpheuswire_plan_video_ms_fuse(budget.plan) then
    raise exception 'production_attempt_or_duration_limit';
  end if;
  target_limit := public.morpheuswire_plan_max_attempts(budget.plan, p_category, p_purpose);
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

create or replace function public.morpheuswire_record_machine_look_verdict(
  p_run_id uuid,p_owner_user_id uuid,p_verdict_id uuid,p_candidate_reference jsonb,p_candidate_canonical text,
  p_receipt_reference jsonb,p_receipt_canonical text,p_owner_response_canonical text,
  p_owner_request_canonical text,p_owner_input_canonical text,p_visual_bible_canonical text,p_promoted_canonical jsonb,
  p_owner_attempt_id uuid,p_verdict_reference jsonb,p_verdict_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype; run public.morpheuswire_production_runs%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype; prior public.morpheuswire_machine_look_verdicts%rowtype;
  candidate jsonb; receipt jsonb; response jsonb; request jsonb; input jsonb; assignment jsonb; runtime jsonb;
  bible jsonb; verdict jsonb; promoted jsonb; approved jsonb; catalog jsonb; expected_catalog jsonb; look jsonb;
  texts jsonb; envelope jsonb; scene text; decision text; reason text; entry_index integer; variant_index integer; asset_index integer;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.owner_user_id is distinct from p_owner_user_id or run.project_id is distinct from budget.project_id
    or run.context->>'review_policy' is distinct from 'automatic_clear' then raise exception 'automatic_policy_required'; end if;
  candidate:=public.morpheuswire_automatic_document(budget.project_id,p_candidate_reference,p_candidate_canonical,'manifest');
  receipt:=public.morpheuswire_automatic_document(budget.project_id,p_receipt_reference,p_receipt_canonical,'observation');
  verdict:=public.morpheuswire_automatic_document(budget.project_id,p_verdict_reference,p_verdict_canonical,'observation');
  select * into prior from public.morpheuswire_machine_look_verdicts where id=p_verdict_id or (run_id=p_run_id and candidate_reference=p_candidate_reference);
  if found then
    if prior.id is distinct from p_verdict_id or prior.run_id is distinct from p_run_id or prior.owner_user_id is distinct from p_owner_user_id
      or prior.owner_attempt_id is distinct from p_owner_attempt_id or prior.candidate_reference is distinct from p_candidate_reference
      or prior.candidate is distinct from candidate or prior.receipt_reference is distinct from p_receipt_reference
      or prior.receipt is distinct from receipt or prior.verdict_reference is distinct from p_verdict_reference or prior.verdict is distinct from verdict
      then raise exception 'machine_look_replay_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if run.status='closed' or budget.state<>'authorized' or candidate->'revision_stamp' is distinct from budget.revision_stamp
    then raise exception 'machine_look_revision_conflict'; end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    run.context_reference,run.context->>'authoring_revision');
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and job_key='production_prepare' and not cancel_requested
    and payload#>>'{ms_director,run_id}'=p_run_id::text;
  if not found then raise exception 'machine_look_claim_invalid'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_owner_attempt_id and run_id=p_run_id for share;
  if not found or attempt.category is distinct from 'agent' or attempt.target_id is distinct from (receipt->>'request_id')||':owner'
    or attempt.status is distinct from 'complete' or attempt.outcome is distinct from 'delivered'
    or attempt.revision_stamp is distinct from candidate->'revision_stamp' or attempt.actual_micro_usd is null
    or attempt.artifact_id is null or attempt.response_manifest is null or attempt.terminal_receipt is null
    or attempt.terminal_receipt->>'response_digest' is distinct from attempt.response_manifest->>'sha256'
    or not exists(select 1 from public.morpheuswire_token_usage where id=attempt.id and usage_job_id=attempt.usage_job_id
      and user_id=p_owner_user_id and project_id=budget.project_id and metadata->>'production_attempt_id'=attempt.id::text)
    then raise exception 'machine_look_settled_owner_required'; end if;
  response:=public.morpheuswire_automatic_document(budget.project_id,attempt.response_manifest,p_owner_response_canonical,'observation');
  request:=public.morpheuswire_automatic_document(budget.project_id,attempt.input_manifest,p_owner_request_canonical,'manifest');
  input:=public.morpheuswire_automatic_document(budget.project_id,request->'input_reference',p_owner_input_canonical,'manifest');
  assignment:=(input->>'task_json')::jsonb->'OWNER_REQUEST'; runtime:=assignment#>'{task,runtime_context}';
  if request->>'format' is distinct from 'morpheus.paid_story_owner/v1' or request->>'request_digest' is distinct from attempt.request_digest
    or request->>'target_id' is distinct from attempt.target_id or request->'revision_stamp' is distinct from attempt.revision_stamp
    or input->>'format' is distinct from 'morpheus.owner_input/v1' or assignment->>'phase' is distinct from 'visuals'
    or assignment->>'request_id' is distinct from receipt->>'request_id' or runtime->>'bible_id' is distinct from candidate->>'target_id'
    or runtime->>'project_id' is distinct from budget.project_id or runtime->'revision_stamp' is distinct from candidate->'revision_stamp'
    or runtime->'catalog_draft_reference' is distinct from candidate->'catalog_reference'
    or candidate->>'format' is distinct from 'ms.director_review/v1' or candidate->>'stage' is distinct from 'look'
    or candidate->>'owner_attempt_id' is distinct from p_owner_attempt_id::text or candidate->'receipt_reference' is distinct from p_receipt_reference
    or candidate->'catalog_reference' is distinct from run.context#>'{refs,catalog_draft}'
    or candidate->'catalog_sources_reference' is distinct from run.context#>'{refs,catalog_sources}'
    then raise exception 'machine_look_input_mismatch'; end if;
  select coalesce(jsonb_agg(part->'text'),'[]') into texts from jsonb_array_elements(response->'output') item,
    lateral jsonb_array_elements(case when jsonb_typeof(item->'content')='array' then item->'content' else '[]'::jsonb end) part
    where item->>'type'='message' and item->>'role'='assistant' and part->>'type'='output_text';
  if response->>'status' is distinct from 'completed' or response->>'id' is distinct from attempt.provider_request_id
    or response->>'model' is distinct from attempt.tariff_snapshot->>'model' or jsonb_array_length(texts)<>1
    or jsonb_typeof(texts->0) is distinct from 'string' or texts->>0 is distinct from receipt->>'raw_response'
    or encode(sha256(convert_to(texts->>0,'UTF8')),'hex') is distinct from receipt->>'raw_response_sha256'
    or receipt->>'format' is distinct from 'storyatom.visual_authoring_receipt/v1'
    then raise exception 'machine_look_response_mismatch'; end if;
  envelope:=(texts->>0)::jsonb;
  if receipt->'response' is distinct from envelope or envelope->>'request_id' is distinct from receipt->>'request_id'
    or envelope->>'status' is distinct from 'ready' then raise exception 'machine_look_envelope_mismatch'; end if;
  bible:=public.morpheuswire_automatic_document(budget.project_id,candidate->'visual_bible_reference',p_visual_bible_canonical,'look');
  if bible is distinct from coalesce(nullif(receipt->'result','null'::jsonb),receipt->'draft_result')
    or bible is distinct from envelope->'result'
    or bible->>'bible_id' is distinct from candidate->>'target_id' or bible->>'look_revision' is distinct from budget.revision_stamp->>'look_revision'
    or bible->>'approval' is distinct from 'draft' or bible->'reference_artifact_ids' is distinct from runtime->'reference_artifact_ids'
    or jsonb_typeof(bible->'unresolved_decisions') is distinct from 'array'
    or jsonb_typeof(verdict->'look_preflight') is distinct from 'object' or jsonb_typeof(verdict->'renderer_capacity') is distinct from 'object'
    or jsonb_typeof(verdict#>'{look_preflight,valid}') is distinct from 'boolean'
    or verdict#>>'{look_preflight,bible_sha256}' is distinct from candidate#>>'{visual_bible_reference,sha256}'
    or jsonb_typeof(verdict#>'{renderer_capacity,blocked}') is distinct from 'boolean'
    then raise exception 'machine_look_draft_mismatch'; end if;
  decision:=case when receipt->>'status'='accepted' and verdict#>'{look_preflight,valid}'='true'::jsonb
    and verdict#>'{renderer_capacity,blocked}'='false'::jsonb and bible->'unresolved_decisions'='[]'::jsonb then 'accept' else 'repair' end;
  reason:=case when decision='accept' then 'The exact paid visual draft preserves its supplied references and passes semantic and renderer checks.'
    else 'Repair the recorded semantic, renderer-capacity or unresolved visual constraints within the approved limits; preserve the complete creative brief and locks.' end;
  promoted:=verdict->'promoted_refs';
  if decision='repair' then
    if promoted is distinct from '{}'::jsonb or p_promoted_canonical is distinct from '{}'::jsonb then raise exception 'machine_look_repair_promoted'; end if;
  else
    if jsonb_typeof(promoted) is distinct from 'object' or promoted-array['visual_bible','catalog','looks']<>'{}'
      or jsonb_typeof(p_promoted_canonical) is distinct from 'object' or p_promoted_canonical-array['visual_bible','catalog','looks']<>'{}'
      or jsonb_typeof(promoted->'looks') is distinct from 'object' or jsonb_typeof(p_promoted_canonical->'looks') is distinct from 'object'
      then raise exception 'machine_look_promotion_invalid'; end if;
    approved:=public.morpheuswire_automatic_document(budget.project_id,promoted->'visual_bible',p_promoted_canonical->>'visual_bible','look');
    if approved is distinct from jsonb_set(bible,'{approval}','"approved"'::jsonb) then raise exception 'machine_look_promotion_changed'; end if;
    catalog:=public.morpheuswire_automatic_document(budget.project_id,promoted->'catalog',p_promoted_canonical->>'catalog','catalog');
    expected_catalog:=runtime->'catalog_draft';
    if jsonb_typeof(expected_catalog->'entries') is distinct from 'array' then raise exception 'machine_look_catalog_missing'; end if;
    for entry_index in 0..jsonb_array_length(expected_catalog->'entries')-1 loop
      for variant_index in 0..jsonb_array_length(expected_catalog#>array['entries',entry_index::text,'variants'])-1 loop
        for asset_index in 0..jsonb_array_length(expected_catalog#>array['entries',entry_index::text,'variants',variant_index::text,'assets'])-1 loop
          expected_catalog:=jsonb_set(expected_catalog,array['entries',entry_index::text,'variants',variant_index::text,'assets',asset_index::text,'approval'],'"approved"'::jsonb);
        end loop;
        if jsonb_array_length(expected_catalog#>array['entries',entry_index::text,'variants',variant_index::text,'assets'])>0 then
          expected_catalog:=jsonb_set(expected_catalog,array['entries',entry_index::text,'variants',variant_index::text,'availability'],'"ready"'::jsonb);
        end if;
      end loop;
    end loop;
    if catalog is distinct from expected_catalog then raise exception 'machine_look_catalog_changed'; end if;
    if (select coalesce(jsonb_agg(key order by key),'[]') from jsonb_object_keys(promoted->'looks') key)
      is distinct from public.morpheuswire_authorization_scene_ids(budget.plan)
      or (select coalesce(jsonb_agg(key order by key),'[]') from jsonb_object_keys(p_promoted_canonical->'looks') key)
      is distinct from (select coalesce(jsonb_agg(key order by key),'[]') from jsonb_object_keys(promoted->'looks') key)
      then raise exception 'machine_look_scene_scope_changed'; end if;
    for scene in select jsonb_object_keys(promoted->'looks') loop
      look:=public.morpheuswire_automatic_document(budget.project_id,promoted#>array['looks',scene],p_promoted_canonical#>>array['looks',scene],'look');
      if look->>'scene_id' is distinct from scene or look->>'source_bible_id' is distinct from bible->>'bible_id'
        or look->>'look_revision' is distinct from bible->>'look_revision' then raise exception 'machine_look_snapshot_changed'; end if;
      -- The pinned SDK resolves scene semantics in the fenced worker; this
      -- transaction binds its exact stored result, not a second look compiler.
    end loop;
  end if;
  if verdict is distinct from jsonb_build_object('format','ms.machine_look_verdict/v1','verdict_id',p_verdict_id,
    'run_id',p_run_id,'project_id',budget.project_id,'owner_user_id',p_owner_user_id,'stage','look','target_id',candidate->>'target_id',
    'revision_stamp',candidate->'revision_stamp','candidate_reference',p_candidate_reference,'receipt_reference',p_receipt_reference,
    'owner_attempt_id',p_owner_attempt_id,'policy','automatic_clear','decision',decision,'actor','machine','reviewer_user_id',null,
    'reason',reason,'look_preflight',verdict->'look_preflight','renderer_capacity',verdict->'renderer_capacity',
    'unresolved_decisions',bible->'unresolved_decisions','promoted_refs',promoted) then raise exception 'machine_look_verdict_mismatch'; end if;
  insert into public.morpheuswire_machine_look_verdicts(id,run_id,project_id,owner_user_id,candidate_reference,candidate,
    receipt_reference,receipt,owner_attempt_id,verdict_reference,verdict,job_id,fence_token,fence_version)
    values(p_verdict_id,p_run_id,budget.project_id,p_owner_user_id,p_candidate_reference,candidate,p_receipt_reference,receipt,
      p_owner_attempt_id,p_verdict_reference,verdict,p_job_id,p_fence_token,p_fence_version) returning * into prior;
  return to_jsonb(prior);
end; $$;

revoke all on function public.morpheuswire_create_production_budget(uuid,text,uuid,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_create_production_budget(uuid,text,uuid,jsonb,jsonb) to service_role;
revoke all on function public.morpheuswire_reserve_production_attempt(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_production_attempt(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text) to service_role;
revoke all on function public.morpheuswire_record_machine_look_verdict(uuid,uuid,uuid,jsonb,text,jsonb,text,text,text,text,text,jsonb,uuid,jsonb,text,uuid,uuid,bigint)
  from public,anon,authenticated,service_role;
grant execute on function public.morpheuswire_record_machine_look_verdict(uuid,uuid,uuid,jsonb,text,jsonb,text,text,text,text,text,jsonb,uuid,jsonb,text,uuid,uuid,bigint) to service_role;
revoke all on function public.morpheuswire_machine_repair_block_reason(uuid,uuid,text,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_machine_repair_block_reason(uuid,uuid,text,text) to service_role;
commit;
