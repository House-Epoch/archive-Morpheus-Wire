-- One MVCC statement projects the active run and current accepted pointers.
-- Historical/rejected takes are never independently enumerated as output.
begin;
-- New runs must expose an empty frame lane so the claimed runtime can register
-- the exact authored coverage; an absent lane is not a persistence outage.
create or replace function public.morpheuswire_production_board_snapshot(p_run_id uuid,p_owner_user_id uuid)
returns jsonb language plpgsql stable security invoker set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  lane public.morpheuswire_production_frame_lanes%rowtype;
  slots jsonb; next_frame text;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into lane from public.morpheuswire_production_frame_lanes where run_id=p_run_id;
  select jsonb_agg(to_jsonb(s)||jsonb_build_object('acceptance',to_jsonb(a)) order by s.position) into slots
    from public.morpheuswire_production_frame_slots s left join public.morpheuswire_production_frame_acceptances a
    on a.id=s.accepted_take_id where s.run_id=p_run_id;
  select frame_id into next_frame from public.morpheuswire_production_frame_slots
    where run_id=p_run_id and accepted_take_id is null order by position limit 1;
  return jsonb_build_object('run_id',p_run_id,'project_id',budget.project_id,'revision_stamp',budget.revision_stamp,
    'state',budget.state,'lane',case when lane.run_id is null then null else to_jsonb(lane) end,
    'slots',coalesce(slots,'[]'::jsonb),'next_frame_id',next_frame);
end; $$;
create function public.morpheuswire_production_output_snapshot(p_project_id text,p_owner_user_id uuid)
returns jsonb language plpgsql stable security invoker set search_path=public,pg_temp as $$
declare
  active public.morpheuswire_production_runs%rowtype;
  budget public.morpheuswire_production_budgets%rowtype;
  frames jsonb; clips jsonb; frame_lane jsonb; clip_lane jsonb;
begin
  perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  select * into active from public.morpheuswire_production_runs
    where project_id=p_project_id and owner_user_id=p_owner_user_id and status<>'closed';
  if not found then return null; end if;
  select * into budget from public.morpheuswire_production_budgets where id=active.run_id;
  select to_jsonb(l) into frame_lane from public.morpheuswire_production_frame_lanes l where run_id=active.run_id;
  select to_jsonb(l) into clip_lane from public.morpheuswire_production_clip_lanes l where run_id=active.run_id;
  select jsonb_agg(to_jsonb(s)||jsonb_build_object('acceptance',to_jsonb(a)) order by s.position) into frames
    from public.morpheuswire_production_frame_slots s left join public.morpheuswire_production_frame_acceptances a
    on a.id=s.accepted_take_id and a.run_id=s.run_id and a.frame_id=s.frame_id where s.run_id=active.run_id;
  select jsonb_agg(to_jsonb(s)||jsonb_build_object('acceptance',to_jsonb(a)) order by s.position) into clips
    from public.morpheuswire_production_clip_slots s left join public.morpheuswire_production_clip_acceptances a
    on a.id=s.accepted_take_id and a.run_id=s.run_id and a.clip_id=s.clip_id where s.run_id=active.run_id;
  return jsonb_build_object('run',to_jsonb(active),'revision_stamp',budget.revision_stamp,
    'frame_lane',frame_lane,'clip_lane',clip_lane,'frames',coalesce(frames,'[]'::jsonb),'clips',coalesce(clips,'[]'::jsonb));
end; $$;
revoke all on function public.morpheuswire_production_output_snapshot(text,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_production_output_snapshot(text,uuid) to service_role;
commit;
