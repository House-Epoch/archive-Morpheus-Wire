-- Isolated predecessor fixture shared by PGlite and independent-session tests.
-- Exact relevant table/default/FK/RLS shapes from the migration sources listed
-- in project-metadata-commands.test.mjs. auth.users is reduced to its UUID key;
-- auth claim helpers simulate already verified claims, never actual JWT linking.
-- No production credentials, source databases, provider or financial records.
create extension citext;
create role anon; create role authenticated; create role service_role bypassrls;
create role public_only; create role restricted_mirror_writer;
create schema auth;
create table auth.users(id uuid primary key);
create function auth.uid() returns uuid language sql stable as $$
  select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid
$$;
create function auth.role() returns text language sql stable as $$
  select nullif(current_setting('request.jwt.claim.role',true),'')
$$;
grant usage on schema public,auth to anon,authenticated,service_role,public_only,restricted_mirror_writer;
-- Reproduce generous hosted function defaults so explicit REVOKEs are tested.
alter default privileges in schema public grant execute on functions to anon,authenticated,service_role;
create function public.touch_updated_at() returns trigger language plpgsql as $$
begin new.updated_at=timezone('utc',now()); return new; end $$;
create function public.set_updated_at() returns trigger language plpgsql as $$
begin new.updated_at=timezone('utc',now()); return new; end $$;

create table public.user_projects (
  id text primary key,
  owner_user_id uuid not null references auth.users(id) on delete cascade,
  owner_email citext not null,
  name text not null,
  description text not null default '',
  status text not null default 'onboarding',
  progress integer not null default 0,
  concept jsonb not null default '{}'::jsonb,
  manifest_summary jsonb not null default '{}'::jsonb,
  cover_image_url text,
  storage_prefix text,
  created_at timestamptz not null default timezone('utc',now()),
  updated_at timestamptz not null default timezone('utc',now()),
  last_opened_at timestamptz
);
create index user_projects_owner_idx on public.user_projects(owner_user_id,updated_at desc);
create trigger user_projects_touch_updated_at before update on public.user_projects
  for each row execute function public.touch_updated_at();
alter table public.user_projects enable row level security;
create policy "users can read their own projects" on public.user_projects
  for select to authenticated using(owner_user_id=auth.uid());
create policy "users can insert their own projects" on public.user_projects
  for insert to authenticated with check(owner_user_id=auth.uid());
create policy "users can update their own projects" on public.user_projects
  for update to authenticated using(owner_user_id=auth.uid()) with check(owner_user_id=auth.uid());
create policy "users can delete their own projects" on public.user_projects
  for delete to authenticated using(owner_user_id=auth.uid());

create table public.morpheuswire_projects (
  id text primary key,
  slug text unique,
  name text not null,
  manifest_project_id text,
  owner_user_id uuid references auth.users(id) on delete set null,
  status text not null default 'draft',
  storage_prefix text not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc',now()),
  updated_at timestamptz not null default timezone('utc',now())
);
create table public.morpheuswire_project_memberships (
  id uuid primary key default gen_random_uuid(),
  project_id text not null references public.morpheuswire_projects(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'viewer',
  permissions jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc',now()),
  updated_at timestamptz not null default timezone('utc',now()),
  unique(project_id,user_id)
);
create trigger set_screenwire_projects_updated_at before update on public.morpheuswire_projects
  for each row execute function public.set_updated_at();
alter table public.morpheuswire_projects enable row level security;
alter table public.morpheuswire_project_memberships enable row level security;
create view public.screenwire_projects with(security_invoker=true) as select * from public.morpheuswire_projects;
create view public.screenwire_project_memberships with(security_invoker=true)
  as select * from public.morpheuswire_project_memberships;
create function public.is_screenwire_project_member(target_project_id text,target_user_id uuid)
returns boolean language sql stable security definer set search_path=public,pg_temp as $$
  select exists(select 1 from public.screenwire_project_memberships membership
    where membership.project_id=target_project_id and membership.user_id=target_user_id)
  or exists(select 1 from public.screenwire_projects project
    where project.id=target_project_id and project.owner_user_id=target_user_id)
$$;
create policy "screenwire project members can read projects" on public.morpheuswire_projects
  for select to authenticated using(public.is_screenwire_project_member(id,auth.uid()));
create policy "screenwire project members can read memberships" on public.morpheuswire_project_memberships
  for select to authenticated using(public.is_screenwire_project_member(project_id,auth.uid()));
grant select,insert,update,delete on public.user_projects,public.morpheuswire_projects,
  public.morpheuswire_project_memberships,public.screenwire_projects,public.screenwire_project_memberships
  to authenticated,service_role;
