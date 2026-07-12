-- Canonical graph revisions, approval events, and hero-frame selections.
-- Service-role writes remain behind project-owner authenticated gateway routes.

create table if not exists public.morpheuswire_graph_revisions (
  id uuid primary key default gen_random_uuid(),
  project_id text not null,
  run_id uuid references public.morpheuswire_pipeline_runs(id) on delete set null,
  revision_number bigint not null check (revision_number > 0),
  content_hash text not null check (content_hash ~ '^[a-f0-9]{64}$'),
  graph_storage_path text not null,
  schema_version integer not null default 5 check (schema_version >= 5),
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  unique (project_id, revision_number),
  unique (project_id, content_hash)
);

create table if not exists public.morpheuswire_approval_events (
  id uuid primary key default gen_random_uuid(),
  project_id text not null,
  run_id uuid not null references public.morpheuswire_pipeline_runs(id) on delete cascade,
  gate text not null check (gate in ('skeleton', 'entity', 'references', 'timeline')),
  decision text not null check (decision in ('approved', 'changes_requested')),
  graph_content_hash text,
  feedback text,
  actor_id uuid references auth.users(id) on delete set null,
  idempotency_key text not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  unique (project_id, run_id, gate, idempotency_key)
);

create table if not exists public.morpheuswire_timeline_selections (
  id uuid primary key default gen_random_uuid(),
  project_id text not null,
  run_id uuid references public.morpheuswire_pipeline_runs(id) on delete set null,
  beat_id text not null,
  frame_id text not null,
  graph_content_hash text,
  metadata jsonb not null default '{}'::jsonb,
  selected_at timestamptz not null default timezone('utc', now()),
  unique (project_id, beat_id)
);

create index if not exists idx_mw_graph_revisions_project_created
  on public.morpheuswire_graph_revisions(project_id, created_at desc);
create index if not exists idx_mw_approval_events_run_created
  on public.morpheuswire_approval_events(run_id, created_at desc);
create index if not exists idx_mw_timeline_selections_run_selected
  on public.morpheuswire_timeline_selections(run_id, selected_at desc);

alter table public.morpheuswire_graph_revisions enable row level security;
alter table public.morpheuswire_approval_events enable row level security;
alter table public.morpheuswire_timeline_selections enable row level security;

drop policy if exists mw_graph_revisions_service_role_all on public.morpheuswire_graph_revisions;
create policy mw_graph_revisions_service_role_all
  on public.morpheuswire_graph_revisions for all to service_role
  using (true) with check (true);

drop policy if exists mw_approval_events_service_role_all on public.morpheuswire_approval_events;
create policy mw_approval_events_service_role_all
  on public.morpheuswire_approval_events for all to service_role
  using (true) with check (true);

drop policy if exists mw_timeline_selections_service_role_all on public.morpheuswire_timeline_selections;
create policy mw_timeline_selections_service_role_all
  on public.morpheuswire_timeline_selections for all to service_role
  using (true) with check (true);
