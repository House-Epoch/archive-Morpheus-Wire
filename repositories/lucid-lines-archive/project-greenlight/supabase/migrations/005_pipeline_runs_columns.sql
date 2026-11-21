-- Add missing columns to pipeline_runs for progress tracking
-- These columns support real-time progress UI for all pipeline types

-- Current stage name (e.g. "Generate Frames", "Save Outputs")
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS current_stage TEXT;

-- Item-based progress (storyboard frames, director scenes)
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS current_item TEXT;
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS total_items INTEGER DEFAULT 0;
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS completed_items INTEGER DEFAULT 0;

-- Field-based progress (world builder fields)
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS total_fields INTEGER DEFAULT 0;
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS completed_fields INTEGER DEFAULT 0;

-- Time-based progress (outline generator estimated duration)
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS estimated_duration_s INTEGER;

-- Pipeline-specific result data
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS variants JSONB;
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS field_updates JSONB;
