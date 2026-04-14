create extension if not exists citext;
create extension if not exists pgcrypto;

do $$
begin
  if not exists (
    select 1
    from pg_type t
    join pg_namespace n on n.oid = t.typnamespace
    where n.nspname = 'public'
      and t.typname = 'app_role'
  ) then
    create type public.app_role as enum ('super_admin', 'admin', 'premium', 'basic', 'member', 'beta_user', 'trial');
  end if;
end $$;

create or replace function public.touch_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = timezone('utc', now());
  return new;
end;
$$;

create table if not exists public.access_grants (
  id uuid primary key default gen_random_uuid(),
  email citext not null,
  role public.app_role not null,
  permissions text[] not null default array[]::text[],
  expires_at timestamptz,
  granted_by_email citext not null,
  note text,
  revoked_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create unique index if not exists access_grants_email_role_idx
  on public.access_grants (email, role);

create table if not exists public.projects (
  id uuid primary key default gen_random_uuid(),
  slug text not null unique,
  title text not null,
  tagline text,
  summary text,
  cover_path text,
  owner_email citext,
  project_kind text not null default 'standard',
  demo_token text,
  featured_rank integer not null default 100,
  status text not null default 'active',
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.project_assets (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  storage_path text not null,
  asset_kind text not null default 'cover',
  aspect_ratio text,
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.contact_requests (
  id uuid primary key default gen_random_uuid(),
  requester_email citext not null,
  name text not null,
  company text,
  message text not null,
  viewer_role text,
  status text not null default 'new',
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.beta_signups (
  id uuid primary key default gen_random_uuid(),
  requester_email citext not null,
  name text not null,
  company text,
  interest text not null,
  source_role text,
  status text not null default 'new',
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.user_feature_guides (
  id uuid primary key default gen_random_uuid(),
  email citext not null,
  guide_key text not null,
  completed_at timestamptz not null default timezone('utc', now()),
  created_at timestamptz not null default timezone('utc', now())
);

drop trigger if exists access_grants_touch_updated_at on public.access_grants;
create trigger access_grants_touch_updated_at
before update on public.access_grants
for each row execute procedure public.touch_updated_at();

drop trigger if exists projects_touch_updated_at on public.projects;
create trigger projects_touch_updated_at
before update on public.projects
for each row execute procedure public.touch_updated_at();

create or replace function public.current_app_role()
returns text
language sql
stable
as $$
  select coalesce(
    (
      select ag.role::text
      from public.access_grants ag
      where ag.email = auth.email()
        and ag.revoked_at is null
        and (ag.expires_at is null or ag.expires_at > timezone('utc', now()))
      order by
        case ag.role
          when 'super_admin' then 4
          when 'admin' then 3
          when 'premium' then 2
          when 'basic' then 2
          when 'member' then 2
          when 'beta_user' then 1
          when 'trial' then 1
        end desc,
        ag.created_at desc
      limit 1
    ),
    'locked'
  );
$$;

alter table public.access_grants enable row level security;
alter table public.projects enable row level security;
alter table public.project_assets enable row level security;
alter table public.contact_requests enable row level security;
alter table public.beta_signups enable row level security;
alter table public.user_feature_guides enable row level security;

drop policy if exists "admins can read all grants" on public.access_grants;
create policy "admins can read all grants"
on public.access_grants
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "users can read their own grants" on public.access_grants;
create policy "users can read their own grants"
on public.access_grants
for select
to authenticated
using (email = auth.email());

drop policy if exists "approved users can read projects" on public.projects;
create policy "approved users can read projects"
on public.projects
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin', 'member', 'trial'));

drop policy if exists "approved users can read project assets" on public.project_assets;
create policy "approved users can read project assets"
on public.project_assets
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin', 'member', 'trial'));

drop policy if exists "admins can read contact requests" on public.contact_requests;
create policy "admins can read contact requests"
on public.contact_requests
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can read beta signups" on public.beta_signups;
create policy "admins can read beta signups"
on public.beta_signups
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "signed-in users can create contact requests" on public.contact_requests;
create policy "signed-in users can create contact requests"
on public.contact_requests
for insert
to authenticated
with check (requester_email = auth.email());

drop policy if exists "signed-in users can create beta signups" on public.beta_signups;
create policy "signed-in users can create beta signups"
on public.beta_signups
for insert
to authenticated
with check (requester_email = auth.email());

drop policy if exists "users can read their own feature guide" on public.user_feature_guides;
create policy "users can read their own feature guide"
on public.user_feature_guides
for select
to authenticated
using (email = auth.email());

drop policy if exists "users can upsert their own feature guide" on public.user_feature_guides;
create policy "users can upsert their own feature guide"
on public.user_feature_guides
for insert
to authenticated
with check (email = auth.email());

insert into storage.buckets (id, name, public)
values ('project-assets', 'project-assets', false)
on conflict (id) do nothing;

drop policy if exists "approved users can read project assets bucket" on storage.objects;
create policy "approved users can read project assets bucket"
on storage.objects
for select
to authenticated
using (
  bucket_id = 'project-assets'
  and public.current_app_role() in ('super_admin', 'admin', 'member', 'trial')
);

drop policy if exists "admins can upload project assets bucket" on storage.objects;
create policy "admins can upload project assets bucket"
on storage.objects
for insert
to authenticated
with check (
  bucket_id = 'project-assets'
  and public.current_app_role() in ('super_admin', 'admin')
);

drop policy if exists "admins can update project assets bucket" on storage.objects;
create policy "admins can update project assets bucket"
on storage.objects
for update
to authenticated
using (
  bucket_id = 'project-assets'
  and public.current_app_role() in ('super_admin', 'admin')
);
