-- A story position is consumed before submission, never inferred from how
-- many paid takes eventually pass observation. Historical policies are inert.
begin;
create table public.morpheuswire_frame_dispatch_positions (
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  frame_id text not null,
  first_attempt_id uuid not null references public.morpheuswire_production_attempts(id),
  primary key (run_id, frame_id)
);
alter table public.morpheuswire_frame_dispatch_positions enable row level security;
revoke all on public.morpheuswire_frame_dispatch_positions from public, anon, authenticated;
grant select, insert on public.morpheuswire_frame_dispatch_positions to service_role;
create policy frame_dispatch_service on public.morpheuswire_frame_dispatch_positions
  for all to service_role using (true) with check (true);

create function public.morpheuswire_guard_frame_dispatch_position()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  policy jsonb;
  budget public.morpheuswire_production_budgets%rowtype;
  frame text;
  used bigint;
begin
  if new.status is distinct from 'submitting' or old.status='submitting' then return new; end if;
  select context->'sequential_policy' into policy from public.morpheuswire_production_runs where run_id=new.run_id;
  if policy is null then return new; end if;
  if new.category='image' then frame := new.target_id;
  elsif new.category='agent' and right(new.target_id,9)=':director' then frame := left(new.target_id,-9);
  else return new;
  end if;
  -- Clip directors use the same accounting category, but no new still position.
  if exists(select 1 from public.morpheuswire_production_clip_slots
            where run_id=new.run_id and clip_id=frame) then return new; end if;
  select * into budget from public.morpheuswire_production_budgets where id=new.run_id for update;
  if not found or budget.state is distinct from 'authorized'
     or budget.revision_stamp is distinct from new.revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and owner_job_id=new.job_id and lease_token=new.fence_token
    and fence_version=new.fence_version and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  if not exists(select 1 from public.morpheuswire_production_frame_slots
                where run_id=new.run_id and frame_id=frame) then
    raise exception 'production_frame_position_unregistered';
  end if;
  if exists(select 1 from public.morpheuswire_frame_dispatch_positions
            where run_id=new.run_id and frame_id=frame) then return new; end if;
  -- Also change the locked row: a repeatable-read caller with an older
  -- snapshot must serialize, never count positions from that stale snapshot.
  update public.morpheuswire_production_budgets set updated_at=clock_timestamp()
    where id=new.run_id;
  -- Include accepted pre-migration positions as well as uncertain/unfinished
  -- purchases. Exact retakes/reuse retain their position without another count.
  select count(*) into used from (
    select frame_id from public.morpheuswire_frame_dispatch_positions where run_id=new.run_id
    union select frame_id from public.morpheuswire_production_frame_slots
      where run_id=new.run_id and accepted_take_id is not null and frame_id<>frame
  ) positions;
  if used >= (policy->>'frame_budget')::bigint then
    raise exception 'production_frame_budget_exhausted';
  end if;
  insert into public.morpheuswire_frame_dispatch_positions(run_id,frame_id,first_attempt_id)
    values(new.run_id,frame,new.id);
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_frame_dispatch_position() from public,anon,authenticated;
grant execute on function public.morpheuswire_guard_frame_dispatch_position() to service_role;
create trigger mw_frame_dispatch_position before update of status
on public.morpheuswire_production_attempts for each row
execute function public.morpheuswire_guard_frame_dispatch_position();
commit;
