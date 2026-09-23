-- Reconciliation path for generated media committed before event plumbing was
-- installed, and for crashes between a media commit and event publication.
begin;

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
    (select coalesce(max(e.sequence), 0) from public.morpheuswire_progressive_run_events e where e.run_id=m.run_id)
      + row_number() over (partition by m.run_id order by m.created_at, m.id),
    'generated_media:' || m.id::text,
    case when m.target_kind='frame' then 'frame' else 'reference_asset' end,
    m.target_id,
    jsonb_build_object('generated_media_id',m.id,'artifact',m.artifact_reference),
    jsonb_build_object('target_kind',m.target_kind,'target_id',m.target_id)
  from public.morpheuswire_production_generated_media m
  where m.run_id=p_run_id
    and not exists (
      select 1 from public.morpheuswire_progressive_run_events e
      where e.run_id=m.run_id and e.event_id='generated_media:' || m.id::text
    )
  on conflict (run_id,event_id) do nothing;
  get diagnostics inserted_count = row_count;
  return inserted_count;
end;
$$;

revoke all on function public.morpheuswire_reconcile_progressive_media_events(uuid) from public, anon, authenticated;
grant execute on function public.morpheuswire_reconcile_progressive_media_events(uuid) to service_role;

commit;
