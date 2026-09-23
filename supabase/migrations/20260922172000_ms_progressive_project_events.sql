-- Owner-scoped project events cover authoring checkpoints before a production
-- run exists. Run-scoped event identity and RLS remain unchanged.
begin;

create table if not exists public.morpheuswire_progressive_project_events (
  project_id text not null references public.user_projects(id) on delete cascade,
  owner_user_id uuid not null,
  sequence bigint not null,
  event_id text not null,
  kind text not null check (kind in (
    'story_atom', 'reference_asset', 'frame', 'provisional_operation_cost',
    'settled_operation', 'director_cost_settled'
  )),
  artifact_id text,
  artifact_reference jsonb,
  operation_id text,
  usage_job_id text,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  primary key (project_id, owner_user_id, sequence),
  unique (project_id, owner_user_id, event_id),
  check (jsonb_typeof(metadata) = 'object')
);

create index if not exists morpheuswire_progressive_project_events_cursor_idx
  on public.morpheuswire_progressive_project_events(project_id, owner_user_id, sequence);

alter table public.morpheuswire_progressive_project_events enable row level security;
drop policy if exists progressive_project_events_owner_read
  on public.morpheuswire_progressive_project_events;
create policy progressive_project_events_owner_read
  on public.morpheuswire_progressive_project_events for select to authenticated
  using (
    owner_user_id = (select auth.uid())
    and exists (
      select 1 from public.user_projects p
      where p.id = project_id and p.owner_user_id = (select auth.uid())
    )
  );

create or replace function public.morpheuswire_append_progressive_project_event(
  p_project_id text, p_owner_user_id uuid, p_event_id text, p_kind text,
  p_artifact_id text default null, p_artifact_reference jsonb default null,
  p_operation_id text default null, p_usage_job_id text default null,
  p_metadata jsonb default '{}'::jsonb
) returns public.morpheuswire_progressive_project_events
language plpgsql security invoker set search_path = public, pg_temp as $$
declare result_row public.morpheuswire_progressive_project_events;
begin
  if p_event_id is null or length(trim(p_event_id)) = 0 then
    raise exception 'progressive_event_id_required';
  end if;
  if p_metadata is null or jsonb_typeof(p_metadata) <> 'object' then
    raise exception 'progressive_event_metadata_object_required';
  end if;
  if p_kind not in ('story_atom', 'reference_asset', 'frame',
                    'provisional_operation_cost', 'settled_operation',
                    'director_cost_settled') then
    raise exception 'progressive_event_kind_invalid';
  end if;
  if not exists (
    select 1 from public.user_projects p
    where p.id = p_project_id and p.owner_user_id = p_owner_user_id
  ) then
    raise exception 'progressive_project_owner_mismatch';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_project_id || ':' || p_owner_user_id::text, 0));
  insert into public.morpheuswire_progressive_project_events
    (project_id, owner_user_id, sequence, event_id, kind, artifact_id,
     artifact_reference, operation_id, usage_job_id, metadata)
  select p_project_id, p_owner_user_id,
    coalesce(max(sequence), 0) + 1, p_event_id, p_kind, p_artifact_id,
    p_artifact_reference, p_operation_id, p_usage_job_id, p_metadata
  from public.morpheuswire_progressive_project_events
  where project_id = p_project_id and owner_user_id = p_owner_user_id
  on conflict (project_id, owner_user_id, event_id)
    do update set event_id = excluded.event_id
  returning * into result_row;
  if result_row.project_id is null then
    select * into result_row from public.morpheuswire_progressive_project_events
    where project_id = p_project_id and owner_user_id = p_owner_user_id
      and event_id = p_event_id;
  end if;
  return result_row;
end;
$$;

create or replace function public.morpheuswire_read_progressive_project_events(
  p_project_id text, p_owner_user_id uuid,
  p_after_sequence bigint default 0, p_limit integer default 100
) returns setof public.morpheuswire_progressive_project_events
language sql security invoker set search_path = public, pg_temp as $$
  select e.* from public.morpheuswire_progressive_project_events e
  where e.project_id = p_project_id
    and (
      (auth.uid() is not null
        and e.owner_user_id = (select auth.uid())
        and p_owner_user_id = (select auth.uid()))
      or
      (auth.uid() is null and current_user = 'service_role'
        and e.owner_user_id = p_owner_user_id
        and exists (
          select 1 from public.user_projects p
          where p.id = e.project_id and p.owner_user_id = p_owner_user_id
        ))
    )
    and e.sequence > greatest(coalesce(p_after_sequence, 0), 0)
  order by e.sequence asc
  limit least(greatest(coalesce(p_limit, 100), 1), 500)
$$;

revoke all on public.morpheuswire_progressive_project_events from public, anon, authenticated;
grant select on public.morpheuswire_progressive_project_events to authenticated;
grant select, insert, update on public.morpheuswire_progressive_project_events to service_role;
revoke all on function public.morpheuswire_append_progressive_project_event(text,uuid,text,text,text,jsonb,text,text,jsonb)
  from public, anon, authenticated;
grant execute on function public.morpheuswire_append_progressive_project_event(text,uuid,text,text,text,jsonb,text,text,jsonb)
  to service_role;
revoke all on function public.morpheuswire_read_progressive_project_events(text,uuid,bigint,integer)
  from public, anon;
grant execute on function public.morpheuswire_read_progressive_project_events(text,uuid,bigint,integer)
  to authenticated, service_role;

commit;
