-- Missing JSON keys are SQL NULL. Reject incomplete create receipts explicitly.
-- pgcrypto lives in Supabase's extensions schema, outside the RPC search_path.
-- Preserve immutable launch identity, ownership checks and terminal invocation permits.
BEGIN;

CREATE OR REPLACE FUNCTION public.create_morpheuswire_storyatom_launch_intent(
  p_project_id text,
  p_owner_user_id uuid,
  p_launch_request_id uuid
)
RETURNS SETOF public.morpheuswire_storyatom_launch_intents
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
  project_row public.user_projects%ROWTYPE;
  creation_contract jsonb;
  confirmed jsonb;
  snapshot jsonb;
  revision text;
  inputs jsonb := '{"jobKey":"atom_outline","operation":"atom_outline","targetPhase":1,"skeletonOnly":true}'::jsonb;
  existing public.morpheuswire_storyatom_launch_intents%ROWTYPE;
  identity jsonb;
  asset_row public.morpheuswire_project_assets%ROWTYPE;
  v_logical_path text;
BEGIN
  SELECT * INTO project_row
  FROM public.user_projects
  WHERE id = p_project_id
  FOR SHARE;

  IF NOT FOUND OR project_row.owner_user_id IS DISTINCT FROM p_owner_user_id THEN
    RAISE EXCEPTION 'storyatom_launch_owner_or_project_mismatch'
      USING ERRCODE = '42501';
  END IF;

  creation_contract := coalesce(project_row.manifest_summary, '{}'::jsonb)->'creationContract';
  IF creation_contract->>'version' IS DISTINCT FROM 'morpheus.project_creation/v1'
     OR creation_contract->>'state' IS DISTINCT FROM 'ready'
     OR jsonb_typeof(creation_contract->'confirmedAssets') IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'storyatom_launch_project_not_ready'
      USING ERRCODE = '55000';
  END IF;

  SELECT coalesce(jsonb_agg(jsonb_build_object(
    'logicalPath', asset.logical_path,
    'assetId', asset.id,
    'bucket', asset.storage_bucket,
    'objectPath', asset.storage_object_path,
    'sha256', asset.checksum_sha256,
    'byteSize', asset.byte_size
  ) ORDER BY asset.logical_path), '[]'::jsonb)
  INTO confirmed
  FROM public.morpheuswire_project_assets asset
  WHERE asset.project_id = p_project_id
    AND (
      (asset.logical_path = 'project_manifest.json' AND asset.asset_kind = 'project_file')
      OR (asset.logical_path LIKE 'source_files/%' AND asset.asset_kind = 'source_file')
    );
  IF jsonb_typeof(confirmed) IS DISTINCT FROM 'array'
     OR NOT EXISTS (
       SELECT 1 FROM jsonb_array_elements(confirmed) a
       WHERE a->>'logicalPath' = 'project_manifest.json'
     )
     OR NOT EXISTS (
       SELECT 1 FROM jsonb_array_elements(confirmed) a
       WHERE a->>'logicalPath' = 'source_files/onboarding_config.json'
     ) THEN
    RAISE EXCEPTION 'storyatom_launch_confirmed_inputs_missing'
      USING ERRCODE = '55000';
  END IF;

  IF coalesce(nullif(btrim(project_row.concept->>'sourceText'), ''),
              nullif(btrim(project_row.concept->>'synopsis'), ''),
              nullif(btrim(creation_contract->'inputs'->>'description'), ''), '') = ''
     AND coalesce(creation_contract->'inputs'->'seedFile', 'null'::jsonb) = 'null'::jsonb
     AND NOT EXISTS (
       SELECT 1 FROM jsonb_array_elements(confirmed) a
       WHERE a->>'logicalPath' LIKE 'source_files/%'
         AND a->>'logicalPath' <> 'source_files/onboarding_config.json'
     ) THEN
    RAISE EXCEPTION 'storyatom_launch_source_missing'
      USING ERRCODE = '55000';
  END IF;

  FOR identity IN SELECT value FROM jsonb_array_elements(confirmed) LOOP
    v_logical_path := identity->>'logicalPath';
    IF coalesce(v_logical_path, '') = ''
       OR coalesce(identity->>'assetId', '') = ''
       OR coalesce(identity->>'bucket', '') = ''
       OR coalesce(identity->>'objectPath', '') = ''
       OR coalesce(identity->>'sha256', '') !~ '^[a-f0-9]{64}$'
       OR coalesce(identity->>'byteSize', '') !~ '^[0-9]+$' THEN
      RAISE EXCEPTION 'storyatom_launch_asset_identity_invalid'
        USING ERRCODE = '23514';
    END IF;
    SELECT * INTO asset_row
    FROM public.morpheuswire_project_assets
    WHERE id = (identity->>'assetId')::uuid
      AND project_id = p_project_id
      AND morpheuswire_project_assets.logical_path = v_logical_path
    FOR SHARE;
    IF NOT FOUND
       OR asset_row.storage_bucket IS DISTINCT FROM identity->>'bucket'
       OR asset_row.storage_object_path IS DISTINCT FROM identity->>'objectPath'
       OR asset_row.checksum_sha256 IS DISTINCT FROM identity->>'sha256'
       OR asset_row.byte_size IS DISTINCT FROM (identity->>'byteSize')::bigint THEN
      RAISE EXCEPTION 'storyatom_launch_asset_mismatch: %', v_logical_path
        USING ERRCODE = '55000';
    END IF;
  END LOOP;

  snapshot := jsonb_build_object(
    'projectId', p_project_id,
    'ownerUserId', p_owner_user_id,
    'creationContract', creation_contract,
    'concept', coalesce(project_row.concept, '{}'::jsonb)
  );
  revision := encode(extensions.digest(snapshot::text || E'\n' || confirmed::text, 'sha256'), 'hex');

  SELECT * INTO existing
  FROM public.morpheuswire_storyatom_launch_intents
  WHERE project_id = p_project_id AND launch_request_id = p_launch_request_id
  FOR UPDATE;
  IF FOUND THEN
    IF existing.owner_user_id IS DISTINCT FROM p_owner_user_id
       OR existing.input_revision IS DISTINCT FROM revision
       OR existing.source_snapshot IS DISTINCT FROM snapshot
       OR existing.confirmed_assets IS DISTINCT FROM confirmed
       OR existing.launch_inputs IS DISTINCT FROM inputs THEN
      RAISE EXCEPTION 'storyatom_launch_idempotency_conflict'
        USING ERRCODE = '23505';
    END IF;
    RETURN NEXT existing;
    RETURN;
  END IF;

  INSERT INTO public.morpheuswire_storyatom_launch_intents (
    project_id, launch_request_id, job_key, owner_user_id, contract_version,
    input_revision, source_snapshot, confirmed_assets, launch_inputs
  ) VALUES (
    p_project_id, p_launch_request_id, 'atom_outline', p_owner_user_id,
    'morpheus.storyatom_launch/v1', revision, snapshot, confirmed, inputs
  ) RETURNING * INTO existing;
  RETURN NEXT existing;
END;
$$;

CREATE OR REPLACE FUNCTION public.assert_morpheuswire_storyatom_inputs_fresh(
  p_project_id text,
  p_owner_user_id uuid,
  p_expected_snapshot jsonb,
  p_expected_assets jsonb,
  p_expected_revision text
)
RETURNS void
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
  project_row public.user_projects%ROWTYPE;
  creation_contract jsonb;
  confirmed jsonb;
  snapshot jsonb;
  revision text;
BEGIN
  SELECT * INTO project_row FROM public.user_projects
  WHERE id = p_project_id AND owner_user_id = p_owner_user_id
  FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'storyatom_launch_stale_inputs' USING ERRCODE = '55000';
  END IF;
  creation_contract := coalesce(project_row.manifest_summary, '{}'::jsonb)->'creationContract';
  IF creation_contract->>'version' IS DISTINCT FROM 'morpheus.project_creation/v1'
     OR creation_contract->>'state' IS DISTINCT FROM 'ready' THEN
    RAISE EXCEPTION 'storyatom_launch_stale_inputs' USING ERRCODE = '55000';
  END IF;
  PERFORM id FROM public.morpheuswire_project_assets
  WHERE project_id = p_project_id
    AND ((logical_path = 'project_manifest.json' AND asset_kind = 'project_file')
      OR (logical_path LIKE 'source_files/%' AND asset_kind = 'source_file'))
  FOR SHARE;
  SELECT coalesce(jsonb_agg(jsonb_build_object(
    'logicalPath', asset.logical_path, 'assetId', asset.id,
    'bucket', asset.storage_bucket, 'objectPath', asset.storage_object_path,
    'sha256', asset.checksum_sha256, 'byteSize', asset.byte_size
  ) ORDER BY asset.logical_path), '[]'::jsonb)
  INTO confirmed FROM public.morpheuswire_project_assets asset
  WHERE asset.project_id = p_project_id
    AND ((asset.logical_path = 'project_manifest.json' AND asset.asset_kind = 'project_file')
      OR (asset.logical_path LIKE 'source_files/%' AND asset.asset_kind = 'source_file'));
  snapshot := jsonb_build_object('projectId', p_project_id,
    'ownerUserId', p_owner_user_id, 'creationContract', creation_contract,
    'concept', coalesce(project_row.concept, '{}'::jsonb));
  revision := encode(extensions.digest(snapshot::text || E'\n' || confirmed::text, 'sha256'), 'hex');
  IF revision IS DISTINCT FROM p_expected_revision
     OR snapshot IS DISTINCT FROM p_expected_snapshot
     OR confirmed IS DISTINCT FROM p_expected_assets THEN
    RAISE EXCEPTION 'storyatom_launch_stale_inputs' USING ERRCODE = '55000';
  END IF;
END;
$$;

COMMIT;
