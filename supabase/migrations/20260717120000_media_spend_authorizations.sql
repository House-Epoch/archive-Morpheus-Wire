-- Immutable, service-owned audit records for paid media provider authorization.

create table if not exists public.morpheuswire_media_spend_authorizations (
  id uuid primary key,
  project_id text not null,
  stage text not null check (stage in ('references', 'frames', 'clips')),
  plan_hash text not null check (plan_hash ~ '^[a-f0-9]{64}$'),
  authoring_hash text not null check (authoring_hash ~ '^[a-f0-9]{64}$'),
  actor_id uuid not null references auth.users(id) on delete restrict,
  currency text not null default 'USD' check (currency = 'USD'),
  authorized_max_usd numeric(12, 6) not null check (authorized_max_usd > 0),
  estimated_max_usd numeric(12, 6) not null check (estimated_max_usd > 0),
  reserved_usd numeric(12, 6) not null check (reserved_usd > 0),
  idempotency_key text not null check (
    length(btrim(idempotency_key)) between 1 and 200
    and idempotency_key = btrim(idempotency_key)
  ),
  status text not null default 'authorized' check (status in ('authorized', 'consumed', 'revoked')),
  authorized_at timestamptz not null default timezone('utc', now()),
  created_at timestamptz not null default timezone('utc', now()),
  unique (project_id, stage, plan_hash),
  unique (project_id, idempotency_key),
  check (authorized_max_usd >= estimated_max_usd),
  check (reserved_usd <= authorized_max_usd)
);

create index if not exists idx_mw_media_spend_project_authorized
  on public.morpheuswire_media_spend_authorizations(project_id, authorized_at desc);

alter table public.morpheuswire_media_spend_authorizations enable row level security;

drop policy if exists mw_media_spend_service_role_all
  on public.morpheuswire_media_spend_authorizations;
create policy mw_media_spend_service_role_all
  on public.morpheuswire_media_spend_authorizations for all to service_role
  using (true) with check (true);

revoke all on public.morpheuswire_media_spend_authorizations from anon, authenticated;
grant select, insert, update on public.morpheuswire_media_spend_authorizations to service_role;
