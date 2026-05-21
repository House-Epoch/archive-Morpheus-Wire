-- Morpheus Pipeline Schema — New tables for morpheuswire_plan.md
--
-- This migration ADDS new tables only. No existing tables are altered or removed.
-- These tables support the new pipeline architecture:
--   - Beat/Frame sensitivity packs (§3.3)
--   - Scene/Frame context packs (§4.4, §4.5.5)
--   - Morpheus job orchestration (§5.1)
--   - Ripple wave directive logs (§4.5.4)

-- ═══════════════════════════════════════════════════════════════════════════════
-- Morpheus Job — top-level orchestration record (§5.1)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_jobs (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id    uuid NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  state         text NOT NULL DEFAULT 'draft'
    CHECK (state IN (
      'draft','normalizing','outlining','story_planning',
      'awaiting_outline_approval','ref_generating','beat_writing',
      'awaiting_script_approval','frame_writing','assembled','done',
      'outline_rejected','script_rejected','ref_service_unavailable',
      'awaiting_approval_expired','agent_failure_unrecoverable'
    )),
  job_input     jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_jobs_project ON morpheus_jobs(project_id);
CREATE INDEX IF NOT EXISTS idx_morpheus_jobs_state   ON morpheus_jobs(state);

-- ═══════════════════════════════════════════════════════════════════════════════
-- Stage records — per-stage execution metadata (§5.1)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_stage_records (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id      uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  stage_name  text NOT NULL,
  status      text NOT NULL DEFAULT 'pending',
  started_at  timestamptz,
  ended_at    timestamptz,
  cost        numeric(12,6) DEFAULT 0,
  retries     int DEFAULT 0,
  metadata    jsonb DEFAULT '{}'::jsonb,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_stages_job ON morpheus_stage_records(job_id);

-- ═══════════════════════════════════════════════════════════════════════════════
-- Approval records — outline + script gates (§4.3.5, §4.5.6)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_approval_records (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id       uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  gate_name    text NOT NULL CHECK (gate_name IN ('outline_approval','script_approval')),
  state        text NOT NULL DEFAULT 'pending'
    CHECK (state IN ('pending','approved','rejected','expired')),
  decided_by   text DEFAULT '',
  decided_at   timestamptz,
  notes        text DEFAULT '',
  edits        jsonb DEFAULT '[]'::jsonb,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_approvals_job ON morpheus_approval_records(job_id);

-- ═══════════════════════════════════════════════════════════════════════════════
-- Beat Sensitivity Packs — persisted per beat per wave (§3.3, §4.5)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_beat_sensitivity_packs (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id        uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  beat_id       text NOT NULL,
  pass_number   int NOT NULL DEFAULT 1,
  wave          text NOT NULL DEFAULT 'forward',
  pack_data     jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_bsp_job_beat ON morpheus_beat_sensitivity_packs(job_id, beat_id);

-- ═══════════════════════════════════════════════════════════════════════════════
-- Frame Sensitivity Packs — persisted per frame per wave (§3.3, §4.6)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_frame_sensitivity_packs (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id          uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  frame_id        text NOT NULL,
  parent_beat_id  text NOT NULL DEFAULT '',
  pass_number     int NOT NULL DEFAULT 1,
  wave            text NOT NULL DEFAULT 'forward',
  pack_data       jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_fsp_job_frame ON morpheus_frame_sensitivity_packs(job_id, frame_id);

-- ═══════════════════════════════════════════════════════════════════════════════
-- Scene Context Packs — deterministic joins for beat workers (§4.4)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_scene_context_packs (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id      uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  scene_id    text NOT NULL,
  pack_data   jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_scp_job_scene ON morpheus_scene_context_packs(job_id, scene_id);

-- ═══════════════════════════════════════════════════════════════════════════════
-- Frame Context Packs — deterministic joins for frame workers (§4.5.5)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_frame_context_packs (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id      uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  beat_id     text NOT NULL,
  pack_data   jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_fcp_job_beat ON morpheus_frame_context_packs(job_id, beat_id);

-- ═══════════════════════════════════════════════════════════════════════════════
-- Ripple directive log — tracks directives across waves (§4.5.4, §5.5)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_ripple_directives (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id            uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  level             text NOT NULL CHECK (level IN ('beat','frame')),
  wave_number       int NOT NULL,
  source_id         text NOT NULL,
  target_id         text NOT NULL,
  agent_type        text NOT NULL,
  directive_kind    text NOT NULL,
  directive_text    text NOT NULL DEFAULT '',
  satisfied         boolean DEFAULT false,
  conflict_reason   text DEFAULT '',
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_directives_job ON morpheus_ripple_directives(job_id);

-- ═══════════════════════════════════════════════════════════════════════════════
-- DSL artifacts — persisted agent outputs per stage (§5.4)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_dsl_artifacts (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id       uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  stage_name   text NOT NULL,
  artifact_tag text NOT NULL DEFAULT '',
  dsl_text     text NOT NULL DEFAULT '',
  metadata     jsonb DEFAULT '{}'::jsonb,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_artifacts_job ON morpheus_dsl_artifacts(job_id, stage_name);

-- ═══════════════════════════════════════════════════════════════════════════════
-- Reference records — per stable image ID (§3.9.3)
-- ═══════════════════════════════════════════════════════════════════════════════

CREATE TABLE IF NOT EXISTS morpheus_reference_records (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id            uuid NOT NULL REFERENCES morpheus_jobs(id) ON DELETE CASCADE,
  ref_id            text NOT NULL,
  variant_descriptor text NOT NULL DEFAULT '',
  request_dsl       text NOT NULL DEFAULT '',
  returned_url      text DEFAULT '',
  status            text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','generating','completed','failed')),
  retry_count       int DEFAULT 0,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_morpheus_refs_job ON morpheus_reference_records(job_id);

-- RLS: enable row-level security on all new tables (same pattern as existing tables)
ALTER TABLE morpheus_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_stage_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_approval_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_beat_sensitivity_packs ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_frame_sensitivity_packs ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_scene_context_packs ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_frame_context_packs ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_ripple_directives ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_dsl_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE morpheus_reference_records ENABLE ROW LEVEL SECURITY;
