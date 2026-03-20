CREATE TABLE "board_runs" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"project_id" uuid NOT NULL,
	"source_id" uuid NOT NULL,
	"status" varchar(50) DEFAULT 'pending' NOT NULL,
	"model" varchar(50) NOT NULL,
	"mode" varchar(20) NOT NULL,
	"total_frames" integer DEFAULT 0,
	"completed_frames" integer DEFAULT 0,
	"failed_frames" integer DEFAULT 0,
	"config" jsonb DEFAULT '{}'::jsonb,
	"started_at" timestamp with time zone,
	"completed_at" timestamp with time zone,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
ALTER TABLE "entities" DROP CONSTRAINT "entities_tag_unique";--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "draft_image_url" text;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "board_image_url" text;--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "board_model" varchar(50);--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "board_generated_at" timestamp with time zone;--> statement-breakpoint
ALTER TABLE "reference_images" ADD COLUMN "original_url" text;--> statement-breakpoint
ALTER TABLE "reference_images" ADD COLUMN "is_tagged" boolean DEFAULT false NOT NULL;--> statement-breakpoint
ALTER TABLE "reference_images" ADD COLUMN "tagged_at" timestamp with time zone;--> statement-breakpoint
ALTER TABLE "board_runs" ADD CONSTRAINT "board_runs_project_id_projects_id_fk" FOREIGN KEY ("project_id") REFERENCES "public"."projects"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "board_runs" ADD CONSTRAINT "board_runs_source_id_sources_id_fk" FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "board_runs_project_id_idx" ON "board_runs" USING btree ("project_id");--> statement-breakpoint
CREATE INDEX "board_runs_source_id_idx" ON "board_runs" USING btree ("source_id");--> statement-breakpoint
CREATE INDEX "points_location_id_idx" ON "points" USING btree ("location_id");--> statement-breakpoint
ALTER TABLE "entities" ADD CONSTRAINT "entities_source_tag_unique" UNIQUE("source_id","tag");