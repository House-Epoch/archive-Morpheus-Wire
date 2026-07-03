-- Observer share links for workspace projects.
--
-- A project owner mints a view-only link from the studio; the visible token is
-- returned once and only its SHA-256 hash is persisted here. The public
-- (unauthenticated) /share/projects/{token} endpoints resolve the token to the
-- owner's project and grant strictly read-only ("observer") access through the
-- gateway runtime proxy. Links can be revoked at any time and may carry an
-- optional expiry.

create table if not exists public.morpheuswire_project_share_links (
  id uuid primary key default gen_random_uuid(),
  project_id text not null references public.user_projects (id) on delete cascade,
  owner_user_id uuid not null references auth.users (id) on delete cascade,
  token_hash text not null unique,
  status text not null default 'active' check (status in ('active', 'revoked')),
  view_count integer not null default 0,
  last_viewed_at timestamptz,
  expires_at timestamptz,
  revoked_at timestamptz,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists morpheuswire_project_share_links_project_idx
  on public.morpheuswire_project_share_links (project_id, created_at desc);

create index if not exists morpheuswire_project_share_links_owner_idx
  on public.morpheuswire_project_share_links (owner_user_id, created_at desc);

alter table public.morpheuswire_project_share_links enable row level security;

-- The gateway reads/writes these rows with the service-role key (which
-- bypasses RLS), both for owner management and for the public token fetch.
-- This policy only grants owners read access for any future direct queries.
drop policy if exists "owners can read their share links"
  on public.morpheuswire_project_share_links;
create policy "owners can read their share links"
on public.morpheuswire_project_share_links
for select
to authenticated
using (owner_user_id = auth.uid());
