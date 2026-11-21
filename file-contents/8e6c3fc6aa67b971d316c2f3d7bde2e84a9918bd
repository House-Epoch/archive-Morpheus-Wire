-- SA-2: TIME POINT, STATE, WORKSPACE forms + media pointers (file 12 NODE FORM SCHEMAS, SHARED CONTRACT rules 1-2).
-- Repeatable. NOT APPLIED TO ANY LIVE DATABASE by this build.

-- STATE FORM nodes live in sa_nodes as kind 'state' (born_from = [of_node]); every other kind is a LEVEL DAG kind
alter table sa_nodes drop constraint if exists sa_nodes_kind_check;
alter table sa_nodes add constraint sa_nodes_kind_check check (kind in (
  'time', 'space', 'genre', 'theme',
  'setting', 'era', 'principles', 'tone', 'story_time', 'time_of_day',
  'world', 'culture', 'existence', 'advancements', 'events',
  'characters', 'locations', 'props', 'factions', 'narratives', 'information',
  'goals', 'conflicts', 'arcs', 'plot', 'perspective', 'narrator', 'relationships', 'motifs', 'character_interior',
  'color', 'media_style', 'sound', 'ambience', 'wardrobe', 'camera', 'action', 'dialogue', 'narrative_voice', 'progression',
  'state'));

-- media sits above the DAG: links handed over by Morpheus Wire (link_media). Truth stays in core:
-- references hang on nodes, frames/clips on their ORIGINAL time point (snap-back, rule 2).
alter table sa_nodes       add column if not exists media jsonb not null default '[]'::jsonb;
alter table sa_time_points add column if not exists media jsonb not null default '[]'::jsonb;
-- FRAME REVIEW decisions per workspace: {"workspace_x": {"value": "regenerate|edit|keep", "at": "..."}}
alter table sa_time_points add column if not exists frame_review jsonb not null default '{}'::jsonb;

-- TIME POINT FORM: time_of_day is an enum (empty = carries over from the last stated one)
update sa_time_points set time_of_day = null
  where time_of_day is not null and time_of_day not in ('dawn', 'morning', 'midday', 'afternoon', 'late_afternoon', 'dusk', 'evening', 'night');
alter table sa_time_points drop constraint if exists sa_time_points_time_of_day_check;
alter table sa_time_points add constraint sa_time_points_time_of_day_check
  check (time_of_day is null or time_of_day in ('dawn', 'morning', 'midday', 'afternoon', 'late_afternoon', 'dusk', 'evening', 'night'));

-- workspace lifecycle: the selected workspace of a project (one chat = one project + one active output)
alter table sa_projects add column if not exists current_workspace_id text;
