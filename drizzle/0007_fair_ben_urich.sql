CREATE TABLE "action_videos" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"frame_component_id" uuid NOT NULL,
	"beat_shot_id" uuid,
	"video_url" text,
	"prompt" text NOT NULL,
	"model_id" varchar(255) NOT NULL,
	"status" varchar(50) DEFAULT 'pending' NOT NULL,
	"duration_sec" numeric,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
CREATE TABLE "frame_cuts" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"beat_shot_id" uuid NOT NULL,
	"frame_point_id" uuid,
	"image_url" text,
	"camera_direction" text NOT NULL,
	"prompt" text NOT NULL,
	"status" varchar(50) DEFAULT 'pending' NOT NULL,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
ALTER TABLE "action_videos" ADD CONSTRAINT "action_videos_frame_component_id_frame_components_id_fk" FOREIGN KEY ("frame_component_id") REFERENCES "public"."frame_components"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "action_videos" ADD CONSTRAINT "action_videos_beat_shot_id_beat_shots_id_fk" FOREIGN KEY ("beat_shot_id") REFERENCES "public"."beat_shots"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "frame_cuts" ADD CONSTRAINT "frame_cuts_beat_shot_id_beat_shots_id_fk" FOREIGN KEY ("beat_shot_id") REFERENCES "public"."beat_shots"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "frame_cuts" ADD CONSTRAINT "frame_cuts_frame_point_id_points_id_fk" FOREIGN KEY ("frame_point_id") REFERENCES "public"."points"("id") ON DELETE cascade ON UPDATE no action;