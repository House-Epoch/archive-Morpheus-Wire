-- Additive, opt-in guard. No old acceptance, request or receipt is rewritten.
-- This does not implement the scene-independent lane/cursor scheduler.
begin;

create function public.morpheuswire_guard_sequential_run_policy()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare policy jsonb;
begin
  if tg_op='UPDATE' and old.context ? 'sequential_policy'
     and old.context->'sequential_policy' is distinct from new.context->'sequential_policy' then
    raise exception 'production_sequential_policy_immutable';
  end if;
  if not (new.context ? 'sequential_policy') then return new; end if;
  policy := new.context->'sequential_policy';
  if jsonb_typeof(policy) is distinct from 'object'
     or jsonb_typeof(policy->'frame_budget') is distinct from 'number'
     or coalesce(policy->>'frame_budget','') !~ '^[1-9][0-9]{0,8}$'
     or coalesce(policy->>'story_revision','') = ''
     or policy->>'story_revision' is distinct from new.context#>>'{revision_stamp,story_revision}'
     or (policy - 'frame_budget' - 'story_revision') is distinct from
       '{"format":"ms.sequential_direction/v1","story_profile":"storyatom.semantic_only/v1",
         "aspect_ratio":"16:9","preferred_video_resolution":"480p","delivery_video_resolution":"1080p",
         "finishing_policy":"upscale_selected_if_qualified","context_layout":"ms.director_context_layout/v2"}'::jsonb then
    raise exception 'production_sequential_policy_invalid';
  end if;
  -- Do not opt an existing legacy run into different frame semantics.
  if tg_op='UPDATE' and not (old.context ? 'sequential_policy') then
    raise exception 'production_sequential_policy_requires_new_run';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_sequential_run_policy() from public,anon,authenticated;
grant execute on function public.morpheuswire_guard_sequential_run_policy() to service_role;
create trigger mw_sequential_policy_guard before insert or update of context
on public.morpheuswire_production_runs for each row
execute function public.morpheuswire_guard_sequential_run_policy();

create function public.morpheuswire_guard_selected_frame_position()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare policy jsonb; selected_count bigint;
begin
  if new.accepted_take_id is null then return new; end if;
  select context->'sequential_policy' into policy from public.morpheuswire_production_runs where run_id=new.run_id;
  if policy is null then return new; end if;
  -- Same first lock as existing acceptance/dispatch RPCs. Updating the locked
  -- row also makes a stale repeatable-read contender abort instead of counting
  -- an obsolete snapshot. No financial amount or timestamp is changed here.
  update public.morpheuswire_production_budgets set updated_at=updated_at where id=new.run_id;
  if not found then raise exception 'production_run_unavailable'; end if;
  -- Run trigger validates the immutable saved policy. Count selected positions,
  -- not artifact identities or historical acceptance rows. Replacing/replaying
  -- a take in the same position therefore needs no new cinematic slot.
  select count(*) into selected_count from public.morpheuswire_production_frame_slots
    where run_id=new.run_id and frame_id<>new.frame_id and accepted_take_id is not null;
  if selected_count >= (policy->>'frame_budget')::integer then
    raise exception 'production_frame_budget_exhausted';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_selected_frame_position() from public,anon,authenticated;
grant execute on function public.morpheuswire_guard_selected_frame_position() to service_role;
create trigger mw_selected_frame_position_guard before insert or update of accepted_take_id
on public.morpheuswire_production_frame_slots for each row
execute function public.morpheuswire_guard_selected_frame_position();
commit;
