-- v0.4: media provider connections (Higgsfield, Runway). Morpheus Wire is the OAuth client here.
-- Tokens and PKCE verifiers arrive already encrypted by the service (AES-256-GCM); this schema never sees plaintext.
-- Additive: no existing table or function changes.
begin;
create table public.mwcp_provider_clients(provider text not null, authorization_server text not null, redirect_uri text not null,
 client_id text not null, client_secret_enc text, created_at timestamptz not null default now(),
 primary key(provider,authorization_server,redirect_uri));
create table public.mwcp_provider_auth(state_hash text primary key, owner_user_id uuid not null references auth.users, provider text not null,
 authorization_server text not null, client_id text not null, redirect_uri text not null, verifier_enc text not null,
 expires_at timestamptz not null, used_at timestamptz);
create table public.mwcp_provider_connections(owner_user_id uuid not null references auth.users, provider text not null,
 authorization_server text not null, client_id text not null, access_enc text not null, refresh_enc text, expires_at timestamptz,
 scope text, created_at timestamptz not null default now(), updated_at timestamptz not null default now(), primary key(owner_user_id,provider));
do $$
declare t text;
begin
 foreach t in array array['provider_clients','provider_auth','provider_connections'] loop
  execute format('alter table public.mwcp_%I enable row level security',t);
  execute format('revoke all on public.mwcp_%I from public,anon,authenticated',t);
  execute format('grant all on public.mwcp_%I to service_role',t);
 end loop;
end $$;

create function public.mwcp_provider(action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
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
  insert into public.mwcp_provider_auth values(p->>'state_hash',(p->>'owner')::uuid,p->>'provider',p->>'authorization_server',p->>'client_id',
   p->>'redirect_uri',p->>'verifier_enc',now()+interval '10 minutes',null);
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
