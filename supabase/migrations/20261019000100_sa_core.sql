-- STORY ATOM CORE SCHEMA (sa_*) - docs/samo/12 DEPLOYMENT v0.2 "NEW sa_: projects, users, sources, time_points,
-- nodes, edges(born_from), node_versions, workspaces, flags, runs"; SHARED CONTRACT rules 9-15.
-- Story Atom owns projects + users (DECIDED Oct 19): sa_* is keyed to sa_projects, never to mwcp_projects.
-- Every id is full-word lowercase snake_case (character_evan_mercer, time_point_0001); code builds them.
-- Repeatable: safe to run again on a database that already has these tables.
-- NOT APPLIED TO ANY LIVE DATABASE by this build (SA-1).

create or replace function sa_is_id(value text) returns boolean
language sql immutable as $$ select value ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$' $$;

create table if not exists sa_users (
  id            text primary key check (sa_is_id(id)),          -- user_<name>
  email         text unique,
  display_name  text,
  auth_subject  text unique,                                    -- subject of the shared token issued by Story Atom
  created_at    timestamptz not null default now()
);

create table if not exists sa_projects (
  id                         text primary key check (sa_is_id(id)),   -- project_<name>
  owner_id                   text not null references sa_users(id) on delete restrict,
  name                       text not null,
  living_stage_completed_at  timestamptz,                             -- null = born_from may still be pending (rule 15)
  default_media_style        text,                                    -- core default media style node id
  cover_media_id             text,
  created_at                 timestamptz not null default now(),
  updated_at                 timestamptz not null default now()
);
create index if not exists sa_projects_owner_idx on sa_projects(owner_id);

create table if not exists sa_sources (
  project_id  text not null references sa_projects(id) on delete cascade,
  id          text not null check (sa_is_id(id)),                -- source_0001
  file_name   text,
  format      text not null check (format in ('pdf', 'docx', 'txt', 'md', 'text')),
  text        text not null,                                    -- plain text, converted on upload before EXTRACT
  sha256      text not null,
  word_count  integer not null check (word_count >= 0),
  created_by  text references sa_users(id) on delete set null,
  created_at  timestamptz not null default now(),
  primary key (project_id, id)
);

create table if not exists sa_time_points (
  project_id   text not null references sa_projects(id) on delete cascade,
  id           text not null check (id ~ '^time_point_[0-9]{4,}$'),
  "order"      integer not null,
  text         text not null,                                   -- verbatim 25 source words
  source_span  jsonb not null default '{}'::jsonb,              -- {source_id, word_start, word_end}
  location     text,                                            -- location node id
  "cast"       text[] not null default '{}',
  props        text[] not null default '{}',
  action       text,
  dialogue     text[] not null default '{}',
  time_of_day  text,                                            -- time_of_day node id
  created_at   timestamptz not null default now(),
  primary key (project_id, id),
  unique (project_id, "order")
);

create table if not exists sa_nodes (
  project_id    text not null references sa_projects(id) on delete cascade,
  id            text not null check (sa_is_id(id)),
  kind          text not null check (kind in (
    'time', 'space', 'genre', 'theme',
    'setting', 'era', 'principles', 'tone', 'story_time', 'time_of_day',
    'world', 'culture', 'existence', 'advancements', 'events',
    'characters', 'locations', 'props', 'factions', 'narratives', 'information',
    'goals', 'conflicts', 'arcs', 'plot', 'perspective', 'narrator', 'relationships', 'motifs', 'character_interior',
    'color', 'media_style', 'sound', 'ambience', 'wardrobe', 'camera', 'action', 'dialogue', 'narrative_voice', 'progression')),
  level         smallint not null check (level between 1 and 6),
  name          text not null,
  description   text,
  fields        jsonb not null default '{}'::jsonb,             -- kind form fields (appearance, marks, worn_by, ...)
  time_points   text[] not null default '{}',
  confidence    numeric(4,3) check (confidence between 0 and 1),
  version       integer not null default 1 check (version >= 1),  -- first write wins (rule 13)
  stale         boolean not null default false,
  stale_reason  text,
  stale_from    text,                                           -- node id whose change made this stale
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  primary key (project_id, id)
);
create index if not exists sa_nodes_kind_idx on sa_nodes(project_id, kind);
create index if not exists sa_nodes_time_points_idx on sa_nodes using gin (time_points);

-- born_from only: arrow = child -> parent. A parent may be PENDING (not yet written) until the living stage.
create table if not exists sa_edges (
  project_id   text not null references sa_projects(id) on delete cascade,
  child_id     text not null,
  parent_id    text not null check (sa_is_id(parent_id)),
  relation     text not null default 'born_from' check (relation = 'born_from'),
  parent_kind  text,
  status       text not null default 'resolved' check (status in ('resolved', 'pending')),
  created_at   timestamptz not null default now(),
  primary key (project_id, child_id, parent_id),
  foreign key (project_id, child_id) references sa_nodes(project_id, id) on delete cascade,
  check (child_id <> parent_id)
);
create index if not exists sa_edges_parent_idx on sa_edges(project_id, parent_id);

create table if not exists sa_node_versions (
  project_id  text not null,
  node_id     text not null,
  version     integer not null check (version >= 1),
  data        jsonb not null,                                   -- full node snapshot at this version
  written_by  text,                                             -- user id, run id or system
  created_at  timestamptz not null default now(),
  primary key (project_id, node_id, version),
  foreign key (project_id, node_id) references sa_nodes(project_id, id) on delete cascade
);

create table if not exists sa_workspaces (
  project_id   text not null references sa_projects(id) on delete cascade,
  id           text not null check (sa_is_id(id)),               -- workspace_<name>
  name         text not null,
  output       text not null check (output in ('film', 'trailer', 'social', 'comic', 'music_video')),
  time_points  text[] not null default '{}',                    -- own running order
  media_style  text,
  style_ref    text,
  media        jsonb not null default '{}'::jsonb,              -- media pointers only; truth stays in core
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  primary key (project_id, id)
);

create table if not exists sa_flags (
  project_id   text not null references sa_projects(id) on delete cascade,
  id           text not null check (id ~ '^flag_[0-9]{6,}$'),
  source       text not null check (source in ('system', 'user')),
  kind         text not null check (sa_is_id(kind)),
  target       text,                                            -- node / time point / run id the flag is about
  message      text not null,
  status       text not null default 'open' check (status in ('open', 'resolved', 'dismissed')),
  created_at   timestamptz not null default now(),
  resolved_at  timestamptz,
  primary key (project_id, id)
);
create index if not exists sa_flags_open_idx on sa_flags(project_id) where status = 'open';

-- background runs: a long tool returns its run id at once; callers poll (test/cloud-pregraph-loop pattern)
create table if not exists sa_runs (
  id           text primary key check (sa_is_id(id)),           -- run_20261019_182500_0001
  project_id   text references sa_projects(id) on delete cascade,
  kind         text not null check (sa_is_id(kind)),
  status       text not null default 'running' check (status in ('running', 'done', 'failed')),
  job          integer not null default 0,
  jobs         integer,
  result       jsonb,
  error        text,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  finished_at  timestamptz
);
create index if not exists sa_runs_project_idx on sa_runs(project_id, created_at desc);

-- service role only (Story Atom service uses SUPABASE_SECRET_KEY); no anon access
alter table sa_users         enable row level security;
alter table sa_projects      enable row level security;
alter table sa_sources       enable row level security;
alter table sa_time_points   enable row level security;
alter table sa_nodes         enable row level security;
alter table sa_edges         enable row level security;
alter table sa_node_versions enable row level security;
alter table sa_workspaces    enable row level security;
alter table sa_flags         enable row level security;
alter table sa_runs          enable row level security;
