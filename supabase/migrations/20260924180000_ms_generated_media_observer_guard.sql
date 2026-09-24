-- The generated-media runtime has no review policy or paid observer. Keep the
-- observer commitment guard for historical reviewed runs, but let the new
-- Morpheus-owned frame and clip lanes reserve their own fenced paid attempts.
-- This also removes the live reference to the dropped lane.review_policy
-- column that raised SQLSTATE 42703 before the first clip director request.
begin;

create or replace function public.morpheuswire_guard_observer_commitment() returns trigger
language plpgsql security definer set search_path=public,pg_temp as $$
declare target text; stage_name text; commitment public.morpheuswire_observer_commitments%rowtype;
  budget public.morpheuswire_production_budgets%rowtype; used bigint; allowed bigint; rewrite boolean:=false;
begin
  if TG_OP='UPDATE' and not (OLD.status='reserved' and NEW.status='submitting') then return NEW; end if;
  if NEW.category='agent' and NEW.purpose in ('contract_repair','semantic_replan') and TG_OP='INSERT' then
    select * into budget from public.morpheuswire_production_budgets where id=NEW.run_id for update;
    allowed:=(budget.plan->>case NEW.purpose when 'contract_repair' then 'contract_repair_call_cap' else 'semantic_replan_cap' end)::bigint;
    used:=(select count(*) from public.morpheuswire_production_attempts where run_id=NEW.run_id and category='agent' and purpose=NEW.purpose and status<>'canceled')
      +(select count(*) from public.morpheuswire_observer_commitments where run_id=NEW.run_id and state='held' and purpose=NEW.purpose);
    if used+1>allowed then raise exception 'production_observer_purpose_capacity_required'; end if;
  end if;
  if NEW.category in ('image','video') then
    target:=NEW.target_id; stage_name:=case when NEW.category='image' then 'frames' else 'clips' end;
  elsif NEW.category='agent' and right(NEW.target_id,9)=':director' then
    target:=left(NEW.target_id,length(NEW.target_id)-9);
    stage_name:=case when exists(select 1 from public.morpheuswire_production_frame_slots where run_id=NEW.run_id and frame_id=target)
      then 'frames' else 'clips' end;
  else return NEW; end if;
  if not ((stage_name='frames' and exists(select 1 from public.morpheuswire_production_frame_slots where run_id=NEW.run_id and frame_id=target))
    or (stage_name='clips' and exists(select 1 from public.morpheuswire_production_clip_slots where run_id=NEW.run_id and clip_id=target))) then return NEW; end if;

  -- Current runs carry the generated-media contract and deliberately have no
  -- review_policy key. They cannot mint an observer commitment. The paid
  -- reservation still passes budget limits, exact usage, job and fence guards.
  if exists(select 1 from public.morpheuswire_production_runs r
    where r.run_id=NEW.run_id and r.context->>'format'='ms.director_runtime/v1'
      and r.context->>'mode'='ms.director' and not (r.context ? 'review_policy')) then return NEW; end if;

  select * into commitment from public.morpheuswire_observer_commitments where run_id=NEW.run_id and stage=stage_name and target_id=target
    and state='held' and revision_stamp=NEW.revision_stamp
    and (case when NEW.category='agent' then director_attempt_id=NEW.id else media_attempt_id=NEW.id end);
  if not found and NEW.category='agent' and stage_name='clips' and NEW.repair and NEW.purpose='contract_repair' then
    select c.* into commitment from public.morpheuswire_observer_commitments c
      join public.morpheuswire_clip_director_rewrites r on r.commitment_id=c.id
      where r.attempt_id=NEW.id and c.run_id=NEW.run_id and c.stage='clips' and c.target_id=target
        and c.state='held' and c.revision_stamp=NEW.revision_stamp
        and not exists(select 1 from public.morpheuswire_production_attempts where id in(c.media_attempt_id,c.observer_attempt_id));
    rewrite:=found;
  end if;
  if commitment.id is null then
    -- Historical automatic frame runs also have no observer. Read their
    -- policy from the retained run context, since lane columns are gone.
    if stage_name='frames' and exists(select 1 from public.morpheuswire_production_runs r
      where r.run_id=NEW.run_id and r.context->>'review_policy'='automatic_clear') then return NEW; end if;
    raise exception 'production_observer_commitment_required';
  end if;
  if NEW.category='agent' and (NEW.tariff_snapshot is distinct from commitment.tariff_snapshot
    or NEW.maximum_micro_usd is distinct from commitment.maximum_micro_usd
    or (not rewrite and (NEW.repair is distinct from commitment.director_repair or NEW.purpose is distinct from commitment.director_purpose)))
    then raise exception 'production_observer_commitment_conflict'; end if;
  return NEW;
end; $$;

revoke all on function public.morpheuswire_guard_observer_commitment() from public,anon,authenticated,service_role;
commit;
