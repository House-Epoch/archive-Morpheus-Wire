ALTER TABLE "dialogue_audio" ADD COLUMN "group_audio_url" text;--> statement-breakpoint
ALTER TABLE "dialogue_audio" ADD COLUMN "group_id" varchar(64);--> statement-breakpoint
ALTER TABLE "dialogue_audio" ADD COLUMN "offset_ms" integer;--> statement-breakpoint
ALTER TABLE "dialogue_audio" ADD COLUMN "duration_ms" integer;--> statement-breakpoint
ALTER TABLE "entities" ADD COLUMN "tag" varchar(255);--> statement-breakpoint
ALTER TABLE "point_entity_presence" ADD COLUMN "character_name" varchar(255);--> statement-breakpoint
ALTER TABLE "points" ADD COLUMN "location_id" uuid;--> statement-breakpoint
ALTER TABLE "points" ADD CONSTRAINT "points_location_id_entities_id_fk" FOREIGN KEY ("location_id") REFERENCES "public"."entities"("id") ON DELETE set null ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "entities" ADD CONSTRAINT "entities_tag_unique" UNIQUE("tag");