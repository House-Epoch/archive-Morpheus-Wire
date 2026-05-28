-- Drop the team-member SELECT policies added in
-- 20260501010000_team_id_attribution_columns.sql.
--
-- Symptom: Admin Console hits screenwire_projects (and related tables)
-- and Postgres returns 500 with code 54001 'stack depth limit
-- exceeded'. PostgREST trace shows the failure originates from RLS
-- policy evaluation, not from the gateway.
--
-- Root cause: the policies I added do
--   USING ( team_id IS NOT NULL AND EXISTS (
--     SELECT 1 FROM public.screenwire_team_members stm
--     WHERE stm.team_id = <table>.team_id AND stm.user_id = auth.uid()
--   ))
-- on user_projects, screenwire_pipeline_jobs, and
-- screenwire_pipeline_events. screenwire_team_members itself has RLS
-- that references back to screenwire_projects, which references the
-- new policies, which reference screenwire_team_members again. The
-- per-row policy evaluator recurses through this loop until it blows
-- past max_stack_depth=2048kB and Postgres aborts with 54001.
--
-- Removal is safe: the Admin Console reader already filters every
-- query by team_id at the application layer, and the existing
-- owner-based policies remain in place for direct project access.
-- We lose the future ability for non-owner team members to see each
-- other's projects via the SELECT policy, but that affordance never
-- shipped to the UI — the reader does the team join itself.

BEGIN;

DROP POLICY IF EXISTS user_projects_team_member_select
  ON public.user_projects;

DROP POLICY IF EXISTS screenwire_pipeline_jobs_team_member_select
  ON public.screenwire_pipeline_jobs;

DROP POLICY IF EXISTS screenwire_pipeline_events_team_member_select
  ON public.screenwire_pipeline_events;

COMMIT;

-- Re-verify Admin Console after this migration applies — Operations,
-- Reports, Usage, Members, Requests, Trials hubs should all stop
-- returning 500 supabase_read_failed once Postgres no longer recurses
-- into screenwire_team_members.
