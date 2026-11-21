-- v0.5: a provider sign-in returns to the homepage address it started from. The homepage answers on several
-- addresses and each keeps its own sign-in, so returning anywhere else can show a different account.
-- Additive: one nullable column; mwcp_provider stores it on auth_put and returns it from auth_take.
begin;
alter table public.mwcp_provider_auth add column return_origin text
 check (return_origin is null or return_origin ~ '^https://[a-z0-9.-]+(:[0-9]{1,5})?$');

create or replace function public.mwcp_provider(action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare a public.mwcp_provider_auth; c public.mwcp_provider_connections; k public.mwcp_provider_clients; answer jsonb;
begin
 if action='client_get' then
  select * into k from public.mwcp_provider_clients where provider=p->>'provider' and authorization_server=p->>'authorization_server' and redirect_uri=p->>'redirect_uri';
  return case when found then to_jsonb(k) else null end;
 elsif action='client_put' then
  insert into public.mwcp_provider_clients(provider,authorization_server,redirect_uri,client_id,client_secret_enc)
   values(p->>'provider',p->>'authorization_server',p->>'redirect_uri',p->>'client_id',p->>'client_secret_enc')
   on conflict(provider,authorization_server,redirect_uri) do update set client_id=excluded.client_id,client_secret_enc=excluded.client_secret_enc,created_at=now();
  return jsonb_build_object('ok',true);
 elsif action='auth_put' then
  delete from public.mwcp_provider_auth where expires_at<now()-interval '1 day';
  insert into public.mwcp_provider_auth(state_hash,owner_user_id,provider,authorization_server,client_id,redirect_uri,verifier_enc,expires_at,used_at,return_origin)
   values(p->>'state_hash',(p->>'owner')::uuid,p->>'provider',p->>'authorization_server',p->>'client_id',
   p->>'redirect_uri',p->>'verifier_enc',now()+interval '10 minutes',null,p->>'return_origin');
  return jsonb_build_object('ok',true);
 elsif action='auth_take' then
  -- Single use: the first callback with this state wins, and only within ten minutes.
  select * into a from public.mwcp_provider_auth where state_hash=p->>'state_hash' and provider=p->>'provider' for update;
  if not found or a.used_at is not null or a.expires_at<=now() then raise exception 'invalid_state'; end if;
  update public.mwcp_provider_auth set used_at=now() where state_hash=a.state_hash;
  return to_jsonb(a);
 elsif action='conn_put' then
  insert into public.mwcp_provider_connections(owner_user_id,provider,authorization_server,client_id,access_enc,refresh_enc,expires_at,scope)
   values((p->>'owner')::uuid,p->>'provider',p->>'authorization_server',p->>'client_id',p->>'access_enc',p->>'refresh_enc',(p->>'expires_at')::timestamptz,p->>'scope')
   on conflict(owner_user_id,provider) do update set authorization_server=excluded.authorization_server,client_id=excluded.client_id,access_enc=excluded.access_enc,
    refresh_enc=coalesce(excluded.refresh_enc,mwcp_provider_connections.refresh_enc),expires_at=excluded.expires_at,scope=excluded.scope,updated_at=now();
  return jsonb_build_object('ok',true);
 elsif action='conn_get' then
  select * into c from public.mwcp_provider_connections where owner_user_id=(p->>'owner')::uuid and provider=p->>'provider';
  return case when found then to_jsonb(c) else null end;
 elsif action='conn_list' then
  select coalesce(jsonb_agg(jsonb_build_object('provider',provider,'scope',scope,'expires_at',expires_at,'created_at',created_at,'updated_at',updated_at,
   'refreshable',refresh_enc is not null) order by provider),'[]') into answer
   from public.mwcp_provider_connections where owner_user_id=(p->>'owner')::uuid;
  return jsonb_build_object('connections',answer);
 elsif action='conn_delete' then
  delete from public.mwcp_provider_connections where owner_user_id=(p->>'owner')::uuid and provider=p->>'provider' returning * into c;
  return case when found then to_jsonb(c) else null end;
 else raise exception 'unknown_action'; end if;
end $$;
revoke all on function public.mwcp_provider(text,jsonb) from public,anon,authenticated;
grant execute on function public.mwcp_provider(text,jsonb) to service_role;
commit;
