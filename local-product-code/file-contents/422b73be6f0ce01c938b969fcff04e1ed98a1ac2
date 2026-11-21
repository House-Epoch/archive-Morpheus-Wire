-- Durable per-project model task attempt ledger for cloud graph builds.
create table if not exists public.sa_provider_tasks (
  project_id text not null references public.sa_projects(id) on delete cascade,
  task_key text not null check (task_key ~ '^[0-9a-f]{64}$'),
  request_hash text not null check (request_hash ~ '^[0-9a-f]{64}$'),
  generation integer not null default 0 check (generation >= 0),
  attempts integer not null default 0 check (attempts between 0 and 2),
  total_attempts integer not null default 0 check (total_attempts >= attempts),
  state text not null check (state in ('in_flight','succeeded','failed')),
  result jsonb,
  error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (project_id, task_key),
  check ((state = 'succeeded' and result is not null) or state <> 'succeeded')
);
create index if not exists sa_provider_tasks_project_state_idx on public.sa_provider_tasks(project_id, state, updated_at);
alter table public.sa_provider_tasks enable row level security;
revoke all on public.sa_provider_tasks from public, anon, authenticated;
grant all on public.sa_provider_tasks to service_role;
