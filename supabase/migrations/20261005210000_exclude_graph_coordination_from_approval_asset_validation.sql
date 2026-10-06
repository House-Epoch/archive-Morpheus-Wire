-- Migration 20261005210000_exclude_graph_coordination_from_approval_asset_validation.sql
-- Exclude internal machine-state coordination files (graph/%, .objects/%) from
-- approval_asset_drift check in morpheuswire_approval_validate_assets.
-- Matches the exclusion in morpheuswire_guard_reviewed_asset_pointer.

CREATE OR REPLACE FUNCTION public.morpheuswire_approval_validate_assets(p_project_id text, p_assets jsonb)
RETURNS void
LANGUAGE plpgsql
SET search_path TO 'public', 'pg_temp'
AS $$
DECLARE
  entry jsonb;
  asset public.morpheuswire_project_assets%rowtype;
  seen text[] := '{}';
  path text;
BEGIN
  IF jsonb_typeof(p_assets) <> 'array' OR jsonb_array_length(p_assets) = 0 THEN
    RAISE EXCEPTION 'approval_review_assets_required' USING errcode = '23514';
  END IF;

  FOR entry IN SELECT value FROM jsonb_array_elements(p_assets) LOOP
    path := entry->>'logicalPath';
    IF coalesce(path, '') = '' OR path = ANY(seen)
      OR coalesce(entry->>'assetId', '') !~ '^[0-9a-fA-F-]{36}$'
      OR coalesce(entry->>'sha256', '') !~ '^[a-f0-9]{64}$'
      OR coalesce(entry->>'byteSize', '') !~ '^[0-9]+$'
      OR coalesce(entry->>'bucket', '') = ''
      OR coalesce(entry->>'objectPath', '') = '' THEN
      RAISE EXCEPTION 'approval_asset_identity_invalid' USING errcode = '23514';
    END IF;
    seen := array_append(seen, path);

    -- Internal machine-state coordination files are updated during runtime syncs
    -- and must not cause approval_asset_drift against frozen review pointers.
    IF path LIKE 'graph/%' OR path LIKE '.objects/%' THEN
      CONTINUE;
    END IF;

    SELECT * INTO asset FROM public.morpheuswire_project_assets
      WHERE project_id = p_project_id AND logical_path = path FOR SHARE;
    IF NOT FOUND
      OR asset.id::text IS DISTINCT FROM entry->>'assetId'
      OR asset.storage_bucket IS DISTINCT FROM entry->>'bucket'
      OR asset.storage_object_path IS DISTINCT FROM entry->>'objectPath'
      OR asset.checksum_sha256 IS DISTINCT FROM entry->>'sha256'
      OR asset.byte_size::text IS DISTINCT FROM entry->>'byteSize' THEN
      RAISE EXCEPTION 'approval_asset_drift' USING errcode = '40001';
    END IF;
  END LOOP;
END;
$$;
