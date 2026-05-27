-- Alpha-tester feedback table.
--
-- Lets internal teammates drop a quick note from anywhere in the studio
-- via the Help menu's "Leave note" flow. Captured fields:
--   user_email     — who submitted (resolved server-side from the JWT)
--   user_id        — auth.uid resolved server-side
--   project_id     — currently-open project (nullable; some notes are
--                    studio-wide / pre-project)
--   surface        — URL path or component label where the note was
--                    filed ("storyboard", "agent_chat", "/runtime/<id>")
--   severity       — info | suggestion | bug | blocker (free text;
--                    UI offers the four choices)
--   note           — the actual feedback body
--   resolved_at    — when an internal viewer marked it triaged
--   resolved_by    — who marked it
--
-- Non-destructive, idempotent.

CREATE TABLE IF NOT EXISTS public.alpha_feedback (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_email text NULL,
  user_id uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
  project_id text NULL,
  surface text NULL,
  severity text NOT NULL DEFAULT 'suggestion',
  note text NOT NULL,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  resolved_at timestamptz NULL,
  resolved_by uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL,
  resolved_note text NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Open / unresolved feed sorted by recency is the most-common scan
-- pattern for the Admin Console feedback queue.
CREATE INDEX IF NOT EXISTS idx_alpha_feedback_open
  ON public.alpha_feedback(created_at DESC)
  WHERE resolved_at IS NULL;

-- Per-project drill-down on the Operations / Reports hub.
CREATE INDEX IF NOT EXISTS idx_alpha_feedback_project
  ON public.alpha_feedback(project_id, created_at DESC);

-- Per-tester filter (who has filed what this week).
CREATE INDEX IF NOT EXISTS idx_alpha_feedback_user
  ON public.alpha_feedback(user_id, created_at DESC);

ALTER TABLE public.alpha_feedback ENABLE ROW LEVEL SECURITY;

-- Any authenticated user can INSERT a note about their own session.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname='public' AND tablename='alpha_feedback'
      AND policyname='alpha_feedback_self_insert'
  ) THEN
    EXECUTE $sql$
      CREATE POLICY alpha_feedback_self_insert
      ON public.alpha_feedback
      FOR INSERT
      WITH CHECK (
        auth.uid() IS NOT NULL
        AND (user_id IS NULL OR user_id = auth.uid())
      )
    $sql$;
  END IF;

  -- Authors can read their own notes (for the "your feedback history"
  -- view if we add it).
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname='public' AND tablename='alpha_feedback'
      AND policyname='alpha_feedback_self_select'
  ) THEN
    EXECUTE $sql$
      CREATE POLICY alpha_feedback_self_select
      ON public.alpha_feedback
      FOR SELECT
      USING (user_id IS NOT NULL AND user_id = auth.uid())
    $sql$;
  END IF;

  -- Internal staff (super_admin / admin / promoter) can read + triage
  -- every note via the Admin Console feedback queue.
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname='public' AND tablename='alpha_feedback'
      AND policyname='alpha_feedback_staff_all'
  ) THEN
    EXECUTE $sql$
      CREATE POLICY alpha_feedback_staff_all
      ON public.alpha_feedback
      FOR ALL
      USING (
        public.current_app_role() IN ('super_admin', 'admin', 'promoter')
      )
      WITH CHECK (
        public.current_app_role() IN ('super_admin', 'admin', 'promoter')
      )
    $sql$;
  END IF;
END $$;

-- Updated-at trigger so the resolved_* fields don't drift silently.
CREATE OR REPLACE FUNCTION public._touch_alpha_feedback()
RETURNS trigger
LANGUAGE plpgsql AS $func$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$func$;

DROP TRIGGER IF EXISTS trg_alpha_feedback_touch ON public.alpha_feedback;
CREATE TRIGGER trg_alpha_feedback_touch
  BEFORE UPDATE ON public.alpha_feedback
  FOR EACH ROW EXECUTE FUNCTION public._touch_alpha_feedback();
