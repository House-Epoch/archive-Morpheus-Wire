-- Migration 012: Add project lifecycle status field
-- Valid values: initializing (world builder pending), ready (complete), error (pipeline failed)

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'projects' AND column_name = 'status'
    ) THEN
        ALTER TABLE projects ADD COLUMN status TEXT NOT NULL DEFAULT 'ready';
        COMMENT ON COLUMN projects.status IS 'Project lifecycle status. Valid values: initializing (world builder pipeline pending), ready (fully built), error (pipeline failed)';
    END IF;
END
$$;

-- Ensure all existing projects are marked ready
UPDATE projects SET status = 'ready' WHERE status IS NULL OR status = '';
