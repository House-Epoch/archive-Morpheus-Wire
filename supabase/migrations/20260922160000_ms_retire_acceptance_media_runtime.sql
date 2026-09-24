-- Cutover boundary: generated-media facts are the only active frame/clip
-- runtime contract. The prior acceptance RPCs are intentionally removed after
-- 20260922150000 has converted historical rows into generated facts.
begin;

drop function if exists public.morpheuswire_register_frame_lane(uuid,uuid,jsonb,jsonb,jsonb,text,uuid,uuid,bigint);
drop function if exists public.morpheuswire_register_clip_lane(uuid,uuid,jsonb,jsonb,jsonb,text,uuid,uuid,bigint);
drop function if exists public.morpheuswire_commit_frame_acceptance(uuid,uuid,uuid,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint);
drop function if exists public.morpheuswire_commit_clip_acceptance(uuid,uuid,uuid,text,jsonb,text,uuid,jsonb,uuid,uuid,bigint);
drop function if exists public.morpheuswire_production_board_snapshot(uuid,uuid);
drop function if exists public.morpheuswire_production_clip_snapshot(uuid,uuid);
do $$
begin
  if exists (
    select 1 from public.morpheuswire_production_frame_slots
    where accepted_take_id is not null and generated_media_id is distinct from accepted_take_id
  ) or exists (
    select 1 from public.morpheuswire_production_clip_slots
    where accepted_take_id is not null and generated_media_id is distinct from accepted_take_id
  ) or exists (
    select 1 from public.morpheuswire_production_frame_acceptances a
    left join public.morpheuswire_production_generated_media g
      on g.id=a.id and g.run_id=a.run_id and g.target_kind='frame'
    where g.id is null
  ) or exists (
    select 1 from public.morpheuswire_production_clip_acceptances a
    left join public.morpheuswire_production_generated_media g
      on g.id=a.id and g.run_id=a.run_id and g.target_kind='clip'
    where g.id is null
  ) then
    raise exception 'historical_generated_media_backfill_incomplete';
  end if;
end; $$;
-- These triggers implement the retired acceptance/review workflow.  The
-- frame trigger is bound to the column being removed; the lane trigger would
-- reject future writes after review_policy is removed.
drop trigger if exists mw_clip_frame_dependency_changed on public.morpheuswire_production_frame_slots;
drop function if exists public.morpheuswire_invalidate_clips_for_frame();
drop trigger if exists mw_clip_lane_policy on public.morpheuswire_production_clip_lanes;
drop function if exists public.morpheuswire_clip_lane_policy();
alter table public.morpheuswire_production_frame_slots drop column if exists accepted_take_id;
alter table public.morpheuswire_production_clip_slots drop column if exists accepted_take_id;
alter table public.morpheuswire_production_frame_lanes drop column if exists review_policy;
alter table public.morpheuswire_production_clip_lanes drop column if exists review_policy;

commit;
