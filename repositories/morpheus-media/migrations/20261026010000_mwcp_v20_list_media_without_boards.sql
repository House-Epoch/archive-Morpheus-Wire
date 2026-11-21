-- v0.20 list_media leaves the director board out at the source (board-policy.js: the composed board and its working sheets
-- are never returned to a person or an MCP caller). Until now the SQL list dropped only media flagged internal; a board or
-- working sheet without that flag, or any media linked as the board, still came back and was filtered later in the service,
-- after the page was cut. Now the list itself excludes:
--   - media whose metadata.kind is a working kind (director board, layout, cast, location and prop sheets);
--   - media linked to any node with the board role or the director_board slot.
-- Every other media gateway action is answered by the v14 gateway, unchanged.
begin;

alter function public.mwcp_media_gateway(text,text,jsonb) rename to mwcp_media_gateway_v14;

create function public.mwcp_media_gateway(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text:=p->>'project_id'; sid text:=coalesce(p->>'session_id','default'); lim int; offst int; answer jsonb;
begin
 if p_action is distinct from 'list_media' then return public.mwcp_media_gateway_v14(p_owner,p_action,p); end if;
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 lim:=least(100,greatest(1,coalesce((p->>'limit')::int,30))); offst:=greatest(0,coalesce((p->>'offset')::int,0));
 if offst>1000000 then raise exception 'invalid_offset'; end if;
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 -- The person only ever sees clean copies (12 rule 18); tagged copies feed generation. Board media never appears.
 select jsonb_build_object('project_id',pid,'session_id',sid,
  'selection_revision',coalesce((select revision from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=sid),0),
  'selection',(select media_id from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=sid),
  'media',coalesce(jsonb_agg(x),'[]')) into answer from
  (select m.media_id,m.mime_type,m.size,m.status,m.metadata,m.object_path,m.source,m.provider,m.width,m.height,m.duration_ms,m.created_at from public.mwcp_media m
   where m.project_id=pid and m.owner_user_id=u and m.variant='clean' and not coalesce((m.metadata->>'internal')::boolean,false)
    and coalesce(m.metadata->>'kind','') not in ('morpheus.director_board/v1','morpheus.layout_sheet/v1','morpheus.cast_sheet/v1','morpheus.location_sheet/v1','morpheus.prop_sheet/v1')
    and not exists(select 1 from public.mwcp_node_media l where l.media_id=m.media_id and l.project_id=pid and l.owner_user_id=u
     and (l.role='board' or l.slot='director_board'))
   order by m.created_at,m.media_id limit lim offset offst) x;
 return answer;
end $$;

do $$
declare f regprocedure;
begin
 for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname like 'mwcp\_%' loop
  execute format('revoke all on function %s from public,anon,authenticated',f);
  execute format('grant execute on function %s to service_role',f);
 end loop;
end $$;
commit;
