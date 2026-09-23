-- Keep generated clips distinct from actual reference assets in the durable
-- progressive event projection. Historical rows are unaffected; current
-- generated_media target kinds are explicitly mapped by the replacement RPC.
begin;

alter table public.morpheuswire_progressive_run_events
  drop constraint if exists morpheuswire_progressive_run_events_kind_check;
alter table public.morpheuswire_progressive_run_events
  add constraint morpheuswire_progressive_run_events_kind_check
  check (kind in (
    'story_atom', 'reference_asset', 'frame', 'video_clip',
    'provisional_operation_cost', 'settled_operation', 'director_cost_settled'
  ));

alter table public.morpheuswire_progressive_project_events
  drop constraint if exists morpheuswire_progressive_project_events_kind_check;
alter table public.morpheuswire_progressive_project_events
  add constraint morpheuswire_progressive_project_events_kind_check
  check (kind in (
    'story_atom', 'reference_asset', 'frame', 'video_clip',
    'provisional_operation_cost', 'settled_operation', 'director_cost_settled'
  ));

-- Correct already-reconciled clip events; only rows with generated-media
-- provenance are eligible, leaving real reference-asset events untouched.
update public.morpheuswire_progressive_run_events
set kind = 'video_clip'
where kind = 'reference_asset'
  and event_id like 'generated_media:%'
  and metadata->>'target_kind' = 'clip';

create or replace function public.morpheuswire_reconcile_progressive_media_events(
  p_run_id uuid
) returns integer
language plpgsql security definer set search_path = public, pg_temp as $$
declare inserted_count integer := 0;
begin
  perform pg_advisory_xact_lock(hashtextextended(p_run_id::text, 0));
  insert into public.morpheuswire_progressive_run_events
    (run_id, sequence, event_id, kind, artifact_id, artifact_reference, metadata)
  select m.run_id,
    (select coalesce(max(e.sequence), 0)
       from public.morpheuswire_progressive_run_events e where e.run_id=m.run_id)
      + row_number() over (partition by m.run_id order by m.created_at, m.id),
    'generated_media:' || m.id::text,
    case m.target_kind
      when 'frame' then 'frame'
      when 'clip' then 'video_clip'
    end,
    m.id::text,
    jsonb_build_object('generated_media_id', m.id, 'artifact', m.artifact_reference),
    jsonb_build_object('target_kind', m.target_kind, 'target_id', m.target_id)
  from public.morpheuswire_production_generated_media m
  where m.run_id=p_run_id and m.target_kind in ('frame', 'clip')
    and not exists (
      select 1 from public.morpheuswire_progressive_run_events e
      where e.run_id=m.run_id and e.event_id='generated_media:' || m.id::text
    )
  on conflict (run_id, event_id) do nothing;
  get diagnostics inserted_count = row_count;
  return inserted_count;
end;
$$;

revoke all on function public.morpheuswire_reconcile_progressive_media_events(uuid)
  from public, anon, authenticated;
grant execute on function public.morpheuswire_reconcile_progressive_media_events(uuid)
  to service_role;

-- Publish generated-media events in the same transaction as the durable fact;
-- websocket reads stay read-only and do not reconcile under per-socket locks.
create or replace function public.morpheuswire_publish_progressive_media_event()
returns trigger
language plpgsql security definer set search_path = public, pg_temp as $$
begin
  perform public.morpheuswire_reconcile_progressive_media_events(new.run_id);
  return new;
end;
$$;

drop trigger if exists morpheuswire_publish_progressive_media_event
  on public.morpheuswire_production_generated_media;
create trigger morpheuswire_publish_progressive_media_event
  after insert on public.morpheuswire_production_generated_media
  for each row execute function public.morpheuswire_publish_progressive_media_event();

revoke all on function public.morpheuswire_publish_progressive_media_event()
  from public, anon, authenticated;

commit;
