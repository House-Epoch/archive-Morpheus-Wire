-- Database-selected landing-page demo project.
--
-- public.user_projects remains the source of real pipeline project rows. This
-- migration adds a stable ULID for newly-created projects and a singleton
-- pointer table for the public featured demo. The singleton row makes the
-- "only one demo project" rule enforceable in the database instead of relying
-- on Admin Console UI state.

alter table public.user_projects
  add column if not exists ulid text;

create unique index if not exists user_projects_ulid_uidx
  on public.user_projects (ulid)
  where ulid is not null;

alter table public.screenwire_projects
  add column if not exists ulid text;

create unique index if not exists screenwire_projects_ulid_uidx
  on public.screenwire_projects (ulid)
  where ulid is not null;

create table if not exists public.featured_demo_project (
  singleton_key text primary key default 'featured'
    check (singleton_key = 'featured'),
  source_type text not null
    check (source_type in ('platform_project', 'external_project')),
  project_id text,
  project_ulid text,
  owner_user_id uuid,
  owner_email citext,
  project_path text not null,
  title text,
  summary text,
  set_by_user_id uuid,
  set_by_email citext,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  check (
    (
      source_type = 'platform_project'
      and project_id is not null
      and owner_user_id is not null
    )
    or source_type = 'external_project'
  )
);

drop trigger if exists featured_demo_project_touch_updated_at on public.featured_demo_project;
create trigger featured_demo_project_touch_updated_at
  before update on public.featured_demo_project
  for each row execute function public.touch_updated_at();

alter table public.featured_demo_project enable row level security;

drop policy if exists "admins can read featured demo project" on public.featured_demo_project;
create policy "admins can read featured demo project"
  on public.featured_demo_project
  for select
  to authenticated
  using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can set featured demo project" on public.featured_demo_project;
create policy "admins can set featured demo project"
  on public.featured_demo_project
  for insert
  to authenticated
  with check (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can update featured demo project" on public.featured_demo_project;
create policy "admins can update featured demo project"
  on public.featured_demo_project
  for update
  to authenticated
  using (public.current_app_role() in ('super_admin', 'admin'))
  with check (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can delete featured demo project" on public.featured_demo_project;
create policy "admins can delete featured demo project"
  on public.featured_demo_project
  for delete
  to authenticated
  using (public.current_app_role() in ('super_admin', 'admin'));
