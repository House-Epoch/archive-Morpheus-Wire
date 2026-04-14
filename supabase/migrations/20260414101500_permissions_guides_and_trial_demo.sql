alter type public.app_role add value if not exists 'beta_user';
alter type public.app_role add value if not exists 'basic';
alter type public.app_role add value if not exists 'premium';

alter table public.access_grants
  add column if not exists permissions text[] not null default array[]::text[];

update public.access_grants
set permissions = case role::text
  when 'super_admin' then array['view_directory', 'view_beta_news', 'manage_members', 'manage_projects', 'review_requests', 'advertising_trials']
  when 'admin' then array['view_directory', 'view_beta_news', 'manage_members', 'front_house', 'manage_projects', 'review_requests', 'advertising_trials']
  when 'member' then array['view_directory', 'view_beta_news']
  when 'basic' then array['view_directory', 'view_beta_news']
  when 'premium' then array['view_directory', 'view_beta_news']
  when 'beta_user' then array['view_directory', 'view_beta_news']
  when 'trial' then array['view_directory', 'view_beta_news']
  else array[]::text[]
end
where permissions = array[]::text[];

alter table public.projects
  add column if not exists owner_email citext,
  add column if not exists project_kind text not null default 'standard',
  add column if not exists demo_token text;

create index if not exists projects_owner_email_kind_idx
  on public.projects (owner_email, project_kind);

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

create unique index if not exists user_feature_guides_email_key_idx
  on public.user_feature_guides (email, guide_key);

alter table public.beta_signups enable row level security;
alter table public.user_feature_guides enable row level security;

drop policy if exists "admins can read beta signups" on public.beta_signups;
create policy "admins can read beta signups"
on public.beta_signups
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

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
