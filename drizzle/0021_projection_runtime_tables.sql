DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'projection_analysis_type') THEN
    CREATE TYPE "public"."projection_analysis_type" AS ENUM (
      'thread_gap',
      'unfulfilled_promise',
      'pacing_domination',
      'pacing_dead_zone',
      'thread_convergence'
    );
  END IF;
END $$;
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS "projection_results" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "source_id" uuid NOT NULL,
  "analysis_type" "public"."projection_analysis_type" NOT NULL,
  "payload" jsonb NOT NULL,
  "is_dismissed" boolean DEFAULT false NOT NULL,
  "seeded_block_id" uuid,
  "created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'projection_results_source_id_sources_id_fk') THEN
    ALTER TABLE "projection_results"
      ADD CONSTRAINT "projection_results_source_id_sources_id_fk"
      FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE cascade ON UPDATE no action;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'projection_results_seeded_block_id_outline_blocks_id_fk') THEN
    ALTER TABLE "projection_results"
      ADD CONSTRAINT "projection_results_seeded_block_id_outline_blocks_id_fk"
      FOREIGN KEY ("seeded_block_id") REFERENCES "public"."outline_blocks"("id") ON DELETE set null ON UPDATE no action;
  END IF;
END $$;
--> statement-breakpoint

CREATE INDEX IF NOT EXISTS "projection_results_source_idx" ON "projection_results" USING btree ("source_id");
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "projection_results_type_idx" ON "projection_results" USING btree ("analysis_type");
--> statement-breakpoint

CREATE TABLE IF NOT EXISTS "entity_arc_trajectories" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "entity_id" uuid NOT NULL,
  "source_id" uuid NOT NULL,
  "arc_label" varchar(255) NOT NULL,
  "phases" jsonb NOT NULL,
  "current_trajectory" text NOT NULL,
  "tension_peak" varchar(255),
  "episode_count" integer NOT NULL,
  "created_at" timestamp with time zone DEFAULT now() NOT NULL,
  "updated_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'entity_arc_trajectories_entity_id_entities_id_fk') THEN
    ALTER TABLE "entity_arc_trajectories"
      ADD CONSTRAINT "entity_arc_trajectories_entity_id_entities_id_fk"
      FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'entity_arc_trajectories_source_id_sources_id_fk') THEN
    ALTER TABLE "entity_arc_trajectories"
      ADD CONSTRAINT "entity_arc_trajectories_source_id_sources_id_fk"
      FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE cascade ON UPDATE no action;
  END IF;
END $$;
--> statement-breakpoint

CREATE UNIQUE INDEX IF NOT EXISTS "arc_trajectory_unique" ON "entity_arc_trajectories" USING btree ("entity_id","source_id");
--> statement-breakpoint
CREATE INDEX IF NOT EXISTS "arc_trajectory_entity_idx" ON "entity_arc_trajectories" USING btree ("entity_id");
