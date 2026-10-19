-- Add batch/group fields to dialogue_audio for combined scene audio
ALTER TABLE "dialogue_audio" ADD COLUMN IF NOT EXISTS "group_audio_url" text;
ALTER TABLE "dialogue_audio" ADD COLUMN IF NOT EXISTS "group_id" varchar(64);
ALTER TABLE "dialogue_audio" ADD COLUMN IF NOT EXISTS "offset_ms" integer;
ALTER TABLE "dialogue_audio" ADD COLUMN IF NOT EXISTS "duration_ms" integer;
