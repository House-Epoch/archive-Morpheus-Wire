-- Classify production spend JSON so missing/malformed contracts fail closed
-- with a named reason. New writes remain ms.spend_authorization/v1 only.
-- Legacy BudgetPlan stays a reader for in-flight rows, not a second create API.
-- Helper bodies match 20260910180000 so this migration is self-contained.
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
  fmt text;
  saw_legacy boolean := false;
begin
  if jsonb_typeof(p_plan) is distinct from 'object' then
    raise exception 'production_plan_missing';
  end if;
  if jsonb_typeof(p_revision_stamp) is distinct from 'object' then
    raise exception 'production_plan_missing';
  end if;
  fmt := nullif(p_plan->>'format', '');
  if fmt = 'ms.spend_authorization/v1' then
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
       then raise exception 'production_plan_current_invalid'; end if;
    return;
  end if;
  if fmt is not null then
    raise exception 'production_plan_unsupported_format';
  end if;
  foreach field in array array['authorized_micro_usd','repair_hold_micro_usd',
    'image_attempt_cap','video_attempt_cap','agent_call_cap','generated_video_ms_cap',
    'delivered_video_ms_cap','per_image_attempt_cap','per_clip_attempt_cap',
    'contract_repair_call_cap','semantic_replan_cap','upper_frames'] loop
    if coalesce(p_plan->>field,'') ~ '^[0-9]+$' then
      saw_legacy := true;
    elsif p_plan ? field then
      raise exception 'production_plan_legacy_invalid';
    end if;
  end loop;
  if not saw_legacy then
    raise exception 'production_plan_missing';
  end if;
  foreach field in array array['authorized_micro_usd','repair_hold_micro_usd',
    'image_attempt_cap','video_attempt_cap','agent_call_cap','generated_video_ms_cap',
    'delivered_video_ms_cap','per_image_attempt_cap','per_clip_attempt_cap',
    'contract_repair_call_cap','semantic_replan_cap','upper_frames'] loop
    if coalesce(p_plan->>field,'') !~ '^[0-9]+$' or (p_plan->>field)::numeric > 9223372036854775807 then
      raise exception 'production_plan_legacy_invalid';
    end if;
  end loop;
  if coalesce(p_plan->>'budget_revision','') = '' or coalesce(p_plan->>'tariff_revision','') = ''
     or p_revision_stamp->>'budget_revision' is distinct from p_plan->>'budget_revision'
     or (p_plan->>'repair_hold_micro_usd')::bigint > (p_plan->>'authorized_micro_usd')::bigint then
    raise exception 'production_plan_legacy_invalid';
  end if;
end;
$$;

-- Recreate the budget insert path from 20260910180000 so current-format
-- writes do not still require BudgetPlan repair_hold_micro_usd.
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

commit;
