-- =============================================================================
-- Storyboard v2 Schema
-- 
-- Adds tables for:
-- - Prompt versioning
-- - Composition settings
-- - Undo/redo stack
-- - Reference cache
-- - Timeline data
-- =============================================================================

-- Enable UUID generation
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- =============================================================================
-- SCENES TABLE
-- Hierarchical organization of storyboard scenes
-- =============================================================================

CREATE TABLE storyboard_scenes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES production_runs(id) ON DELETE CASCADE,
    
    -- Identification
    scene_number INT NOT NULL,
    title TEXT DEFAULT '',
    summary TEXT DEFAULT '',
    
    -- Setting
    location TEXT DEFAULT '',
    time_of_day TEXT DEFAULT 'day',
    
    -- Cast
    characters_present JSONB DEFAULT '[]'::jsonb,
    
    -- Narrative
    narrative_beat TEXT DEFAULT '',
    emotional_arc TEXT DEFAULT '',
    
    -- Timing (for video)
    target_duration FLOAT DEFAULT 0,
    actual_duration FLOAT DEFAULT 0,
    
    -- UI state
    collapsed BOOLEAN DEFAULT false,
    color_code TEXT DEFAULT NULL,
    
    -- Metadata
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),
    
    -- Constraints
    UNIQUE(project_id, run_id, scene_number)
);

CREATE INDEX idx_storyboard_scenes_project ON storyboard_scenes(project_id);
CREATE INDEX idx_storyboard_scenes_run ON storyboard_scenes(run_id);
CREATE INDEX idx_storyboard_scenes_number ON storyboard_scenes(scene_number);

-- =============================================================================
-- STORYBOARD FRAMES V2 TABLE
-- Enhanced frames with composition control and versioning
-- =============================================================================

CREATE TABLE storyboard_frames_v2 (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    frame_id TEXT NOT NULL,  -- User-facing ID like "S01.F02"
    
    -- Hierarchy
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES production_runs(id) ON DELETE CASCADE,
    scene_id UUID REFERENCES storyboard_scenes(id) ON DELETE CASCADE,
    
    -- Sequence numbers
    frame_number INT NOT NULL,           -- Global sequence
    scene_frame_number INT NOT NULL,     -- Within scene
    
    -- Content
    caption TEXT DEFAULT '',
    action TEXT DEFAULT '',
    dialogue TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    emotional_beat TEXT DEFAULT '',
    
    -- Entities
    characters JSONB DEFAULT '[]'::jsonb,
    location TEXT DEFAULT '',
    props JSONB DEFAULT '[]'::jsonb,
    
    -- Composition (stored as JSONB for flexibility)
    composition JSONB DEFAULT '{}'::jsonb,
    
    -- Prompts
    image_prompt TEXT DEFAULT '',
    style_suffix TEXT DEFAULT '',
    negative_prompt TEXT DEFAULT '',
    
    -- Generation status
    status TEXT DEFAULT 'pending',  -- pending, preview-generating, preview-ready, generating, complete, error, outdated
    
    -- Images
    preview_image_url TEXT,
    preview_generated_at TIMESTAMPTZ,
    
    final_image_url TEXT,
    final_image_storage_path TEXT,
    generated_at TIMESTAMPTZ,
    
    -- Generation metadata
    model_used TEXT DEFAULT '',
    generation_time_ms INT DEFAULT 0,
    seed BIGINT,
    
    -- Video-specific
    duration_seconds FLOAT DEFAULT 4.0,
    transition_in TEXT DEFAULT 'cut',
    transition_out TEXT DEFAULT 'cut',
    video_url TEXT,
    
    -- Versioning
    current_version INT DEFAULT 1,
    
    -- Relationships & Continuity (stored as JSONB)
    relationships JSONB DEFAULT '{}'::jsonb,
    continuity JSONB DEFAULT '{}'::jsonb,
    
    -- Reference tracking
    resolved_refs JSONB DEFAULT '{}'::jsonb,
    ref_checksum TEXT DEFAULT '',
    
    -- Timeline position
    timeline_start FLOAT DEFAULT 0,
    timeline_end FLOAT DEFAULT 4.0,
    
    -- Metadata
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),
    
    -- Constraints
    UNIQUE(project_id, run_id, frame_number)
);

CREATE INDEX idx_frames_v2_project ON storyboard_frames_v2(project_id);
CREATE INDEX idx_frames_v2_run ON storyboard_frames_v2(run_id);
CREATE INDEX idx_frames_v2_scene ON storyboard_frames_v2(scene_id);
CREATE INDEX idx_frames_v2_frame_number ON storyboard_frames_v2(frame_number);
CREATE INDEX idx_frames_v2_status ON storyboard_frames_v2(status);

-- =============================================================================
-- PROMPT VERSIONS TABLE
-- Version history for frame prompts
-- =============================================================================

CREATE TABLE prompt_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    version_id TEXT NOT NULL UNIQUE,
    
    -- References
    frame_id UUID NOT NULL REFERENCES storyboard_frames_v2(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    
    -- Version info
    version_number INT NOT NULL,
    parent_version_id TEXT,  -- For branching
    is_branch BOOLEAN DEFAULT false,
    branch_name TEXT,
    
    -- Content (snapshot of frame at this version)
    image_prompt TEXT DEFAULT '',
    caption TEXT DEFAULT '',
    dialogue TEXT DEFAULT '',
    composition JSONB DEFAULT '{}'::jsonb,
    characters JSONB DEFAULT '[]'::jsonb,
    location TEXT DEFAULT '',
    props JSONB DEFAULT '[]'::jsonb,
    
    -- Generation settings
    model TEXT DEFAULT 'flux_2_pro',
    visual_style TEXT DEFAULT 'live_action',
    
    -- Metadata
    created_at TIMESTAMPTZ DEFAULT now(),
    created_by TEXT DEFAULT '',  -- User ID or 'system'
    change_summary TEXT DEFAULT '',
    
    UNIQUE(frame_id, version_number)
);

CREATE INDEX idx_prompt_versions_frame ON prompt_versions(frame_id);
CREATE INDEX idx_prompt_versions_project ON prompt_versions(project_id);
CREATE INDEX idx_prompt_versions_number ON prompt_versions(version_number);

-- =============================================================================
-- UNDO/REDO STACK TABLE
-- Persistent undo/redo for storyboard editing
-- =============================================================================

CREATE TABLE undo_stacks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    stack_id TEXT NOT NULL UNIQUE,
    
    -- Ownership
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES production_runs(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    
    -- Stack data (stored as JSONB array)
    actions JSONB DEFAULT '[]'::jsonb,
    current_position INT DEFAULT -1,
    max_stack_size INT DEFAULT 50,
    
    -- Metadata
    created_at TIMESTAMPTZ DEFAULT now(),
    last_action_at TIMESTAMPTZ,
    
    UNIQUE(project_id, run_id, user_id)
);

CREATE INDEX idx_undo_stacks_project ON undo_stacks(project_id);
CREATE INDEX idx_undo_stacks_user ON undo_stacks(user_id);

-- =============================================================================
-- REFERENCE USAGE CACHE TABLE
-- Tracks which references are used by which frames
-- =============================================================================

CREATE TABLE reference_usage_cache (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Ownership
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES production_runs(id) ON DELETE CASCADE,
    
    -- Frame reference mapping
    frame_id UUID NOT NULL REFERENCES storyboard_frames_v2(id) ON DELETE CASCADE,
    
    -- References used by this frame: {entity_tag: filename}
    resolved_refs JSONB DEFAULT '{}'::jsonb,
    ref_checksum TEXT DEFAULT '',
    
    -- Metadata
    last_used TIMESTAMPTZ DEFAULT now(),
    created_at TIMESTAMPTZ DEFAULT now(),
    
    UNIQUE(project_id, run_id, frame_id)
);

CREATE INDEX idx_ref_usage_project ON reference_usage_cache(project_id);
CREATE INDEX idx_ref_usage_run ON reference_usage_cache(run_id);
CREATE INDEX idx_ref_usage_frame ON reference_usage_cache(frame_id);
CREATE INDEX idx_ref_usage_checksum ON reference_usage_cache(ref_checksum);

-- =============================================================================
-- TIMELINE DATA TABLE
-- Visual timeline configuration and state
-- =============================================================================

CREATE TABLE timeline_data (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Ownership
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id UUID REFERENCES production_runs(id) ON DELETE CASCADE,
    
    -- Time settings
    total_duration FLOAT DEFAULT 0,
    time_scale FLOAT DEFAULT 1.0,
    
    -- Tracks (stored as JSONB)
    tracks JSONB DEFAULT '[]'::jsonb,
    
    -- Scene boundaries: [(time, scene_id), ...]
    scene_boundaries JSONB DEFAULT '[]'::jsonb,
    
    -- Markers
    markers JSONB DEFAULT '[]'::jsonb,
    
    -- State
    playhead_position FLOAT DEFAULT 0,
    zoom_level FLOAT DEFAULT 1.0,
    selected_clip_ids JSONB DEFAULT '[]'::jsonb,
    
    -- Metadata
    updated_at TIMESTAMPTZ DEFAULT now(),
    created_at TIMESTAMPTZ DEFAULT now(),
    
    UNIQUE(project_id, run_id)
);

CREATE INDEX idx_timeline_project ON timeline_data(project_id);
CREATE INDEX idx_timeline_run ON timeline_data(run_id);

-- =============================================================================
-- COMPOSITION TEMPLATES TABLE
-- Reusable composition presets
-- =============================================================================

CREATE TABLE composition_templates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_id TEXT NOT NULL UNIQUE,
    
    -- Info
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    
    -- Composition settings
    composition JSONB NOT NULL,
    
    -- Categorization
    tags JSONB DEFAULT '[]'::jsonb,
    shot_type TEXT DEFAULT '',
    
    -- Ownership (null = global template)
    created_by TEXT,
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    
    -- Metadata
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),
    usage_count INT DEFAULT 0
);

CREATE INDEX idx_comp_templates_project ON composition_templates(project_id);
CREATE INDEX idx_comp_templates_shot_type ON composition_templates(shot_type);

-- =============================================================================
-- ROW LEVEL SECURITY
-- =============================================================================

ALTER TABLE storyboard_scenes ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_scenes" ON storyboard_scenes FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE storyboard_frames_v2 ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_frames" ON storyboard_frames_v2 FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE prompt_versions ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_versions" ON prompt_versions FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE undo_stacks ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_undo" ON undo_stacks FOR ALL
    USING (user_id = auth.uid()::text);

ALTER TABLE reference_usage_cache ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_ref_cache" ON reference_usage_cache FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE timeline_data ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_timeline" ON timeline_data FOR ALL
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

ALTER TABLE composition_templates ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users_own_templates" ON composition_templates FOR ALL
    USING (created_by = auth.uid()::text OR project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

-- =============================================================================
-- TRIGGERS
-- =============================================================================

-- Auto-update updated_at on storyboard_frames_v2
CREATE OR REPLACE FUNCTION update_frame_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_frames_v2_updated_at
    BEFORE UPDATE ON storyboard_frames_v2
    FOR EACH ROW EXECUTE FUNCTION update_frame_updated_at();

-- Auto-update updated_at on storyboard_scenes
CREATE TRIGGER trg_scenes_updated_at
    BEFORE UPDATE ON storyboard_scenes
    FOR EACH ROW EXECUTE FUNCTION update_frame_updated_at();

-- Auto-update project last_modified when frames change
CREATE OR REPLACE FUNCTION update_project_from_frame()
RETURNS TRIGGER AS $$
BEGIN
    UPDATE projects SET last_modified = now() WHERE id = NEW.project_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_frame_update_project
    AFTER INSERT OR UPDATE ON storyboard_frames_v2
    FOR EACH ROW EXECUTE FUNCTION update_project_from_frame();

-- =============================================================================
-- DEFAULT TEMPLATES
-- =============================================================================

INSERT INTO composition_templates (template_id, name, description, composition, tags, shot_type) VALUES
('est_wide', 'Wide Establishing', 'Wide shot to establish location and context', 
 '{"shot_type": "WS", "angle": "EL", "movement": "static", "subject_position": "center", "lens": {"focal_length_mm": 24}}',
 '["establishing", "wide"]', 'WS'),

('dialogue_ots', 'Dialogue OTS', 'Over-the-shoulder for dialogue scenes',
 '{"shot_type": "OTS", "angle": "EL", "movement": "static", "subject_position": "left-third", "lens": {"focal_length_mm": 50}}',
 '["dialogue", "intimate"]', 'OTS'),

('emotional_cu', 'Emotional Close-Up', 'Close-up for emotional beats',
 '{"shot_type": "CU", "angle": "EL", "movement": "static", "subject_position": "rule-of-thirds", "lens": {"focal_length_mm": 85, "depth_of_field": "shallow"}}',
 '["emotional", "intimate", "shallow-dof"]', 'CU'),

('action_tracking', 'Action Tracking', 'Following movement with camera',
 '{"shot_type": "MS", "angle": "EL", "movement": "tracking", "subject_position": "center", "lens": {"focal_length_mm": 35}}',
 '["action", "movement"]', 'MS'),

('power_low', 'Power Low Angle', 'Low angle to convey power/dominance',
 '{"shot_type": "MWS", "angle": "LA", "movement": "static", "subject_position": "center", "lens": {"focal_length_mm": 24}}',
 '["power", "dramatic"]', 'MWS');

-- =============================================================================
-- RPC FUNCTIONS
-- =============================================================================

-- Increment template usage count
CREATE OR REPLACE FUNCTION increment_template_usage(template_id TEXT)
RETURNS VOID AS $$
BEGIN
    UPDATE composition_templates 
    SET usage_count = usage_count + 1, updated_at = now()
    WHERE template_id = $1;
END;
$$ LANGUAGE plpgsql;
