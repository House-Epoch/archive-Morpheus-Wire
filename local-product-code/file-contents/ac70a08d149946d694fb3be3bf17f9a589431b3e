-- WORKSPACE OVERRIDES
-- New overrides are stored in sa_workspaces.arrangement. This column exists so writes journaled before that change can
-- apply: a stored write naming a missing column retries forever and stops the service starting on its next restart.
-- Repeatable and safe to run on existing databases.

alter table public.sa_workspaces
  add column if not exists overrides jsonb;
