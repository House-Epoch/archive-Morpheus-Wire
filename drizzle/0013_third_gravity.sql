ALTER TABLE "sources" ADD COLUMN "current_text" text;

-- ◈TSP-6: Seed current_text from raw_text for all existing sources.
-- current_text is the live writer version; raw_text remains the immutable pipeline seed.
UPDATE "sources" SET "current_text" = "raw_text" WHERE "current_text" IS NULL AND "raw_text" IS NOT NULL;