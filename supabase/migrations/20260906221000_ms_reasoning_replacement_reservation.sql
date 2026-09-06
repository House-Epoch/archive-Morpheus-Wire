-- Explicit reasoning replacements coexist with only their immutable mapped
-- unresolved ancestors. Keep original holds and all normal money/target/fence
-- gates. No attempt, usage, receipt, or wallet row is rewritten by migration.
begin;

-- Reconstruct the same finite lineage as runtime.attempt_id without caller-
-- supplied roots. UUID namespaces come only from durable logical roots.
create function public.morpheuswire_reasoning_replacement_path(
  p_run_id uuid,p_owner_user_id uuid,p_project_id text,p_target_id text,p_revision_stamp jsonb,p_attempt_id uuid
) returns uuid[] language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  ids uuid[]; stops uuid[]; root uuid; candidate uuid; successor uuid;
  seen uuid[]; path uuid[]; answer uuid[] := '{}'; matches integer := 0;
  mapping public.morpheuswire_reasoning_replacements%rowtype;
begin
  if not exists(select 1 from public.morpheuswire_reasoning_replacements
      where run_id=p_run_id and target_id=p_target_id) then
    if exists(select 1 from public.morpheuswire_reasoning_replacements where replacement_attempt_id=p_attempt_id)
      then raise exception 'reasoning_replacement_reservation_conflict'; end if;
    return answer;
  end if;
  select coalesce(array_agg(id),'{}') into ids from public.morpheuswire_production_attempts
    where run_id=p_run_id and target_id=p_target_id and category='agent' and revision_stamp=p_revision_stamp;
  if cardinality(ids)>128 then raise exception 'reasoning_replacement_chain_limit'; end if;
  select coalesce(array_agg(a.id),'{}') into stops from public.morpheuswire_production_attempts a
    where a.id=any(ids) and a.status='canceled' and a.cancel_requested=true
      and a.job_id is null and a.fence_token is null and a.provider_request_id is null and a.receipt is null
      and a.response_manifest is null and a.terminal_receipt is null and a.actual_micro_usd is null
      and a.artifact_id is null and a.outcome is null
      and a.stopped_before_submission->>'format'='ms.owner_stop_before_submission/v1'
      and a.stopped_before_submission->>'reason'='owner_stop'
      and jsonb_typeof(a.stopped_before_submission->'fence_version')='number'
      and a.stopped_before_submission->>'fence_version' ~ '^[1-9][0-9]*$'
      and coalesce(a.stopped_before_submission->>'stopped_at','')<>''
      and a.stopped_before_submission->>'fence_token' ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
      and exists(select 1 from public.morpheuswire_pipeline_jobs j where j.project_id=p_project_id
        and j.owner_user_id=p_owner_user_id and j.id=case
          when a.stopped_before_submission->>'job_id' ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
          then (a.stopped_before_submission->>'job_id')::uuid end);
  for root in select candidate_id from unnest(ids) candidate_id
    where not exists(select 1 from public.morpheuswire_reasoning_replacements m where m.run_id=p_run_id
      and m.replacement_attempt_id=candidate_id)
    and not exists(select 1 from unnest(ids) base_id cross join unnest(stops) stopped_id
      where extensions.uuid_generate_v5(base_id,'resume-after-owner-stop:'||stopped_id::text)=candidate_id)
  loop
    candidate:=root; seen:='{}'; path:='{}';
    for step in 1..128 loop
      if candidate=any(seen) then raise exception 'reasoning_replacement_chain_invalid'; end if;
      if candidate=p_attempt_id and cardinality(path)>0 then
        matches:=matches+1; answer:=path; exit;
      end if;
      exit when not candidate=any(ids);
      seen:=array_append(seen,candidate);
      -- The installed runtime follows explicit permission before Stop.
      select * into mapping from public.morpheuswire_reasoning_replacements
        where original_attempt_id=candidate and run_id=p_run_id;
      if found then
        if mapping.owner_user_id is distinct from p_owner_user_id or mapping.project_id is distinct from p_project_id
           or mapping.target_id is distinct from p_target_id or mapping.revision_stamp is distinct from p_revision_stamp
          then raise exception 'reasoning_replacement_reservation_conflict'; end if;
        candidate:=mapping.replacement_attempt_id;
        path:=array_append(path,candidate);
      elsif candidate=any(stops) then
        successor:=extensions.uuid_generate_v5(root,'resume-after-owner-stop:'||candidate::text);
        candidate:=successor;
      else
        exit;
      end if;
    end loop;
  end loop;
  if matches>1 then raise exception 'reasoning_replacement_lineage_ambiguous'; end if;
  if matches=0 and exists(select 1 from public.morpheuswire_reasoning_replacements where replacement_attempt_id=p_attempt_id)
    then raise exception 'reasoning_replacement_reservation_conflict'; end if;
  return answer;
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

revoke all on function public.morpheuswire_reserve_production_attempt(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_production_attempt(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text) to service_role;
revoke all on function public.morpheuswire_reasoning_replacement_path(uuid,uuid,text,text,jsonb,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_reasoning_replacement_path(uuid,uuid,text,text,jsonb,uuid) to service_role;
commit;
