-- SAMO 01 sections 1, 3, 4; 03 sections 7-9; 07 outage/background; 09 ownership.
-- Apply after Story Atom authority. This replaces development-only legacy MW authority.
begin;
do $$
declare entry record;
begin
 if to_regclass('public.sa_users') is null or to_regclass('public.sa_workspaces') is null then
  raise exception 'STORY_ATOM_AUTHORITY_REQUIRED';
 end if;
 for entry in select p.oid::regprocedure::text signature from pg_proc p join pg_namespace n on n.oid=p.pronamespace
  where n.nspname='public' and p.proname like 'mwcp\_%' escape '\' and p.proname<>'mwcp_provider'
 loop execute 'drop function if exists '||entry.signature||' cascade'; end loop;
end $$;
drop table if exists public.mwcp_clients,public.mwcp_requests,public.mwcp_connections,public.mwcp_codes,public.mwcp_tokens,
 public.mwcp_projects,public.mwcp_documents,public.mwcp_document_versions,public.mwcp_media,public.mwcp_selections,
 public.mwcp_receipts,public.mwcp_story_nodes,public.mwcp_story_node_versions,public.mwcp_story_edges,
 public.mwcp_node_media,public.mwcp_stage_state,public.mwcp_level_pass,public.mwcp_vault_queries,
 public.mwcp_execution_jobs,public.mwcp_execution_events,public.mwcp_execution_inputs,public.mwcp_waves,
 public.mwcp_agent_tasks,public.mwcp_graph_nodes,public.mwcp_graph_edges cascade;

-- SAMO provider-owner fragment. Integrate inside the caller's BEGIN/COMMIT.
-- Story Atom authority and user mappings must exist first. No credentials are logged.
-- Existing encrypted values, provider client registrations, and timestamps are retained.
do $provider_owner_preflight$
declare
 relation_name text;
 relation_oid oid;
 owner_type oid;
 missing_mapping boolean;
begin
 if to_regclass('public.sa_users') is null then
  raise exception 'provider_owner_authority_required';
 end if;
 lock table public.sa_users in share mode;
 foreach relation_name in array array['mwcp_provider_auth','mwcp_provider_connections'] loop
  relation_oid := to_regclass('public.' || relation_name);
  if relation_oid is null then continue; end if;
  execute format('lock table public.%I in access exclusive mode', relation_name);
  select atttypid into owner_type from pg_attribute
   where attrelid=relation_oid and attname='owner_user_id' and not attisdropped;
  if owner_type is null or owner_type not in ('uuid'::regtype, 'text'::regtype) then
   raise exception 'provider_owner_schema_unsupported';
  end if;
  if owner_type='uuid'::regtype then
   execute format('select exists(select 1 from public.%I p where not exists
    (select 1 from public.sa_users u where u.auth_subject::text=p.owner_user_id::text))', relation_name)
    into missing_mapping;
  else
   execute format('select exists(select 1 from public.%I p where not exists
    (select 1 from public.sa_users u where u.id=p.owner_user_id))', relation_name)
    into missing_mapping;
  end if;
  if missing_mapping then raise exception 'provider_owner_mapping_required'; end if;
 end loop;
end
$provider_owner_preflight$;

-- Fresh databases start canonical. CREATE IF NOT EXISTS preserves legacy credential tables.
create table if not exists public.mwcp_provider_clients (
 provider text not null,
 authorization_server text not null,
 redirect_uri text not null,
 client_id text not null,
 client_secret_enc text,
 created_at timestamptz not null default now(),
 primary key(provider,authorization_server,redirect_uri)
);
create table if not exists public.mwcp_provider_auth (
 state_hash text primary key,
 owner_user_id text not null references public.sa_users(id),
 provider text not null,
 authorization_server text not null,
 client_id text not null,
 redirect_uri text not null,
 verifier_enc text not null,
 expires_at timestamptz not null,
 used_at timestamptz,
 return_origin text check (return_origin is null or return_origin ~ '^https://[a-z0-9.-]+(:[0-9]{1,5})?$')
);
create table if not exists public.mwcp_provider_connections (
 owner_user_id text not null references public.sa_users(id),
 provider text not null,
 authorization_server text not null,
 client_id text not null,
 access_enc text not null,
 refresh_enc text,
 expires_at timestamptz,
 scope text,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 primary key(owner_user_id,provider)
);
-- Also supports an existing v04 installation whose v05 callback-origin column is absent.
alter table public.mwcp_provider_auth add column if not exists return_origin text
 check (return_origin is null or return_origin ~ '^https://[a-z0-9.-]+(:[0-9]{1,5})?$');

do $provider_owner_conversion$
declare
 relation_name text;
 relation_oid oid;
 owner_number smallint;
 owner_type oid;
 constraint_name text;
begin
 foreach relation_name in array array['mwcp_provider_auth','mwcp_provider_connections'] loop
  relation_oid := to_regclass('public.' || relation_name);
  select attnum,atttypid into owner_number,owner_type from pg_attribute
   where attrelid=relation_oid and attname='owner_user_id' and not attisdropped;
  if owner_type='uuid'::regtype then
   -- Drop only the verified legacy owner FK, never other constraints or tables.
   for constraint_name in select conname from pg_constraint
    where conrelid=relation_oid and contype='f' and conkey=array[owner_number]
     and confrelid='auth.users'::regclass loop
    execute format('alter table public.%I drop constraint %I', relation_name, constraint_name);
   end loop;
   execute format('alter table public.%I alter column owner_user_id type text using owner_user_id::text', relation_name);
   execute format('update public.%I p set owner_user_id=u.id from public.sa_users u
    where p.owner_user_id=u.auth_subject::text', relation_name);
  end if;
  if not exists(select 1 from pg_constraint c
   where c.conrelid=relation_oid and c.contype='f' and c.conkey=array[owner_number]
    and c.confrelid='public.sa_users'::regclass and c.confkey=array[
     (select attnum from pg_attribute where attrelid='public.sa_users'::regclass and attname='id' and not attisdropped)
    ] and c.convalidated) then
   execute format('alter table public.%I add constraint %I foreign key(owner_user_id) references public.sa_users(id)',
    relation_name, relation_name || '_owner_user_id_fkey');
  end if;
 end loop;
end
$provider_owner_conversion$;

alter table public.mwcp_provider_clients enable row level security;
alter table public.mwcp_provider_auth enable row level security;
alter table public.mwcp_provider_connections enable row level security;
revoke all on public.mwcp_provider_clients,public.mwcp_provider_auth,public.mwcp_provider_connections from public,anon,authenticated;
grant all on public.mwcp_provider_clients,public.mwcp_provider_auth,public.mwcp_provider_connections to service_role;

create or replace function public.mwcp_provider(action text,p jsonb) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $provider_store$
declare a public.mwcp_provider_auth; c public.mwcp_provider_connections; k public.mwcp_provider_clients; answer jsonb;
begin
 if action in ('auth_put','conn_put','conn_get','conn_list','conn_delete') then
  if jsonb_typeof(p->'owner') is distinct from 'string'
   or p->>'owner' !~ '^user_[a-z0-9]+(_[a-z0-9]+)*$'
   or not exists(select 1 from public.sa_users u where u.id=p->>'owner') then
   raise exception 'invalid_provider_owner';
  end if;
 end if;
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
   values(p->>'state_hash',p->>'owner',p->>'provider',p->>'authorization_server',p->>'client_id',
   p->>'redirect_uri',p->>'verifier_enc',now()+interval '10 minutes',null,p->>'return_origin');
  return jsonb_build_object('ok',true);
 elsif action='auth_take' then
  select * into a from public.mwcp_provider_auth where state_hash=p->>'state_hash' and provider=p->>'provider' for update;
  if not found or a.used_at is not null or a.expires_at<=now() then raise exception 'invalid_state'; end if;
  update public.mwcp_provider_auth set used_at=now() where state_hash=a.state_hash;
  return to_jsonb(a);
 elsif action='conn_put' then
  insert into public.mwcp_provider_connections(owner_user_id,provider,authorization_server,client_id,access_enc,refresh_enc,expires_at,scope)
   values(p->>'owner',p->>'provider',p->>'authorization_server',p->>'client_id',p->>'access_enc',p->>'refresh_enc',(p->>'expires_at')::timestamptz,p->>'scope')
   on conflict(owner_user_id,provider) do update set authorization_server=excluded.authorization_server,client_id=excluded.client_id,access_enc=excluded.access_enc,
    refresh_enc=coalesce(excluded.refresh_enc,mwcp_provider_connections.refresh_enc),expires_at=excluded.expires_at,scope=excluded.scope,updated_at=now();
  return jsonb_build_object('ok',true);
 elsif action='conn_get' then
  select * into c from public.mwcp_provider_connections where owner_user_id=p->>'owner' and provider=p->>'provider';
  return case when found then to_jsonb(c) else null end;
 elsif action='conn_list' then
  select coalesce(jsonb_agg(jsonb_build_object('provider',provider,'scope',scope,'expires_at',expires_at,'created_at',created_at,'updated_at',updated_at,
   'refreshable',refresh_enc is not null) order by provider),'[]') into answer
   from public.mwcp_provider_connections where owner_user_id=p->>'owner';
  return jsonb_build_object('connections',answer);
 elsif action='conn_delete' then
  delete from public.mwcp_provider_connections where owner_user_id=p->>'owner' and provider=p->>'provider' returning * into c;
  return case when found then to_jsonb(c) else null end;
 else raise exception 'unknown_action'; end if;
end
$provider_store$;
revoke all on function public.mwcp_provider(text,jsonb) from public,anon,authenticated;
grant execute on function public.mwcp_provider(text,jsonb) to service_role;


create sequence if not exists public.mw_media_identifiers;
create sequence if not exists public.mw_media_request_order;
create or replace function public.mw_media_identifier(p_kind text) returns text
language sql volatile security invoker set search_path='' as $$
 select p_kind||'_'||lpad(nextval('public.mw_media_identifiers')::text,12,'0')
$$;
create table if not exists public.mw_media_runs (
 project_id text not null references public.sa_projects(id) on delete cascade,
 run_id text not null check(public.sa_canonical_id(run_id) and run_id like 'run_%'),
 workspace_id text not null check(public.sa_canonical_id(workspace_id)),
 manifest_version integer not null default 1 check(manifest_version=1),
 manifest jsonb not null check(jsonb_typeof(manifest)='object'),
 manifest_hash text not null check(manifest_hash~'^[a-f0-9]{64}$'),
 created_at timestamptz not null default clock_timestamp(),
 primary key(project_id,run_id)
 -- Workspace is a scope, not the owner of core media. Its deletion never cascades here.
);
create table if not exists public.mw_media_approvals (
 project_id text not null,
 run_id text not null,
 approval_id text not null check(public.sa_canonical_id(approval_id) and approval_id like 'approval_%'),
 manifest_version integer not null,
 manifest_hash text not null,
 approved_at timestamptz not null default clock_timestamp(),
 primary key(project_id,run_id),
 unique(project_id,approval_id),
 foreign key(project_id,run_id) references public.mw_media_runs on delete cascade
);
create table if not exists public.mw_media_outputs (
 project_id text not null references public.sa_projects(id) on delete cascade,
 workspace_id text not null check(public.sa_canonical_id(workspace_id)),
 node text not null check(public.sa_canonical_id(node)),
 slot text not null check(slot~'^[a-z][a-z0-9]*(_[a-z0-9]+)*$'),
 latest_request_order bigint not null default 0,
 current_media_id text check(current_media_id is null or public.sa_canonical_id(current_media_id)),
 primary key(project_id,workspace_id,node,slot)
);
create table if not exists public.mw_media_jobs (
 project_id text not null,
 job_id text not null check(public.sa_canonical_id(job_id) and job_id like 'job_%'),
 run_id text not null,
 workspace_id text not null,
 item_key text not null check(public.sa_canonical_id(item_key)),
 node text not null,
 slot text not null,
 request_order bigint not null unique,
 origin_request_version integer not null default 1 check(origin_request_version=1),
 request jsonb not null check(jsonb_typeof(request)='object'),
 state text not null check(state in ('awaiting_approval','queued','dispatching','running','ingesting','completed','superseded','failed','uncertain')),
 provider_receipt jsonb,
 provider_output jsonb,
 error_code text,
 created_at timestamptz not null default clock_timestamp(),
 started_at timestamptz,
 completed_at timestamptz,
 primary key(project_id,job_id),
 unique(project_id,run_id,item_key),
 foreign key(project_id,run_id) references public.mw_media_runs on delete cascade,
 foreign key(project_id,workspace_id,node,slot) references public.mw_media_outputs
);
create index if not exists mw_media_jobs_pending on public.mw_media_jobs(state,request_order);
create table if not exists public.mw_media_versions (
 project_id text not null,
 media_id text not null check(public.sa_canonical_id(media_id) and media_id like 'media_%'),
 job_id text not null,
 run_id text not null,
 workspace_id text not null,
 node text not null,
 slot text not null,
 role text not null,
 request_order bigint not null,
 origin_request_version integer not null,
 base_versions jsonb not null,
 storage_key text not null check(public.sa_canonical_id(storage_key)),
 content_type text not null,
 byte_length bigint not null check(byte_length>0),
 content_hash text not null check(content_hash~'^[a-f0-9]{64}$'),
 stale boolean not null,
 created_at timestamptz not null default clock_timestamp(),
 primary key(project_id,media_id),
 unique(project_id,job_id),
 unique(storage_key),
 foreign key(project_id,job_id) references public.mw_media_jobs on delete cascade
);
create table if not exists public.mw_media_deliveries (
 project_id text not null references public.sa_projects(id) on delete cascade,
 delivery_id text not null check(public.sa_canonical_id(delivery_id)),
 kind text not null check(kind in ('link_media','raise_flag')),
 run_id text not null,
 job_id text,
 request_order bigint,
 origin_request_version integer,
 payload jsonb not null check(jsonb_typeof(payload)='object'),
 delivered_at timestamptz,
 lease_until timestamptz,
 lease_token text,
 attempts integer not null default 0,
 primary key(project_id,delivery_id),
 foreign key(project_id,run_id) references public.mw_media_runs on delete cascade
);
create index if not exists mw_media_deliveries_pending on public.mw_media_deliveries(delivered_at,request_order);
create table if not exists public.mw_media_service_state (
 service_name text primary key check(service_name='story_atom'),
 unavailable_since timestamptz
);
insert into public.mw_media_service_state(service_name) values('story_atom') on conflict do nothing;

create or replace function public.mw_media_immutable() returns trigger
language plpgsql security invoker set search_path='' as $$
begin raise exception 'IMMUTABLE_MEDIA_REQUEST'; end $$;
drop trigger if exists mw_media_runs_immutable on public.mw_media_runs;
create trigger mw_media_runs_immutable before update on public.mw_media_runs for each row execute function public.mw_media_immutable();
drop trigger if exists mw_media_approvals_immutable on public.mw_media_approvals;
create trigger mw_media_approvals_immutable before update on public.mw_media_approvals for each row execute function public.mw_media_immutable();
drop trigger if exists mw_media_versions_immutable on public.mw_media_versions;
create trigger mw_media_versions_immutable before update on public.mw_media_versions for each row execute function public.mw_media_immutable();
create or replace function public.mw_media_job_immutable() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 if (new.project_id,new.job_id,new.run_id,new.workspace_id,new.item_key,new.node,new.slot,new.request_order,new.origin_request_version,new.request)
  is distinct from (old.project_id,old.job_id,old.run_id,old.workspace_id,old.item_key,old.node,old.slot,old.request_order,old.origin_request_version,old.request)
 then raise exception 'IMMUTABLE_MEDIA_REQUEST'; end if;
 return new;
end $$;
drop trigger if exists mw_media_jobs_request_immutable on public.mw_media_jobs;
create trigger mw_media_jobs_request_immutable before update on public.mw_media_jobs for each row execute function public.mw_media_job_immutable();


create or replace function public.mw_media_delivery_immutable() returns trigger
language plpgsql security invoker set search_path='' as $$
begin
 if (new.project_id,new.delivery_id,new.kind,new.run_id,new.job_id,new.request_order,new.origin_request_version,new.payload)
  is distinct from (old.project_id,old.delivery_id,old.kind,old.run_id,old.job_id,old.request_order,old.origin_request_version,old.payload)
 then raise exception 'IMMUTABLE_MEDIA_DELIVERY'; end if;
 return new;
end $$;
drop trigger if exists mw_media_deliveries_payload_immutable on public.mw_media_deliveries;
create trigger mw_media_deliveries_payload_immutable before update on public.mw_media_deliveries for each row execute function public.mw_media_delivery_immutable();

create or replace function public.mw_media_scope(p_owner text,p_project text,p_workspace text,p_active boolean default true) returns void
language plpgsql security invoker set search_path='' as $$
begin
 perform public.sa_owned_project(p_owner,p_project);
 if not public.sa_canonical_id(p_workspace) or (p_active and not exists(
  select 1 from public.sa_workspaces where project_id=p_project and id=p_workspace and deleted_at is null))
 then raise exception 'WORKSPACE_NOT_FOUND' using errcode='P0002'; end if;
end $$;
create or replace function public.mw_media_read(p_owner text,p_project text,p_workspace text,p_run text) returns jsonb
language plpgsql stable security invoker set search_path='' as $$
declare run public.mw_media_runs;
begin
 perform public.mw_media_scope(p_owner,p_project,p_workspace,false);
 select * into run from public.mw_media_runs where project_id=p_project and run_id=p_run and workspace_id=p_workspace;
 if not found then raise exception 'MEDIA_RUN_NOT_FOUND' using errcode='P0002'; end if;
 return to_jsonb(run)||jsonb_build_object('approved',exists(select 1 from public.mw_media_approvals where project_id=p_project and run_id=p_run),
  'jobs',(select coalesce(jsonb_agg(to_jsonb(j) order by j.request_order),'[]'::jsonb) from public.mw_media_jobs j where j.project_id=p_project and j.run_id=p_run),
  'media',(select coalesce(jsonb_agg(to_jsonb(v) order by v.request_order),'[]'::jsonb) from public.mw_media_versions v where v.project_id=p_project and v.run_id=p_run),
  'reconnecting',(select unavailable_since is not null from public.mw_media_service_state where service_name='story_atom'),
  'held_links',(select count(*) from public.mw_media_deliveries where project_id=p_project and run_id=p_run and kind='link_media' and delivered_at is null));
end $$;
create or replace function public.mw_media_prepare(p_owner text,p_project text,p_workspace text,p_manifest jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare identifier text; item jsonb; point text; base jsonb; ordering bigint; job text; dependency text;
begin
 perform public.mw_media_scope(p_owner,p_project,p_workspace);
 if jsonb_typeof(p_manifest->'items') is distinct from 'array' or jsonb_array_length(p_manifest->'items')=0 then raise exception 'EMPTY_MEDIA_MANIFEST'; end if;
 if (select count(*) from jsonb_array_elements(p_manifest->'items'))<>(select count(distinct value->>'item_key') from jsonb_array_elements(p_manifest->'items'))
  or (select count(*) from jsonb_array_elements(p_manifest->'items'))<>(select count(distinct (value->>'node',value->>'slot')) from jsonb_array_elements(p_manifest->'items'))
 then raise exception 'DUPLICATE_MEDIA_OUTPUT'; end if;
 identifier:=public.mw_media_identifier('run_media');
 insert into public.mw_media_runs(project_id,run_id,workspace_id,manifest,manifest_hash)
  values(p_project,identifier,p_workspace,p_manifest,encode(sha256(convert_to(p_manifest::text,'UTF8')),'hex'));
 -- Lock output rows in the same order in every prepare, claim and completion transaction.
 for item in select value from jsonb_array_elements(p_manifest->'items') order by value->>'node',value->>'slot' loop
  if not public.sa_canonical_id(item->>'item_key') or not public.sa_canonical_id(item->>'node') or
   (item->>'slot')!~'^[a-z][a-z0-9]*(_[a-z0-9]+)*$' or (item->>'role')!~'^[a-z][a-z0-9]*(_[a-z0-9]+)*$' or
   jsonb_typeof(item->'provider_request') is distinct from 'object' or jsonb_typeof(item->'time_points') is distinct from 'array'
   or jsonb_array_length(item->'time_points')=0 or jsonb_typeof(item->'base_versions') is distinct from 'array'
   or jsonb_typeof(item->'depends_on') is distinct from 'array' or jsonb_typeof(item->'rebase') is distinct from 'boolean'
   then raise exception 'INVALID_MEDIA_ITEM'; end if;
  if not exists(select 1 from public.sa_nodes where project_id=p_project and id=item->>'node') then raise exception 'MEDIA_NODE_NOT_FOUND'; end if;
  for point in select jsonb_array_elements_text(item->'time_points') loop
   if not exists(select 1 from public.sa_workspace_time_points where project_id=p_project and workspace_id=p_workspace and time_point_id=point)
    then raise exception 'MEDIA_TIME_POINT_NOT_IN_WORKSPACE'; end if;
  end loop;
  for base in select value from jsonb_array_elements(item->'base_versions') loop
   if not exists(select 1 from public.sa_nodes where project_id=p_project and id=base->>'node' and current_version=(base->>'version')::integer)
    then raise exception 'MEDIA_BASE_VERSION_CHANGED'; end if;
  end loop;
  for dependency in select jsonb_array_elements_text(item->'depends_on') loop
   if dependency=item->>'item_key' or not exists(select 1 from jsonb_array_elements(p_manifest->'items') i where i->>'item_key'=dependency)
    then raise exception 'INVALID_MEDIA_DEPENDENCY'; end if;
  end loop;
  insert into public.mw_media_outputs(project_id,workspace_id,node,slot) values(p_project,p_workspace,item->>'node',item->>'slot') on conflict do nothing;
  perform 1 from public.mw_media_outputs where project_id=p_project and workspace_id=p_workspace and node=item->>'node' and slot=item->>'slot' for update;
  ordering:=nextval('public.mw_media_request_order');
  job:=public.mw_media_identifier('job_media');
  update public.mw_media_jobs set state='superseded',completed_at=clock_timestamp()
   where project_id=p_project and workspace_id=p_workspace and node=item->>'node' and slot=item->>'slot' and state in ('awaiting_approval','queued');
  insert into public.mw_media_jobs(project_id,job_id,run_id,workspace_id,item_key,node,slot,request_order,request,state)
   values(p_project,job,identifier,p_workspace,item->>'item_key',item->>'node',item->>'slot',ordering,item,'awaiting_approval');
  update public.mw_media_outputs set latest_request_order=ordering,current_media_id=null
   where project_id=p_project and workspace_id=p_workspace and node=item->>'node' and slot=item->>'slot';
 end loop;
 if exists(with recursive walk(start,item,path,cycle) as (
  select value->>'item_key',value->>'item_key',array[value->>'item_key'],false from jsonb_array_elements(p_manifest->'items')
  union all select w.start,d.value,w.path||d.value,d.value=any(w.path) from walk w
   join lateral (select i.value from jsonb_array_elements(p_manifest->'items') i where i.value->>'item_key'=w.item) i on true
   cross join lateral jsonb_array_elements_text(i.value->'depends_on') d where not w.cycle
 ) select 1 from walk where cycle) then raise exception 'MEDIA_DEPENDENCY_CYCLE'; end if;
 return public.mw_media_read(p_owner,p_project,p_workspace,identifier);
end $$;
create or replace function public.mw_media_approve(p_owner text,p_project text,p_workspace text,p_run text,p_hash text,p_version integer,p_approval text) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare run public.mw_media_runs; existing public.mw_media_approvals;
begin
 perform public.mw_media_scope(p_owner,p_project,p_workspace);
 select * into run from public.mw_media_runs where project_id=p_project and run_id=p_run and workspace_id=p_workspace for update;
 if not found then raise exception 'MEDIA_RUN_NOT_FOUND'; end if;
 if run.manifest_hash<>p_hash or run.manifest_version<>p_version then raise exception 'APPROVAL_MANIFEST_MISMATCH'; end if;
 select * into existing from public.mw_media_approvals where project_id=p_project and run_id=p_run;
 if found then
  if existing.approval_id<>p_approval then raise exception 'APPROVAL_RECEIPT_CONFLICT'; end if;
 else
  insert into public.mw_media_approvals(project_id,run_id,approval_id,manifest_version,manifest_hash) values(p_project,p_run,p_approval,p_version,p_hash);
  update public.mw_media_jobs set state='queued' where project_id=p_project and run_id=p_run and state='awaiting_approval';
 end if;
 return public.mw_media_read(p_owner,p_project,p_workspace,p_run);
end $$;
create or replace function public.mw_media_flag(p_owner text,p_project text,p_run text,p_job text,p_kind text,p_node text,p_message text,p_failure_key text default null) returns void
language plpgsql security invoker set search_path='' as $$
declare identifier text:='flag_'||p_kind||'_'||coalesce(p_job,p_run)||case when p_failure_key is null then '' else '_'||p_failure_key end;
begin
 perform public.sa_owned_project(p_owner,p_project);
 insert into public.mw_media_deliveries(project_id,delivery_id,kind,run_id,job_id,payload)
 values(p_project,'delivery_'||identifier,'raise_flag',p_run,p_job,
  jsonb_build_object('project_id',p_project,'source','system','kind',p_kind,'node',p_node,'message',p_message))
 on conflict do nothing;
end $$;
create or replace function public.mw_media_pending() returns jsonb
language sql stable security invoker set search_path='' as $$
 select coalesce(jsonb_agg(to_jsonb(j)||jsonb_build_object('owner_user_id',p.owner_user_id) order by j.request_order),'[]'::jsonb)
 from public.mw_media_jobs j join public.sa_projects p on p.id=j.project_id
 where j.state in ('queued','dispatching','running','ingesting')
$$;
create or replace function public.mw_media_claim(p_owner text,p_project text,p_job text) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare job public.mw_media_jobs; base jsonb; dependency text; dependency_state text;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into job from public.mw_media_jobs where project_id=p_project and job_id=p_job;
 if not found then raise exception 'MEDIA_JOB_NOT_FOUND'; end if;
 perform 1 from public.mw_media_outputs where project_id=p_project and workspace_id=job.workspace_id and node=job.node and slot=job.slot for update;
 select * into job from public.mw_media_jobs where project_id=p_project and job_id=p_job for update;
 if job.state<>'queued' then return null; end if;
 perform public.mw_media_scope(p_owner,p_project,job.workspace_id);
 if not exists(select 1 from public.mw_media_approvals a join public.mw_media_runs r using(project_id,run_id)
   where a.project_id=p_project and a.run_id=job.run_id and a.manifest_hash=r.manifest_hash and a.manifest_version=r.manifest_version)
  then raise exception 'APPROVAL_REQUIRED'; end if;
 if not exists(select 1 from public.mw_media_outputs where project_id=p_project and workspace_id=job.workspace_id and node=job.node and slot=job.slot and latest_request_order=job.request_order)
  then update public.mw_media_jobs set state='superseded' where project_id=p_project and job_id=p_job; return null; end if;
 for dependency in select jsonb_array_elements_text(job.request->'depends_on') loop
  select state into dependency_state from public.mw_media_jobs where project_id=p_project and run_id=job.run_id and item_key=dependency;
  if dependency_state='superseded' then
   update public.mw_media_jobs set state='superseded',error_code='MEDIA_DEPENDENCY_SUPERSEDED',completed_at=clock_timestamp() where project_id=p_project and job_id=p_job;
   return null;
  elsif dependency_state in ('failed','uncertain') then
   update public.mw_media_jobs set state='failed',error_code='MEDIA_DEPENDENCY_FAILED',completed_at=clock_timestamp() where project_id=p_project and job_id=p_job;
   perform public.mw_media_flag(p_owner,p_project,job.run_id,p_job,'media_dependency_failure',job.node,'A required approved media request failed or needs reconciliation. Prepare a new request after resolving it.');
   return null;
  elsif dependency_state is distinct from 'completed' then return null;
  end if;
 end loop;
 for base in select value from jsonb_array_elements(job.request->'base_versions') loop
  if not exists(select 1 from public.sa_nodes where project_id=p_project and id=base->>'node' and current_version=(base->>'version')::integer) then
   update public.mw_media_jobs set state='failed',error_code='MEDIA_BASE_VERSION_CHANGED',completed_at=clock_timestamp() where project_id=p_project and job_id=p_job;
   perform public.mw_media_flag(p_owner,p_project,job.run_id,p_job,'media_base_changed',job.node,'The base changed before generation started. Prepare a new request.');
   return null;
  end if;
 end loop;
 update public.mw_media_jobs set state='dispatching',started_at=clock_timestamp() where project_id=p_project and job_id=p_job returning * into job;
 return to_jsonb(job);
end $$;
create or replace function public.mw_media_dispatched(p_owner text,p_project text,p_job text,p_receipt jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare job public.mw_media_jobs;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into job from public.mw_media_jobs where project_id=p_project and job_id=p_job for update;
 if job.state='running' and job.provider_receipt=p_receipt then return to_jsonb(job); end if;
 if job.state not in ('dispatching','uncertain') or job.provider_receipt is not null or jsonb_typeof(p_receipt) is distinct from 'object' then raise exception 'INVALID_PROVIDER_RECEIPT'; end if;
 update public.mw_media_jobs set state='running',provider_receipt=p_receipt,error_code=null where project_id=p_project and job_id=p_job returning * into job;
 return to_jsonb(job);
end $$;
create or replace function public.mw_media_result(p_owner text,p_project text,p_job text,p_output jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare job public.mw_media_jobs;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into job from public.mw_media_jobs where project_id=p_project and job_id=p_job for update;
 if job.state='ingesting' and job.provider_output=p_output then return to_jsonb(job); end if;
 if job.state<>'running' or jsonb_typeof(p_output) is distinct from 'object' then raise exception 'INVALID_PROVIDER_OUTPUT'; end if;
 update public.mw_media_jobs set state='ingesting',provider_output=p_output where project_id=p_project and job_id=p_job returning * into job;
 return to_jsonb(job);
end $$;
create or replace function public.mw_media_complete(p_owner text,p_project text,p_job text,p_object jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare job public.mw_media_jobs; media public.mw_media_versions; point text; outdated boolean; identifier text;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into job from public.mw_media_jobs where project_id=p_project and job_id=p_job;
 if not found then raise exception 'MEDIA_JOB_NOT_FOUND'; end if;
 perform 1 from public.mw_media_outputs where project_id=p_project and workspace_id=job.workspace_id and node=job.node and slot=job.slot for update;
 select * into job from public.mw_media_jobs where project_id=p_project and job_id=p_job for update;
 if job.state='completed' then
  select * into media from public.mw_media_versions where project_id=p_project and job_id=p_job;
  if media.storage_key<>p_object->>'storage_key' or media.content_hash<>p_object->>'content_hash' or media.content_type<>p_object->>'content_type' or media.byte_length<>(p_object->>'byte_length')::bigint then raise exception 'MEDIA_RESULT_CONFLICT'; end if;
  return to_jsonb(media);
 end if;
 if job.state<>'ingesting' then raise exception 'MEDIA_JOB_NOT_INGESTING'; end if;
 identifier:='media_'||p_job;
 select exists(select 1 from jsonb_array_elements(job.request->'base_versions') b
  where not exists(select 1 from public.sa_nodes n where n.project_id=p_project and n.id=b->>'node' and n.current_version=(b->>'version')::integer)) into outdated;
 insert into public.mw_media_versions(project_id,media_id,job_id,run_id,workspace_id,node,slot,role,request_order,origin_request_version,base_versions,storage_key,content_type,byte_length,content_hash,stale)
 values(p_project,identifier,p_job,job.run_id,job.workspace_id,job.node,job.slot,job.request->>'role',job.request_order,job.origin_request_version,
  job.request->'base_versions',p_object->>'storage_key',p_object->>'content_type',(p_object->>'byte_length')::bigint,p_object->>'content_hash',outdated)
 returning * into media;
 update public.mw_media_outputs set current_media_id=identifier
  where project_id=p_project and workspace_id=job.workspace_id and node=job.node and slot=job.slot and latest_request_order=job.request_order;
 update public.mw_media_jobs set state='completed',completed_at=clock_timestamp() where project_id=p_project and job_id=p_job;
 for point in select distinct jsonb_array_elements_text(job.request->'time_points') loop
  insert into public.mw_media_deliveries(project_id,delivery_id,kind,run_id,job_id,request_order,origin_request_version,payload)
   values(p_project,'delivery_'||identifier||'_'||point,'link_media',job.run_id,p_job,job.request_order,job.origin_request_version,
    jsonb_build_object('node',job.node,'media_id',identifier,'role',job.request->>'role','workspace_id',job.workspace_id,'time_point',point,'rebase',(job.request->>'rebase')::boolean));
 end loop;
 return to_jsonb(media);
end $$;
create or replace function public.mw_media_fail(p_owner text,p_project text,p_job text,p_code text,p_uncertain boolean default false) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare job public.mw_media_jobs;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into job from public.mw_media_jobs where project_id=p_project and job_id=p_job for update;
 if not found then raise exception 'MEDIA_JOB_NOT_FOUND'; end if;
 if job.state in ('completed','superseded') then return to_jsonb(job); end if;
 update public.mw_media_jobs set state=case when p_uncertain then 'uncertain' else 'failed' end,error_code=p_code,completed_at=clock_timestamp()
  where project_id=p_project and job_id=p_job returning * into job;
 perform public.mw_media_flag(p_owner,p_project,job.run_id,p_job,'media_failure',job.node,p_code,lower(p_code));
 return to_jsonb(job);
end $$;
create or replace function public.mw_media_availability(p_available boolean) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare outage timestamptz; run record;
begin
 select unavailable_since into outage from public.mw_media_service_state where service_name='story_atom' for update;
 if p_available then update public.mw_media_service_state set unavailable_since=null where service_name='story_atom'; return jsonb_build_object('reconnecting',false); end if;
 if outage is null then outage:=clock_timestamp(); update public.mw_media_service_state set unavailable_since=outage where service_name='story_atom'; end if;
 if outage<clock_timestamp()-interval '1 minute' then
  for run in select distinct j.project_id,j.run_id,j.workspace_id,p.owner_user_id from public.mw_media_jobs j join public.sa_projects p on p.id=j.project_id where j.state in ('queued','dispatching','running','ingesting') or exists(select 1 from public.mw_media_deliveries d where d.project_id=j.project_id and d.run_id=j.run_id and d.kind='link_media' and d.delivered_at is null) loop
   perform public.mw_media_flag(run.owner_user_id,run.project_id,run.run_id,null,'story_atom_unavailable',run.workspace_id,'Story Atom has been unreachable for more than one minute. Results are held and no new jobs start.');
  end loop;
 end if;
 return jsonb_build_object('reconnecting',true,'unavailable_since',outage);
end $$;
create or replace function public.mw_media_delivery_claim(p_limit integer default 50) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare result jsonb;
begin
 with candidates as (select project_id,delivery_id from public.mw_media_deliveries
  where delivered_at is null and (lease_until is null or lease_until<clock_timestamp())
  order by attempts,request_order nulls first,delivery_id for update skip locked limit least(greatest(p_limit,1),100)),
 claimed as (update public.mw_media_deliveries d set lease_until=clock_timestamp()+interval '30 seconds',
  lease_token=public.mw_media_identifier('lease_delivery'),attempts=attempts+1 from candidates c
  where (d.project_id,d.delivery_id)=(c.project_id,c.delivery_id) returning d.*)
 select coalesce(jsonb_agg(to_jsonb(c)||jsonb_build_object('owner_user_id',p.owner_user_id,'base_versions',v.base_versions,'stale',v.stale,
   'flag_id',case when c.kind='raise_flag' then substring(c.delivery_id from length('delivery_')+1) else null end) order by c.attempts,c.request_order nulls first,c.delivery_id),'[]'::jsonb)
  into result from claimed c join public.sa_projects p on p.id=c.project_id left join public.mw_media_versions v on (v.project_id,v.job_id)=(c.project_id,c.job_id);
 return result;
end $$;
create or replace function public.mw_media_delivery_finish(p_owner text,p_project text,p_delivery text,p_lease text,p_delivered boolean) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare result public.mw_media_deliveries;
begin
 perform public.sa_owned_project(p_owner,p_project);
 update public.mw_media_deliveries set delivered_at=case when p_delivered then clock_timestamp() else null end,lease_until=null,lease_token=null
  where project_id=p_project and delivery_id=p_delivery and lease_token=p_lease and delivered_at is null returning * into result;
 return to_jsonb(result);
end $$;

-- Server-only tables and routines. No browser/MCP token can call these through PostgREST.
do $$
declare entry record;
begin
 for entry in select tablename from pg_tables where schemaname='public' and tablename like 'mw_media_%' loop
  execute format('alter table public.%I enable row level security',entry.tablename);
  execute format('revoke all on public.%I from public,anon,authenticated',entry.tablename);
  execute format('grant select,insert,update,delete on public.%I to service_role',entry.tablename);
 end loop;
 for entry in select p.oid::regprocedure signature from pg_proc p join pg_namespace n on n.oid=p.pronamespace
  where n.nspname='public' and p.proname like 'mw_media_%' loop
  execute 'revoke all on function '||entry.signature||' from public,anon,authenticated';
  execute 'grant execute on function '||entry.signature||' to service_role';
 end loop;
end $$;
revoke all on sequence public.mw_media_identifiers,public.mw_media_request_order from public,anon,authenticated;
grant usage,select on sequence public.mw_media_identifiers,public.mw_media_request_order to service_role;
commit;
