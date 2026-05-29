-- User profiles — user-owned profile data separate from access_grants.
--
-- access_grants stores permission/role state controlled by admins; this
-- table stores the user's own profile preferences (display name, social
-- handle, newsletter opt-in, avatar URL). RLS lets each user read and
-- update their own row only; service_role manages everything.
--
-- The avatar storage bucket itself is provisioned in a follow-up
-- migration (PR E); this PR ships the column so the bootstrap payload
-- has somewhere to point once that lands.

create table if not exists public.user_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null default '',
  social_handle text not null default '',
  avatar_url text,
  newsletter_opt_in boolean not null default false,
  data_share_opt_in boolean not null default false,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

drop trigger if exists user_profiles_touch_updated_at on public.user_profiles;
create trigger user_profiles_touch_updated_at
before update on public.user_profiles
for each row execute procedure public.touch_updated_at();

alter table public.user_profiles enable row level security;

drop policy if exists "users can read own profile" on public.user_profiles;
create policy "users can read own profile"
on public.user_profiles
for select
to authenticated
using (user_id = auth.uid());

drop policy if exists "users can insert own profile" on public.user_profiles;
create policy "users can insert own profile"
on public.user_profiles
for insert
to authenticated
with check (user_id = auth.uid());

drop policy if exists "users can update own profile" on public.user_profiles;
create policy "users can update own profile"
on public.user_profiles
for update
to authenticated
using (user_id = auth.uid())
with check (user_id = auth.uid());

drop policy if exists "admins can read profiles" on public.user_profiles;
create policy "admins can read profiles"
on public.user_profiles
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "service role manages profiles" on public.user_profiles;
create policy "service role manages profiles"
on public.user_profiles
for all
to service_role
using (true)
with check (true);
