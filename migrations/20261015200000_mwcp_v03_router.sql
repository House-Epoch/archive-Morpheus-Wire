-- v0.3: router context for tokens, idempotent re-approval, consent shows the redirect target.
-- Additive. Every v0.2 function keeps its signature, so services still on v0.2 keep working.
begin;

-- Who a token belongs to and which client holds it; the capability router reads the client name.
create or replace function public.mwcp_token_context(p_hash text,p_resource text) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare answer jsonb;
begin
 select jsonb_build_object('owner',c.owner_user_id,'client_id',c.client_id,'client_name',cl.name,'scopes',to_jsonb(c.scopes)) into answer
 from public.mwcp_tokens t join public.mwcp_connections c on c.id=t.connection_id join public.mwcp_clients cl on cl.id=c.client_id
 where t.hash=p_hash and t.kind='access' and t.expires_at>now() and t.revoked_at is null and c.revoked_at is null and c.resource=p_resource;
 if answer is null then raise exception 'unauthorized' using errcode='28000'; end if;
 return answer;
end $$;

create or replace function public.mwcp_oauth(action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare req public.mwcp_requests; code public.mwcp_codes; tok public.mwcp_tokens; con public.mwcp_connections;
 cl public.mwcp_clients; family uuid; answer jsonb;
begin
 if action='register' then
  insert into public.mwcp_clients values(p->>'id',p->>'name',p->'redirect_uris'); return p;
 elsif action='authorize' then
  select * into cl from public.mwcp_clients where id=p->>'client_id';
  if not found or not(cl.redirect_uris ? (p->>'redirect_uri')) then raise exception 'invalid_client'; end if;
  insert into public.mwcp_requests values(p->>'hash',cl.id,p->>'redirect_uri',p->>'resource',p->>'state',p->>'challenge',
   array(select jsonb_array_elements_text(p->'scopes')),now()+interval '10 minutes',null);
  return jsonb_build_object('ok',true);
 elsif action in ('request','consent') then
  select * into req from public.mwcp_requests where hash=p->>'hash' for update;
  if not found or req.expires_at<=now() or req.used_at is not null then raise exception 'invalid_request'; end if;
  if action='request' then
   -- prior_approval: this person already granted this exact client the same access to this resource.
   return jsonb_build_object('scopes',req.scopes,'client_name',(select name from public.mwcp_clients where id=req.client_id),'expires_at',req.expires_at,
    'redirect_uri',req.redirect_uri,
    'prior_approval',p ? 'owner' and exists(select 1 from public.mwcp_connections c where c.owner_user_id=(p->>'owner')::uuid and c.client_id=req.client_id
     and c.resource=req.resource and c.revoked_at is null and c.scopes @> req.scopes));
  end if;
  update public.mwcp_requests set used_at=now() where hash=req.hash;
  if p->>'decision'='allow' then
   -- Reuse an active matching connection instead of stacking duplicates on every re-authorization.
   select * into con from public.mwcp_connections c where c.owner_user_id=(p->>'owner')::uuid and c.client_id=req.client_id
    and c.resource=req.resource and c.revoked_at is null and c.scopes @> req.scopes and c.scopes <@ req.scopes
    order by c.created_at desc limit 1 for update;
   if not found then
    insert into public.mwcp_connections(owner_user_id,client_id,resource,scopes) values((p->>'owner')::uuid,req.client_id,req.resource,req.scopes) returning * into con;
   end if;
   insert into public.mwcp_codes values(p->>'code_hash',con.id,req.client_id,req.redirect_uri,req.challenge,now()+interval '5 minutes',null);
  end if;
  return jsonb_build_object('redirect_uri',req.redirect_uri,'state',req.state);
 elsif action='code' then
  select * into code from public.mwcp_codes where hash=p->>'hash' for update;
  if not found or code.used_at is not null or code.expires_at<=now() or code.client_id is distinct from p->>'client_id' or
   code.redirect_uri is distinct from p->>'redirect_uri' or
   code.challenge is distinct from p->>'challenge' then raise exception 'invalid_grant'; end if;
  select * into con from public.mwcp_connections where id=code.connection_id for update;
  if con.revoked_at is not null or con.resource is distinct from p->>'resource' then raise exception 'invalid_grant'; end if;
  update public.mwcp_codes set used_at=now() where hash=code.hash; family:=gen_random_uuid();
 elsif action='refresh' then
  select * into tok from public.mwcp_tokens where hash=p->>'hash' and kind='refresh';
  if not found then return jsonb_build_object('error','invalid_grant'); end if;
  select * into con from public.mwcp_connections where id=tok.connection_id for update;
  select * into tok from public.mwcp_tokens where hash=p->>'hash' and kind='refresh' for update;
  if con.resource is distinct from p->>'resource' then return jsonb_build_object('error','invalid_target'); end if;
  if p ? 'scope' and (p->>'scope' is null or not(string_to_array(p->>'scope',' ') @> con.scopes and string_to_array(p->>'scope',' ') <@ con.scopes and cardinality(string_to_array(p->>'scope',' '))=cardinality(con.scopes))) then return jsonb_build_object('error','invalid_scope'); end if;
  if con.client_id is distinct from p->>'client_id' or con.revoked_at is not null or tok.expires_at<=now() or tok.revoked_at is not null
   then return jsonb_build_object('error','invalid_grant'); end if;
  if tok.used_at is not null then
   update public.mwcp_tokens set revoked_at=now() where family_id=tok.family_id;
   return jsonb_build_object('error','invalid_grant');
  end if;
  update public.mwcp_tokens set used_at=now() where hash=tok.hash; family:=tok.family_id;
 elsif action='revoke' then
  select c.* into con from public.mwcp_tokens t join public.mwcp_connections c on c.id=t.connection_id
   where t.hash=p->>'hash' and c.client_id=p->>'client_id' for update of c;
  if found then update public.mwcp_connections set revoked_at=now() where id=con.id; end if;
  return jsonb_build_object('ok',true);
 elsif action='connections' then
  select coalesce(jsonb_agg(x),'[]') into answer from
   (select c.id,c.scopes,c.created_at,c.revoked_at,client_row.name as client_name,c.resource from public.mwcp_connections c join public.mwcp_clients client_row on client_row.id=c.client_id
    where c.owner_user_id=(p->>'owner')::uuid order by c.created_at desc limit 100) x;
  return jsonb_build_object('connections',answer);
 elsif action='disconnect' then
  update public.mwcp_connections set revoked_at=now() where id=(p->>'id')::uuid and owner_user_id=(p->>'owner')::uuid;
  return jsonb_build_object('ok',true);
 else raise exception 'unknown_action'; end if;
 insert into public.mwcp_tokens values(p->>'access_hash',con.id,family,'access',now()+interval '15 minutes',null,null);
 insert into public.mwcp_tokens values(p->>'refresh_hash',con.id,family,'refresh',now()+interval '30 days',null,null);
 return jsonb_build_object('scope',array_to_string(con.scopes,' '));
end $$;

-- Read-only project view for the homepage, keyed by the owner the homepage session resolved to.
create or replace function public.mwcp_portal_snapshot(p_owner uuid,p_project uuid) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare pr public.mwcp_projects;
begin
 select * into pr from public.mwcp_projects where id=p_project and owner_user_id=p_owner;
 if not found then raise exception 'not_found'; end if;
 return jsonb_build_object(
  'project',jsonb_build_object('id',pr.id,'name',pr.manifest->>'name','revision',pr.revision,'updated_at',pr.updated_at,'manifest',pr.manifest),
  'documents',coalesce((select jsonb_agg(jsonb_build_object('path',path,'revision',revision,'mime_type',mime_type,'bytes',octet_length(content)) order by path)
   from public.mwcp_documents where project_id=pr.id and owner_user_id=p_owner),'[]'),
  'nodes',coalesce((select jsonb_agg(data order by cid) from (select cid,data from public.mwcp_graph_nodes where project_id=pr.id and owner_user_id=p_owner order by cid limit 2000) n),'[]'),
  'edges',coalesce((select jsonb_agg(data order by ordinal) from (select ordinal,data from public.mwcp_graph_edges where project_id=pr.id and owner_user_id=p_owner order by ordinal limit 6000) e),'[]'),
  'media',coalesce((select jsonb_agg(jsonb_build_object('asset_id',asset_id,'mime_type',mime_type,'size',size,'status',status,'metadata',metadata,'object_path',object_path) order by asset_id)
   from public.mwcp_media where project_id=pr.id and owner_user_id=p_owner),'[]'));
end $$;

revoke all on function public.mwcp_token_context(text,text),public.mwcp_portal_snapshot(uuid,uuid) from public,anon,authenticated;
grant execute on function public.mwcp_token_context(text,text),public.mwcp_portal_snapshot(uuid,uuid) to service_role;
commit;
