-- Durable OAuth 2.1 public-client authorization and revocable MCP grants.
-- Credentials are random opaque secrets stored only as SHA-256 digests.
begin;
create table mw2_private.oauth_clients (
 id uuid primary key default gen_random_uuid(),client_name text not null,
 redirect_uris text[] not null check(cardinality(redirect_uris) between 1 and 5),
 created_at timestamptz not null default now()
);
create table mw2_private.oauth_requests (
 id uuid primary key default gen_random_uuid(),client_id uuid not null references mw2_private.oauth_clients(id),
 redirect_uri text not null,resource text not null,requested_scopes text[] not null,
 code_challenge text not null check(code_challenge~'^[A-Za-z0-9_-]{43}$'),state text,
 expires_at timestamptz not null default now()+interval '10 minutes',decided_at timestamptz,
 created_at timestamptz not null default now()
);
create table public.mcp_grants (
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),
 user_id uuid not null references auth.users(id),client_id uuid not null references mw2_private.oauth_clients(id),
 client_name text not null,resource text not null,scopes text[] not null,
 expires_at timestamptz not null,revoked_at timestamptz,created_at timestamptz not null default now(),
 unique(account_id,id),check(cardinality(scopes)>0),
 check(scopes<@array['account:read','projects:read','bible:read','sources:read','sources:write','productions:write','wallet:read']::text[])
);
create table public.mcp_grant_projects (
 account_id uuid not null,grant_id uuid not null,project_id uuid not null,
 primary key(grant_id,project_id),foreign key(account_id,grant_id) references public.mcp_grants(account_id,id),
 foreign key(account_id,project_id) references public.projects(account_id,id)
);
create table mw2_private.oauth_codes (
 code_hash text primary key check(code_hash~'^[a-f0-9]{64}$'),grant_id uuid not null references public.mcp_grants(id),
 request_id uuid not null unique references mw2_private.oauth_requests(id),expires_at timestamptz not null default now()+interval '5 minutes',
 consumed_at timestamptz,created_at timestamptz not null default now()
);
create table mw2_private.mcp_tokens (
 token_hash text primary key check(token_hash~'^[a-f0-9]{64}$'),grant_id uuid not null references public.mcp_grants(id),
 resource text not null,expires_at timestamptz not null,revoked_at timestamptz,created_at timestamptz not null default now()
);
create table public.mcp_access_events (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,grant_id uuid not null,
 request_id uuid not null,tool_name text not null,project_id uuid,status text not null check(status in('succeeded','denied','failed')),
 created_at timestamptz not null default now(),foreign key(account_id,grant_id) references public.mcp_grants(account_id,id),
 foreign key(account_id,project_id) references public.projects(account_id,id)
);
create trigger mcp_access_immutable before update or delete on public.mcp_access_events for each row execute function mw2_private.reject_mutation();
create index on mw2_private.mcp_tokens(grant_id);
create index on mw2_private.oauth_requests(expires_at);
do $$ declare t text; begin
 foreach t in array array['mcp_grants','mcp_grant_projects','mcp_access_events'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
  execute format('create index on public.%I(account_id)',t);
 end loop;
 foreach t in array array['oauth_clients','oauth_requests','oauth_codes','mcp_tokens'] loop
  execute format('alter table mw2_private.%I enable row level security',t);
  execute format('revoke all on mw2_private.%I from public,anon,authenticated',t);
 end loop;
end $$;
commit;
