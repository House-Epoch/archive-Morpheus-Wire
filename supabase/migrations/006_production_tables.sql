-- ============================================================================
-- 006: Production tables for CineProAgent + Lucidboard integration
-- ============================================================================

-- Production runs — tracks the full CineProAgent → Lucidboard pipeline
CREATE TABLE IF NOT EXISTS production_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status TEXT DEFAULT 'initializing',
    progress FLOAT DEFAULT 0.0,

    -- CineProAgent tracking
    cinepro_session_id TEXT,
    cinepro_status TEXT DEFAULT 'pending',
    cinepro_cost DECIMAL(10,4) DEFAULT 0,

    -- Lucidboard tracking
    lucidboard_storyboard_id TEXT,
    lucidboard_status TEXT DEFAULT 'pending',
    lucidboard_cost DECIMAL(10,4) DEFAULT 0,

    -- Prompt counts from CineProAgent
    image_prompts_count INT DEFAULT 0,
    video_prompts_count INT DEFAULT 0,
    dialogue_prompts_count INT DEFAULT 0,
    sound_prompts_count INT DEFAULT 0,

    -- Asset counts from Lucidboard
    images_generated INT DEFAULT 0,
    videos_generated INT DEFAULT 0,
    audio_generated INT DEFAULT 0,

    -- Config and logs
    generation_config JSONB DEFAULT '{}'::jsonb,
    logs JSONB DEFAULT '[]'::jsonb,

    -- Timestamps
    started_at TIMESTAMPTZ DEFAULT now(),
    completed_at TIMESTAMPTZ,
    error TEXT
);

-- Production mappings — links Greenlight projects to external service IDs
CREATE TABLE IF NOT EXISTS production_mappings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID UNIQUE NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    cinepro_session_id TEXT,
    lucidboard_storyboard_id TEXT,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_production_runs_project ON production_runs(project_id);
CREATE INDEX IF NOT EXISTS idx_production_runs_status ON production_runs(status);

-- ============================================================================
-- RLS Policies (same pattern as pipeline_runs)
-- ============================================================================

ALTER TABLE production_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE production_mappings ENABLE ROW LEVEL SECURITY;

-- production_runs: users can read their own runs (via project ownership)
CREATE POLICY "Users can read own production runs"
    ON production_runs FOR SELECT
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

-- production_runs: service role can do everything (for background tasks)
CREATE POLICY "Service role full access on production_runs"
    ON production_runs FOR ALL
    USING (auth.role() = 'service_role');

-- production_mappings: users can read their own mappings
CREATE POLICY "Users can read own production mappings"
    ON production_mappings FOR SELECT
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

-- production_mappings: service role can do everything
CREATE POLICY "Service role full access on production_mappings"
    ON production_mappings FOR ALL
    USING (auth.role() = 'service_role');

-- RPC for atomic log append (same pattern as pipeline_runs)
CREATE OR REPLACE FUNCTION append_production_log(run_id UUID, log_entry TEXT)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
BEGIN
    UPDATE production_runs
    SET logs = logs || to_jsonb(log_entry)
    WHERE id = run_id;
END;
$$;
