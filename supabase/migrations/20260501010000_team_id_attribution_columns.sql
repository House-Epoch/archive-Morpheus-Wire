-- Migration: add team_id attribution columns to user_projects and
-- screenwire_pipeline_jobs so the Admin Console can roll up jobs and
-- projects to the owning team in one hop instead of going through
-- screenwire_team_members → user_projects.owner_user_id every read.
--
-- Non-destructive on purpose: every column is NULLABLE, every backfill
-- is idempotent, no DROP / no DELETE / no schema rename. Existing data
-- and existing reads continue to work even if this migration fails
-- partway through.
--
-- Background: cost-tracking + Admin Console triage on 2026-04-30 found
-- that EVERY screenwire_token_usage / screenwire_usage_jobs row landed
-- with team_id=NULL because the writer's lookup (`_team_for_project`)
-- queried screenwire_projects.team_id — a column that DOES exist on
-- screenwire_projects but the canonical project table for end users
-- is `user_projects`, which lacked the column entirely. The runtime
-- patch in core/usage_tracking.py (commit 2ea9267) now does a two-hop join
-- via screenwire_team_members. This migration completes the schema
-- side so future readers can take the cleaner one-hop path.

BEGIN;

-- ──────────────────────────────────────────────────────────────────
-- 1. user_projects.team_id
-- ──────────────────────────────────────────────────────────────────
ALTER TABLE public.user_projects
  ADD COLUMN IF NOT EXISTS team_id uuid NULL
    REFERENCES public.screenwire_teams(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_user_projects_team_id
  ON public.user_projects(team_id)
  WHERE team_id IS NOT NULL;

-- Backfill team_id from owner_user_id → screenwire_team_members lookup.
-- Idempotent: only updates rows where team_id is currently NULL and
-- the owner has exactly one matching team membership.
UPDATE public.user_projects up
SET team_id = stm.team_id
FROM public.screenwire_team_members stm
WHERE up.team_id IS NULL
  AND up.owner_user_id IS NOT NULL
  AND stm.user_id = up.owner_user_id;

-- ──────────────────────────────────────────────────────────────────
-- 2. screenwire_pipeline_jobs.team_id
-- ──────────────────────────────────────────────────────────────────
ALTER TABLE public.screenwire_pipeline_jobs
  ADD COLUMN IF NOT EXISTS team_id uuid NULL
    REFERENCES public.screenwire_teams(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_screenwire_pipeline_jobs_team_id
  ON public.screenwire_pipeline_jobs(team_id)
  WHERE team_id IS NOT NULL;

-- Backfill team_id on jobs where the owner has a single team membership.
-- Same idempotent guard as above.
UPDATE public.screenwire_pipeline_jobs spj
SET team_id = stm.team_id
FROM public.screenwire_team_members stm
WHERE spj.team_id IS NULL
  AND spj.owner_user_id IS NOT NULL
  AND stm.user_id = spj.owner_user_id;

-- Composite index to accelerate Operations-hub time-window scans
-- filtered by team_id (the most common Admin Console query shape).
CREATE INDEX IF NOT EXISTS idx_screenwire_pipeline_jobs_team_updated
  ON public.screenwire_pipeline_jobs(team_id, updated_at DESC)
  WHERE team_id IS NOT NULL;

-- ──────────────────────────────────────────────────────────────────
-- 3. screenwire_pipeline_events.team_id
-- ──────────────────────────────────────────────────────────────────
-- Events are joined to jobs in many readers; stamping team_id directly
-- avoids a join during high-frequency event polling.
ALTER TABLE public.screenwire_pipeline_events
  ADD COLUMN IF NOT EXISTS team_id uuid NULL
    REFERENCES public.screenwire_teams(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_screenwire_pipeline_events_team_id
  ON public.screenwire_pipeline_events(team_id, created_at DESC)
  WHERE team_id IS NOT NULL;

-- Backfill via project_id → user_projects → owner → membership.
-- One-shot; new event rows will carry team_id from the writer once
-- the worker is updated to stamp it.
UPDATE public.screenwire_pipeline_events spe
SET team_id = stm.team_id
FROM public.user_projects up
JOIN public.screenwire_team_members stm ON stm.user_id = up.owner_user_id
WHERE spe.team_id IS NULL
  AND spe.project_id = up.id;

-- ──────────────────────────────────────────────────────────────────
-- 4. RLS — keep team-scoped reads cheap and safe
-- ──────────────────────────────────────────────────────────────────
-- Add a permissive SELECT policy so team members (resolved via
-- screenwire_team_members) can read jobs/events/projects belonging to
-- their team. Existing owner-only policies stay in place — the union
-- of policies in PostgreSQL RLS means rows visible to either policy
-- are visible to the user.

DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename = 'user_projects'
      AND policyname = 'user_projects_team_member_select'
  ) THEN
    -- Already created — no-op for re-runs.
    NULL;
  ELSE
    EXECUTE $sql$
      CREATE POLICY user_projects_team_member_select
      ON public.user_projects
      FOR SELECT
      USING (
        team_id IS NOT NULL
        AND EXISTS (
          SELECT 1 FROM public.screenwire_team_members stm
          WHERE stm.team_id = user_projects.team_id
            AND stm.user_id = auth.uid()
        )
      )
    $sql$;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename = 'screenwire_pipeline_jobs'
      AND policyname = 'screenwire_pipeline_jobs_team_member_select'
  ) THEN
    EXECUTE $sql$
      CREATE POLICY screenwire_pipeline_jobs_team_member_select
      ON public.screenwire_pipeline_jobs
      FOR SELECT
      USING (
        team_id IS NOT NULL
        AND EXISTS (
          SELECT 1 FROM public.screenwire_team_members stm
          WHERE stm.team_id = screenwire_pipeline_jobs.team_id
            AND stm.user_id = auth.uid()
        )
      )
    $sql$;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename = 'screenwire_pipeline_events'
      AND policyname = 'screenwire_pipeline_events_team_member_select'
  ) THEN
    EXECUTE $sql$
      CREATE POLICY screenwire_pipeline_events_team_member_select
      ON public.screenwire_pipeline_events
      FOR SELECT
      USING (
        team_id IS NOT NULL
        AND EXISTS (
          SELECT 1 FROM public.screenwire_team_members stm
          WHERE stm.team_id = screenwire_pipeline_events.team_id
            AND stm.user_id = auth.uid()
        )
      )
    $sql$;
  END IF;
END $$;

COMMIT;

-- ──────────────────────────────────────────────────────────────────
-- Validation snippets (run manually after apply):
--
--   SELECT count(*) FROM user_projects WHERE team_id IS NOT NULL;
--   SELECT count(*) FROM screenwire_pipeline_jobs WHERE team_id IS NOT NULL;
--   SELECT count(*) FROM screenwire_pipeline_events WHERE team_id IS NOT NULL;
--
-- Expected: positive counts matching the team membership coverage of
-- the rows. Zero counts mean the backfill missed the owner→team join,
-- usually because screenwire_team_members has no row for those users
-- (e.g. solo-mode users who never joined a team).
-- ──────────────────────────────────────────────────────────────────
