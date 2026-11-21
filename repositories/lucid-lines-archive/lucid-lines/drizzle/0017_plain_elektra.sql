CREATE TYPE "public"."attachment_type" AS ENUM('dialogue', 'frame', 'signal');--> statement-breakpoint
CREATE TYPE "public"."beat_type" AS ENUM('action', 'dialogue', 'setting', 'relation', 'state');--> statement-breakpoint
CREATE TYPE "public"."confidence_tier" AS ENUM('high', 'low', 'unknown');--> statement-breakpoint
CREATE TYPE "public"."scene_boundary_reason" AS ENUM('location_change', 'time_jump', 'character_focus', 'paragraph_completion', 'user_manual', 'import_detected');--> statement-breakpoint
CREATE TYPE "public"."tag_provenance" AS ENUM('user', 'auto', 'import');--> statement-breakpoint
CREATE TYPE "public"."time_of_day" AS ENUM('dawn', 'morning', 'midday', 'afternoon', 'dusk', 'night');--> statement-breakpoint
CREATE TYPE "public"."world_detail_type" AS ENUM('faction', 'culture', 'technology', 'religion', 'magic_system', 'organization', 'economy', 'custom');--> statement-breakpoint
CREATE TABLE "beat_attachments" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"beat_id" uuid NOT NULL,
	"attachment_type" "attachment_type" NOT NULL,
	"ordinal" integer DEFAULT 0 NOT NULL,
	"speaker_entity_id" uuid,
	"content" text,
	"frame_description" text,
	"camera_direction" text,
	"signal_type" varchar(50),
	"signal_content" text,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "beats" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"point_id" uuid NOT NULL,
	"ordinal" integer DEFAULT 0 NOT NULL,
	"beat_type" "beat_type" NOT NULL,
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
	"confidence_tier" "confidence_tier",
	"shorthand_line" text,
	"is_confirmed" boolean DEFAULT false NOT NULL,
	"beat_origin" varchar(50) DEFAULT 'tagger' NOT NULL,
	"is_attempted" boolean DEFAULT false NOT NULL,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL,
	"updated_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "character_states" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"entity_id" uuid NOT NULL,
	"state_type" varchar(100) NOT NULL,
	"state_value" text NOT NULL,
	"trigger_beat_id" uuid NOT NULL,
	"resolution_beat_id" uuid,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL,
	"updated_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "context_chain_cache" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"scope_level" varchar(50) NOT NULL,
	"scope_point_id" uuid NOT NULL,
	"entity_id" uuid,
	"payload" jsonb NOT NULL,
	"is_fresh" boolean DEFAULT true NOT NULL,
	"is_stale_since" timestamp with time zone,
	"token_count" integer,
	"generated_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "entity_possessions" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"owner_entity_id" uuid NOT NULL,
	"owned_entity_id" uuid NOT NULL,
	"start_point_id" uuid NOT NULL,
	"end_point_id" uuid,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "entity_sub_entries" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"entity_id" uuid NOT NULL,
	"category" varchar(100) NOT NULL,
	"field_name" varchar(255) NOT NULL,
	"field_value" text,
	"origin" varchar(50) DEFAULT 'user' NOT NULL,
	"confidence" real,
	"ordinal" integer DEFAULT 0,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL,
	"updated_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "pending_ir_records" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"point_id" uuid NOT NULL,
	"ir_payload" jsonb NOT NULL,
	"confidence" real NOT NULL,
	"confidence_tier" "confidence_tier" NOT NULL,
	"prose_hash" varchar(64) NOT NULL,
	"is_stale" boolean DEFAULT false NOT NULL,
	"is_reviewed" boolean DEFAULT false NOT NULL,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "scene_entity_presence" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"point_id" uuid NOT NULL,
	"entity_id" uuid NOT NULL,
	"entity_type" "entity_type" NOT NULL,
	"role" varchar(255),
	"character_name" varchar(255),
	"origin" varchar(50) DEFAULT 'pipeline' NOT NULL,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL,
	CONSTRAINT "scene_entity_presence_unique" UNIQUE("point_id","entity_id")
);
--> statement-breakpoint
CREATE TABLE "scene_tags" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"point_id" uuid NOT NULL,
	"thread_id" uuid NOT NULL,
	"added_by" "tag_provenance" DEFAULT 'user' NOT NULL,
	"intensity" real,
	"added_at" timestamp with time zone DEFAULT now() NOT NULL,
	CONSTRAINT "scene_tags_unique" UNIQUE("point_id","thread_id")
);
--> statement-breakpoint
ALTER TABLE "entities" DROP CONSTRAINT IF EXISTS "entities_source_name_unique";--> statement-breakpoint
ALTER TABLE "entities" DROP CONSTRAINT IF EXISTS "entities_source_tag_unique";--> statement-breakpoint
ALTER TABLE "entities" DROP CONSTRAINT IF EXISTS "entities_source_id_sources_id_fk";
--> statement-breakpoint
ALTER TABLE "action_videos" ALTER COLUMN "duration_sec" SET DATA TYPE varchar(20);--> statement-breakpoint
ALTER TABLE "entities" ALTER COLUMN "source_id" DROP NOT NULL;--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "project_id" uuid;--> statement-breakpoint
UPDATE "entities" e SET "project_id" = s."project_id" FROM "sources" s WHERE e."source_id" = s."id" AND e."project_id" IS NULL;--> statement-breakpoint
DELETE FROM "entities" WHERE "project_id" IS NULL;--> statement-breakpoint
ALTER TABLE "entities" ALTER COLUMN "project_id" SET NOT NULL;--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "detail_type" "world_detail_type";--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "description" text;--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "significance" text;--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "version_hash" varchar(64);--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "user_tags" jsonb DEFAULT '[]'::jsonb;--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "updated_at" timestamp with time zone DEFAULT now() NOT NULL;--> statement-breakpoint
ALTER TABLE "entity_aliases" ADD COLUMN "is_primary" boolean DEFAULT false NOT NULL;--> statement-breakpoint
ALTER TABLE "entity_aliases" ADD COLUMN "alias_type" varchar(50) DEFAULT 'nickname' NOT NULL;--> statement-breakpoint
ALTER TABLE "entity_aliases" ADD COLUMN "origin" varchar(50) DEFAULT 'user' NOT NULL;--> statement-breakpoint
ALTER TABLE "entity_relationships" ADD COLUMN "edge_type" varchar(50);--> statement-breakpoint
ALTER TABLE "entity_relationships" ADD COLUMN "created_at" timestamp with time zone DEFAULT now() NOT NULL;--> statement-breakpoint
ALTER TABLE "narrative_threads" ADD COLUMN "created_at" timestamp with time zone DEFAULT now() NOT NULL;--> statement-breakpoint
ALTER TABLE "narrative_threads" ADD COLUMN "updated_at" timestamp with time zone DEFAULT now() NOT NULL;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "location_text" text;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "time_of_day" time_of_day;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "sequence" integer;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "explicit_time" varchar(255);--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "boundary_reason" "scene_boundary_reason";--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "cached_summary" text;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "cached_summary_at" timestamp with time zone;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "is_summary_cache_fresh" boolean DEFAULT true;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "updated_at" timestamp with time zone DEFAULT now() NOT NULL;--> statement-breakpoint
ALTER TABLE "beat_attachments" ADD CONSTRAINT "beat_attachments_beat_id_beats_id_fk" FOREIGN KEY ("beat_id") REFERENCES "public"."beats"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "beat_attachments" ADD CONSTRAINT "beat_attachments_speaker_entity_id_entities_id_fk" FOREIGN KEY ("speaker_entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "beats" ADD CONSTRAINT "beats_point_id_points_id_fk" FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "beats" ADD CONSTRAINT "beats_item_entity_id_entities_id_fk" FOREIGN KEY ("item_entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "beats" ADD CONSTRAINT "beats_object_entity_id_entities_id_fk" FOREIGN KEY ("object_entity_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "character_states" ADD CONSTRAINT "character_states_entity_id_entities_id_fk" FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "character_states" ADD CONSTRAINT "character_states_trigger_beat_id_beats_id_fk" FOREIGN KEY ("trigger_beat_id") REFERENCES "public"."beats"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "character_states" ADD CONSTRAINT "character_states_resolution_beat_id_beats_id_fk" FOREIGN KEY ("resolution_beat_id") REFERENCES "public"."beats"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "context_chain_cache" ADD CONSTRAINT "context_chain_cache_scope_point_id_points_id_fk" FOREIGN KEY ("scope_point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "context_chain_cache" ADD CONSTRAINT "context_chain_cache_entity_id_entities_id_fk" FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "entity_possessions" ADD CONSTRAINT "entity_possessions_owner_entity_id_entities_id_fk" FOREIGN KEY ("owner_entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "entity_possessions" ADD CONSTRAINT "entity_possessions_owned_entity_id_entities_id_fk" FOREIGN KEY ("owned_entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "entity_possessions" ADD CONSTRAINT "entity_possessions_start_point_id_points_id_fk" FOREIGN KEY ("start_point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "entity_possessions" ADD CONSTRAINT "entity_possessions_end_point_id_points_id_fk" FOREIGN KEY ("end_point_id") REFERENCES "public"."points"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "entity_sub_entries" ADD CONSTRAINT "entity_sub_entries_entity_id_entities_id_fk" FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "pending_ir_records" ADD CONSTRAINT "pending_ir_records_point_id_points_id_fk" FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "scene_entity_presence" ADD CONSTRAINT "scene_entity_presence_point_id_points_id_fk" FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "scene_entity_presence" ADD CONSTRAINT "scene_entity_presence_entity_id_entities_id_fk" FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "scene_tags" ADD CONSTRAINT "scene_tags_point_id_points_id_fk" FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "scene_tags" ADD CONSTRAINT "scene_tags_thread_id_narrative_threads_id_fk" FOREIGN KEY ("thread_id") REFERENCES "public"."narrative_threads"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "beat_attachments_beat_id_idx" ON "beat_attachments" USING btree ("beat_id");--> statement-breakpoint
CREATE INDEX "beats_point_id_idx" ON "beats" USING btree ("point_id");--> statement-breakpoint
CREATE INDEX "beats_item_entity_id_idx" ON "beats" USING btree ("item_entity_id");--> statement-breakpoint
CREATE INDEX "beats_object_entity_id_idx" ON "beats" USING btree ("object_entity_id");--> statement-breakpoint
CREATE INDEX "beats_beat_type_idx" ON "beats" USING btree ("beat_type");--> statement-breakpoint
CREATE INDEX "character_states_entity_id_idx" ON "character_states" USING btree ("entity_id");--> statement-breakpoint
CREATE INDEX "character_states_trigger_beat_idx" ON "character_states" USING btree ("trigger_beat_id");--> statement-breakpoint
CREATE INDEX "context_cache_scope_idx" ON "context_chain_cache" USING btree ("scope_level","scope_point_id");--> statement-breakpoint
CREATE INDEX "context_cache_entity_idx" ON "context_chain_cache" USING btree ("entity_id");--> statement-breakpoint
CREATE INDEX "entity_sub_entries_entity_id_idx" ON "entity_sub_entries" USING btree ("entity_id");--> statement-breakpoint
CREATE INDEX "entity_sub_entries_category_idx" ON "entity_sub_entries" USING btree ("entity_id","category");--> statement-breakpoint
CREATE INDEX "pending_ir_point_idx" ON "pending_ir_records" USING btree ("point_id");--> statement-breakpoint
CREATE INDEX "pending_ir_stale_idx" ON "pending_ir_records" USING btree ("is_stale","is_reviewed");--> statement-breakpoint
CREATE INDEX "scene_entity_presence_point_idx" ON "scene_entity_presence" USING btree ("point_id");--> statement-breakpoint
CREATE INDEX "scene_entity_presence_entity_idx" ON "scene_entity_presence" USING btree ("entity_id");--> statement-breakpoint
CREATE INDEX "scene_tags_point_idx" ON "scene_tags" USING btree ("point_id");--> statement-breakpoint
CREATE INDEX "scene_tags_thread_idx" ON "scene_tags" USING btree ("thread_id");--> statement-breakpoint
ALTER TABLE "entities" ADD CONSTRAINT "entities_project_id_projects_id_fk" FOREIGN KEY ("project_id") REFERENCES "public"."projects"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "entities" ADD CONSTRAINT "entities_source_id_sources_id_fk" FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "entities_project_id_idx" ON "entities" USING btree ("project_id");--> statement-breakpoint
CREATE INDEX "entities_entity_type_idx" ON "entities" USING btree ("entity_type");--> statement-breakpoint
CREATE INDEX "entities_source_id_idx" ON "entities" USING btree ("source_id");--> statement-breakpoint
CREATE INDEX "entity_aliases_entity_id_idx" ON "entity_aliases" USING btree ("entity_id");--> statement-breakpoint
CREATE INDEX "points_parent_id_idx" ON "points" USING btree ("parent_id");--> statement-breakpoint
CREATE INDEX "points_source_class_idx" ON "points" USING btree ("source_id","point_class");--> statement-breakpoint
ALTER TABLE "entities" ADD CONSTRAINT "entities_project_name_type_unique" UNIQUE("project_id","name","entity_type");--> statement-breakpoint
ALTER TABLE "entity_aliases" ADD CONSTRAINT "entity_aliases_unique" UNIQUE("entity_id","alias_name");--> statement-breakpoint
ALTER TABLE "public"."entities" ALTER COLUMN "entity_type" SET DATA TYPE text;--> statement-breakpoint
ALTER TABLE "public"."point_entity_presence" ALTER COLUMN "entity_type" SET DATA TYPE text;--> statement-breakpoint
ALTER TABLE "public"."scene_entity_presence" ALTER COLUMN "entity_type" SET DATA TYPE text;--> statement-breakpoint
DROP TYPE "public"."entity_type";--> statement-breakpoint
CREATE TYPE "public"."entity_type" AS ENUM('character', 'location', 'prop', 'world', 'world_detail');--> statement-breakpoint
ALTER TABLE "public"."entities" ALTER COLUMN "entity_type" SET DATA TYPE "public"."entity_type" USING "entity_type"::"public"."entity_type";--> statement-breakpoint
ALTER TABLE "public"."point_entity_presence" ALTER COLUMN "entity_type" SET DATA TYPE "public"."entity_type" USING "entity_type"::"public"."entity_type";--> statement-breakpoint
ALTER TABLE "public"."scene_entity_presence" ALTER COLUMN "entity_type" SET DATA TYPE "public"."entity_type" USING "entity_type"::"public"."entity_type";