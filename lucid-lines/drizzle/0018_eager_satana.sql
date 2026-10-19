CREATE TYPE "public"."outline_block_status" AS ENUM('outline', 'committed', 'stale', 'suggested');--> statement-breakpoint
CREATE TABLE "outline_blocks" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"thread_id" uuid NOT NULL,
	"target_point_id" uuid NOT NULL,
	"block_text" text NOT NULL,
	"sort_order" integer DEFAULT 0 NOT NULL,
	"status" "outline_block_status" DEFAULT 'outline' NOT NULL,
	"committed_scene_id" uuid,
	"committed_at" timestamp with time zone,
	"drift_score" real,
	"tension_target" real DEFAULT 0.5 NOT NULL,
	"projection_result_id" uuid,
	"source_id" uuid NOT NULL,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL,
	"updated_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD CONSTRAINT "outline_blocks_thread_id_narrative_threads_id_fk" FOREIGN KEY ("thread_id") REFERENCES "public"."narrative_threads"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD CONSTRAINT "outline_blocks_target_point_id_points_id_fk" FOREIGN KEY ("target_point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD CONSTRAINT "outline_blocks_committed_scene_id_points_id_fk" FOREIGN KEY ("committed_scene_id") REFERENCES "public"."points"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "outline_blocks" ADD CONSTRAINT "outline_blocks_source_id_sources_id_fk" FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "outline_blocks_thread_idx" ON "outline_blocks" USING btree ("thread_id");--> statement-breakpoint
CREATE INDEX "outline_blocks_target_idx" ON "outline_blocks" USING btree ("target_point_id");--> statement-breakpoint
CREATE INDEX "outline_blocks_status_idx" ON "outline_blocks" USING btree ("status");--> statement-breakpoint
CREATE INDEX "outline_blocks_committed_scene_idx" ON "outline_blocks" USING btree ("committed_scene_id");--> statement-breakpoint
CREATE INDEX "outline_blocks_projection_idx" ON "outline_blocks" USING btree ("projection_result_id");