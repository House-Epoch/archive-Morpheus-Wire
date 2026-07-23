-- Local-first workflow observability parity schema.
--
-- The application records to per-project SQLite in local shadow mode today.
-- These additive columns/tables preserve the same evidence model for a later
-- Supabase shadow sink. morpheuswire_pipeline_jobs remains sole claim authority
-- until the separately gated primary cutover is implemented and soaked.

ALTER TABLE morpheuswire_pipeline_runs
  ADD COLUMN IF NOT EXISTS configured_mode text NOT NULL DEFAULT 'shadow',
  ADD COLUMN IF NOT EXISTS effective_mode text NOT NULL DEFAULT 'shadow',
  ADD COLUMN IF NOT EXISTS claim_authority text NOT NULL DEFAULT 'jobs',
  ADD COLUMN IF NOT EXISTS dry_run boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS start_phase integer,
  ADD COLUMN IF NOT EXISTS end_phase integer,
  ADD COLUMN IF NOT EXISTS only_phase integer,
  ADD COLUMN IF NOT EXISTS started_at timestamptz,
  ADD COLUMN IF NOT EXISTS finished_at timestamptz,
  ADD COLUMN IF NOT EXISTS duration_seconds double precision,
  ADD COLUMN IF NOT EXISTS error_type text,
  ADD COLUMN IF NOT EXISTS error_message text,
  ADD COLUMN IF NOT EXISTS host jsonb NOT NULL DEFAULT '{}'::jsonb,
  ADD COLUMN IF NOT EXISTS config jsonb NOT NULL DEFAULT '{}'::jsonb,
  ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE morpheuswire_stage_runs
  ADD COLUMN IF NOT EXISTS phase_number integer,
  ADD COLUMN IF NOT EXISTS label text,
  ADD COLUMN IF NOT EXISTS input_hash text,
  ADD COLUMN IF NOT EXISTS input_artifact_count integer NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS output_artifact_count integer NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS started_at timestamptz,
  ADD COLUMN IF NOT EXISTS finished_at timestamptz,
  ADD COLUMN IF NOT EXISTS duration_seconds double precision,
  ADD COLUMN IF NOT EXISTS skip_reason text,
  ADD COLUMN IF NOT EXISTS error_type text,
  ADD COLUMN IF NOT EXISTS error_message text,
  ADD COLUMN IF NOT EXISTS issues jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE morpheuswire_work_items
  ADD COLUMN IF NOT EXISTS error_message text,
  ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE morpheuswire_work_attempts
  ADD COLUMN IF NOT EXISTS duration_seconds double precision,
  ADD COLUMN IF NOT EXISTS error_type text,
  ADD COLUMN IF NOT EXISTS diagnostics jsonb NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE IF NOT EXISTS morpheuswire_artifacts (
  id text PRIMARY KEY,
  run_id uuid NOT NULL REFERENCES morpheuswire_pipeline_runs(id) ON DELETE CASCADE,
  stage_run_id uuid REFERENCES morpheuswire_stage_runs(id) ON DELETE SET NULL,
  work_item_id uuid REFERENCES morpheuswire_work_items(id) ON DELETE SET NULL,
  stage_key text NOT NULL,
  role text NOT NULL,
  logical_path text NOT NULL,
  artifact_kind text NOT NULL,
  content_sha256 text,
  hash_state text NOT NULL DEFAULT 'full',
  size_bytes bigint NOT NULL DEFAULT 0,
  source_modified_at timestamptz,
  exists_now boolean NOT NULL DEFAULT true,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, stage_key, role, logical_path)
);

CREATE INDEX IF NOT EXISTS idx_mw_artifacts_run_stage
  ON morpheuswire_artifacts (run_id, stage_key, role);
CREATE INDEX IF NOT EXISTS idx_mw_artifacts_logical_path
  ON morpheuswire_artifacts (logical_path);
CREATE INDEX IF NOT EXISTS idx_mw_artifacts_content_hash
  ON morpheuswire_artifacts (content_sha256)
  WHERE content_sha256 IS NOT NULL;

CREATE TABLE IF NOT EXISTS morpheuswire_workflow_anomalies (
  id text PRIMARY KEY,
  run_id uuid REFERENCES morpheuswire_pipeline_runs(id) ON DELETE CASCADE,
  stage_run_id uuid REFERENCES morpheuswire_stage_runs(id) ON DELETE SET NULL,
  project_id text NOT NULL,
  severity text NOT NULL,
  code text NOT NULL,
  title text NOT NULL,
  message text NOT NULL,
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  detected_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  resolution_note text,
  UNIQUE (run_id, stage_run_id, code, message)
);

CREATE INDEX IF NOT EXISTS idx_mw_workflow_anomalies_project
  ON morpheuswire_workflow_anomalies (project_id, detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_mw_workflow_anomalies_open_severity
  ON morpheuswire_workflow_anomalies (severity, detected_at DESC)
  WHERE resolved_at IS NULL;

ALTER TABLE morpheuswire_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheuswire_workflow_anomalies ENABLE ROW LEVEL SECURITY;

COMMENT ON TABLE morpheuswire_artifacts IS
  'Immutable/verified workflow artifact evidence. Local SQLite is the active shadow recorder until a Supabase sink is enabled.';
COMMENT ON TABLE morpheuswire_workflow_anomalies IS
  'Integrity findings produced by manifest, telemetry, artifact, and native-3D handoff reconciliation.';
COMMENT ON COLUMN morpheuswire_pipeline_runs.claim_authority IS
  'Must remain jobs during shadow rollout; changing the label does not implement claim cutover.';
