DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'entity_aliases'
      AND column_name = 'alias'
  ) AND NOT EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'entity_aliases'
      AND column_name = 'alias_name'
  ) THEN
    ALTER TABLE "entity_aliases" RENAME COLUMN "alias" TO "alias_name";
  END IF;
END $$;
--> statement-breakpoint

ALTER TABLE "entity_aliases" ADD COLUMN IF NOT EXISTS "alias_type" varchar(50);--> statement-breakpoint
ALTER TABLE "entity_aliases" ADD COLUMN IF NOT EXISTS "origin" varchar(50);--> statement-breakpoint
UPDATE "entity_aliases" SET "alias_type" = COALESCE("alias_type", 'nickname');--> statement-breakpoint
UPDATE "entity_aliases" SET "origin" = COALESCE("origin", 'user');--> statement-breakpoint
ALTER TABLE "entity_aliases" ALTER COLUMN "alias_name" SET NOT NULL;--> statement-breakpoint
ALTER TABLE "entity_aliases" ALTER COLUMN "alias_type" SET DEFAULT 'nickname';--> statement-breakpoint
ALTER TABLE "entity_aliases" ALTER COLUMN "alias_type" SET NOT NULL;--> statement-breakpoint
ALTER TABLE "entity_aliases" ALTER COLUMN "origin" SET DEFAULT 'user';--> statement-breakpoint
ALTER TABLE "entity_aliases" ALTER COLUMN "origin" SET NOT NULL;--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "entity_aliases_entity_id_idx" ON "entity_aliases" USING btree ("entity_id");--> statement-breakpoint
CREATE UNIQUE INDEX IF NOT EXISTS "entity_aliases_unique" ON "entity_aliases" USING btree ("entity_id", "alias_name");--> statement-breakpoint
--> statement-breakpoint

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'world_detail_type') THEN
    CREATE TYPE "public"."world_detail_type" AS ENUM (
      'faction',
      'culture',
      'technology',
      'religion',
      'magic_system',
      'organization',
      'economy',
      'custom'
    );
  END IF;
END $$;
--> statement-breakpoint

ALTER TABLE "entities" ADD COLUMN IF NOT EXISTS "role_tag" varchar(255);--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN IF NOT EXISTS "tag" varchar(255);--> statement-breakpoint

UPDATE "entities"
SET "role_tag" = COALESCE("role_tag", "detail_type"::text)
WHERE "entity_type"::text = 'character'
  AND "detail_type" IS NOT NULL
  AND "role_tag" IS NULL;
--> statement-breakpoint

UPDATE "entities"
SET "tag" = COALESCE("tag", "detail_type"::text)
WHERE "entity_type"::text IN ('location', 'prop')
  AND "detail_type" IS NOT NULL
  AND "tag" IS NULL;
--> statement-breakpoint

-- detail_type is already world_detail_type after 0017 — cast CASE arms; never COALESCE(enum, '')
UPDATE "entities"
SET
  "entity_type" = 'world_detail',
  "detail_type" = CASE
    WHEN lower(COALESCE("detail_type"::text, '')) IN ('organization', 'corporation', 'company', 'agency', 'guild', 'family', 'team', 'alliance', 'coalition', 'enterprise', 'institution')
      THEN 'organization'::"public"."world_detail_type"
    ELSE 'faction'::"public"."world_detail_type"
  END
WHERE "entity_type"::text = 'faction';
--> statement-breakpoint

UPDATE "entities"
SET "detail_type" = NULL
WHERE "entity_type"::text <> 'world_detail'
  AND "detail_type" IS NOT NULL;
--> statement-breakpoint

DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'entities'
      AND column_name = 'detail_type'
      AND udt_name = 'text'
  ) THEN
    ALTER TABLE "entities"
      ALTER COLUMN "detail_type" TYPE "public"."world_detail_type"
      USING CASE
        WHEN "detail_type" IS NULL THEN NULL
        WHEN lower("detail_type"::text) IN ('faction', 'culture', 'technology', 'religion', 'magic_system', 'organization', 'economy', 'custom')
          THEN lower("detail_type"::text)::"public"."world_detail_type"
        WHEN lower("detail_type"::text) IN ('corporation', 'company', 'agency', 'guild', 'family', 'team', 'alliance', 'coalition', 'enterprise', 'institution')
          THEN 'organization'::"public"."world_detail_type"
        ELSE NULL
      END;
  END IF;
END $$;
--> statement-breakpoint

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'entity_type_v2') THEN
    CREATE TYPE "public"."entity_type_v2" AS ENUM (
      'character',
      'location',
      'prop',
      'world',
      'world_detail'
    );
  END IF;
END $$;
--> statement-breakpoint

ALTER TABLE "entities"
  ALTER COLUMN "entity_type" TYPE "public"."entity_type_v2"
  USING CASE
    WHEN "entity_type"::text IN ('character', 'chr') THEN 'character'::"public"."entity_type_v2"
    WHEN "entity_type"::text IN ('location', 'loc') THEN 'location'::"public"."entity_type_v2"
    WHEN "entity_type"::text IN ('prop', 'prp') THEN 'prop'::"public"."entity_type_v2"
    WHEN "entity_type"::text IN ('world', 'wld') THEN 'world'::"public"."entity_type_v2"
    ELSE 'world_detail'::"public"."entity_type_v2"
  END;
--> statement-breakpoint

-- Detach columns that still use the old entity_type enum before rename
ALTER TABLE "point_entity_presence" DROP COLUMN IF EXISTS "entity_type";--> statement-breakpoint
ALTER TABLE "scene_entity_presence" DROP COLUMN IF EXISTS "entity_type";--> statement-breakpoint
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'entity_type') THEN
    DROP TYPE "public"."entity_type";
  END IF;
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'entity_type_v2') THEN
    ALTER TYPE "public"."entity_type_v2" RENAME TO "entity_type";
  END IF;
END $$;
--> statement-breakpoint

CREATE INDEX IF NOT EXISTS "entities_project_id_idx" ON "entities" USING btree ("project_id");--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "entities_entity_type_idx" ON "entities" USING btree ("entity_type");--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "entities_source_id_idx" ON "entities" USING btree ("source_id");--> statement-breakpoint
--> statement-breakpoint

ALTER TABLE "point_entity_presence" ADD COLUMN IF NOT EXISTS "entity_type" "public"."entity_type";--> statement-breakpoint
DELETE FROM "point_entity_presence" pep
WHERE NOT EXISTS (
  SELECT 1
  FROM "entities" e
  WHERE e."id" = pep."entity_id"
);
--> statement-breakpoint
UPDATE "point_entity_presence" pep
SET "entity_type" = e."entity_type"
FROM "entities" e
WHERE e."id" = pep."entity_id"
  AND (pep."entity_type" IS NULL OR pep."entity_type"::text <> e."entity_type"::text);
--> statement-breakpoint
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM "point_entity_presence" WHERE "entity_type" IS NULL) THEN
    RAISE EXCEPTION 'point_entity_presence still contains unresolved entity_type values after orphan cleanup';
  END IF;
END $$;
--> statement-breakpoint
ALTER TABLE "point_entity_presence" ALTER COLUMN "entity_type" SET NOT NULL;--> statement-breakpoint
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'point_entity_presence_point_id_points_id_fk') THEN
    ALTER TABLE "point_entity_presence"
      ADD CONSTRAINT "point_entity_presence_point_id_points_id_fk"
      FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'point_entity_presence_entity_id_entities_id_fk') THEN
    ALTER TABLE "point_entity_presence"
      ADD CONSTRAINT "point_entity_presence_entity_id_entities_id_fk"
      FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;
  END IF;
END $$;
--> statement-breakpoint
--> statement-breakpoint

-- Align 0017 column names (category/field_value) with runtime schema (field_category/value)
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'entity_sub_entries' AND column_name = 'category'
  ) AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'entity_sub_entries' AND column_name = 'field_category'
  ) THEN
    ALTER TABLE "entity_sub_entries" RENAME COLUMN "category" TO "field_category";
  END IF;
  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'entity_sub_entries' AND column_name = 'field_value'
  ) AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'entity_sub_entries' AND column_name = 'value'
  ) THEN
    ALTER TABLE "entity_sub_entries" RENAME COLUMN "field_value" TO "value";
  END IF;
END $$;
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "entity_sub_entries_entity_id_idx" ON "entity_sub_entries" USING btree ("entity_id");--> statement-breakpoint
DROP INDEX IF EXISTS "entity_sub_entries_category_idx";--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "entity_sub_entries_category_idx" ON "entity_sub_entries" USING btree ("entity_id", "field_category");--> statement-breakpoint
ALTER TABLE "entity_sub_entries" DROP COLUMN IF EXISTS "source";--> statement-breakpoint
ALTER TABLE "entity_sub_entries" DROP COLUMN IF EXISTS "sort_order";--> statement-breakpoint
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'sub_entry_source') THEN
    DROP TYPE "public"."sub_entry_source";
  END IF;
END $$;
--> statement-breakpoint

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM "beats" LIMIT 1) THEN
    RAISE EXCEPTION '0020 requires beats to be empty before recreation';
  END IF;
  IF EXISTS (SELECT 1 FROM "beat_attachments" LIMIT 1) THEN
    RAISE EXCEPTION '0020 requires beat_attachments to be empty before recreation';
  END IF;
  IF EXISTS (SELECT 1 FROM "character_states" LIMIT 1) THEN
    RAISE EXCEPTION '0020 requires character_states to be empty before recreation';
  END IF;
  IF EXISTS (SELECT 1 FROM "scene_tags" LIMIT 1) THEN
    RAISE EXCEPTION '0020 requires scene_tags to be empty before recreation';
  END IF;
  IF EXISTS (SELECT 1 FROM "scene_entity_presence" LIMIT 1) THEN
    RAISE EXCEPTION '0020 requires scene_entity_presence to be empty before recreation';
  END IF;
END $$;
--> statement-breakpoint

DROP TABLE IF EXISTS "beat_attachments";--> statement-breakpoint
DROP TABLE IF EXISTS "character_states";--> statement-breakpoint
DROP TABLE IF EXISTS "beats";--> statement-breakpoint
DROP TABLE IF EXISTS "scene_tags";--> statement-breakpoint
DROP TABLE IF EXISTS "scene_entity_presence";--> statement-breakpoint
--> statement-breakpoint

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'attachment_type') THEN
    DROP TYPE "public"."attachment_type";
  END IF;
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'beat_type') THEN
    DROP TYPE "public"."beat_type";
  END IF;
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'beat_origin') THEN
    DROP TYPE "public"."beat_origin";
  END IF;
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'character_state_type') THEN
    DROP TYPE "public"."character_state_type";
  END IF;
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'scene_tag_added_by') THEN
    DROP TYPE "public"."scene_tag_added_by";
  END IF;
END $$;
--> statement-breakpoint

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'beat_type') THEN
    CREATE TYPE "public"."beat_type" AS ENUM ('action', 'dialogue', 'setting', 'relation', 'state');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'attachment_type') THEN
    CREATE TYPE "public"."attachment_type" AS ENUM ('dialogue', 'frame', 'signal');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'tag_provenance') THEN
    CREATE TYPE "public"."tag_provenance" AS ENUM ('user', 'auto', 'import');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'confidence_tier') THEN
    CREATE TYPE "public"."confidence_tier" AS ENUM ('high', 'low', 'unknown');
  END IF;
END $$;
--> statement-breakpoint

CREATE TABLE "beats" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "point_id" uuid NOT NULL,
  "ordinal" integer DEFAULT 0 NOT NULL,
  "beat_type" "public"."beat_type" NOT NULL,
  "item_entity_id" uuid,
  "item_text" varchar(512) NOT NULL,
  "verb_canonical" varchar(100),
  "verb_original" varchar(255),
  "object_entity_id" uuid,
  "object_text" text,
  "prose_span" text,
  "prose_offset_start" integer,
  "prose_offset_end" integer,
  "confidence" real,
  "confidence_tier" "public"."confidence_tier",
  "shorthand_line" text,
  "is_confirmed" boolean DEFAULT false NOT NULL,
  "beat_origin" varchar(50) DEFAULT 'tagger' NOT NULL,
  "is_attempted" boolean DEFAULT false NOT NULL,
  "created_at" timestamp with time zone DEFAULT now() NOT NULL,
  "updated_at" timestamp with time zone DEFAULT now() NOT NULL,
  CONSTRAINT "beats_point_id_points_id_fk" FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action,
  CONSTRAINT "beats_item_entity_id_entities_id_fk" FOREIGN KEY ("item_entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action,
  CONSTRAINT "beats_object_entity_id_entities_id_fk" FOREIGN KEY ("object_entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action
);--> statement-breakpoint

CREATE INDEX "beats_point_id_idx" ON "beats" USING btree ("point_id");--> statement-breakpoint
CREATE INDEX "beats_item_entity_id_idx" ON "beats" USING btree ("item_entity_id");--> statement-breakpoint
CREATE INDEX "beats_object_entity_id_idx" ON "beats" USING btree ("object_entity_id");--> statement-breakpoint
CREATE INDEX "beats_beat_type_idx" ON "beats" USING btree ("beat_type");--> statement-breakpoint
--> statement-breakpoint

CREATE TABLE "beat_attachments" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "beat_id" uuid NOT NULL,
  "attachment_type" "public"."attachment_type" NOT NULL,
  "ordinal" integer DEFAULT 0 NOT NULL,
  "speaker_entity_id" uuid,
  "content" text,
  "frame_description" text,
  "camera_direction" text,
  "signal_type" varchar(50),
  "signal_content" text,
  "created_at" timestamp with time zone DEFAULT now() NOT NULL,
  CONSTRAINT "beat_attachments_beat_id_beats_id_fk" FOREIGN KEY ("beat_id") REFERENCES "public"."beats"("id") ON DELETE cascade ON UPDATE no action,
  CONSTRAINT "beat_attachments_speaker_entity_id_entities_id_fk" FOREIGN KEY ("speaker_entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action
);--> statement-breakpoint

CREATE INDEX "beat_attachments_beat_id_idx" ON "beat_attachments" USING btree ("beat_id");--> statement-breakpoint
--> statement-breakpoint

CREATE TABLE "character_states" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "entity_id" uuid NOT NULL,
  "state_type" varchar(100) NOT NULL,
  "state_value" text NOT NULL,
  "trigger_beat_id" uuid NOT NULL,
  "resolution_beat_id" uuid,
  "created_at" timestamp with time zone DEFAULT now() NOT NULL,
  "updated_at" timestamp with time zone DEFAULT now() NOT NULL,
  CONSTRAINT "character_states_entity_id_entities_id_fk" FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action,
  CONSTRAINT "character_states_trigger_beat_id_beats_id_fk" FOREIGN KEY ("trigger_beat_id") REFERENCES "public"."beats"("id") ON DELETE cascade ON UPDATE no action,
  CONSTRAINT "character_states_resolution_beat_id_beats_id_fk" FOREIGN KEY ("resolution_beat_id") REFERENCES "public"."beats"("id") ON DELETE set null ON UPDATE no action
);--> statement-breakpoint

CREATE INDEX "character_states_entity_id_idx" ON "character_states" USING btree ("entity_id");--> statement-breakpoint
CREATE INDEX "character_states_trigger_beat_idx" ON "character_states" USING btree ("trigger_beat_id");--> statement-breakpoint
--> statement-breakpoint

CREATE TABLE "scene_entity_presence" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "point_id" uuid NOT NULL,
  "entity_id" uuid NOT NULL,
  "entity_type" "public"."entity_type" NOT NULL,
  "role" varchar(255),
  "character_name" varchar(255),
  "origin" varchar(50) DEFAULT 'pipeline' NOT NULL,
  "created_at" timestamp with time zone DEFAULT now() NOT NULL,
  CONSTRAINT "scene_entity_presence_point_id_points_id_fk" FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action,
  CONSTRAINT "scene_entity_presence_entity_id_entities_id_fk" FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action,
  CONSTRAINT "scene_entity_presence_unique" UNIQUE("point_id", "entity_id")
);--> statement-breakpoint

CREATE INDEX "scene_entity_presence_point_idx" ON "scene_entity_presence" USING btree ("point_id");--> statement-breakpoint
CREATE INDEX "scene_entity_presence_entity_idx" ON "scene_entity_presence" USING btree ("entity_id");--> statement-breakpoint
--> statement-breakpoint

CREATE TABLE "scene_tags" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "point_id" uuid NOT NULL,
  "thread_id" uuid NOT NULL,
  "added_by" "public"."tag_provenance" DEFAULT 'user' NOT NULL,
  "intensity" real,
  "added_at" timestamp with time zone DEFAULT now() NOT NULL,
  CONSTRAINT "scene_tags_point_id_points_id_fk" FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action,
  CONSTRAINT "scene_tags_thread_id_narrative_threads_id_fk" FOREIGN KEY ("thread_id") REFERENCES "public"."narrative_threads"("id") ON DELETE cascade ON UPDATE no action,
  CONSTRAINT "scene_tags_unique" UNIQUE("point_id", "thread_id")
);--> statement-breakpoint

CREATE INDEX "scene_tags_point_idx" ON "scene_tags" USING btree ("point_id");--> statement-breakpoint
CREATE INDEX "scene_tags_thread_idx" ON "scene_tags" USING btree ("thread_id");--> statement-breakpoint
