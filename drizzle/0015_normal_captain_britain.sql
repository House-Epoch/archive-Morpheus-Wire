ALTER TABLE "dialogue_audio" ADD COLUMN IF NOT EXISTS "group_audio_url" text;--> statement-breakpoint
ALTER TABLE "dialogue_audio" ADD COLUMN IF NOT EXISTS "group_id" varchar(64);--> statement-breakpoint
ALTER TABLE "dialogue_audio" ADD COLUMN IF NOT EXISTS "offset_ms" integer;--> statement-breakpoint
ALTER TABLE "dialogue_audio" ADD COLUMN IF NOT EXISTS "duration_ms" integer;--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN IF NOT EXISTS "tag" varchar(255);--> statement-breakpoint
ALTER TABLE "point_entity_presence" ADD COLUMN IF NOT EXISTS "character_name" varchar(255);--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN IF NOT EXISTS "location_id" uuid;--> statement-breakpoint
DO $$ BEGIN
  -- Drop the old global unique on tag if it exists
  IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'entities_tag_unique') THEN
    ALTER TABLE "entities" DROP CONSTRAINT "entities_tag_unique";
  END IF;
  -- Add composite unique on (source_id, tag) matching Drizzle schema
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'entities_source_tag_unique') THEN
    ALTER TABLE "entities" ADD CONSTRAINT "entities_source_tag_unique" UNIQUE("source_id", "tag");
  END IF;
END $$;--> statement-breakpoint
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'points_location_id_entities_id_fk') THEN
    ALTER TABLE "points" ADD CONSTRAINT "points_location_id_entities_id_fk" FOREIGN KEY ("location_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;
  END IF;
END $$;

-- BACKFILL NOTE: Existing rows in point_characters need manual migration to
-- point_entity_presence. The new table adds entity_type, origin, and a unique
-- constraint on (point_id, entity_id). A backfill script should:
--   1. JOIN point_characters with entities to get entity_type
--   2. INSERT INTO point_entity_presence with origin='pipeline'
--   3. Skip duplicates (ON CONFLICT DO NOTHING)
-- This migration does NOT perform the backfill automatically.