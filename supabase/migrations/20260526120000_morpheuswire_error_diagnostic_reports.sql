-- Shareable, signed-token diagnostic reports for pipeline errors.
--
-- Staff generate a link from the Admin Console error panel; the visible token
-- is returned once and only its SHA-256 hash is persisted here. The public
-- (unauthenticated) endpoint renders the stored `context` snapshot so an
-- external AI agent can fetch a clean diagnostic report without logging in.
-- Links carry an expiry (default 7 days) and can be revoked.

create table if not exists public.morpheuswire_error_diagnostic_reports (
  id uuid primary key default gen_random_uuid(),
  team_id text not null,
  error_signature text not null,
  source_event_id uuid,
  token_hash text not null unique,
  status text not null default 'open' check (status in ('open', 'revoked')),
  title text,
  failure_cause text,
  occurrence_count integer not null default 0,
  first_seen timestamptz,
  last_seen timestamptz,
  project_ids text[] not null default '{}',
  affected_phases text[] not null default '{}',
  context jsonb not null default '{}'::jsonb,
  created_by text,
  expires_at timestamptz not null,
  view_count integer not null default 0,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists morpheuswire_error_diagnostic_reports_team_idx
  on public.morpheuswire_error_diagnostic_reports (team_id, created_at desc);

create index if not exists morpheuswire_error_diagnostic_reports_signature_idx
  on public.morpheuswire_error_diagnostic_reports (error_signature)
  where status = 'open';

alter table public.morpheuswire_error_diagnostic_reports enable row level security;

-- The gateway reads/writes these rows with the service-role key (which bypasses
-- RLS), both for admin generation and for the public token fetch. This policy
-- only grants authenticated admins read access for any future direct queries.
drop policy if exists "admins can read diagnostic reports"
  on public.morpheuswire_error_diagnostic_reports;
create policy "admins can read diagnostic reports"
on public.morpheuswire_error_diagnostic_reports
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));
