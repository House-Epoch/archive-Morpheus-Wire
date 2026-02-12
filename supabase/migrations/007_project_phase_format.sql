-- Migration 007: Add phase tracking and output format to projects
-- Sprint 1: Clean Greenlight — v2/beta architecture

-- Add current_phase to track where the project is in the pipeline
ALTER TABLE projects ADD COLUMN IF NOT EXISTS current_phase text DEFAULT 'ingestion';

-- Add output_format to store the user's chosen production format
ALTER TABLE projects ADD COLUMN IF NOT EXISTS output_format text DEFAULT NULL;

-- Add constraint for valid phases
-- Phases: ingestion → world_building → confirmed → producing → editing → exported
ALTER TABLE projects ADD CONSTRAINT projects_phase_check
  CHECK (current_phase IN ('ingestion', 'world_building', 'confirmed', 'producing', 'editing', 'exported'));

-- Add constraint for valid output formats
ALTER TABLE projects ADD CONSTRAINT projects_format_check
  CHECK (output_format IS NULL OR output_format IN ('comic', 'video', 'storyboard'));

-- Comment for documentation
COMMENT ON COLUMN projects.current_phase IS 'Current pipeline phase: ingestion → world_building → confirmed → producing → editing → exported';
COMMENT ON COLUMN projects.output_format IS 'Chosen output format: comic, video, or storyboard (NULL until user selects)';
