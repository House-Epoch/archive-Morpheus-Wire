-- =============================================================================
-- apply-missing-migrations.sql
-- Safe idempotent script to apply migrations 0006–0011 to Railway PostgreSQL.
-- All operations are guarded so re-running is harmless.
-- =============================================================================
-- P0 BLOCKER FIX: If beat_shots table is missing, handleRerun points stage
-- throws on first write → all point records wiped, not re-inserted →
-- Script View and storyboard go blank (confirmed cause for projects molly & drew).
-- =============================================================================

-- ─────────────────────────────────────────────────────────────────────────────
-- MIGRATION 0006 — beat_shot_status enum + beat_shots table
-- ─────────────────────────────────────────────────────────────────────────────

-- Create enum (no IF NOT EXISTS in PG for types; use DO block)
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_type
    WHERE typname = 'beat_shot_status'
      AND typnamespace = (SELECT oid FROM pg_namespace WHERE nspname = 'public')
  ) THEN
    CREATE TYPE "public"."beat_shot_status" AS ENUM ('pending', 'generating', 'complete', 'error');
  END IF;
END$$;

-- Create beat_shots table
CREATE TABLE IF NOT EXISTS "beat_shots" (
  "id"                uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "point_id"          uuid NOT NULL,
  "source_id"         uuid NOT NULL,
  "image_url"         text,
  "prompt"            text NOT NULL,
  "model_id"          varchar(255) NOT NULL,
  "status"            "public"."beat_shot_status" DEFAULT 'pending' NOT NULL,
  "replicate_id"      varchar(255),
  "generation_params" jsonb,
  "created_at"        timestamp with time zone DEFAULT now() NOT NULL
);

-- Add foreign keys only if they don't exist
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'beat_shots_point_id_points_id_fk'
      AND table_name = 'beat_shots'
  ) THEN
    ALTER TABLE "beat_shots"
      ADD CONSTRAINT "beat_shots_point_id_points_id_fk"
      FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE CASCADE;
  END IF;
END$$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'beat_shots_source_id_sources_id_fk'
      AND table_name = 'beat_shots'
  ) THEN
    ALTER TABLE "beat_shots"
      ADD CONSTRAINT "beat_shots_source_id_sources_id_fk"
      FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE CASCADE;
  END IF;
END$$;

-- ─────────────────────────────────────────────────────────────────────────────
-- MIGRATION 0007 — action_videos + frame_cuts tables
-- ─────────────────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS "action_videos" (
  "id"                  uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "frame_component_id"  uuid NOT NULL,
  "beat_shot_id"        uuid,
  "video_url"           text,
  "prompt"              text NOT NULL,
  "model_id"            varchar(255) NOT NULL,
  "status"              varchar(50) DEFAULT 'pending' NOT NULL,
  "duration_sec"        numeric,
  "created_at"          timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS "frame_cuts" (
  "id"               uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "beat_shot_id"     uuid NOT NULL,
  "frame_point_id"   uuid,
  "image_url"        text,
  "camera_direction" text NOT NULL,
  "prompt"           text NOT NULL,
  "status"           varchar(50) DEFAULT 'pending' NOT NULL,
  "created_at"       timestamp with time zone DEFAULT now() NOT NULL
);

-- action_videos foreign keys
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'action_videos_frame_component_id_frame_components_id_fk'
      AND table_name = 'action_videos'
  ) THEN
    ALTER TABLE "action_videos"
      ADD CONSTRAINT "action_videos_frame_component_id_frame_components_id_fk"
      FOREIGN KEY ("frame_component_id") REFERENCES "public"."frame_components"("id") ON DELETE CASCADE;
  END IF;
END$$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'action_videos_beat_shot_id_beat_shots_id_fk'
      AND table_name = 'action_videos'
  ) THEN
    ALTER TABLE "action_videos"
      ADD CONSTRAINT "action_videos_beat_shot_id_beat_shots_id_fk"
      FOREIGN KEY ("beat_shot_id") REFERENCES "public"."beat_shots"("id") ON DELETE SET NULL;
  END IF;
END$$;

-- frame_cuts foreign keys
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'frame_cuts_beat_shot_id_beat_shots_id_fk'
      AND table_name = 'frame_cuts'
  ) THEN
    ALTER TABLE "frame_cuts"
      ADD CONSTRAINT "frame_cuts_beat_shot_id_beat_shots_id_fk"
      FOREIGN KEY ("beat_shot_id") REFERENCES "public"."beat_shots"("id") ON DELETE CASCADE;
  END IF;
END$$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'frame_cuts_frame_point_id_points_id_fk'
      AND table_name = 'frame_cuts'
  ) THEN
    ALTER TABLE "frame_cuts"
      ADD CONSTRAINT "frame_cuts_frame_point_id_points_id_fk"
      FOREIGN KEY ("frame_point_id") REFERENCES "public"."points"("id") ON DELETE CASCADE;
  END IF;
END$$;

-- ─────────────────────────────────────────────────────────────────────────────
-- MIGRATION 0008 — add origin column to point_entity_presence
-- ─────────────────────────────────────────────────────────────────────────────

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_name = 'point_entity_presence' AND column_name = 'origin'
  ) THEN
    ALTER TABLE "point_entity_presence"
      ADD COLUMN "origin" varchar(50) DEFAULT 'pipeline' NOT NULL;
  END IF;
END$$;

-- ─────────────────────────────────────────────────────────────────────────────
-- MIGRATION 0009 — add qa_result column to beat_shots
-- ─────────────────────────────────────────────────────────────────────────────

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_name = 'beat_shots' AND column_name = 'qa_result'
  ) THEN
    ALTER TABLE "beat_shots" ADD COLUMN "qa_result" jsonb;
  END IF;
END$$;

-- ─────────────────────────────────────────────────────────────────────────────
-- MIGRATION 0010 — add test_mode column to beat_shots
-- ─────────────────────────────────────────────────────────────────────────────

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_name = 'beat_shots' AND column_name = 'test_mode'
  ) THEN
    ALTER TABLE "beat_shots" ADD COLUMN "test_mode" varchar(64);
  END IF;
END$$;

-- ─────────────────────────────────────────────────────────────────────────────
-- MIGRATION 0011 — unique constraints on entities and points
-- ─────────────────────────────────────────────────────────────────────────────

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'entities_source_name_unique'
      AND table_name = 'entities'
  ) THEN
    ALTER TABLE "entities"
      ADD CONSTRAINT "entities_source_name_unique" UNIQUE ("source_id", "name");
  END IF;
END$$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'points_source_breadcrumb_unique'
      AND table_name = 'points'
  ) THEN
    ALTER TABLE "points"
      ADD CONSTRAINT "points_source_breadcrumb_unique" UNIQUE ("source_id", "breadcrumb");
  END IF;
END$$;

-- =============================================================================
-- VERIFICATION — run these SELECT statements after applying to confirm success
-- =============================================================================
-- SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'beat_shots')      AS beat_shots_ok;
-- SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'action_videos')   AS action_videos_ok;
-- SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'frame_cuts')      AS frame_cuts_ok;
-- SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'point_entity_presence' AND column_name = 'origin') AS origin_col_ok;
-- SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'beat_shots' AND column_name = 'qa_result')        AS qa_result_ok;
-- SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'beat_shots' AND column_name = 'test_mode')        AS test_mode_ok;
-- =============================================================================
