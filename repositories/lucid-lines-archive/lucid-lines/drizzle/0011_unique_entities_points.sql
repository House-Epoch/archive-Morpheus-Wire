-- ◈BF-3: Add unique constraints to entities and points tables
-- Enables onConflictDoUpdate upserts in the bootstrap pipeline (stageExtractEntities,
-- stageExtractPoints) so re-runs refresh existing data rather than failing or duplicating.
ALTER TABLE "entities" ADD CONSTRAINT "entities_source_name_unique" UNIQUE("source_id","name");--> statement-breakpoint
ALTER TABLE "points" ADD CONSTRAINT "points_source_breadcrumb_unique" UNIQUE("source_id","breadcrumb");
