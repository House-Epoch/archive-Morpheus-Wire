-- =============================================================================
-- Project Greenlight: Initial Database Schema
-- Supabase PostgreSQL + Row Level Security
-- =============================================================================

-- Enable UUID generation
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- =============================================================================
-- TABLES
-- =============================================================================

-- Projects: core table, all other tables reference this
CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    visual_style TEXT DEFAULT 'live_action',
    media_type TEXT DEFAULT 'standard',
    template TEXT DEFAULT 'feature_film',
    logline TEXT DEFAULT '',
    genre TEXT DEFAULT 'Drama',
    created_at TIMESTAMPTZ DEFAULT now(),
    last_modified TIMESTAMPTZ DEFAULT now(),
    UNIQUE(user_id, name)
);

CREATE INDEX idx_projects_user_id ON projects(user_id);
CREATE INDEX idx_projects_last_modified ON projects(last_modified DESC);

-- Pitches: text content for each project
CREATE TABLE pitches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    content TEXT DEFAULT '',
    updated_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE(project_id)
);

-- World configs: complete world bible stored as JSONB
CREATE TABLE world_configs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    config JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE(project_id)
);

-- Outlines: story outline variants and confirmed outline
CREATE TABLE outlines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    variants JSONB DEFAULT '{}'::jsonb,
    selected_variant TEXT,
    confirmed_beats JSONB DEFAULT '[]'::jsonb,
    confirmed_outline JSONB DEFAULT NULL,
    status TEXT DEFAULT 'pending',
    confirmed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE(project_id)
);

-- Visual scripts: director output (frame-by-frame breakdown)
CREATE TABLE visual_scripts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    script JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE(project_id)
);

-- Storyboard prompts: editable frame prompts
CREATE TABLE storyboard_prompts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    prompts JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE(project_id)
);

-- Ingestion data: extracted and confirmed entities from document processing
CREATE TABLE ingestion_data (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    chunks JSONB DEFAULT '[]'::jsonb,
    extracted_entities JSONB DEFAULT '{}'::jsonb,
    confirmed_entities JSONB DEFAULT '{}'::jsonb,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE(project_id)
);

-- Checkpoints: versioned snapshots of project state
CREATE TABLE checkpoints (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    checkpoint_type TEXT DEFAULT 'manual',
    data_snapshot JSONB DEFAULT '{}'::jsonb,
    files_archived JSONB DEFAULT '[]'::jsonb,
    frames_archived INT DEFAULT 0,
    total_frames INT DEFAULT 0,
    total_scenes INT DEFAULT 0,
    file_size_bytes BIGINT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_checkpoints_project_id ON checkpoints(project_id);

-- Frame versions: iteration history for individual frames
CREATE TABLE frame_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    frame_id TEXT NOT NULL,
    version_number INT NOT NULL DEFAULT 1,
    image_storage_path TEXT,
    thumbnail_storage_path TEXT,
    healing_notes TEXT DEFAULT '',
    continuity_score FLOAT DEFAULT 0.0,
    prompt_snapshot TEXT DEFAULT '',
    file_size_bytes BIGINT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_frame_versions_project_frame ON frame_versions(project_id, frame_id);

-- Pipeline runs: tracks pipeline execution status (replaces in-memory dict)
CREATE TABLE pipeline_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    pipeline_type TEXT NOT NULL,
    status TEXT DEFAULT 'initializing',
    progress FLOAT DEFAULT 0.0,
    message TEXT DEFAULT '',
    logs JSONB DEFAULT '[]'::jsonb,
    stages JSONB DEFAULT '[]'::jsonb,
    metadata JSONB DEFAULT '{}'::jsonb,
    started_at TIMESTAMPTZ DEFAULT now(),
    completed_at TIMESTAMPTZ,
    error TEXT
);

CREATE INDEX idx_pipeline_runs_project_id ON pipeline_runs(project_id);
CREATE INDEX idx_pipeline_runs_status ON pipeline_runs(status);

-- =============================================================================
-- ROW LEVEL SECURITY
-- =============================================================================

-- Projects: users can only access their own projects
ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_projects" ON projects FOR ALL
    USING (auth.uid() = user_id);

-- All child tables: access through project ownership
ALTER TABLE pitches ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_pitches" ON pitches FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE world_configs ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_world_configs" ON world_configs FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE outlines ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_outlines" ON outlines FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE visual_scripts ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_visual_scripts" ON visual_scripts FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE storyboard_prompts ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_storyboard_prompts" ON storyboard_prompts FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE ingestion_data ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_ingestion_data" ON ingestion_data FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE checkpoints ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_checkpoints" ON checkpoints FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE frame_versions ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_frame_versions" ON frame_versions FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE pipeline_runs ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_pipeline_runs" ON pipeline_runs FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

-- =============================================================================
-- STORAGE BUCKETS
-- =============================================================================
-- Note: Run these via Supabase dashboard or supabase CLI, not raw SQL.
-- Included here for reference.

-- INSERT INTO storage.buckets (id, name, public) VALUES ('reference-images', 'reference-images', false);
-- INSERT INTO storage.buckets (id, name, public) VALUES ('storyboard-frames', 'storyboard-frames', false);
-- INSERT INTO storage.buckets (id, name, public) VALUES ('uploads', 'uploads', false);
-- INSERT INTO storage.buckets (id, name, public) VALUES ('checkpoint-images', 'checkpoint-images', false);

-- Storage RLS: users can manage files under their own project IDs
-- CREATE POLICY "users_manage_own_files" ON storage.objects FOR ALL
--     USING (
--         (storage.foldername(name))[1] IN (
--             SELECT id::text FROM projects WHERE user_id = auth.uid()
--         )
--     );

-- =============================================================================
-- HELPER FUNCTIONS
-- =============================================================================

-- Auto-update last_modified on projects when child tables change
CREATE OR REPLACE FUNCTION update_project_last_modified()
RETURNS TRIGGER AS $$
BEGIN
    UPDATE projects SET last_modified = now() WHERE id = NEW.project_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

CREATE TRIGGER trg_pitches_update_project
    AFTER INSERT OR UPDATE ON pitches
    FOR EACH ROW EXECUTE FUNCTION update_project_last_modified();

CREATE TRIGGER trg_world_configs_update_project
    AFTER INSERT OR UPDATE ON world_configs
    FOR EACH ROW EXECUTE FUNCTION update_project_last_modified();

CREATE TRIGGER trg_outlines_update_project
    AFTER INSERT OR UPDATE ON outlines
    FOR EACH ROW EXECUTE FUNCTION update_project_last_modified();

CREATE TRIGGER trg_visual_scripts_update_project
    AFTER INSERT OR UPDATE ON visual_scripts
    FOR EACH ROW EXECUTE FUNCTION update_project_last_modified();

CREATE TRIGGER trg_storyboard_prompts_update_project
    AFTER INSERT OR UPDATE ON storyboard_prompts
    FOR EACH ROW EXECUTE FUNCTION update_project_last_modified();
