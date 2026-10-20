begin;

-- Story Atom owns projects in sa_projects. Keep the existing Morpheus token/scope
-- check, but read the canonical owner_id/name contract instead of the removed
-- mwcp_projects table or the retired project revision/metadata columns.
create or replace function public.mwcp_list_projects(
  p_hash text,
  p_limit integer default 30,
  p_offset integer default 0,
  p_resource text default null
) returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog
as $$
declare
  u uuid;
  v_sa_user text;
  lim integer;
  offst integer;
  answer jsonb;
begin
  u := public.mwcp_owner(p_hash, 'projects:read', p_resource);
  v_sa_user := public.sa_ensure_user(u);
  lim := least(100, greatest(1, coalesce(p_limit, 30)));
  offst := greatest(0, coalesce(p_offset, 0));
  if offst > 1000000 then raise exception 'invalid_offset'; end if;

  select jsonb_build_object(
    'projects', coalesce(jsonb_agg(
      jsonb_build_object(
        'id', project.id,
        'name', project.name,
        'updated_at', project.updated_at,
        'living_stage_completed_at', project.living_stage_completed_at,
        'default_media_style', project.default_media_style,
        'cover_media_id', project.cover_media_id,
        'current_workspace_id', project.current_workspace_id,
        'graph_pass', project.graph_pass
      ) order by project.id
    ), '[]'::jsonb),
    'offset', offst,
    'limit', lim
  )
  into answer
  from (
    select id, name, updated_at, living_stage_completed_at,
           default_media_style, cover_media_id, current_workspace_id, graph_pass
    from public.sa_projects
    where owner_id = v_sa_user
    order by id
    limit lim offset offst
  ) project;

  return answer;
end
$$;

revoke all on function public.mwcp_list_projects(text, integer, integer, text) from public, anon, authenticated;
grant execute on function public.mwcp_list_projects(text, integer, integer, text) to service_role;

commit;
