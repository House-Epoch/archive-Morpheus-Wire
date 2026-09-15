-- 20260914160000 (#830) moved the per-attempt runaway gate in
-- morpheuswire_reserve_production_attempt from
-- morpheuswire_plan_runaway_fuse(plan) to
-- morpheuswire_plan_category_fuse(plan, counter_key), but no migration ever
-- created that helper. Every paid reservation on a schema built from
-- migrations therefore raises 42883 -> cloud_state_operation_failed. Define it
-- with the semantics #830 named, restoring the per-counter fuse that
-- 20260906233000 enforced inline as (plan->>counter_key)::bigint:
--   * ms.spend_authorization/v1 declares no per-category caps at all
--     (20260911180000 rejects image_attempt_cap / video_attempt_cap /
--     agent_call_cap outright), so its fuse stays the single
--     runaway_request_fuse read by morpheuswire_plan_runaway_fuse.
--   * Legacy BudgetPlan carries a cap per counter under exactly the counter's
--     own name; that declared cap is the fuse, not the maximum of all three.
--   * A legacy plan missing (or malforming) that one field falls back to the
--     runaway fuse rather than NULL, so an in-flight row cannot brick every
--     reservation on a plan shape the caps assertion already accepted.
begin;

-- Pure plan reader over its jsonb argument: no table access, so invoker
-- privileges are the correct and intended mode. Declared inline so a later
-- CREATE OR REPLACE cannot silently inherit something else.
-- plpgsql, like morpheuswire_plan_max_attempts: an inlined SQL CASE is folded
-- with the caller's plan constants, so a malformed legacy cap would raise 22P02
-- from the branch that never runs instead of falling back.
create or replace function public.morpheuswire_plan_category_fuse(p_plan jsonb, p_counter_key text)
returns bigint language plpgsql immutable security invoker as $$
begin
  if p_plan->>'format' is distinct from 'ms.spend_authorization/v1'
     and p_counter_key in ('image_attempt_cap','video_attempt_cap','agent_call_cap')
     and coalesce(p_plan->>p_counter_key,'') ~ '^[0-9]+$' then
    return (p_plan->>p_counter_key)::bigint;
  end if;
  return public.morpheuswire_plan_runaway_fuse(p_plan);
end;
$$;

commit;
