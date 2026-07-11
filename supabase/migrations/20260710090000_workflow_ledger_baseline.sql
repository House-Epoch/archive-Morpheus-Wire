-- ENGINE_COMPLETENESS PR-06: workflow ledger baseline (shadow dual-write).
-- Jobs remain sole claim authority until MORPHEUSWIRE_WORKFLOW_LEDGER=primary.

CREATE TABLE IF NOT EXISTS morpheuswire_pipeline_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id text NOT NULL,
  job_id uuid,
  graph_revision text,
  graph_content_hash text,
  status text NOT NULL DEFAULT 'pending',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_mw_pipeline_runs_project
  ON morpheuswire_pipeline_runs (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_mw_pipeline_runs_job
  ON morpheuswire_pipeline_runs (job_id);

CREATE TABLE IF NOT EXISTS morpheuswire_stage_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id uuid NOT NULL REFERENCES morpheuswire_pipeline_runs(id) ON DELETE CASCADE,
  stage_key text NOT NULL,
  status text NOT NULL DEFAULT 'pending',
  graph_content_hash_pin text,
  cas_version int NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, stage_key)
);

CREATE TABLE IF NOT EXISTS morpheuswire_work_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id uuid NOT NULL REFERENCES morpheuswire_pipeline_runs(id) ON DELETE CASCADE,
  stage_key text NOT NULL,
  entity_key text NOT NULL,
  input_hash text NOT NULL,
  status text NOT NULL DEFAULT 'pending',
  attempt_count int NOT NULL DEFAULT 0,
  result_artifact_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
  error_code text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, stage_key, entity_key, input_hash)
);

CREATE TABLE IF NOT EXISTS morpheuswire_work_attempts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  work_item_id uuid NOT NULL REFERENCES morpheuswire_work_items(id) ON DELETE CASCADE,
  attempt_no int NOT NULL,
  status text NOT NULL DEFAULT 'running',
  error_code text,
  error_message text,
  provider_request_id text,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  UNIQUE (work_item_id, attempt_no)
);

CREATE TABLE IF NOT EXISTS morpheuswire_outbox_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id uuid,
  stage_key text,
  event_type text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz
);

CREATE TABLE IF NOT EXISTS morpheuswire_invalidations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id text NOT NULL,
  run_id uuid,
  cause text NOT NULL,
  graph_content_hash text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS morpheuswire_artifact_edges (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  parent_artifact_id text NOT NULL,
  child_artifact_id text NOT NULL,
  edge_role text NOT NULL DEFAULT 'input',
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Service-role oriented: enable RLS; no public policies (gateway uses service role / membership checks).
ALTER TABLE morpheuswire_pipeline_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheuswire_stage_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheuswire_work_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheuswire_work_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheuswire_outbox_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheuswire_invalidations ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheuswire_artifact_edges ENABLE ROW LEVEL SECURITY;
