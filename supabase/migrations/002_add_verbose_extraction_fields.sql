-- Migration 002: Add verbose extraction fields
-- Adds columns for rich entity data from LLM extraction

-- Add description column for entity descriptions
ALTER TABLE gaia_bible_extraction_results 
ADD COLUMN IF NOT EXISTS description TEXT;

-- Add inferred_details JSONB for structured inferred data
-- Contains: age_range, occupation, social_status, personality_traits, motivations, skills, etc.
ALTER TABLE gaia_bible_extraction_results 
ADD COLUMN IF NOT EXISTS inferred_details JSONB DEFAULT '{}';

-- Add relationships JSONB array for entity relationships
-- Format: ["[CHAR_MEI] -> loves -> [CHAR_LIN]", ...]
ALTER TABLE gaia_bible_extraction_results 
ADD COLUMN IF NOT EXISTS relationships JSONB DEFAULT '[]';

-- Add narrative_role for story function
ALTER TABLE gaia_bible_extraction_results 
ADD COLUMN IF NOT EXISTS narrative_role TEXT;

-- Add visual_details for visual descriptions
ALTER TABLE gaia_bible_extraction_results 
ADD COLUMN IF NOT EXISTS visual_details TEXT;

-- Add emotional_tone for mood/atmosphere
ALTER TABLE gaia_bible_extraction_results 
ADD COLUMN IF NOT EXISTS emotional_tone TEXT;

-- Create index on description for text search
CREATE INDEX IF NOT EXISTS idx_extractions_description 
ON gaia_bible_extraction_results USING gin(to_tsvector('english', description));

-- Comment on columns for documentation
COMMENT ON COLUMN gaia_bible_extraction_results.description IS 'Full paragraph description of the entity';
COMMENT ON COLUMN gaia_bible_extraction_results.inferred_details IS 'Structured inferred data: age_range, occupation, personality_traits, etc.';
COMMENT ON COLUMN gaia_bible_extraction_results.relationships IS 'Array of relationship strings in format [TAG] -> relation -> [TAG]';
COMMENT ON COLUMN gaia_bible_extraction_results.narrative_role IS 'Story function: protagonist, antagonist, setting, macguffin, etc.';
COMMENT ON COLUMN gaia_bible_extraction_results.visual_details IS 'Visual description for art/reference';
COMMENT ON COLUMN gaia_bible_extraction_results.emotional_tone IS 'Mood/atmosphere associated with entity';

