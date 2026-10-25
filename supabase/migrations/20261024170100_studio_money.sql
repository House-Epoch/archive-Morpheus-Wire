-- Morpheus Wire Studio: money and records (dev wallet, prefs, job cost log, model answers, explore and image records).
-- Every table is owner-scoped: user_id text is the Studio person id.
--   studio_wallets           one row per person: balance_c and held_c in hundredths of a credit (held_c <= balance_c)
--   studio_wallet_entries    the append-only ledger (seed, hold, debit, release); seq is per person, from 1
--   studio_wallet_holds      one row per hold; status open -> closed exactly once (settle or release)
--   studio_wallet_requests   each time a person asked for credits
--   studio_prefs             use_subscription and payer per person
--   studio_costs             job cost log; entry holds the rest of the row as jsonb
--   studio_answers           raw model answers; user_id is 'unattributed' when the call carries no person
--   studio_explore_usage     one row per explore image made (the daily cap counts these)
--   studio_explore_images    explore PNG bytes
--   studio_image_jobs        image job records (record as jsonb)
--   studio_image_files       image bytes, one per finished job
-- The wallet changes only through the studio_wallet_* functions. Each runs as one transaction and locks the person's
-- wallet row first, so two requests for one person cannot overspend. The functions are SECURITY INVOKER and are granted
-- to service_role only.
-- Only the Studio server (service role) reaches these tables: row-level security is on with no policies, and anon and
-- authenticated hold no grants.

create table if not exists public.studio_wallets (
  user_id text primary key,
  balance_c bigint not null default 0,
  held_c bigint not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint studio_wallets_held_range check (held_c >= 0 and held_c <= balance_c)
);

create table if not exists public.studio_wallet_entries (
  id bigint generated always as identity primary key,
  user_id text not null,
  seq integer not null,
  type text not null check (type in ('seed', 'hold', 'debit', 'release')),
  amount_c bigint not null check (amount_c >= 0),
  hold_id text,
  ref text,
  at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint studio_wallet_entries_user_seq_key unique (user_id, seq)
);
create index if not exists studio_wallet_entries_seed_ref_idx on public.studio_wallet_entries (user_id, ref) where type = 'seed';

create table if not exists public.studio_wallet_holds (
  hold_id text primary key,
  user_id text not null,
  amount_c bigint not null check (amount_c > 0),
  status text not null default 'open' check (status in ('open', 'closed')),
  ref text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_wallet_holds_user_status_idx on public.studio_wallet_holds (user_id, status);

create table if not exists public.studio_wallet_requests (
  id bigint generated always as identity primary key,
  user_id text not null,
  at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_wallet_requests_user_at_idx on public.studio_wallet_requests (user_id, at desc);

create table if not exists public.studio_prefs (
  user_id text primary key,
  use_subscription boolean not null default false,
  payer text not null default 'wallet' check (payer in ('wallet', 'higgsfield', 'runway')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.studio_costs (
  id bigint generated always as identity primary key,
  user_id text not null,
  kind text not null,
  project_id text,
  at timestamptz not null default now(),
  entry jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_costs_user_at_idx on public.studio_costs (user_id, at desc);

create table if not exists public.studio_answers (
  id bigint generated always as identity primary key,
  user_id text not null default 'unattributed',
  at timestamptz not null default now(),
  stage text,
  api text,
  model text,
  response_id text,
  text text,
  calls jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_answers_user_at_idx on public.studio_answers (user_id, at desc);

create table if not exists public.studio_explore_usage (
  id bigint generated always as identity primary key,
  user_id text not null,
  project_id text not null,
  image_id text not null check (image_id ~ '^ex_[0-9a-f]{12}$'),
  output_tokens integer,
  usd numeric(12, 6),
  at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_explore_usage_user_at_idx on public.studio_explore_usage (user_id, at desc);

create table if not exists public.studio_explore_images (
  image_id text primary key check (image_id ~ '^ex_[0-9a-f]{12}$'),
  user_id text not null,
  content_type text not null default 'image/png',
  data bytea not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.studio_image_jobs (
  image_id text primary key check (image_id ~ '^img_[0-9a-f]{32}$'),
  user_id text not null,
  project_id text not null,
  status text not null,
  record jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_image_jobs_user_created_idx on public.studio_image_jobs (user_id, created_at desc);

create table if not exists public.studio_image_files (
  image_id text primary key references public.studio_image_jobs (image_id) on delete cascade,
  user_id text not null,
  file_name text not null,
  content_type text not null,
  data bytea not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Row-level security on, no policies: the service role bypasses RLS; no other role can reach these rows.
alter table public.studio_wallets enable row level security;
alter table public.studio_wallet_entries enable row level security;
alter table public.studio_wallet_holds enable row level security;
alter table public.studio_wallet_requests enable row level security;
alter table public.studio_prefs enable row level security;
alter table public.studio_costs enable row level security;
alter table public.studio_answers enable row level security;
alter table public.studio_explore_usage enable row level security;
alter table public.studio_explore_images enable row level security;
alter table public.studio_image_jobs enable row level security;
alter table public.studio_image_files enable row level security;

revoke all on public.studio_wallets, public.studio_wallet_entries, public.studio_wallet_holds, public.studio_wallet_requests,
  public.studio_prefs, public.studio_costs, public.studio_answers, public.studio_explore_usage, public.studio_explore_images,
  public.studio_image_jobs, public.studio_image_files from anon, authenticated;

grant select, insert, update on public.studio_wallets, public.studio_wallet_entries, public.studio_wallet_holds,
  public.studio_wallet_requests, public.studio_prefs, public.studio_costs, public.studio_answers, public.studio_explore_usage,
  public.studio_explore_images, public.studio_image_jobs, public.studio_image_files to service_role;

grant usage on sequence public.studio_wallet_entries_id_seq, public.studio_wallet_requests_id_seq,
  public.studio_costs_id_seq, public.studio_answers_id_seq, public.studio_explore_usage_id_seq to service_role;

-- Seed test credits for a person (amount_c > 0). Returns the new ledger row.
create or replace function public.studio_wallet_seed(p_user text, p_amount_c bigint, p_ref text)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_at timestamptz := now();
  v_seq integer;
begin
  insert into public.studio_wallets (user_id) values (p_user) on conflict (user_id) do nothing;
  update public.studio_wallets set balance_c = balance_c + p_amount_c, updated_at = v_at where user_id = p_user;
  select coalesce(max(seq), 0) + 1 into v_seq from public.studio_wallet_entries where user_id = p_user;
  insert into public.studio_wallet_entries (user_id, seq, type, amount_c, ref, at, updated_at)
    values (p_user, v_seq, 'seed', p_amount_c, p_ref, v_at, v_at);
  return jsonb_build_object('seq', v_seq, 'at', v_at, 'amount_c', p_amount_c, 'ref', p_ref);
end;
$$;

-- Holds p_amount_c for an image. The conditional update is the whole check: it changes the row only when the
-- available amount (balance_c - held_c) covers the hold. Returns null when it does not (the caller answers 402).
create or replace function public.studio_wallet_hold(p_user text, p_hold_id text, p_amount_c bigint, p_ref text)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_at timestamptz := now();
  v_seq integer;
begin
  insert into public.studio_wallets (user_id) values (p_user) on conflict (user_id) do nothing;
  update public.studio_wallets set held_c = held_c + p_amount_c, updated_at = v_at
    where user_id = p_user and balance_c - held_c >= p_amount_c;
  if not found then
    return null;
  end if;
  insert into public.studio_wallet_holds (hold_id, user_id, amount_c, status, ref, created_at, updated_at)
    values (p_hold_id, p_user, p_amount_c, 'open', p_ref, v_at, v_at);
  select coalesce(max(seq), 0) + 1 into v_seq from public.studio_wallet_entries where user_id = p_user;
  insert into public.studio_wallet_entries (user_id, seq, type, amount_c, hold_id, ref, at, updated_at)
    values (p_user, v_seq, 'hold', p_amount_c, p_hold_id, p_ref, v_at, v_at);
  return jsonb_build_object('hold_id', p_hold_id, 'amount_c', p_amount_c, 'seq', v_seq);
end;
$$;

-- Closes an open hold: debits p_actual_c (0 to the hold amount) and returns the rest. Returns null when the hold is not
-- open for this person. Raises invalid_amount when p_actual_c is outside 0..hold amount (the whole call is rolled back).
create or replace function public.studio_wallet_settle(p_user text, p_hold_id text, p_actual_c bigint)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_at timestamptz := now();
  v_held bigint;
  v_back bigint;
  v_seq integer;
begin
  update public.studio_wallet_holds set status = 'closed', updated_at = v_at
    where hold_id = p_hold_id and user_id = p_user and status = 'open'
    returning amount_c into v_held;
  if not found then
    return null;
  end if;
  if p_actual_c < 0 or p_actual_c > v_held then
    raise exception 'invalid_amount';
  end if;
  v_back := v_held - p_actual_c;
  update public.studio_wallets set balance_c = balance_c - p_actual_c, held_c = held_c - v_held, updated_at = v_at
    where user_id = p_user;
  if p_actual_c > 0 then
    select coalesce(max(seq), 0) + 1 into v_seq from public.studio_wallet_entries where user_id = p_user;
    insert into public.studio_wallet_entries (user_id, seq, type, amount_c, hold_id, at, updated_at)
      values (p_user, v_seq, 'debit', p_actual_c, p_hold_id, v_at, v_at);
  end if;
  if v_back > 0 then
    select coalesce(max(seq), 0) + 1 into v_seq from public.studio_wallet_entries where user_id = p_user;
    insert into public.studio_wallet_entries (user_id, seq, type, amount_c, hold_id, at, updated_at)
      values (p_user, v_seq, 'release', v_back, p_hold_id, v_at, v_at);
  end if;
  return jsonb_build_object('debited_c', p_actual_c, 'returned_c', v_back);
end;
$$;

-- Returns the whole hold. Returns null when the hold is not open for this person.
create or replace function public.studio_wallet_release(p_user text, p_hold_id text)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_at timestamptz := now();
  v_held bigint;
  v_seq integer;
begin
  update public.studio_wallet_holds set status = 'closed', updated_at = v_at
    where hold_id = p_hold_id and user_id = p_user and status = 'open'
    returning amount_c into v_held;
  if not found then
    return null;
  end if;
  update public.studio_wallets set held_c = held_c - v_held, updated_at = v_at where user_id = p_user;
  select coalesce(max(seq), 0) + 1 into v_seq from public.studio_wallet_entries where user_id = p_user;
  insert into public.studio_wallet_entries (user_id, seq, type, amount_c, hold_id, at, updated_at)
    values (p_user, v_seq, 'release', v_held, p_hold_id, v_at, v_at);
  return jsonb_build_object('returned_c', v_held);
end;
$$;

revoke all on function public.studio_wallet_seed(text, bigint, text) from public, anon, authenticated;
revoke all on function public.studio_wallet_hold(text, text, bigint, text) from public, anon, authenticated;
revoke all on function public.studio_wallet_settle(text, text, bigint) from public, anon, authenticated;
revoke all on function public.studio_wallet_release(text, text) from public, anon, authenticated;
grant execute on function public.studio_wallet_seed(text, bigint, text) to service_role;
grant execute on function public.studio_wallet_hold(text, text, bigint, text) to service_role;
grant execute on function public.studio_wallet_settle(text, text, bigint) to service_role;
grant execute on function public.studio_wallet_release(text, text) to service_role;
