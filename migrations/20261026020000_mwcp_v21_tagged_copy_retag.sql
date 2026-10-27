-- v0.21 the stored tagged copy stays paired with its clean original (EJ Q4, 2026-10-26: when the original moves or changes, the
-- tagged copy moves or is replaced with it). One tagged row per clean original already exists (mwcp_media_tagged_once). When the
-- copy is stamped again in place (the node it is linked under, its label or the original changed), the row now records what it
-- carries: derive_retag {project_id, media_id (the tagged row), sha256, size, metadata}. Until now only the service's memory knew,
-- so after a restart a copy could be served under the tag it had before it was replaced.
-- Every other media gateway action is answered by the v20 gateway, unchanged.
begin;

alter function public.mwcp_media_gateway(text,text,jsonb) rename to mwcp_media_gateway_v20;

create function public.mwcp_media_gateway(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text:=p->>'project_id'; a public.mwcp_media;
begin
 if p_action is distinct from 'derive_retag' then return public.mwcp_media_gateway_v20(p_owner,p_action,p); end if;
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 if coalesce(p->>'sha256','') !~ '^[a-f0-9]{64}$' or coalesce(p->>'size','') !~ '^[1-9][0-9]{0,9}$'
  or jsonb_typeof(p->'metadata') is distinct from 'object' or octet_length((p->'metadata')::text)>4096 then raise exception 'invalid_request'; end if;
 update public.mwcp_media set sha256=p->>'sha256',size=(p->>'size')::bigint,metadata=p->'metadata'
  where media_id=p->>'media_id' and project_id=pid and owner_user_id=u and variant='tagged' and status='ready' returning * into a;
 if not found then raise exception 'not_found'; end if;
 return public.mwcp_media_json(a);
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
