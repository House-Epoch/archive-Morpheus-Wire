-- Migration: Pipeline 8-phase reconstruction
--
-- The pipeline expands from phases 0-6 to phases 0-7. Existing phase fields
-- on screenwire_pipeline_jobs, screenwire_pipeline_events, and
-- screenwire_usage_jobs are unconstrained, so no phase integer widening is
-- required here.

ALTER TABLE public.user_projects
    ADD COLUMN IF NOT EXISTS creative_outline_approved_at timestamptz;

COMMENT ON COLUMN public.user_projects.creative_outline_approved_at IS
    'Set when the user approves the Phase 1 Creative Outline (Bible + Scene Packs) before Phase 2 REP prose writing.';

DO $$
DECLARE
    existing_check text;
BEGIN
    SELECT conname INTO existing_check
    FROM pg_constraint
    WHERE conrelid = 'public.screenwire_usage_alerts'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) ILIKE '%alert_kind%IN%';

    IF existing_check IS NOT NULL THEN
        EXECUTE format('ALTER TABLE public.screenwire_usage_alerts DROP CONSTRAINT %I', existing_check);
    END IF;
END$$;

ALTER TABLE public.screenwire_usage_alerts
    ADD CONSTRAINT screenwire_usage_alerts_alert_kind_check
    CHECK (alert_kind IN (
        'quota_warning',
        'quota_exceeded',
        'cost_spike',
        'failed_jobs_spike',
        'continuity_halt',
        'continuity_score_below_threshold',
        'preflight_estimate',
        'pipeline_stall',
        'checkpoint_timeout',
        'review_gate_stalled',
        'rep_coordination_stall'
    ));

CREATE INDEX IF NOT EXISTS user_projects_creative_outline_gate_idx
    ON public.user_projects (owner_user_id, updated_at DESC)
    WHERE creative_outline_approved_at IS NULL AND current_gate = 'creative_outline';

COMMENT ON COLUMN public.user_projects.current_gate IS
    'The active approval gate (creative_outline, skeleton, pre_assets, references, timeline, video) or NULL while the pipeline is running.';
