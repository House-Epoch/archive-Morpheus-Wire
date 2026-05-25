-- Migration: user_consents (2026-05-25)
-- Append-only record of a user's acceptance of versioned legal documents
-- (Terms of Service, Privacy Policy, AI-processing disclosure, ...). One row is
-- written per acceptance event; the gateway reads it to gate sign-up until the
-- current document versions are accepted, and to evidence consent if disputed.
--   user_id          - auth.uid of the accepting user (cascades on account delete)
--   user_email       - email captured at acceptance time (audit convenience)
--   document_type    - slug, e.g. 'terms-of-service' | 'privacy-policy' | 'ai-processing'
--   document_version - version string accepted, e.g. '2026-05-25'
--   accepted_at      - when the user accepted
--   ip_address / user_agent - captured for proof-of-consent

create extension if not exists "pgcrypto";
create extension if not exists "citext";

create table if not exists public.user_consents (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users(id) on delete cascade,
  user_email citext,
  document_type text not null,
  document_version text not null,
  accepted_at timestamptz not null default timezone('utc', now()),
  ip_address text,
  user_agent text,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists user_consents_user_id_idx on public.user_consents (user_id);
create index if not exists user_consents_user_email_idx on public.user_consents (user_email);
create index if not exists user_consents_lookup_idx
  on public.user_consents (user_id, document_type, document_version);

alter table public.user_consents enable row level security;

-- Gateway writes/reads with the service-role key (bypasses RLS). These policies
-- only govern any direct client access: a user may read their own consents, and
-- staff may read all. No client INSERT/UPDATE/DELETE is granted.
do $$
begin
  if not exists (
    select 1 from pg_policies
    where schemaname = 'public' and tablename = 'user_consents'
      and policyname = 'user_consents_self_select'
  ) then
    execute $sql$
      create policy user_consents_self_select on public.user_consents
      for select using (user_id = auth.uid())
    $sql$;
  end if;

  if not exists (
    select 1 from pg_policies
    where schemaname = 'public' and tablename = 'user_consents'
      and policyname = 'user_consents_staff_select'
  ) then
    execute $sql$
      create policy user_consents_staff_select on public.user_consents
      for select using (public.current_app_role() in ('super_admin', 'admin'))
    $sql$;
  end if;
end $$;
