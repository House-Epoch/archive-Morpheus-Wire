-- Add source_text column to ingestion_data table
-- Stores the full script/pitch text so CineProAgent can extract story beats
ALTER TABLE ingestion_data ADD COLUMN IF NOT EXISTS source_text TEXT DEFAULT '';
