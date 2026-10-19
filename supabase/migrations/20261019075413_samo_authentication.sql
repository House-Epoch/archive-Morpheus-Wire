-- SAMO 01 sections 3/7, 03 section 0, 08/09 DECIDED WITH NIK:
-- Story Atom owns users and issues the shared connector token.
-- Port the existing MW OAuth protocol without preserving MW user/project ownership.
-- Only trusted server code supplies hashes, canonical identifiers and resource allowlists.
begin;

create table if not exists public.sa_oauth_clients (
 id text primary key check (id ~ '^oauth_client_[a-f0-9]+$'),
 name text not null check (length(name) > 0),
 redirect_uris jsonb not null check (jsonb_typeof(redirect_uris) = 'array')
);
create table if not exists public.sa_oauth_requests (
 hash text primary key check (hash ~ '^[a-f0-9]{64}$'),
 client_id text not null references public.sa_oauth_clients(id),
 redirect_uri text not null,
 resources text[] not null check (cardinality(resources) > 0 and array_position(resources,null) is null),
 state text not null,
 challenge text not null check (challenge ~ '^[A-Za-z0-9_-]{43}$'),
 scopes text[] not null check (cardinality(scopes) > 0 and array_position(scopes,null) is null),
 expires_at timestamptz not null,
 used_at timestamptz
);
create table if not exists public.sa_oauth_connections (
 id text primary key check (id ~ '^oauth_connection_[a-f0-9]+$'),
 owner_user_id text not null references public.sa_users(id),
 client_id text not null references public.sa_oauth_clients(id),
 resources text[] not null check (cardinality(resources) > 0 and array_position(resources,null) is null),
 scopes text[] not null check (cardinality(scopes) > 0 and array_position(scopes,null) is null),
 created_at timestamptz not null default now(),
 revoked_at timestamptz
);
create index if not exists sa_oauth_connections_owner on public.sa_oauth_connections(owner_user_id,client_id);
create table if not exists public.sa_oauth_codes (
 hash text primary key check (hash ~ '^[a-f0-9]{64}$'),
 connection_id text not null references public.sa_oauth_connections(id),
 client_id text not null references public.sa_oauth_clients(id),
 redirect_uri text not null,
 challenge text not null check (challenge ~ '^[A-Za-z0-9_-]{43}$'),
 expires_at timestamptz not null,
 used_at timestamptz
);
create table if not exists public.sa_oauth_tokens (
 hash text primary key check (hash ~ '^[a-f0-9]{64}$'),
 connection_id text not null references public.sa_oauth_connections(id),
 family_id text not null check (family_id ~ '^oauth_family_[a-f0-9]+$'),
 kind text not null check (kind in ('access','refresh')),
 expires_at timestamptz not null,
 used_at timestamptz,
 revoked_at timestamptz
);
create index if not exists sa_oauth_tokens_family on public.sa_oauth_tokens(family_id);

do $permissions$
declare table_name text;
begin
 foreach table_name in array array['sa_oauth_clients','sa_oauth_requests','sa_oauth_connections','sa_oauth_codes','sa_oauth_tokens'] loop
  execute format('alter table public.%I enable row level security',table_name);
  execute format('revoke all on public.%I from public,anon,authenticated',table_name);
  execute format('grant all on public.%I to service_role',table_name);
 end loop;
end $permissions$;

create or replace function public.sa_token_context(
 p_hash text,p_resource text,p_scope text default null,p_project_id text default null
) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $context$
declare answer jsonb; connection_id text;
begin
 select t.connection_id into connection_id from public.sa_oauth_tokens t where t.hash=p_hash;
 -- Serialize verification with grant revocation; never return a credential or hash.
 perform 1 from public.sa_oauth_connections c where c.id=connection_id for share;
 select jsonb_build_object(
  'owner_user_id',c.owner_user_id,'client_id',c.client_id,'client_name',cl.name,
  'scopes',to_jsonb(c.scopes),'expires_at',t.expires_at
 ) into answer
 from public.sa_oauth_tokens t
 join public.sa_oauth_connections c on c.id=t.connection_id
 join public.sa_oauth_clients cl on cl.id=c.client_id
 join public.sa_users u on u.id=c.owner_user_id
 where t.hash=p_hash and t.kind='access' and t.expires_at>now()
  and t.revoked_at is null and c.revoked_at is null
  and p_resource=any(c.resources) and (p_scope is null or p_scope=any(c.scopes))
  and (p_project_id is null or exists (
   select 1 from public.sa_projects project
   where project.id=p_project_id and project.owner_user_id=c.owner_user_id
  ));
 if answer is null then raise exception 'unauthorized' using errcode='28000'; end if;
 if p_project_id is not null then answer:=answer||jsonb_build_object('project_id',p_project_id); end if;
 return answer;
end $context$;

create or replace function public.sa_oauth(action text,p jsonb)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $oauth$
declare
 req public.sa_oauth_requests; code public.sa_oauth_codes; tok public.sa_oauth_tokens;
 con public.sa_oauth_connections; cl public.sa_oauth_clients;
 family text; answer jsonb; resource_list text[]; scope_list text[];
 access_expiry timestamptz; refresh_expiry timestamptz;
begin
 if action='register' then
  if jsonb_typeof(p->'redirect_uris') is distinct from 'array' then raise exception 'invalid_client_metadata'; end if;
  if jsonb_array_length(p->'redirect_uris')=0 or exists (
   select 1 from jsonb_array_elements(p->'redirect_uris') redirect
   where jsonb_typeof(redirect) is distinct from 'string' or length(redirect#>>'{}')=0
  ) then raise exception 'invalid_client_metadata'; end if;
  insert into public.sa_oauth_clients(id,name,redirect_uris) values(p->>'id',p->>'name',p->'redirect_uris') returning * into cl;
  return jsonb_build_object('id',cl.id,'name',cl.name,'redirect_uris',cl.redirect_uris);
 elsif action='authorize' then
  select * into cl from public.sa_oauth_clients where id=p->>'client_id';
  if not found or not(cl.redirect_uris ? (p->>'redirect_uri')) then raise exception 'invalid_client'; end if;
  if jsonb_typeof(p->'resources') is distinct from 'array' or jsonb_typeof(p->'scopes') is distinct from 'array'
   then raise exception 'invalid_request'; end if;
  if exists(select 1 from jsonb_array_elements(p->'resources') item where jsonb_typeof(item) is distinct from 'string' or length(item#>>'{}')=0)
   or exists(select 1 from jsonb_array_elements(p->'scopes') item where jsonb_typeof(item) is distinct from 'string' or length(item#>>'{}')=0)
   then raise exception 'invalid_request'; end if;
  select array_agg(value order by value) into resource_list from (select distinct value from jsonb_array_elements_text(p->'resources')) resources;
  select array_agg(value order by value) into scope_list from (select distinct value from jsonb_array_elements_text(p->'scopes')) scopes;
  if cardinality(resource_list) is null or cardinality(scope_list) is null then raise exception 'invalid_request'; end if;
  insert into public.sa_oauth_requests(hash,client_id,redirect_uri,resources,state,challenge,scopes,expires_at)
   values(p->>'hash',cl.id,p->>'redirect_uri',resource_list,p->>'state',p->>'challenge',scope_list,now()+interval '10 minutes');
  return jsonb_build_object('ok',true);
 elsif action in ('request','consent') then
  select * into req from public.sa_oauth_requests where hash=p->>'hash' for update;
  if not found or req.expires_at<=now() or req.used_at is not null then raise exception 'invalid_request'; end if;
  if action='request' then
   return jsonb_build_object(
    'scopes',req.scopes,'resources',req.resources,
    'client_name',(select name from public.sa_oauth_clients where id=req.client_id),
    'expires_at',req.expires_at,'redirect_uri',req.redirect_uri,
    'prior_approval',p ? 'owner' and exists(
     select 1 from public.sa_oauth_connections c join public.sa_users u on u.id=c.owner_user_id
     where c.owner_user_id=p->>'owner' and c.client_id=req.client_id
      and c.resources @> req.resources and c.resources <@ req.resources
      and c.revoked_at is null and c.scopes @> req.scopes
    )
   );
  end if;
  if p->>'decision' is null or p->>'decision' not in ('allow','deny') then raise exception 'invalid_request'; end if;
  -- Lock the canonical user to serialize re-consent across distinct requests.
  perform 1 from public.sa_users where id=p->>'owner' for update;
  if not found then raise exception 'unauthorized' using errcode='28000'; end if;
  update public.sa_oauth_requests set used_at=now() where hash=req.hash;
  if p->>'decision'='allow' then
   select * into con from public.sa_oauth_connections c
    where c.owner_user_id=p->>'owner' and c.client_id=req.client_id
     and c.resources @> req.resources and c.resources <@ req.resources
     and c.revoked_at is null and c.scopes @> req.scopes and c.scopes <@ req.scopes
    order by c.created_at desc limit 1 for update;
   if not found then
    insert into public.sa_oauth_connections(id,owner_user_id,client_id,resources,scopes)
     values(p->>'connection_id',p->>'owner',req.client_id,req.resources,req.scopes) returning * into con;
   end if;
   insert into public.sa_oauth_codes(hash,connection_id,client_id,redirect_uri,challenge,expires_at)
    values(p->>'code_hash',con.id,req.client_id,req.redirect_uri,req.challenge,now()+interval '5 minutes');
  end if;
  return jsonb_build_object('redirect_uri',req.redirect_uri,'state',req.state);
 elsif action='code' then
  select * into code from public.sa_oauth_codes where hash=p->>'hash' for update;
  if not found or code.used_at is not null or code.expires_at<=now()
   or code.client_id is distinct from p->>'client_id'
   or code.redirect_uri is distinct from p->>'redirect_uri'
   or code.challenge is distinct from p->>'challenge' then raise exception 'invalid_grant'; end if;
  select * into con from public.sa_oauth_connections where id=code.connection_id for update;
  if not found or con.revoked_at is not null or not coalesce(p->>'resource'=any(con.resources),false)
   or not exists(select 1 from public.sa_users where id=con.owner_user_id) then raise exception 'invalid_grant'; end if;
  family:=p->>'family_id';
  -- Family identifiers are server generated, never shared across independent grants.
  if exists(select 1 from public.sa_oauth_tokens where family_id=family) then raise exception 'invalid_grant'; end if;
  update public.sa_oauth_codes set used_at=now() where hash=code.hash;
 elsif action='refresh' then
  select * into tok from public.sa_oauth_tokens where hash=p->>'hash' and kind='refresh';
  if not found then return jsonb_build_object('error','invalid_grant'); end if;
  select * into con from public.sa_oauth_connections where id=tok.connection_id for update;
  select * into tok from public.sa_oauth_tokens where hash=p->>'hash' and kind='refresh' for update;
  if not coalesce(p->>'resource'=any(con.resources),false) then return jsonb_build_object('error','invalid_target'); end if;
  if p ? 'scope' and (p->>'scope' is null or not(
   string_to_array(p->>'scope',' ') @> con.scopes and string_to_array(p->>'scope',' ') <@ con.scopes
   and cardinality(string_to_array(p->>'scope',' '))=cardinality(con.scopes)
  )) then return jsonb_build_object('error','invalid_scope'); end if;
  if con.client_id is distinct from p->>'client_id' or con.revoked_at is not null
   or tok.expires_at<=now() or tok.revoked_at is not null
   or not exists(select 1 from public.sa_users where id=con.owner_user_id)
   then return jsonb_build_object('error','invalid_grant'); end if;
  if tok.used_at is not null then
   -- Return, do not raise: the family revocation must commit on replay.
   update public.sa_oauth_tokens set revoked_at=now() where family_id=tok.family_id;
   return jsonb_build_object('error','invalid_grant');
  end if;
  update public.sa_oauth_tokens set used_at=now() where hash=tok.hash;
  family:=tok.family_id;
 elsif action='revoke' then
  select c.* into con from public.sa_oauth_tokens t join public.sa_oauth_connections c on c.id=t.connection_id
   where t.hash=p->>'hash' and c.client_id=p->>'client_id' for update of c;
  if found then update public.sa_oauth_connections set revoked_at=now() where id=con.id; end if;
  return jsonb_build_object('ok',true);
 elsif action='connections' then
  select coalesce(jsonb_agg(connection),'[]') into answer from (
   select c.id,c.scopes,c.created_at,c.revoked_at,client_row.name as client_name,c.resources
   from public.sa_oauth_connections c join public.sa_oauth_clients client_row on client_row.id=c.client_id
   where c.owner_user_id=p->>'owner' order by c.created_at desc limit 100
  ) connection;
  return jsonb_build_object('connections',answer);
 elsif action='disconnect' then
  update public.sa_oauth_connections set revoked_at=now() where id=p->>'id' and owner_user_id=p->>'owner';
  return jsonb_build_object('ok',true);
 else raise exception 'unknown_action';
 end if;
 access_expiry:=now()+interval '900 seconds';
 refresh_expiry:=now()+interval '30 days';
 insert into public.sa_oauth_tokens(hash,connection_id,family_id,kind,expires_at)
  values(p->>'access_hash',con.id,family,'access',access_expiry),
        (p->>'refresh_hash',con.id,family,'refresh',refresh_expiry);
 return jsonb_build_object('scope',array_to_string(con.scopes,' '),'expires_at',access_expiry,
  'expires_in',extract(epoch from (access_expiry-now()))::integer,'refresh_expires_at',refresh_expiry);
end $oauth$;

revoke all on function public.sa_oauth(text,jsonb),public.sa_token_context(text,text,text,text) from public,anon,authenticated;
grant execute on function public.sa_oauth(text,jsonb),public.sa_token_context(text,text,text,text) to service_role;
commit;
