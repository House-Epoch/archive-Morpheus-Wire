-- Server-side one-time tokens for promoter-created trial invites.
-- The visible token is returned once by the Admin Console API; only its
-- SHA-256 hash is persisted here. Public redemption marks the row used
-- before the invited user continues through the normal auth/whitelist flow.

create table if not exists public.trial_invite_tokens (
  id uuid primary key default gen_random_uuid(),
  access_grant_id uuid not null references public.access_grants(id) on delete cascade,
  email citext not null,
  token_hash text not null unique,
  created_by_email citext not null,
  expires_at timestamptz not null,
  redeemed_at timestamptz,
  redeemed_by_email citext,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists trial_invite_tokens_email_idx
  on public.trial_invite_tokens (email, created_at desc);

create index if not exists trial_invite_tokens_active_idx
  on public.trial_invite_tokens (expires_at, redeemed_at)
  where redeemed_at is null;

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
          when 'promoter' then 2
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

drop trigger if exists trial_invite_tokens_touch_updated_at on public.trial_invite_tokens;
create trigger trial_invite_tokens_touch_updated_at
before update on public.trial_invite_tokens
for each row execute procedure public.touch_updated_at();

alter table public.trial_invite_tokens enable row level security;

drop policy if exists "admins can read trial invite tokens" on public.trial_invite_tokens;
create policy "admins can read trial invite tokens"
on public.trial_invite_tokens
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));
