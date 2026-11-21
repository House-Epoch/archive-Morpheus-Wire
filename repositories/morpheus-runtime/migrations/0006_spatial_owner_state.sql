-- Roxy: authored WorldBundle content is authoritative inline owner state; a media
-- asset reference exists only after an actual export/registration, never invented.
BEGIN;
ALTER TABLE spatial_private.world_bundles ALTER COLUMN bundle_asset_id DROP NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS spatial_world_bundles_one_current
  ON spatial_private.world_bundles(world_id) WHERE is_current;
COMMIT;
