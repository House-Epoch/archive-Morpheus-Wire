-- Durable, private progressive-run event projection.  This migration is
-- intentionally separate from generated-media migrations; producers may adopt
-- it only after their source row/artifact is committed.
begin;

create table if not exists public.morpheuswire_progressive_run_events (
  run_id uuid not null references public.morpheuswire_production_budgets(id) on delete cascade,
  sequence bigint not null,
  event_id text not null,
  kind text not null check (kind in ('story_atom','reference_asset','frame','provisional_operation_cost','settled_operation','director_cost_settled')),
  artifact_id text,
  artifact_reference jsonb,
  operation_id text,
  usage_job_id text,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  primary key (run_id, sequence),
  unique (run_id, event_id),
  check (jsonb_typeof(metadata) = 'object')
);

create index if not exists morpheuswire_progressive_run_events_cursor_idx
  on public.morpheuswire_progressive_run_events(run_id, sequence);

alter table public.morpheuswire_progressive_run_events enable row level security;
drop policy if exists progressive_run_events_owner_read on public.morpheuswire_progressive_run_events;
create policy progressive_run_events_owner_read
  on public.morpheuswire_progressive_run_events for select to authenticated
  using (exists (
    select 1 from public.morpheuswire_production_budgets b
    where b.id = run_id and b.owner_user_id = auth.uid()
  ));

create or replace function public.morpheuswire_append_progressive_run_event(
  p_run_id uuid, p_event_id text, p_kind text, p_artifact_id text default null,
  p_artifact_reference jsonb default null, p_operation_id text default null,
  p_usage_job_id text default null, p_metadata jsonb default '{}'::jsonb
) returns public.morpheuswire_progressive_run_events
language plpgsql security definer set search_path = public, pg_temp as $$
declare result_row public.morpheuswire_progressive_run_events;
begin
  if p_event_id is null or length(trim(p_event_id)) = 0 then raise exception 'progressive_event_id_required'; end if;
  if p_metadata is null or jsonb_typeof(p_metadata) <> 'object' then raise exception 'progressive_event_metadata_object_required'; end if;
  -- Serialize allocation for one run; the unique event key still makes
  -- retries idempotent when the caller loses the response.
  perform pg_advisory_xact_lock(hashtextextended(p_run_id::text, 0));
  insert into public.morpheuswire_progressive_run_events
    (run_id, sequence, event_id, kind, artifact_id, artifact_reference, operation_id, usage_job_id, metadata)
  select p_run_id, coalesce(max(sequence), 0) + 1, p_event_id, p_kind, p_artifact_id,
    p_artifact_reference, p_operation_id, p_usage_job_id, p_metadata
  from public.morpheuswire_progressive_run_events
  where run_id = p_run_id
  on conflict (run_id, event_id) do update set event_id = excluded.event_id
  returning * into result_row;
  if result_row.run_id is null then
    select * into result_row from public.morpheuswire_progressive_run_events
      where run_id = p_run_id and event_id = p_event_id;
  end if;
  return result_row;
end;
$$;

create or replace function public.morpheuswire_read_progressive_run_events(
  p_run_id uuid, p_after_sequence bigint default 0, p_limit integer default 100
) returns setof public.morpheuswire_progressive_run_events
language sql security invoker set search_path = public, pg_temp as $$
  select e.* from public.morpheuswire_progressive_run_events e
  where e.run_id = p_run_id and e.sequence > greatest(coalesce(p_after_sequence, 0), 0)
  order by e.sequence asc limit least(greatest(coalesce(p_limit, 100), 1), 500)
$$;

revoke all on function public.morpheuswire_append_progressive_run_event(uuid,text,text,text,jsonb,text,text,jsonb) from public, anon, authenticated;
grant execute on function public.morpheuswire_append_progressive_run_event(uuid,text,text,text,jsonb,text,text,jsonb) to service_role;
grant execute on function public.morpheuswire_read_progressive_run_events(uuid,bigint,integer) to authenticated;

commit;
