-- User-controlled beta improvement capture.
--
-- Operational API logs remain content-free. Exact provider inputs/outputs are
-- isolated in a service-role-only table and may be written only while the
-- owning user has both a current opt-in event and an active beta_user grant.

create table if not exists public.morpheuswire_improvement_consent_events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  enabled boolean not null,
  policy_version text not null,
  source text not null check (source in ('beta_onboarding', 'profile', 'admin_suppression')),
  actor_user_id uuid references auth.users(id) on delete set null,
  request_id text,
  ip_address text,
  user_agent text,
  occurred_at timestamptz not null default timezone('utc', now()),
  created_at timestamptz not null default timezone('utc', now())
);

create unique index if not exists idx_mw_improvement_consent_user_request
  on public.morpheuswire_improvement_consent_events(user_id, request_id)
  where request_id is not null;

create index if not exists idx_mw_improvement_consent_latest
  on public.morpheuswire_improvement_consent_events(user_id, occurred_at desc, created_at desc);

alter table public.morpheuswire_improvement_consent_events enable row level security;

drop policy if exists mw_improvement_consent_own_select
  on public.morpheuswire_improvement_consent_events;
create policy mw_improvement_consent_own_select
  on public.morpheuswire_improvement_consent_events
  for select
  to authenticated
  using (user_id = auth.uid());

drop policy if exists mw_improvement_consent_service_role_all
  on public.morpheuswire_improvement_consent_events;
create policy mw_improvement_consent_service_role_all
  on public.morpheuswire_improvement_consent_events
  for all
  to service_role
  using (true)
  with check (true);

create table if not exists public.morpheuswire_improvement_samples (
  id uuid primary key default gen_random_uuid(),
  consent_event_id uuid not null references public.morpheuswire_improvement_consent_events(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  project_id text,
  execution_id text,
  stage_key text,
  work_item_id text,
  attempt_id text,
  provider_request_id text,
  provider text not null,
  model text,
  api_name text,
  request_payload jsonb,
  response_payload jsonb,
  prompt_text text,
  input_assets jsonb,
  content_hashes jsonb not null default '{}'::jsonb,
  captured_at timestamptz not null default timezone('utc', now()),
  expires_at timestamptz not null default (timezone('utc', now()) + interval '7 days'),
  deleted_at timestamptz
);

create index if not exists idx_mw_improvement_samples_expiry
  on public.morpheuswire_improvement_samples(expires_at)
  where deleted_at is null;

create index if not exists idx_mw_improvement_samples_run_stage
  on public.morpheuswire_improvement_samples(execution_id, stage_key, captured_at desc);

create index if not exists idx_mw_improvement_samples_user
  on public.morpheuswire_improvement_samples(user_id, captured_at desc);

alter table public.morpheuswire_improvement_samples enable row level security;

drop policy if exists mw_improvement_samples_service_role_all
  on public.morpheuswire_improvement_samples;
create policy mw_improvement_samples_service_role_all
  on public.morpheuswire_improvement_samples
  for all
  to service_role
  using (true)
  with check (true);

revoke all on table public.morpheuswire_improvement_samples from public, anon, authenticated;
grant all on table public.morpheuswire_improvement_samples to service_role;

-- Consent changes and sample writes serialize on the owning auth.users row.
-- Without this boundary an opt-out could mark existing rows deleted while a
-- concurrent request that saw the older opt-in inserted a new sample just
-- afterward. The RPC also gives Idempotency-Key one atomic meaning.
create or replace function public.morpheuswire_set_improvement_consent(
  p_user_id uuid,
  p_enabled boolean,
  p_policy_version text,
  p_source text,
  p_actor_user_id uuid,
  p_request_id text,
  p_ip_address text default null,
  p_user_agent text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, auth
as $$
declare
  consent_row public.morpheuswire_improvement_consent_events%rowtype;
begin
  if p_user_id is null
     or p_enabled is null
     or nullif(btrim(p_policy_version), '') is null
     or nullif(btrim(p_request_id), '') is null
     or p_source not in ('beta_onboarding', 'profile', 'admin_suppression') then
    raise exception 'invalid_improvement_consent_request' using errcode = '22023';
  end if;

  -- The same row is locked by morpheuswire_record_improvement_sample.
  perform 1 from auth.users where id = p_user_id for update;
  if not found then
    raise exception 'improvement_consent_user_missing' using errcode = 'P0002';
  end if;

  if p_enabled and not exists (
    select 1
    from auth.users u
    join public.access_grants g on lower(g.email::text) = lower(u.email::text)
    where u.id = p_user_id
      and g.role::text = 'beta_user'
      and g.revoked_at is null
      and (g.expires_at is null or g.expires_at > timezone('utc', now()))
  ) then
    raise exception 'improvement_consent_beta_access_required' using errcode = '42501';
  end if;

  insert into public.morpheuswire_improvement_consent_events(
    user_id, enabled, policy_version, source, actor_user_id, request_id,
    ip_address, user_agent, occurred_at
  ) values (
    p_user_id,
    p_enabled,
    btrim(p_policy_version),
    p_source,
    p_actor_user_id,
    left(btrim(p_request_id), 200),
    nullif(p_ip_address, ''),
    left(nullif(p_user_agent, ''), 1000),
    timezone('utc', now())
  )
  on conflict (user_id, request_id) where request_id is not null do nothing
  returning * into consent_row;

  if consent_row.id is null then
    select * into consent_row
    from public.morpheuswire_improvement_consent_events
    where user_id = p_user_id and request_id = left(btrim(p_request_id), 200)
    limit 1;
    if consent_row.id is null
       or consent_row.enabled is distinct from p_enabled
       or consent_row.policy_version is distinct from btrim(p_policy_version)
       or consent_row.source is distinct from p_source then
      raise exception 'improvement_consent_idempotency_conflict' using errcode = '23505';
    end if;
  end if;

  if not p_enabled then
    update public.morpheuswire_improvement_samples
    set deleted_at = coalesce(deleted_at, timezone('utc', now()))
    where user_id = p_user_id and deleted_at is null;
  end if;

  return to_jsonb(consent_row);
end;
$$;

revoke all on function public.morpheuswire_set_improvement_consent(
  uuid, boolean, text, text, uuid, text, text, text
) from public, anon, authenticated;
grant execute on function public.morpheuswire_set_improvement_consent(
  uuid, boolean, text, text, uuid, text, text, text
) to service_role;

create or replace function public.morpheuswire_improvement_capture_allowed(
  p_user_id uuid,
  p_consent_event_id uuid,
  p_policy_version text
)
returns boolean
language sql
stable
security definer
set search_path = public, auth
as $$
  with latest_event as (
    select e.id, e.enabled, e.policy_version
    from public.morpheuswire_improvement_consent_events e
    where e.user_id = p_user_id
    order by e.occurred_at desc, e.created_at desc, e.id desc
    limit 1
  ), beta_access as (
    select 1
    from auth.users u
    join public.access_grants g on lower(g.email::text) = lower(u.email::text)
    where u.id = p_user_id
      and g.role::text = 'beta_user'
      and g.revoked_at is null
      and (g.expires_at is null or g.expires_at > timezone('utc', now()))
    limit 1
  )
  select exists (
    select 1
    from latest_event e
    where e.id = p_consent_event_id
      and e.enabled = true
      and e.policy_version = p_policy_version
      and exists (select 1 from beta_access)
  );
$$;

revoke all on function public.morpheuswire_improvement_capture_allowed(uuid, uuid, text)
  from public, anon, authenticated;
grant execute on function public.morpheuswire_improvement_capture_allowed(uuid, uuid, text)
  to service_role;

create or replace function public.morpheuswire_record_improvement_sample(p_sample jsonb)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  inserted_id uuid;
  sample_user_id uuid := nullif(p_sample ->> 'user_id', '')::uuid;
  sample_event_id uuid := nullif(p_sample ->> 'consent_event_id', '')::uuid;
  sample_policy text := nullif(p_sample ->> 'policy_version', '');
begin
  if sample_user_id is null or sample_event_id is null or sample_policy is null then
    return null;
  end if;

  -- Serialize with opt-out. If capture wins the lock, the opt-out waits and
  -- marks this row deleted; if opt-out wins, the authorization check fails.
  perform 1 from auth.users where id = sample_user_id for update;
  if not found then
    return null;
  end if;

  if not public.morpheuswire_improvement_capture_allowed(
    sample_user_id,
    sample_event_id,
    sample_policy
  ) then
    return null;
  end if;

  insert into public.morpheuswire_improvement_samples (
    id,
    consent_event_id,
    user_id,
    project_id,
    execution_id,
    stage_key,
    work_item_id,
    attempt_id,
    provider_request_id,
    provider,
    model,
    api_name,
    request_payload,
    response_payload,
    prompt_text,
    input_assets,
    content_hashes,
    captured_at,
    expires_at
  ) values (
    coalesce(nullif(p_sample ->> 'id', '')::uuid, gen_random_uuid()),
    sample_event_id,
    sample_user_id,
    nullif(p_sample ->> 'project_id', ''),
    nullif(p_sample ->> 'execution_id', ''),
    nullif(p_sample ->> 'stage_key', ''),
    nullif(p_sample ->> 'work_item_id', ''),
    nullif(p_sample ->> 'attempt_id', ''),
    nullif(p_sample ->> 'provider_request_id', ''),
    coalesce(nullif(p_sample ->> 'provider', ''), 'unknown'),
    nullif(p_sample ->> 'model', ''),
    nullif(p_sample ->> 'api_name', ''),
    p_sample -> 'request_payload',
    p_sample -> 'response_payload',
    nullif(p_sample ->> 'prompt_text', ''),
    p_sample -> 'input_assets',
    coalesce(p_sample -> 'content_hashes', '{}'::jsonb),
    timezone('utc', now()),
    timezone('utc', now()) + interval '7 days'
  )
  returning id into inserted_id;

  return inserted_id;
end;
$$;

revoke all on function public.morpheuswire_record_improvement_sample(jsonb)
  from public, anon, authenticated;
grant execute on function public.morpheuswire_record_improvement_sample(jsonb)
  to service_role;

-- Retire the legacy project/admin switches as capture authority. They remain
-- temporarily for compatibility with older clients but default and backfill
-- to false; the worker ignores them after this migration's application code.
alter table if exists public.user_projects
  alter column beta_observability_enabled set default false,
  alter column debug_retention set default false;

alter table if exists public.morpheuswire_projects
  alter column beta_observability_enabled set default false,
  alter column debug_retention set default false;

update public.user_projects
set beta_observability_enabled = false,
    beta_observability_expires_at = null,
    debug_retention = false
where beta_observability_enabled = true or debug_retention = true;

update public.morpheuswire_projects
set beta_observability_enabled = false,
    beta_observability_expires_at = null,
    debug_retention = false
where beta_observability_enabled = true or debug_retention = true;

update public.user_profiles set data_share_opt_in = false where data_share_opt_in = true;

-- Remove content accidentally retained in the operational table and restore a
-- bounded metadata retention window. Output paths remain as non-content
-- correlation metadata for staff operations.
alter table if exists public.morpheuswire_api_call_logs
  alter column expires_at set default (timezone('utc', now()) + interval '30 days');

update public.morpheuswire_api_call_logs
set request_payload_sanitized = null,
    response_payload_sanitized = null,
    input_assets = null,
    prompt_text = null,
    raw_payload_captured = false,
    expires_at = least(expires_at, timezone('utc', now()) + interval '30 days')
where request_payload_sanitized is not null
   or response_payload_sanitized is not null
   or input_assets is not null
   or prompt_text is not null
   or raw_payload_captured = true
   or expires_at > timezone('utc', now()) + interval '30 days';

create or replace function public.purge_expired_morpheuswire_api_call_logs()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  deleted_count integer;
begin
  delete from public.morpheuswire_api_call_logs
  where expires_at < timezone('utc', now());
  get diagnostics deleted_count = row_count;
  return deleted_count;
end;
$$;

revoke all on function public.purge_expired_morpheuswire_api_call_logs()
  from public, anon, authenticated;
grant execute on function public.purge_expired_morpheuswire_api_call_logs()
  to service_role;

create or replace function public.purge_expired_morpheuswire_improvement_samples()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  deleted_count integer;
begin
  delete from public.morpheuswire_improvement_samples
  where expires_at < timezone('utc', now()) or deleted_at is not null;
  get diagnostics deleted_count = row_count;
  return deleted_count;
end;
$$;

revoke all on function public.purge_expired_morpheuswire_improvement_samples()
  from public, anon, authenticated;
grant execute on function public.purge_expired_morpheuswire_improvement_samples()
  to service_role;

comment on table public.morpheuswire_improvement_consent_events is
  'Append-only user decisions for beta product-improvement data submission.';
comment on table public.morpheuswire_improvement_samples is
  'Service-only, seven-day exact provider IO samples captured under a current beta-user opt-in.';
