ALTER TYPE "public"."job_status" ADD VALUE 'awaiting_confirmation';--> statement-breakpoint
ALTER TABLE "world_context" ALTER COLUMN "era" SET DATA TYPE text;--> statement-breakpoint
ALTER TABLE "world_context" ALTER COLUMN "culture" SET DATA TYPE text;--> statement-breakpoint
ALTER TABLE "world_context" ALTER COLUMN "technology_level" SET DATA TYPE text;--> statement-breakpoint
ALTER TABLE "world_context" ALTER COLUMN "biome" SET DATA TYPE text;--> statement-breakpoint
ALTER TABLE "world_context" ALTER COLUMN "climate" SET DATA TYPE text;--> statement-breakpoint
ALTER TABLE "world_context" ALTER COLUMN "natural_mood" SET DATA TYPE text;