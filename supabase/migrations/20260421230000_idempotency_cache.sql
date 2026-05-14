-- OBJ-018: Idempotency-Key middleware backing store.
--
-- Clients send POST/PUT/PATCH/DELETE mutations with a stable
-- `Idempotency-Key` header (UUIDv4 per logical operation, reused on
-- retry). The gateway hashes (user_id, method, path, key) and caches
-- the response here for 24h so replayed requests short-circuit to
-- the stored response instead of re-executing the handler.
--
-- See docs/AGENT_READ_HERE_FIRST/CONCURRENCY_ROADMAP.md (OBJ-018) for the
-- full design rationale and integration points.

create table if not exists public.idempotency_cache (
  cache_key text primary key,
  user_id uuid,
  method text not null,
  path text not null,
  -- 'pending' while the handler is executing; flipped to 'complete'
  -- when the response is written. A duplicate arriving during the
  -- window sees 'pending' and gets 409 Conflict + Retry-After.
  state text not null check (state in ('pending', 'complete')) default 'pending',
  response_status integer,
  response_headers jsonb,
  response_body text,
  created_at timestamptz not null default now(),
  -- Expire 24h after the request was received. A periodic cleanup is
  -- cheap because the primary key is a hash — the partial index below
  -- keeps lookups fast even with stale rows lying around.
  expires_at timestamptz not null default now() + interval '24 hours'
);

create index if not exists idx_idempotency_cache_expires
  on public.idempotency_cache (expires_at);
create index if not exists idx_idempotency_cache_user
  on public.idempotency_cache (user_id)
  where user_id is not null;

-- Service-role only: this table should never be read client-side.
alter table public.idempotency_cache enable row level security;

-- Deny-all policy: no RLS rule allows SELECT/INSERT/UPDATE/DELETE
-- from an authenticated or anon role. Only the service role (used by
-- the gateway) can touch this table.
-- (Supabase's service_role bypasses RLS by default — no policies
-- needed. We still enable RLS so a leaked anon key can't read
-- cached response bodies that may include user data.)

-- Helper to prune expired rows. Safe to call anytime; returns the
-- number of rows deleted. The gateway calls this from a startup hook
-- and after every 500 writes as a cheap GC.
create or replace function public.prune_idempotency_cache()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  deleted_count integer;
begin
  delete from public.idempotency_cache
  where expires_at < now();
  get diagnostics deleted_count = row_count;
  return deleted_count;
end;
$$;

grant execute on function public.prune_idempotency_cache() to service_role;

comment on table public.idempotency_cache is
  'OBJ-018 / CONCURRENCY_ROADMAP.md. Backs Idempotency-Key middleware in web_gateway. 24h TTL.';
