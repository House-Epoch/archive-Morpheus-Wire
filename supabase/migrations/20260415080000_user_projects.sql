-- User-owned workspace projects: distinct from public.projects (which is the
-- showcase/marketplace curation table) and from public.project_assets.
--
-- Each row is one Balloon-Kitten-style project owned by a single Supabase
-- auth user. The artifacts themselves (skeleton, frames, video clips) live on
-- the Railway Volume under PROJECTS_ROOT/{owner_user_id}/{id}/ ; this table
-- indexes them so listing/ownership survives redeploys and horizontal scale.

create table if not exists public.user_projects (
  id text primary key,                                         -- matches PROJECT_DIR slug (e.g. balloon_kitten_1776238704191)
  owner_user_id uuid not null references auth.users(id) on delete cascade,
  owner_email citext not null,
  name text not null,
  description text not null default '',
  status text not null default 'onboarding',                   -- mirrors derive_workflow_status() output
  progress integer not null default 0,
  concept jsonb not null default '{}'::jsonb,                  -- snapshot of onboarding_config.json
  manifest_summary jsonb not null default '{}'::jsonb,         -- small phase summary for listing without reading filesystem
  cover_image_url text,
  storage_prefix text,                                         -- future Storage mirror path: {user_id}/{project_id}
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  last_opened_at timestamptz
);

create index if not exists user_projects_owner_idx
  on public.user_projects (owner_user_id, updated_at desc);

drop trigger if exists user_projects_touch_updated_at on public.user_projects;
create trigger user_projects_touch_updated_at
  before update on public.user_projects
  for each row execute function public.touch_updated_at();

alter table public.user_projects enable row level security;

-- Owners can read/insert/update/delete their own rows. Service-role backend
-- (web_gateway) bypasses RLS by design, but the policies also permit direct
-- client access if we ever expose the table to the browser.
drop policy if exists "users can read their own projects" on public.user_projects;
create policy "users can read their own projects"
  on public.user_projects
  for select
  to authenticated
  using (owner_user_id = auth.uid());

drop policy if exists "users can insert their own projects" on public.user_projects;
create policy "users can insert their own projects"
  on public.user_projects
  for insert
  to authenticated
  with check (owner_user_id = auth.uid());

drop policy if exists "users can update their own projects" on public.user_projects;
create policy "users can update their own projects"
  on public.user_projects
  for update
  to authenticated
  using (owner_user_id = auth.uid())
  with check (owner_user_id = auth.uid());

drop policy if exists "users can delete their own projects" on public.user_projects;
create policy "users can delete their own projects"
  on public.user_projects
  for delete
  to authenticated
  using (owner_user_id = auth.uid());
