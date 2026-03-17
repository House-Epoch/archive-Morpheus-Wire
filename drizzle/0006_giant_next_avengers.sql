CREATE TYPE "public"."beat_shot_status" AS ENUM('pending', 'generating', 'complete', 'error');--> statement-breakpoint
CREATE TABLE "beat_shots" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"point_id" uuid NOT NULL,
	"source_id" uuid NOT NULL,
	"image_url" text,
	"prompt" text NOT NULL,
	"model_id" varchar(255) NOT NULL,
	"status" "beat_shot_status" DEFAULT 'pending' NOT NULL,
	"replicate_id" varchar(255),
	"generation_params" jsonb,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
ALTER TABLE "beat_shots" ADD CONSTRAINT "beat_shots_point_id_points_id_fk" FOREIGN KEY ("point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "beat_shots" ADD CONSTRAINT "beat_shots_source_id_sources_id_fk" FOREIGN KEY ("source_id") REFERENCES "public"."sources"("id") ON DELETE cascade ON UPDATE no action;