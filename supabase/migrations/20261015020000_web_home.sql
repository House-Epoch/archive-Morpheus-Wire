-- Morpheus Wire web home: the beta terms, who accepted them, and downloads.
--   beta_terms              every version of the terms, word for word, with its SHA-256
--   beta_terms_acceptances  who accepted which version, when, from which address and browser;
--                           append-only (triggers refuse edits and deletes)
--   beta_downloads          each download link handed out
-- Only the web home server reads and writes these (service role). Browsers never reach the tables:
-- row-level security is on with no policies, and anon/authenticated hold no grants.

create table if not exists public.beta_terms (
  version text primary key,
  title text not null,
  body text not null,           -- exactly as shown: one clause per line
  sha256 text not null,         -- of body, so an acceptance names the exact words
  published_at timestamptz not null default now()
);

create table if not exists public.beta_terms_acceptances (
  id bigint generated always as identity primary key,
  user_id uuid not null,        -- auth.users id; no foreign key, so the record outlives the account
  email text not null,
  terms_version text not null references public.beta_terms (version),
  terms_sha256 text not null,
  accepted_at timestamptz not null default now(),
  ip_address text,
  user_agent text
);
create index if not exists beta_terms_acceptances_user_idx on public.beta_terms_acceptances (user_id, accepted_at desc);

create table if not exists public.beta_downloads (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  version text not null,
  downloaded_at timestamptz not null default now(),
  ip_address text
);
create index if not exists beta_downloads_user_idx on public.beta_downloads (user_id, downloaded_at desc);

-- Permanent records.
create or replace function public.refuse_change()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  raise exception '% is a permanent record.', tg_table_name using errcode = '42501';
end;
$$;

drop trigger if exists beta_terms_no_update on public.beta_terms;
create trigger beta_terms_no_update before update or delete on public.beta_terms
  for each row execute function public.refuse_change();
drop trigger if exists beta_terms_acceptances_no_change on public.beta_terms_acceptances;
create trigger beta_terms_acceptances_no_change before update or delete on public.beta_terms_acceptances
  for each row execute function public.refuse_change();

-- Locked to the server.
alter table public.beta_terms enable row level security;
alter table public.beta_terms_acceptances enable row level security;
alter table public.beta_downloads enable row level security;
revoke all on public.beta_terms, public.beta_terms_acceptances, public.beta_downloads from anon, authenticated;
grant select, insert on public.beta_terms, public.beta_terms_acceptances, public.beta_downloads to service_role;

-- Does an account exist for this email? (Chooses "sign in" or "make an account" on the page.)
create or replace function public.web_home_account_status(p_email text)
returns text
language sql
stable
security definer
set search_path = ''
as $$
  select case
    when u.id is null then 'none'
    when u.email_confirmed_at is null then 'unconfirmed'
    else 'confirmed'
  end
  from (select 1) as one
  left join auth.users u on lower(u.email) = lower(trim(p_email))
  limit 1
$$;

-- The number of accounts, for the team console.
create or replace function public.web_home_user_count()
returns bigint
language sql
stable
security definer
set search_path = ''
as $$
  select count(*) from auth.users
$$;

revoke all on function public.web_home_account_status(text) from public, anon, authenticated;
revoke all on function public.web_home_user_count() from public, anon, authenticated;
revoke all on function public.refuse_change() from public, anon, authenticated;
grant execute on function public.web_home_account_status(text) to service_role;
grant execute on function public.web_home_user_count() to service_role;
