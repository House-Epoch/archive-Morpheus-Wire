-- ============================================
-- ENTITY ARCHIVING MIGRATION
-- ============================================
-- Adds soft-delete archiving for entities and extraction results
-- Allows recovery of accidentally deleted or invalid entities

-- Add archived_at column to entities
ALTER TABLE gaia_bible_entities 
ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ DEFAULT NULL;

-- Add archived_at column to extraction results
ALTER TABLE gaia_bible_extraction_results 
ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ DEFAULT NULL;

-- Add archive_reason column for tracking why entity was archived
ALTER TABLE gaia_bible_entities 
ADD COLUMN IF NOT EXISTS archive_reason TEXT DEFAULT NULL;

ALTER TABLE gaia_bible_extraction_results 
ADD COLUMN IF NOT EXISTS archive_reason TEXT DEFAULT NULL;

-- Index for filtering out archived entities
CREATE INDEX IF NOT EXISTS idx_entities_archived ON gaia_bible_entities(archived_at) WHERE archived_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_extraction_archived ON gaia_bible_extraction_results(archived_at) WHERE archived_at IS NULL;

-- Update existing queries to exclude archived entities by default
-- This is handled in the application layer via repository methods

