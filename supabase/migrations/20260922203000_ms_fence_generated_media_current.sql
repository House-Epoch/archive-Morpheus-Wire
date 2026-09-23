-- A replay of an old generated-media identity must never move the current
-- pointer backwards after a newer fact has been committed for that target.
begin;

create or replace function public.morpheuswire_guard_generated_media_current()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare slot_media_id uuid;
begin
  if new.target_kind='frame' then
    select generated_media_id into slot_media_id
      from public.morpheuswire_production_frame_slots
      where run_id=new.run_id and frame_id=new.target_id;
  elsif new.target_kind='clip' then
    select generated_media_id into slot_media_id
      from public.morpheuswire_production_clip_slots
      where run_id=new.run_id and clip_id=new.target_id;
  else
    raise exception 'production_target_kind_invalid';
  end if;
  if slot_media_id is distinct from new.generated_media_id then
    raise exception 'generated_media_current_target_changed';
  end if;
  return new;
end; $$;

drop trigger if exists mw_generated_media_current_matches_target on public.morpheuswire_production_generated_media_current;
create trigger mw_generated_media_current_matches_target
  before insert or update of generated_media_id on public.morpheuswire_production_generated_media_current
  for each row execute function public.morpheuswire_guard_generated_media_current();

revoke all on function public.morpheuswire_guard_generated_media_current() from public,anon,authenticated;
grant execute on function public.morpheuswire_guard_generated_media_current() to service_role;
commit;
