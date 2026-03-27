DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'outline_block_status') THEN
    CREATE TYPE "public"."outline_block_status" AS ENUM ('outline', 'committed', 'stale', 'suggested');
  END IF;
END $$;
--> statement-breakpoint

DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'outline_blocks'
      AND column_name = 'status'
      AND udt_name <> 'outline_block_status'
  ) THEN
    ALTER TABLE "outline_blocks" ALTER COLUMN "status" DROP DEFAULT;
    ALTER TABLE "outline_blocks"
      ALTER COLUMN "status" TYPE "public"."outline_block_status"
      USING "status"::"public"."outline_block_status";
  END IF;
END $$;
--> statement-breakpoint

ALTER TABLE "outline_blocks" ADD COLUMN IF NOT EXISTS "committed_scene_id" uuid;--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD COLUMN IF NOT EXISTS "committed_at" timestamp with time zone;--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD COLUMN IF NOT EXISTS "drift_score" real;--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD COLUMN IF NOT EXISTS "tension_target" real DEFAULT 0.5;--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD COLUMN IF NOT EXISTS "projection_result_id" uuid;--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD COLUMN IF NOT EXISTS "source_id" uuid;--> statement-breakpoint
--> statement-breakpoint

UPDATE "outline_blocks" ob
SET "source_id" = nt."source_id"
FROM "narrative_threads" nt
WHERE nt."id" = ob."thread_id"
  AND ob."source_id" IS NULL;
--> statement-breakpoint

UPDATE "outline_blocks" ob
SET "source_id" = p."source_id"
FROM "points" p
WHERE p."id" = ob."target_point_id"
  AND ob."source_id" IS NULL;
--> statement-breakpoint

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM "outline_blocks" WHERE "source_id" IS NULL) THEN
    RAISE EXCEPTION 'outline_blocks.source_id could not be backfilled for all rows';
  END IF;
END $$;
--> statement-breakpoint

ALTER TABLE "outline_blocks" ALTER COLUMN "tension_target" SET DEFAULT 0.5;--> statement-breakpoint
ALTER TABLE "outline_blocks" ALTER COLUMN "tension_target" SET NOT NULL;--> statement-breakpoint
ALTER TABLE "outline_blocks" ALTER COLUMN "status" SET DEFAULT 'outline';--> statement-breakpoint
ALTER TABLE "outline_blocks" ALTER COLUMN "source_id" SET NOT NULL;--> statement-breakpoint
--> statement-breakpoint

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'outline_blocks_committed_scene_id_points_id_fk') THEN
    ALTER TABLE "outline_blocks"
      ADD CONSTRAINT "outline_blocks_committed_scene_id_points_id_fk"
      FOREIGN KEY ("committed_scene_id") REFERENCES "public"."points"("id") ON DELETE set null ON UPDATE no action;
  END IF;
END $$;
--> statement-breakpoint

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'outline_blocks_source_id_sources_id_fk') THEN
    ALTER TABLE "outline_blocks"
      ADD CONSTRAINT "outline_blocks_source_id_sources_id_fk"
      FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE cascade ON UPDATE no action;
  END IF;
END $$;
--> statement-breakpoint

CREATE INDEX IF NOT EXISTS "outline_blocks_thread_idx" ON "outline_blocks" USING btree ("thread_id");--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "outline_blocks_target_idx" ON "outline_blocks" USING btree ("target_point_id");--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "outline_blocks_status_idx" ON "outline_blocks" USING btree ("status");--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "outline_blocks_committed_scene_idx" ON "outline_blocks" USING btree ("committed_scene_id");--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "outline_blocks_projection_idx" ON "outline_blocks" USING btree ("projection_result_id");--> statement-breakpoint
--> statement-breakpoint

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'entities_project_name_type_unique') THEN
    ALTER TABLE "entities"
      ADD CONSTRAINT "entities_project_name_type_unique"
      UNIQUE("project_id", "name", "entity_type");
  END IF;
END $$;
