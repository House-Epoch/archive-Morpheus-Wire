-- 01 §§1/4, 03 §2, 10 slot 5 PLACE. Core timeline order is separate from stable IDs and workspace order.
begin;

create or replace function public.sa_timeline_rejection(p_owner text,p_project text,p_run text,p_run_version integer,p_code text) returns jsonb
language plpgsql security invoker set search_path = '' as $$
begin
 perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object(
  'id','flag_timeline_placement_'||p_run||'_'||p_run_version||'_'||lower(p_code),
  'source','system','kind','timeline_placement','target',p_run,'message',p_code));
 return jsonb_build_object('rejected',p_code);
end $$;

create or replace function public.sa_commit_form_with_timeline(
 p_owner text,p_project text,p_run text,p_job integer,p_hash text,p_run_version integer,p_graph_revision bigint,p_nodes jsonb,p_flags jsonb,
 p_placements jsonb,p_expected_order jsonb,p_order jsonb,p_advance boolean default true,p_removals jsonb default '[]'::jsonb,p_form_hash text default null,p_audit jsonb default '[]'::jsonb
) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare run public.sa_runs; current_order jsonb; result jsonb; item jsonb; target text; anchor text; moved jsonb; expected_fixed jsonb; actual_fixed jsonb;
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for update;
 select * into run from public.sa_runs where project_id=p_project and id=p_run for update;
 if not found then raise exception 'RUN_NOT_FOUND' using errcode='P0002'; end if;
 -- The original receipt decides exact replay, even after later timeline edits or stage advancement.
 if exists(select 1 from public.sa_run_submissions where project_id=p_project and run_id=p_run and run_version=p_run_version)
  or run.version<>p_run_version or run.cursor<>p_job then
  return public.sa_commit_form(p_owner,p_project,p_run,p_job,p_hash,p_run_version,p_graph_revision,p_nodes,p_flags,p_advance,p_removals,p_form_hash,p_audit);
 end if;
 if run.source_status<>'ready' or run.pipeline_kind<>'additional_source' or run.pipeline->'jobs'->p_job->>'stage' is distinct from 'rehydrate' then
  return public.sa_timeline_rejection(p_owner,p_project,p_run,p_run_version,'TIMELINE_STAGE_NOT_ALLOWED');
 end if;
 if jsonb_typeof(p_placements) is distinct from 'array' or jsonb_typeof(p_expected_order) is distinct from 'array' or jsonb_typeof(p_order) is distinct from 'array' then
  return public.sa_timeline_rejection(p_owner,p_project,p_run,p_run_version,'INVALID_TIMELINE_PLACEMENT');
 end if;
 select coalesce(jsonb_agg(id order by timeline_order,id),'[]'::jsonb) into current_order from public.sa_time_points where project_id=p_project;
 if current_order<>p_expected_order then
  return public.sa_timeline_rejection(p_owner,p_project,p_run,p_run_version,'TIMELINE_ORDER_CONFLICT');
 end if;
 if jsonb_array_length(p_order)<>jsonb_array_length(p_expected_order)
  or (select count(distinct value) from jsonb_array_elements(p_order))<>jsonb_array_length(p_order)
  or not (p_order @> p_expected_order and p_expected_order @> p_order) then
  return public.sa_timeline_rejection(p_owner,p_project,p_run,p_run_version,'INVALID_TIMELINE_PLACEMENT');
 end if;
 moved:='[]'::jsonb;
 for item in select value from jsonb_array_elements(p_placements) loop
  target:=item->>'time_point_id';
  if jsonb_typeof(item) is distinct from 'object' or target is null or moved ? target
   or not exists(select 1 from public.sa_time_points where project_id=p_project and id=target and source_id=run.source_id)
   or (item ? 'before' and item ? 'after') then
   return public.sa_timeline_rejection(p_owner,p_project,p_run,p_run_version,'INVALID_TIMELINE_PLACEMENT');
  end if;
  if item ? 'before' or item ? 'after' then
   anchor:=coalesce(item->>'before',item->>'after');
   if anchor is null or not exists(select 1 from public.sa_time_points where project_id=p_project and id=anchor and source_id<>run.source_id) then
    return public.sa_timeline_rejection(p_owner,p_project,p_run,p_run_version,'INVALID_TIMELINE_ANCHOR');
   end if;
  end if;
  moved:=moved||jsonb_build_array(target);
 end loop;
 -- Non-target moments retain their relative order. Only current-source moments may be placed.
 select coalesce(jsonb_agg(value order by ordinality),'[]'::jsonb) into expected_fixed
  from jsonb_array_elements_text(p_expected_order) with ordinality where not (moved ? value);
 select coalesce(jsonb_agg(value order by ordinality),'[]'::jsonb) into actual_fixed
  from jsonb_array_elements_text(p_order) with ordinality where not (moved ? value);
 if expected_fixed<>actual_fixed then
  return public.sa_timeline_rejection(p_owner,p_project,p_run,p_run_version,'INVALID_TIMELINE_PLACEMENT');
 end if;
 result:=public.sa_commit_form(p_owner,p_project,p_run,p_job,p_hash,p_run_version,p_graph_revision,p_nodes,p_flags,p_advance,p_removals,p_form_hash,p_audit);
 if result->>'accepted'='true' then
  update public.sa_time_points t set timeline_order=ordered.ordinality-1
   from jsonb_array_elements_text(p_order) with ordinality as ordered(id,ordinality)
   where t.project_id=p_project and t.id=ordered.id;
 end if;
 return result;
end $$;

revoke all on function public.sa_timeline_rejection(text,text,text,integer,text) from public,anon,authenticated;
grant execute on function public.sa_timeline_rejection(text,text,text,integer,text) to service_role;
revoke all on function public.sa_commit_form_with_timeline(text,text,text,integer,text,integer,bigint,jsonb,jsonb,jsonb,jsonb,jsonb,boolean,jsonb,text,jsonb) from public,anon,authenticated;
grant execute on function public.sa_commit_form_with_timeline(text,text,text,integer,text,integer,bigint,jsonb,jsonb,jsonb,jsonb,jsonb,boolean,jsonb,text,jsonb) to service_role;
commit;
