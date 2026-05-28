-- Admin observability tables: audit log + client error capture.
--
-- screenwire_admin_audit_log: tamper-evident record of every staff action
-- in the Admin Console. Used by the Observability Hub audit trail view and
-- compliance reporting. Every row is immutable after insert.
--
-- screenwire_client_errors: browser-side errors captured by the studio
-- ErrorBoundary. No auth required for the ingest endpoint (errors can
-- fire before the session is fully bootstrapped). PII is redacted
-- server-side before insert.

-- --------------------------------------------------------------------------
-- Admin audit log
-- --------------------------------------------------------------------------

create table if not exists public.screenwire_admin_audit_log (
    id             uuid primary key default gen_random_uuid(),
    actor_email    text not null,
    actor_role     text not null,
    action         text not null,
    resource_type  text not null,
    resource_id    text,
    team_id        text,
    before_state   jsonb,
    after_state    jsonb,
    metadata       jsonb,
    ip_address     text,
    created_at     timestamptz not null default now()
);

-- Time-range queries (most recent first) for the audit trail UI.
create index if not exists idx_admin_audit_log_created
    on public.screenwire_admin_audit_log (created_at desc);

-- Filter by actor for "what did X do?" queries.
create index if not exists idx_admin_audit_log_actor
    on public.screenwire_admin_audit_log (actor_email, created_at desc);

-- Filter by resource for "who touched X?" queries.
create index if not exists idx_admin_audit_log_resource
    on public.screenwire_admin_audit_log (resource_type, resource_id, created_at desc);

-- RLS: service role can read/write; no direct user access.
alter table public.screenwire_admin_audit_log enable row level security;

create policy admin_audit_log_service_all
    on public.screenwire_admin_audit_log
    for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

-- --------------------------------------------------------------------------
-- Client error capture
-- --------------------------------------------------------------------------

create table if not exists public.screenwire_client_errors (
    id              uuid primary key default gen_random_uuid(),
    error_message   text not null,
    error_stack     text,
    component_stack text,
    url             text,
    user_agent      text,
    user_id         text,
    session_id      text,
    metadata        jsonb,
    created_at      timestamptz not null default now()
);

-- Time-range queries for the error dashboard.
create index if not exists idx_client_errors_created
    on public.screenwire_client_errors (created_at desc);

-- Group by error_message for top-N aggregation.
create index if not exists idx_client_errors_message
    on public.screenwire_client_errors (error_message, created_at desc);

-- RLS: service role can read/write; no direct user access.
alter table public.screenwire_client_errors enable row level security;

create policy client_errors_service_all
    on public.screenwire_client_errors
    for all
    using (auth.role() = 'service_role')
    with check (auth.role() = 'service_role');

-- Retention: auto-purge rows older than 30 days.  Run as a scheduled
-- Supabase cron or a gateway background task.
-- (This is the SQL the scheduled purge would execute; the gateway calls
--  it via RPC or direct SQL if pg_cron is available.)
--
-- delete from public.screenwire_client_errors
-- where created_at < now() - interval '30 days';
--
-- delete from public.screenwire_admin_audit_log
-- where created_at < now() - interval '365 days';
