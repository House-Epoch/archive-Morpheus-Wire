-- Replace the last output projection and acceptance-only trigger before the
-- historical acceptance tables are retired.
begin;

create or replace function public.morpheuswire_production_output_snapshot(p_project_id text,p_owner_user_id uuid)
returns jsonb language plpgsql stable security invoker set search_path=public,pg_temp as $$
declare active public.morpheuswire_production_runs%rowtype; budget public.morpheuswire_production_budgets%rowtype;
  frames jsonb; clips jsonb; frame_lane jsonb; clip_lane jsonb;
begin
  perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  select * into active from public.morpheuswire_production_runs where project_id=p_project_id and owner_user_id=p_owner_user_id and status<>'closed';
  if not found then return null; end if;
  select * into budget from public.morpheuswire_production_budgets where id=active.run_id;
  select (to_jsonb(l)-'review_policy') into frame_lane from public.morpheuswire_production_frame_lanes l where run_id=active.run_id;
  select (to_jsonb(l)-'review_policy') into clip_lane from public.morpheuswire_production_clip_lanes l where run_id=active.run_id;
  select jsonb_agg((to_jsonb(s)-'accepted_take_id')||jsonb_build_object('generated_media',to_jsonb(g)) order by s.position) into frames
    from public.morpheuswire_production_frame_slots s left join public.morpheuswire_production_generated_media g on g.id=s.generated_media_id and g.run_id=s.run_id and g.target_kind='frame' where s.run_id=active.run_id;
  select jsonb_agg((to_jsonb(s)-'accepted_take_id')||jsonb_build_object('generated_media',to_jsonb(g)) order by s.position) into clips
    from public.morpheuswire_production_clip_slots s left join public.morpheuswire_production_generated_media g on g.id=s.generated_media_id and g.run_id=s.run_id and g.target_kind='clip' where s.run_id=active.run_id;
  return jsonb_build_object('run',to_jsonb(active),'revision_stamp',budget.revision_stamp,'frame_lane',frame_lane,'clip_lane',clip_lane,'frames',coalesce(frames,'[]'::jsonb),'clips',coalesce(clips,'[]'::jsonb));
end; $$;

drop trigger if exists mw_frame_media_contract on public.morpheuswire_production_frame_acceptances;
drop trigger if exists mw_clip_media_contract on public.morpheuswire_production_clip_acceptances;
drop trigger if exists mw_machine_frame_acceptance on public.morpheuswire_production_frame_acceptances;
drop trigger if exists mw_machine_clip_acceptance on public.morpheuswire_production_clip_acceptances;
drop function if exists public.morpheuswire_require_clean_media_acceptance();

-- Preserve historical frame_acceptances for owned audit reads; no active writer uses them.
revoke insert, update, delete on public.morpheuswire_production_frame_acceptances from service_role;
grant select on public.morpheuswire_production_frame_acceptances to service_role;
-- Preserve historical clip_acceptances for owned audit reads; no active writer uses them.
revoke insert, update, delete on public.morpheuswire_production_clip_acceptances from service_role;
grant select on public.morpheuswire_production_clip_acceptances to service_role;

revoke all on function public.morpheuswire_production_output_snapshot(text,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_production_output_snapshot(text,uuid) to service_role;
commit;
