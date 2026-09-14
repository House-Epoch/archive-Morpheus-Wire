-- Automatic frame production is sequential creator work. Observation remains
-- durable evidence, but it is not a machine acceptance authority.
begin;

create or replace function public.morpheuswire_require_machine_frame_acceptance()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare policy text;
begin
  select review_policy into policy
    from public.morpheuswire_production_frame_lanes where run_id=new.run_id;
  -- Keep the trigger name and historical function for compatibility with
  -- existing schemas, while removing the hallucinated between-frame gate.
  if new.record#>>'{review,mode}'='automatic' and policy='automatic_clear' then
    return new;
  end if;
  return new;
end; $$;

commit;
