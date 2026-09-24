-- Keep current SQL spend admission aligned with the Python and vendor duration contract.
-- No stored plan, counter, charge or legacy admission is rewritten.
begin;
create or replace function public.morpheuswire_assert_production_plan(p_plan jsonb, p_revision_stamp jsonb)
returns void language plpgsql security invoker set search_path=public,pg_temp as $$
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
    -- Match Python integer types and the bigint-backed counters before casts.
    -- In particular, omitted duration fuses must not silently become zero.
    foreach field in array array['authorized_micro_usd','max_attempts','runaway_request_fuse',
        'generated_video_ms_fuse','delivered_video_ms_fuse'] loop
      if jsonb_typeof(p_plan->field) is distinct from 'number'
         or coalesce(p_plan->>field,'') !~ '^[0-9]+$' then
        raise exception 'production_plan_current_invalid';
      end if;
      if (p_plan->>field)::numeric > 9223372036854775807 then
        raise exception 'production_plan_current_invalid';
      end if;
    end loop;
    if coalesce(p_plan->>'budget_revision','') = '' or coalesce(p_plan->>'tariff_revision','') = ''
       or p_revision_stamp->>'budget_revision' is distinct from p_plan->>'budget_revision'
       or coalesce(p_plan->>'authorized_micro_usd','') !~ '^[0-9]+$'
       or (p_plan->>'authorized_micro_usd')::bigint < 1
       or coalesce(p_plan->>'max_attempts','') !~ '^[0-9]+$'
       or (p_plan->>'max_attempts')::bigint is distinct from 4
       or coalesce(p_plan->>'runaway_request_fuse','') !~ '^[0-9]+$'
       or (p_plan->>'runaway_request_fuse')::bigint < 1
       or jsonb_typeof(p_plan->'video_enabled') is distinct from 'boolean'
       or jsonb_typeof(p_plan->'scene_ids') is distinct from 'array'
       or jsonb_array_length(p_plan->'scene_ids') < 1
       or p_plan ? 'scene_allocations' or p_plan ? 'requested_frames' or p_plan ? 'lower_frames'
       or p_plan ? 'upper_frames' or p_plan ? 'reserve_slots'
       or p_plan ? 'image_attempt_cap' or p_plan ? 'video_attempt_cap' or p_plan ? 'agent_call_cap'
       or p_plan ? 'per_image_attempt_cap' or p_plan ? 'per_clip_attempt_cap'
       or p_plan ? 'repair_hold_micro_usd' or p_plan ? 'contract_repair_call_cap'
       or p_plan ? 'semantic_replan_cap' or p_plan ? 'generated_video_ms_cap'
       or p_plan ? 'delivered_video_ms_cap'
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

commit;
