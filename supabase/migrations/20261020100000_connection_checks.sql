-- Durable, owner-scoped verification receipts. No credentials, prompts or story text.
create table if not exists sa_connection_checks (
  id text primary key,
  user_id text not null references sa_users(id),
  project_id text not null references sa_projects(id) on delete cascade,
  checked_at timestamptz not null,
  contract_version text not null,
  git_sha text,
  status text not null check (status in ('connected','degraded')),
  workflow_verified boolean not null default false,
  checks jsonb not null
);
create index if not exists sa_connection_checks_project_time on sa_connection_checks(project_id,checked_at desc);
alter table sa_connection_checks enable row level security;
revoke all on sa_connection_checks from anon, authenticated;
grant select,insert on sa_connection_checks to service_role;
