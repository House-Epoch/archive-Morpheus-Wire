CREATE TYPE "public"."dialogue_audio_status" AS ENUM('pending', 'generating', 'complete', 'error');--> statement-breakpoint
CREATE TABLE "dialogue_audio" (
	"id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
	"frame_component_id" uuid NOT NULL,
	"entity_id" uuid NOT NULL,
	"audio_url" text,
	"status" "dialogue_audio_status" DEFAULT 'pending' NOT NULL,
	"eleven_labs_request_id" varchar(255),
	"created_at" timestamp with time zone DEFAULT now() NOT NULL
);
--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "voice_description" text;--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "eleven_labs_voice_id" varchar(255);--> statement-breakpoint
ALTER TABLE "dialogue_audio" ADD CONSTRAINT "dialogue_audio_frame_component_id_frame_components_id_fk" FOREIGN KEY ("frame_component_id") REFERENCES "public"."frame_components"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "dialogue_audio" ADD CONSTRAINT "dialogue_audio_entity_id_entities_id_fk" FOREIGN KEY ("entity_id") REFERENCES "public"."entities"("id") ON DELETE cascade ON UPDATE no action;