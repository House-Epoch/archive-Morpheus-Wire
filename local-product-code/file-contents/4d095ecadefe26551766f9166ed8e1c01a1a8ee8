-- WORKSPACE ARRANGEMENT & PROJECT STORY MAP
-- Adds aspect_ratio and arrangement (pick-scoped cut arrangements & narration scripts) to sa_workspaces,
-- and story_map (compiled Scene & 4-Cell Board Candidate index) to sa_projects.
-- Repeatable and safe to run on existing databases.

alter table public.sa_workspaces
  add column if not exists aspect_ratio text,
  add column if not exists arrangement jsonb;

alter table public.sa_projects
  add column if not exists story_map jsonb;
