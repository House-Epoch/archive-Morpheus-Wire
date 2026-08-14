-- Durable audit trail for project deletions.
--
-- Live 2026-07-28/29: two projects (interknotted_trailer_* and
-- interknotted_trailer_v2_*) were fully cascaded — user_projects row,
-- pipeline jobs, and every storage object gone — and nothing durable
-- recorded who deleted them or when. The only record was a gateway
-- "project_deleted" INFO log line, and the log window had rotated past it
-- within hours. Deletions must leave a tombstone that outlives the logs.
--
-- Service-role only: RLS is enabled with no policies, so clients can
-- neither read nor rewrite audit rows.
create table if not exists public.morpheuswire_project_audit_log (
    id bigint generated always as identity primary key,
    created_at timestamptz not null default now(),
    action text not null,
    project_id text not null,
    project_name text,
    actor_user_id text,
    actor_email text,
    source text not null default '',
    user_agent text,
    client_ip text,
    detail jsonb not null default '{}'::jsonb
);

create index if not exists morpheuswire_project_audit_log_project_idx
    on public.morpheuswire_project_audit_log (project_id, created_at desc);

alter table public.morpheuswire_project_audit_log enable row level security;
