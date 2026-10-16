-- Story Atom levels are the agent's graphing and note-taking passes, not six separate user approval gates.
-- The whole graph is presented for review at the story-to-media transition.
create or replace function public.mwcp_level_complete(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare lvl integer; st public.mwcp_level_pass; missing jsonb := '[]'; pr integer;
begin
 if not public.mwcp_is_vault(p_project) then raise exception 'invalid_request'; end if;
 if jsonb_typeof(p->'level')<>'number' then raise exception 'invalid_request'; end if;
 lvl := (p->>'level')::integer;
 if lvl not between 1 and 6 then raise exception 'invalid_request'; end if;
 select coalesce(jsonb_agg('level '||l||' pass'),'[]') into missing from generate_series(1,lvl-1) l
  where not exists(select 1 from public.mwcp_level_pass where project_id=p_project and level=l and status='confirmed');
 if lvl=1 then
  if not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and type='span' and fields->>'root'='true') then missing := missing||'["a root span (fields.root: true)"]'; end if;
  if not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and type='point') then missing := missing||'["a point"]'; end if;
 elsif not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and public.mwcp_vault_level(type)=lvl and coalesce(fields->>'unresolved','false')<>'true') then
  missing := missing||jsonb_build_array('a level '||lvl||' note bound to time');
 end if;
 if jsonb_array_length(missing)>0 then
  raise exception 'LEVEL_PASS_MISSING' using detail=jsonb_build_object('level',lvl,'missing',missing)::text;
 end if;
 select * into st from public.mwcp_level_pass where project_id=p_project and level=lvl for update;
 if jsonb_typeof(p->'expected_version')='number' and coalesce(st.version,0)<>(p->>'expected_version')::integer then
  raise exception 'REVISION_CONFLICT' using detail=jsonb_build_object('level',lvl,'expected_version',p->'expected_version','current_version',coalesce(st.version,0))::text;
 end if;
 update public.mwcp_projects set revision=revision+1,updated_at=now() where id=p_project returning revision into pr;
 insert into public.mwcp_level_pass(project_id,owner_user_id,level,status,version,confirmed_at,graph_revision)
 values(p_project,p_owner,lvl,'confirmed',1,now(),pr)
 on conflict(project_id,level) do update set status='confirmed',version=mwcp_level_pass.version+1,confirmed_at=now(),graph_revision=excluded.graph_revision,updated_at=now();
 return jsonb_build_object('project_id',p_project,'level',lvl,'project_revision',pr,'levels',public.mwcp_levels(p_project),'stage',public.mwcp_stage_envelope(p_project));
end $$;
