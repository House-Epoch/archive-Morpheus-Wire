create extension if not exists citext;
create extension if not exists pgcrypto;

do $$
begin
  if not exists (
    select 1
    from pg_type t
    join pg_namespace n on n.oid = t.typnamespace
    where n.nspname = 'public'
      and t.typname = 'app_role'
  ) then
    create type public.app_role as enum ('super_admin', 'admin', 'promoter', 'premium', 'basic', 'member', 'beta_user', 'trial');
  end if;
end $$;

create or replace function public.touch_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = timezone('utc', now());
  return new;
end;
$$;

create table if not exists public.access_grants (
  id uuid primary key default gen_random_uuid(),
  email citext not null,
  role public.app_role not null,
  permissions text[] not null default array[]::text[],
  expires_at timestamptz,
  granted_by_email citext not null,
  note text,
  revoked_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create unique index if not exists access_grants_email_role_idx
  on public.access_grants (email, role);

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

create table if not exists public.projects (
  id uuid primary key default gen_random_uuid(),
  slug text not null unique,
  title text not null,
  tagline text,
  summary text,
  cover_path text,
  owner_email citext,
  project_kind text not null default 'standard',
  demo_token text,
  featured_rank integer not null default 100,
  status text not null default 'active',
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.project_assets (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  storage_path text not null,
  asset_kind text not null default 'cover',
  aspect_ratio text,
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.contact_requests (
  id uuid primary key default gen_random_uuid(),
  requester_email citext not null,
  name text not null,
  company text,
  message text not null,
  viewer_role text,
  status text not null default 'new',
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.beta_signups (
  id uuid primary key default gen_random_uuid(),
  requester_email citext not null,
  name text not null,
  company text,
  interest text not null,
  source_role text,
  status text not null default 'new',
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.job_queue (
  id uuid primary key default gen_random_uuid(),
  job_type text not null,
  job_group text,
  source_table text,
  source_id uuid,
  status text not null default 'queued',
  payload jsonb not null default '{}'::jsonb,
  result jsonb,
  priority integer not null default 100,
  attempts integer not null default 0,
  max_attempts integer not null default 3,
  run_after timestamptz not null default timezone('utc', now()),
  locked_by text,
  locked_at timestamptz,
  last_error text,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  finished_at timestamptz
);

create index if not exists job_queue_status_run_after_idx
  on public.job_queue (status, run_after, priority, created_at);

create index if not exists job_queue_source_idx
  on public.job_queue (source_table, source_id);

create table if not exists public.api_rate_limits (
  scope text not null,
  identifier text not null,
  window_started_at timestamptz not null,
  request_count integer not null default 0,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  primary key (scope, identifier, window_started_at)
);

create table if not exists public.user_feature_guides (
  id uuid primary key default gen_random_uuid(),
  email citext not null,
  guide_key text not null,
  completed_at timestamptz not null default timezone('utc', now()),
  created_at timestamptz not null default timezone('utc', now())
);

drop trigger if exists access_grants_touch_updated_at on public.access_grants;
create trigger access_grants_touch_updated_at
before update on public.access_grants
for each row execute procedure public.touch_updated_at();

drop trigger if exists trial_invite_tokens_touch_updated_at on public.trial_invite_tokens;
create trigger trial_invite_tokens_touch_updated_at
before update on public.trial_invite_tokens
for each row execute procedure public.touch_updated_at();

drop trigger if exists projects_touch_updated_at on public.projects;
create trigger projects_touch_updated_at
before update on public.projects
for each row execute procedure public.touch_updated_at();

drop trigger if exists job_queue_touch_updated_at on public.job_queue;
create trigger job_queue_touch_updated_at
before update on public.job_queue
for each row execute procedure public.touch_updated_at();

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

create or replace function public.consume_rate_limit(
  p_scope text,
  p_identifier text,
  p_limit integer,
  p_window_seconds integer
)
returns table (
  allowed boolean,
  limit_count integer,
  remaining integer,
  reset_at timestamptz,
  current_count integer
)
language plpgsql
as $$
declare
  v_window_started timestamptz;
  v_reset_at timestamptz;
  v_count integer;
begin
  if p_limit <= 0 then
    raise exception 'p_limit must be greater than zero';
  end if;

  if p_window_seconds <= 0 then
    raise exception 'p_window_seconds must be greater than zero';
  end if;

  v_window_started :=
    to_timestamp(
      floor(extract(epoch from timezone('utc', now())) / p_window_seconds) * p_window_seconds
    );

  insert into public.api_rate_limits (scope, identifier, window_started_at, request_count)
  values (p_scope, p_identifier, v_window_started, 1)
  on conflict (scope, identifier, window_started_at)
  do update
    set request_count = public.api_rate_limits.request_count + 1,
        updated_at = timezone('utc', now())
  returning request_count into v_count;

  v_reset_at := v_window_started + make_interval(secs => p_window_seconds);

  return query
  select
    v_count <= p_limit,
    p_limit,
    greatest(p_limit - v_count, 0),
    v_reset_at,
    v_count;
end;
$$;

alter function public.consume_rate_limit(text, text, integer, integer)
  set search_path = public;

create or replace function public.requeue_stale_job_queue(p_stale_seconds integer default 600)
returns integer
language plpgsql
as $$
declare
  v_requeued integer;
begin
  with updated as (
    update public.job_queue
    set
      status = case when attempts >= max_attempts then 'failed' else 'queued' end,
      locked_by = null,
      locked_at = null,
      last_error = coalesce(last_error, 'Processing lease expired before completion.'),
      finished_at = case when attempts >= max_attempts then timezone('utc', now()) else finished_at end,
      run_after = case when attempts >= max_attempts then run_after else timezone('utc', now()) end
    where status = 'processing'
      and locked_at is not null
      and locked_at < timezone('utc', now()) - make_interval(secs => p_stale_seconds)
    returning 1
  )
  select count(*) into v_requeued from updated;

  return coalesce(v_requeued, 0);
end;
$$;

create or replace function public.claim_job_queue(
  p_worker_id text,
  p_limit integer default 10,
  p_job_types text[] default null
)
returns setof public.job_queue
language plpgsql
as $$
begin
  return query
  with candidates as (
    select jq.id
    from public.job_queue jq
    where jq.status = 'queued'
      and jq.run_after <= timezone('utc', now())
      and jq.attempts < jq.max_attempts
      and (
        p_job_types is null
        or cardinality(p_job_types) = 0
        or jq.job_type = any(p_job_types)
      )
    order by jq.priority asc, jq.created_at asc
    limit greatest(p_limit, 1)
    for update skip locked
  )
  update public.job_queue jq
  set
    status = 'processing',
    attempts = jq.attempts + 1,
    locked_by = p_worker_id,
    locked_at = timezone('utc', now())
  from candidates
  where jq.id = candidates.id
  returning jq.*;
end;
$$;

alter table public.access_grants enable row level security;
alter table public.trial_invite_tokens enable row level security;
alter table public.projects enable row level security;
alter table public.project_assets enable row level security;
alter table public.contact_requests enable row level security;
alter table public.beta_signups enable row level security;
alter table public.job_queue enable row level security;
alter table public.api_rate_limits enable row level security;
alter table public.user_feature_guides enable row level security;

revoke all on table public.api_rate_limits from anon, authenticated;
revoke execute on function public.consume_rate_limit(text, text, integer, integer) from anon, authenticated;

drop policy if exists "admins can read all grants" on public.access_grants;
create policy "admins can read all grants"
on public.access_grants
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "users can read their own grants" on public.access_grants;
create policy "users can read their own grants"
on public.access_grants
for select
to authenticated
using (email = auth.email());

drop policy if exists "admins can read trial invite tokens" on public.trial_invite_tokens;
create policy "admins can read trial invite tokens"
on public.trial_invite_tokens
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "approved users can read projects" on public.projects;
create policy "approved users can read projects"
on public.projects
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin', 'premium', 'basic', 'member', 'beta_user', 'trial'));

drop policy if exists "approved users can read project assets" on public.project_assets;
create policy "approved users can read project assets"
on public.project_assets
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin', 'premium', 'basic', 'member', 'beta_user', 'trial'));

drop policy if exists "admins can read contact requests" on public.contact_requests;
create policy "admins can read contact requests"
on public.contact_requests
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can read beta signups" on public.beta_signups;
create policy "admins can read beta signups"
on public.beta_signups
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can read jobs" on public.job_queue;
create policy "admins can read jobs"
on public.job_queue
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "signed-in users can create contact requests" on public.contact_requests;
create policy "signed-in users can create contact requests"
on public.contact_requests
for insert
to authenticated
with check (requester_email = auth.email());

drop policy if exists "signed-in users can create beta signups" on public.beta_signups;
create policy "signed-in users can create beta signups"
on public.beta_signups
for insert
to authenticated
with check (requester_email = auth.email());

drop policy if exists "users can read their own feature guide" on public.user_feature_guides;
create policy "users can read their own feature guide"
on public.user_feature_guides
for select
to authenticated
using (email = auth.email());

drop policy if exists "users can upsert their own feature guide" on public.user_feature_guides;
create policy "users can upsert their own feature guide"
on public.user_feature_guides
for insert
to authenticated
with check (email = auth.email());

insert into storage.buckets (id, name, public)
values ('project-assets', 'project-assets', false)
on conflict (id) do nothing;

drop policy if exists "approved users can read project assets bucket" on storage.objects;
create policy "approved users can read project assets bucket"
on storage.objects
for select
to authenticated
using (
  bucket_id = 'project-assets'
  and public.current_app_role() in ('super_admin', 'admin', 'premium', 'basic', 'member', 'beta_user', 'trial')
);

drop policy if exists "admins can upload project assets bucket" on storage.objects;
create policy "admins can upload project assets bucket"
on storage.objects
for insert
to authenticated
with check (
  bucket_id = 'project-assets'
  and public.current_app_role() in ('super_admin', 'admin')
);

drop policy if exists "admins can update project assets bucket" on storage.objects;
create policy "admins can update project assets bucket"
on storage.objects
for update
to authenticated
using (
  bucket_id = 'project-assets'
  and public.current_app_role() in ('super_admin', 'admin')
);

insert into public.access_grants (
  email,
  role,
  permissions,
  expires_at,
  granted_by_email,
  note,
  revoked_at
)
values (
  'earljarred@gmail.com',
  'admin',
  array[
    'view_directory',
    'view_beta_news',
    'manage_members',
    'front_house',
    'manage_projects',
    'review_requests',
    'advertising_trials'
  ],
  null,
  'system@morpheuswire.local',
  'direct grant via admin',
  null
)
on conflict (email, role) do update
set
  permissions = excluded.permissions,
  expires_at = excluded.expires_at,
  granted_by_email = excluded.granted_by_email,
  note = excluded.note,
  revoked_at = null,
  updated_at = timezone('utc', now());
