-- v0.22 all media is visible (owner directive, generic for all projects): list_media and the portal snapshot no longer drop
-- internal-flagged media, the director board, its working sheets or media linked as the board. They still return clean copies only
-- (tagged copies feed generation) and still leave out the pinned guide pictures kept per project as provider inputs
-- (metadata.kind morpheus.service_asset/v1: plumbing, not a person's media).
-- Every other media gateway action is answered by the v21 gateway, unchanged.
begin;

alter function public.mwcp_media_gateway(text,text,jsonb) rename to mwcp_media_gateway_v21;

create function public.mwcp_media_gateway(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text:=p->>'project_id'; sid text:=coalesce(p->>'session_id','default'); lim int; offst int; answer jsonb;
begin
 if p_action is distinct from 'list_media' then return public.mwcp_media_gateway_v21(p_owner,p_action,p); end if;
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 lim:=least(100,greatest(1,coalesce((p->>'limit')::int,30))); offst:=greatest(0,coalesce((p->>'offset')::int,0));
 if offst>1000000 then raise exception 'invalid_offset'; end if;
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 select jsonb_build_object('project_id',pid,'session_id',sid,
  'selection_revision',coalesce((select revision from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=sid),0),
  'selection',(select media_id from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=sid),
  'media',coalesce(jsonb_agg(x),'[]')) into answer from
  (select m.media_id,m.mime_type,m.size,m.status,m.metadata,m.object_path,m.source,m.provider,m.width,m.height,m.duration_ms,m.created_at from public.mwcp_media m
   where m.project_id=pid and m.owner_user_id=u and m.variant='clean' and coalesce(m.metadata->>'kind','')<>'morpheus.service_asset/v1'
   order by m.created_at,m.media_id limit lim offset offst) x;
 return answer;
end $$;

create or replace function public.mwcp_portal_snapshot(p_owner text,p_project text) returns jsonb language plpgsql set search_path=pg_catalog as $$
begin
 if not public.mwcp_valid_id(p_project) then raise exception 'invalid_request'; end if;
 return jsonb_build_object('project_id',p_project,
  'media',coalesce((select jsonb_agg(jsonb_build_object('media_id',media_id,'mime_type',mime_type,'size',size,'status',status,'metadata',metadata,'object_path',object_path) order by created_at,media_id)
   from public.mwcp_media where project_id=p_project and owner_user_id=p_owner and variant='clean' and coalesce(metadata->>'kind','')<>'morpheus.service_asset/v1'),'[]'),
  'links',coalesce((select jsonb_agg(public.mwcp_link_json(l) order by l.node,l.role) from public.mwcp_node_media l
   where l.project_id=p_project and l.owner_user_id=p_owner and l.is_current and l.variant='clean'),'[]'));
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
