-- Supabase Advisor: rls_disabled_in_public on public.api_rate_limits.
-- This table is an internal backing store for consume_rate_limit and should
-- never be directly readable or writable through PostgREST client roles.

alter table public.api_rate_limits enable row level security;

revoke all on table public.api_rate_limits from anon, authenticated;
revoke execute on function public.consume_rate_limit(text, text, integer, integer) from anon, authenticated;

alter function public.consume_rate_limit(text, text, integer, integer)
  set search_path = public;

comment on table public.api_rate_limits is
  'Internal rate-limit counter store. RLS enabled; service-role/backend access only.';
