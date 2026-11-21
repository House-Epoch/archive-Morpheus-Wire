-- Bind shared OAuth records and token rotation to the requested MCP resource.
-- Chain-aware: the owner column type decides how mwcp_oauth reads p->>'owner'.
--  * text owners (fresh chain, after v15): Story Atom ids (user_<name>) are compared as text; Story Atom owns users,
--    so no auth-user provisioning call is made.
--  * uuid owners (legacy upgrade chain): the original uuid casts are kept. deployment/upgrade_story_atom_owner_bridge.sql
--    then maps canonical owners to those uuids.
do $mig$
declare body text;
begin
 body:=$body$
declare
  req public.mwcp_requests;
  code public.mwcp_codes;
  tok public.mwcp_tokens;
  con public.mwcp_connections;
  cl public.mwcp_clients;
  family uuid;
  answer jsonb;
begin
  if action = 'register' then
    insert into public.mwcp_clients values (p->>'id', p->>'name', p->'redirect_uris')
    on conflict (id) do update set name = excluded.name, redirect_uris = excluded.redirect_uris;
    return p;
  elsif action = 'authorize' then
    select * into cl from public.mwcp_clients where id = p->>'client_id';
    if not found or not (cl.redirect_uris ? (p->>'redirect_uri')) then
      raise exception 'invalid_client';
    end if;
    insert into public.mwcp_requests values (
      p->>'hash', cl.id, p->>'redirect_uri', coalesce(p->>'resource', 'shared'), p->>'state', p->>'challenge',
      array(select jsonb_array_elements_text(p->'scopes')), now() + interval '10 minutes', null
    );
    return jsonb_build_object('ok', true);
  elsif action in ('request', 'consent') then
    select * into req from public.mwcp_requests where hash = p->>'hash' for update;
    if not found or req.expires_at <= now() or req.used_at is not null then
      raise exception 'invalid_request';
    end if;
    if action = 'request' then
      return jsonb_build_object(
        'scopes', req.scopes,
        'client_name', (select name from public.mwcp_clients where id = req.client_id),
        'expires_at', req.expires_at,
        'redirect_uri', req.redirect_uri,
        'prior_approval', p ? 'owner' and exists(
          select 1 from public.mwcp_connections c
           where c.owner_user_id = (p->>'owner')::uuid
             and c.client_id = req.client_id
             and c.resource = req.resource
             and c.revoked_at is null
             and c.scopes @> req.scopes
        )
      );
    end if;
    update public.mwcp_requests set used_at = now() where hash = req.hash;
    if p->>'decision' = 'allow' then
      perform public.sa_ensure_user((p->>'owner')::uuid);
      select * into con from public.mwcp_connections c
       where c.owner_user_id = (p->>'owner')::uuid
         and c.client_id = req.client_id
         and c.resource = req.resource
         and c.revoked_at is null
         and c.scopes @> req.scopes and c.scopes <@ req.scopes
       order by c.created_at desc limit 1 for update;
      if not found then
        insert into public.mwcp_connections(owner_user_id, client_id, resource, scopes)
        values ((p->>'owner')::uuid, req.client_id, req.resource, req.scopes)
        returning * into con;
      end if;
      insert into public.mwcp_codes values (
        p->>'code_hash', con.id, req.client_id, req.redirect_uri, req.challenge, now() + interval '5 minutes', null
      );
    end if;
    return jsonb_build_object('redirect_uri', req.redirect_uri, 'state', req.state);
  elsif action = 'code_owner' then
    select * into code from public.mwcp_codes where hash = p->>'hash' for update;
    if not found or code.used_at is not null or code.expires_at <= now()
       or code.client_id is distinct from p->>'client_id'
       or code.redirect_uri is distinct from p->>'redirect_uri'
       or code.challenge is distinct from p->>'challenge' then
      raise exception 'invalid_grant';
    end if;
    select * into con from public.mwcp_connections where id = code.connection_id for update;
    if con.revoked_at is not null or con.resource is distinct from p->>'resource' then
      raise exception 'invalid_grant';
    end if;
    return jsonb_build_object('owner', con.owner_user_id, 'scopes', con.scopes);
  elsif action = 'code' then
    select * into code from public.mwcp_codes where hash = p->>'hash' for update;
    if not found or code.used_at is not null or code.expires_at <= now()
       or code.client_id is distinct from p->>'client_id'
       or code.redirect_uri is distinct from p->>'redirect_uri'
       or code.challenge is distinct from p->>'challenge' then
      raise exception 'invalid_grant';
    end if;
    select * into con from public.mwcp_connections where id = code.connection_id for update;
    if con.revoked_at is not null or con.resource is distinct from p->>'resource' then
      raise exception 'invalid_grant';
    end if;
    update public.mwcp_codes set used_at = now() where hash = code.hash;
    family := gen_random_uuid();
  elsif action = 'refresh_context' then
    select * into tok from public.mwcp_tokens where hash = p->>'hash' and kind = 'refresh' for update;
    if not found or tok.expires_at <= now() or tok.revoked_at is not null or tok.used_at is not null then
      return jsonb_build_object('error', 'invalid_grant');
    end if;
    select * into con from public.mwcp_connections where id = tok.connection_id for update;
    if not found or con.client_id is distinct from p->>'client_id' or con.resource is distinct from p->>'resource'
       or con.revoked_at is not null then
      return jsonb_build_object('error', 'invalid_grant');
    end if;
    if p ? 'scope' and (p->>'scope' is null or not (
      string_to_array(p->>'scope', ' ') @> con.scopes
      and string_to_array(p->>'scope', ' ') <@ con.scopes
      and cardinality(string_to_array(p->>'scope', ' ')) = cardinality(con.scopes)
    )) then
      return jsonb_build_object('error', 'invalid_scope');
    end if;
    return jsonb_build_object('owner', con.owner_user_id, 'scopes', con.scopes);
  elsif action = 'refresh' then
    select * into tok from public.mwcp_tokens where hash = p->>'hash' and kind = 'refresh';
    if not found then return jsonb_build_object('error', 'invalid_grant'); end if;
    select * into con from public.mwcp_connections where id = tok.connection_id for update;
    select * into tok from public.mwcp_tokens where hash = p->>'hash' and kind = 'refresh' for update;
    if p ? 'scope' and (p->>'scope' is null or not (
      string_to_array(p->>'scope', ' ') @> con.scopes
      and string_to_array(p->>'scope', ' ') <@ con.scopes
      and cardinality(string_to_array(p->>'scope', ' ')) = cardinality(con.scopes)
    )) then
      return jsonb_build_object('error', 'invalid_scope');
    end if;
    if con.client_id is distinct from p->>'client_id' or con.resource is distinct from p->>'resource' or con.revoked_at is not null or tok.expires_at <= now() or tok.revoked_at is not null then
      return jsonb_build_object('error', 'invalid_grant');
    end if;
    if tok.used_at is not null then
      update public.mwcp_tokens set revoked_at = now() where family_id = tok.family_id;
      return jsonb_build_object('error', 'invalid_grant');
    end if;
    update public.mwcp_tokens set used_at = now() where hash = tok.hash;
    family := tok.family_id;
  elsif action = 'revoke' then
    select c.* into con from public.mwcp_tokens t join public.mwcp_connections c on c.id = t.connection_id
     where t.hash = p->>'hash' and c.client_id = p->>'client_id' for update of c;
    if found then update public.mwcp_connections set revoked_at = now() where id = con.id; end if;
    return jsonb_build_object('ok', true);
  elsif action = 'connections' then
    select coalesce(jsonb_agg(x), '[]') into answer from (
      select c.id, c.scopes, c.created_at, c.revoked_at, client_row.name as client_name, c.resource
        from public.mwcp_connections c
        join public.mwcp_clients client_row on client_row.id = c.client_id
       where c.owner_user_id = (p->>'owner')::uuid
       order by c.created_at desc limit 100
    ) x;
    return jsonb_build_object('connections', answer);
  elsif action = 'disconnect' then
    update public.mwcp_connections set revoked_at = now() where id = (p->>'id')::uuid and owner_user_id = (p->>'owner')::uuid;
    return jsonb_build_object('ok', true);
  else
    raise exception 'unknown_action';
  end if;
  insert into public.mwcp_tokens values (p->>'access_hash', con.id, family, 'access', now() + interval '60 minutes', null, null);
  insert into public.mwcp_tokens values (p->>'refresh_hash', con.id, family, 'refresh', now() + interval '30 days', null, null);
  return jsonb_build_object('scope', array_to_string(con.scopes, ' '));
end $body$;
 if (select data_type from information_schema.columns where table_schema='public' and table_name='mwcp_connections' and column_name='owner_user_id')='text' then
  body:=regexp_replace(body,'\s*perform public\.sa_ensure_user\(\(p->>''owner''\)::uuid\);\s*',' ');
  body:=replace(body,'(p->>''owner'')::uuid','(p->>''owner'')');
 end if;
 execute 'CREATE OR REPLACE FUNCTION public.mwcp_oauth(action text, p jsonb) RETURNS jsonb LANGUAGE plpgsql SET search_path TO ''pg_catalog'' AS $function$'||body||'$function$';
end $mig$;
GRANT EXECUTE ON FUNCTION public.mwcp_oauth(text, jsonb) TO service_role;
