-- Studio state in the cloud (the Studio's stores: studio/store.mjs and studio/editor/store.mjs, the Supabase backend).
--   studio_chat_entries    chat messages, one row per entry, in order (seq)
--   studio_sources         the attached script, one per project
--   studio_attachments     chat files: metadata and converted text; the bytes are in the private bucket studio-attachments
--   studio_projects        the projects index: name, archived, created/opened times
--   studio_comic_orders    comic page order per workspace
--   studio_held_notes      held answers while a build runs (one list per project)
--   studio_graph_plans     the graph-edit plan awaiting a yes (one per project)
--   studio_editor_media    video editor media index (bytes in the bucket under <user_id>/editor/media/)
--   studio_editor_timelines, studio_editor_transcripts, studio_editor_renders   editor timelines, transcripts and renders
-- Every row is owned by a Studio person (user_id, text: the Studio person id, not an auth uid), and project_id where it applies.
-- Only the server reads and writes these (service role). Browsers never reach the tables: row-level security is on with no
-- policies, and anon/authenticated hold no grants. Idempotent: safe to run twice. Applied by the migration worker, not by the app.

-- The private bucket for attachment and editor bytes (objects keyed <user_id>/<project_id>/<id>, or <user_id>/editor/...).
insert into storage.buckets (id, name, public)
select 'studio-attachments', 'studio-attachments', false
where not exists (select 1 from storage.buckets where id = 'studio-attachments');

-- Keeps updated_at current on every change.
create or replace function public.studio_set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

create table if not exists public.studio_chat_entries (
  seq bigint generated always as identity primary key,
  user_id text not null,
  project_id text not null,
  entry jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists studio_chat_entries_project_idx on public.studio_chat_entries (user_id, project_id, seq);

create table if not exists public.studio_sources (
  user_id text not null,
  project_id text not null,
  name text not null,
  body text not null,
  words integer not null default 0,
  source_at timestamptz not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id)
);

create table if not exists public.studio_attachments (
  user_id text not null,
  project_id text not null,
  id text not null,                       -- att_<16 hex>
  name text not null,
  type text not null,
  size bigint not null,
  kind text not null,                     -- image | pdf | doc | audio | video | text
  words integer,
  text_chars integer,
  convert_error text,
  body text,                              -- the converted text of a document file (null for other kinds)
  media_id text,                          -- Morpheus Wire media id, when the image was uploaded there
  media_error text,                       -- the coded reason when it was not
  uploaded_at timestamptz not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id, id)
);
create index if not exists studio_attachments_project_idx on public.studio_attachments (user_id, project_id, uploaded_at desc);

create table if not exists public.studio_projects (
  user_id text not null,
  project_id text not null,
  name text,
  archived boolean not null default false,
  project_created_at timestamptz,         -- the project's created_at (the server sets it)
  opened_at timestamptz,
  making text check (making in ('comic', 'storyboard', 'video')),  -- null when not chosen
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id)
);

create table if not exists public.studio_comic_orders (
  user_id text not null,
  project_id text not null,
  workspace_id text not null,
  media_ids jsonb not null,               -- the page order: an array of media ids
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id, workspace_id)
);

create table if not exists public.studio_held_notes (
  user_id text not null,
  project_id text not null,
  notes jsonb not null default '[]'::jsonb,  -- replaced whole on each write (at most 100 notes)
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id)
);

create table if not exists public.studio_graph_plans (
  user_id text not null,
  project_id text not null,
  plan jsonb not null,                    -- the plan awaiting a yes; the row is deleted when it clears
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id)
);

create table if not exists public.studio_editor_media (
  user_id text not null,
  id text not null,                       -- em_<24 hex>
  seq bigint generated always as identity,
  name text not null,
  ext text not null,
  kind text not null,
  duration double precision,
  width integer,
  height integer,
  has_audio boolean not null default false,
  has_video boolean not null default false,
  size bigint not null,
  source text not null default 'local',
  morpheus_media_id text,                 -- the Morpheus Wire media id, when imported from a workspace
  project_id text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, id)
);
create index if not exists studio_editor_media_order_idx on public.studio_editor_media (user_id, seq);
create index if not exists studio_editor_media_morpheus_idx on public.studio_editor_media (user_id, morpheus_media_id);

create table if not exists public.studio_editor_timelines (
  user_id text not null,
  project_id text not null,
  timeline jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, project_id)
);

create table if not exists public.studio_editor_transcripts (
  user_id text not null,
  editor_media_id text not null,          -- em_<24 hex>
  transcript jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, editor_media_id)
);

create table if not exists public.studio_editor_renders (
  user_id text not null,
  id text not null,                       -- rnd_<24 hex>
  seq bigint generated always as identity,
  project_id text not null,
  render jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, id)
);
create index if not exists studio_editor_renders_project_idx on public.studio_editor_renders (user_id, project_id, seq);

-- updated_at triggers (drop and create, so a re-run is clean).
drop trigger if exists studio_chat_entries_touch on public.studio_chat_entries;
drop trigger if exists studio_sources_touch on public.studio_sources;
drop trigger if exists studio_attachments_touch on public.studio_attachments;
drop trigger if exists studio_projects_touch on public.studio_projects;
drop trigger if exists studio_comic_orders_touch on public.studio_comic_orders;
drop trigger if exists studio_held_notes_touch on public.studio_held_notes;
drop trigger if exists studio_graph_plans_touch on public.studio_graph_plans;
drop trigger if exists studio_editor_media_touch on public.studio_editor_media;
drop trigger if exists studio_editor_timelines_touch on public.studio_editor_timelines;
drop trigger if exists studio_editor_transcripts_touch on public.studio_editor_transcripts;
drop trigger if exists studio_editor_renders_touch on public.studio_editor_renders;
create trigger studio_chat_entries_touch before update on public.studio_chat_entries for each row execute function public.studio_set_updated_at();
create trigger studio_sources_touch before update on public.studio_sources for each row execute function public.studio_set_updated_at();
create trigger studio_attachments_touch before update on public.studio_attachments for each row execute function public.studio_set_updated_at();
create trigger studio_projects_touch before update on public.studio_projects for each row execute function public.studio_set_updated_at();
create trigger studio_comic_orders_touch before update on public.studio_comic_orders for each row execute function public.studio_set_updated_at();
create trigger studio_held_notes_touch before update on public.studio_held_notes for each row execute function public.studio_set_updated_at();
create trigger studio_graph_plans_touch before update on public.studio_graph_plans for each row execute function public.studio_set_updated_at();
create trigger studio_editor_media_touch before update on public.studio_editor_media for each row execute function public.studio_set_updated_at();
create trigger studio_editor_timelines_touch before update on public.studio_editor_timelines for each row execute function public.studio_set_updated_at();
create trigger studio_editor_transcripts_touch before update on public.studio_editor_transcripts for each row execute function public.studio_set_updated_at();
create trigger studio_editor_renders_touch before update on public.studio_editor_renders for each row execute function public.studio_set_updated_at();

-- Locked to the server: row-level security on, no policies, and no grants to anon or authenticated.
alter table public.studio_chat_entries enable row level security;
alter table public.studio_sources enable row level security;
alter table public.studio_attachments enable row level security;
alter table public.studio_projects enable row level security;
alter table public.studio_comic_orders enable row level security;
alter table public.studio_held_notes enable row level security;
alter table public.studio_graph_plans enable row level security;
alter table public.studio_editor_media enable row level security;
alter table public.studio_editor_timelines enable row level security;
alter table public.studio_editor_transcripts enable row level security;
alter table public.studio_editor_renders enable row level security;

revoke all on public.studio_chat_entries, public.studio_sources, public.studio_attachments, public.studio_projects,
  public.studio_comic_orders, public.studio_held_notes, public.studio_graph_plans, public.studio_editor_media,
  public.studio_editor_timelines, public.studio_editor_transcripts, public.studio_editor_renders from anon, authenticated;
grant select, insert, update, delete on public.studio_chat_entries, public.studio_sources, public.studio_attachments, public.studio_projects,
  public.studio_comic_orders, public.studio_held_notes, public.studio_graph_plans, public.studio_editor_media,
  public.studio_editor_timelines, public.studio_editor_transcripts, public.studio_editor_renders to service_role;

revoke all on function public.studio_set_updated_at() from public, anon, authenticated;
