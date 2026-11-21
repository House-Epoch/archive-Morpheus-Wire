-- Link auto-references pipeline back to the parent world builder run
-- so the frontend can discover and poll reference generation progress.
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS linked_ref_pipeline_id UUID;
