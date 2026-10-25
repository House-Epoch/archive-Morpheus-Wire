-- Studio pipeline state (group C): pregraph run journal, graph note / mesh / investigator state, investigator log and the comic
-- page cache. Every table is owned by a Studio person (user_id text = the Studio person id) and, where relevant, a project.
-- RLS is enabled with NO policies: only the service role (the Studio server) can reach these tables or the studio-cache bucket.
-- Idempotent: safe to run more than once.

-- Pregraph run state, one row per run. `state` is the run as the journal saves it (never the source text, stop or launch).
create table if not exists public.studio_pregraph_runs (
  id text primary key,
  user_id text not null,
  project_id text not null default '',
  status text not null default '',
  state jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_pregraph_runs_user_status_idx on public.studio_pregraph_runs (user_id, status);
create index if not exists studio_pregraph_runs_status_idx on public.studio_pregraph_runs (status);

-- Graph note, mesh and investigator state: one row per person, project and state name
-- ('graph-note', 'graph-note.mesh', 'investigator.state').
create table if not exists public.studio_skill_state (
  user_id text not null,
  project_id text not null,
  name text not null,
  state jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id, name)
);

-- Investigator timeline rows (append-only), read per person and project in time order.
create table if not exists public.studio_investigator_log (
  id uuid primary key default gen_random_uuid(),
  user_id text not null,
  project_id text not null,
  at timestamptz not null default now(),
  row jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_investigator_log_user_project_at_idx on public.studio_investigator_log (user_id, project_id, at);

-- Comic page cache metadata. The bytes sit in the private studio-cache bucket at storage_path.
create table if not exists public.studio_media_cache (
  user_id text not null,
  project_id text not null,
  media_id text not null,
  storage_path text not null,
  mime_type text,
  byte_size bigint,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id, media_id)
);

-- Private bucket for the cached page bytes (no public access; the service role reads and writes it).
insert into storage.buckets (id, name, public)
values ('studio-cache', 'studio-cache', false)
on conflict (id) do nothing;

alter table public.studio_pregraph_runs enable row level security;
alter table public.studio_skill_state enable row level security;
alter table public.studio_investigator_log enable row level security;
alter table public.studio_media_cache enable row level security;

revoke all on public.studio_pregraph_runs from anon, authenticated;
revoke all on public.studio_skill_state from anon, authenticated;
revoke all on public.studio_investigator_log from anon, authenticated;
revoke all on public.studio_media_cache from anon, authenticated;

grant select, insert, update, delete on public.studio_pregraph_runs to service_role;
grant select, insert, update, delete on public.studio_skill_state to service_role;
grant select, insert, update, delete on public.studio_investigator_log to service_role;
grant select, insert, update, delete on public.studio_media_cache to service_role;
