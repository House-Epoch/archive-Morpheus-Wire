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
alter table public.morpheuswire_production_frame_slots drop column if exists accepted_take_id;
alter table public.morpheuswire_production_clip_slots drop column if exists accepted_take_id;
alter table public.morpheuswire_production_frame_lanes drop column if exists review_policy;
alter table public.morpheuswire_production_clip_lanes drop column if exists review_policy;

commit;
