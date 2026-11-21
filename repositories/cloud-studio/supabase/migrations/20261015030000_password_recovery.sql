-- Password recovery codes for the web home: 8 random digits sent by email, good for 10 minutes and
-- 5 tries. Only a keyed hash of the code is stored. Only the web home server can reach this table.

create table if not exists public.web_home_recovery_codes (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  code_hash text not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  attempts integer not null default 0,
  used_at timestamptz,
  ip_address text
);
create index if not exists web_home_recovery_codes_user_idx on public.web_home_recovery_codes (user_id, created_at desc);

alter table public.web_home_recovery_codes enable row level security;
revoke all on public.web_home_recovery_codes from anon, authenticated;
grant select, insert, update on public.web_home_recovery_codes to service_role;

-- The confirmed account for an email, if there is one.
create or replace function public.web_home_confirmed_user(p_email text)
returns uuid
language sql
stable
security definer
set search_path = ''
as $$
  select id from auth.users
  where lower(email) = lower(trim(p_email)) and email_confirmed_at is not null
  limit 1
$$;

revoke all on function public.web_home_confirmed_user(text) from public, anon, authenticated;
grant execute on function public.web_home_confirmed_user(text) to service_role;
