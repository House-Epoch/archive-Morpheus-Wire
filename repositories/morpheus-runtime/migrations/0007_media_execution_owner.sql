BEGIN;
ALTER TABLE media_private.shot_packets ADD COLUMN IF NOT EXISTS dispatch_manifest jsonb;
ALTER TABLE media_private.shot_packets ADD COLUMN IF NOT EXISTS packet_metadata jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE media_private.jobs ADD COLUMN IF NOT EXISTS prepared_command jsonb;
ALTER TABLE media_private.job_attempts ADD COLUMN IF NOT EXISTS prepared_request jsonb;
ALTER TABLE media_private.job_attempts ADD COLUMN IF NOT EXISTS provider_request_id text;
ALTER TABLE media_private.job_attempts ADD COLUMN IF NOT EXISTS connection_provider text;
ALTER TABLE media_private.job_attempts ADD COLUMN IF NOT EXISTS output_asset_id text REFERENCES media_private.assets(asset_id);
COMMIT;
