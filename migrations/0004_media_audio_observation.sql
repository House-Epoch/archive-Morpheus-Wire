-- Media owns immutable asset provenance. No cross-owner tables or triggers.
BEGIN;
ALTER TABLE media_private.assets ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}'::jsonb;
COMMIT;
