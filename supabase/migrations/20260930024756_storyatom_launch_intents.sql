BEGIN;

CREATE TABLE IF NOT EXISTS public.morpheuswire_storyatom_launch_intents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id text NOT NULL REFERENCES public.user_projects(id) ON DELETE CASCADE,
  launch_request_id uuid NOT NULL,
  job_key text NOT NULL CHECK (job_key = 'atom_outline'),
  owner_user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
  contract_version text NOT NULL CHECK (contract_version = 'morpheus.storyatom_launch/v1'),
  input_revision text NOT NULL CHECK (input_revision ~ '^[a-f0-9]{64}$'),
  source_snapshot jsonb NOT NULL,
  confirmed_assets jsonb NOT NULL CHECK (jsonb_typeof(confirmed_assets) = 'array'),
  launch_inputs jsonb NOT NULL,
  state text NOT NULL DEFAULT 'accepted'
    CHECK (state IN ('accepted', 'claimed', 'invocation_authorized')),
  claim_worker text,
  claim_fence_token uuid,
  claim_fence_version bigint,
  claim_count integer NOT NULL DEFAULT 0 CHECK (claim_count >= 0),
  accepted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  claimed_at timestamptz,
  invocation_authorized_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE (project_id, launch_request_id),
  CHECK (
    state = 'accepted'
    OR (claim_worker IS NOT NULL AND claim_fence_token IS NOT NULL AND claim_fence_version IS NOT NULL)
  )
);

CREATE INDEX IF NOT EXISTS idx_mw_storyatom_launch_intents_project_state
  ON public.morpheuswire_storyatom_launch_intents(project_id, state, created_at DESC);

ALTER TABLE public.morpheuswire_storyatom_launch_intents ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mw_storyatom_launch_intents_service_role_all
  ON public.morpheuswire_storyatom_launch_intents;
CREATE POLICY mw_storyatom_launch_intents_service_role_all
  ON public.morpheuswire_storyatom_launch_intents
  FOR ALL TO service_role USING (true) WITH CHECK (true);
REVOKE ALL ON public.morpheuswire_storyatom_launch_intents FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.morpheuswire_storyatom_launch_intents TO service_role;

CREATE OR REPLACE FUNCTION public.guard_morpheuswire_storyatom_launch_intent()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
  IF ROW(
    NEW.project_id, NEW.launch_request_id, NEW.job_key, NEW.owner_user_id,
    NEW.contract_version, NEW.input_revision, NEW.source_snapshot,
    NEW.confirmed_assets, NEW.launch_inputs, NEW.accepted_at
  ) IS DISTINCT FROM ROW(
    OLD.project_id, OLD.launch_request_id, OLD.job_key, OLD.owner_user_id,
    OLD.contract_version, OLD.input_revision, OLD.source_snapshot,
    OLD.confirmed_assets, OLD.launch_inputs, OLD.accepted_at
  ) THEN
    RAISE EXCEPTION 'storyatom_launch_intent_immutable'
      USING ERRCODE = '23514';
  END IF;

  IF NEW.state IS DISTINCT FROM OLD.state AND NOT (
    (OLD.state = 'accepted' AND NEW.state = 'claimed')
    OR (OLD.state = 'claimed' AND NEW.state = 'invocation_authorized')
  ) THEN
    RAISE EXCEPTION 'storyatom_launch_invalid_transition: % -> %', OLD.state, NEW.state
      USING ERRCODE = '23514';
  END IF;
  NEW.updated_at := clock_timestamp();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS guard_morpheuswire_storyatom_launch_intent
  ON public.morpheuswire_storyatom_launch_intents;
CREATE TRIGGER guard_morpheuswire_storyatom_launch_intent
BEFORE UPDATE ON public.morpheuswire_storyatom_launch_intents
FOR EACH ROW EXECUTE FUNCTION public.guard_morpheuswire_storyatom_launch_intent();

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
  IF creation_contract->>'version' <> 'morpheus.project_creation/v1'
     OR creation_contract->>'state' <> 'ready'
     OR jsonb_typeof(creation_contract->'confirmedAssets') <> 'array' THEN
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
  IF jsonb_typeof(confirmed) <> 'array'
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
  revision := encode(digest(snapshot::text || E'\n' || confirmed::text, 'sha256'), 'hex');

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
  IF creation_contract->>'version' <> 'morpheus.project_creation/v1'
     OR creation_contract->>'state' <> 'ready' THEN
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
  revision := encode(digest(snapshot::text || E'\n' || confirmed::text, 'sha256'), 'hex');
  IF revision IS DISTINCT FROM p_expected_revision
     OR snapshot IS DISTINCT FROM p_expected_snapshot
     OR confirmed IS DISTINCT FROM p_expected_assets THEN
    RAISE EXCEPTION 'storyatom_launch_stale_inputs' USING ERRCODE = '55000';
  END IF;
END;
$$;

CREATE OR REPLACE FUNCTION public.claim_morpheuswire_storyatom_launch_intent(
  p_intent_id uuid,
  p_project_id text,
  p_job_id uuid,
  p_worker_name text,
  p_fence_token uuid,
  p_fence_version bigint
)
RETURNS SETOF public.morpheuswire_storyatom_launch_intents
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
  job_row public.morpheuswire_pipeline_jobs%ROWTYPE;
  fence_row public.morpheuswire_project_execution_fences%ROWTYPE;
  intent public.morpheuswire_storyatom_launch_intents%ROWTYPE;
BEGIN
  SELECT * INTO job_row FROM public.morpheuswire_pipeline_jobs
  WHERE id = p_job_id AND project_id = p_project_id AND job_key = 'atom_outline'
  FOR SHARE;
  SELECT * INTO fence_row FROM public.morpheuswire_project_execution_fences
  WHERE project_id = p_project_id
  FOR SHARE;
  IF NOT FOUND OR job_row.status <> 'running'
     OR job_row.worker_name IS DISTINCT FROM p_worker_name
     OR job_row.project_fence_token IS DISTINCT FROM p_fence_token
     OR job_row.project_fence_version IS DISTINCT FROM p_fence_version
     OR fence_row.status <> 'held'
     OR fence_row.expires_at <= clock_timestamp()
     OR fence_row.lease_token IS DISTINCT FROM p_fence_token
     OR fence_row.fence_version IS DISTINCT FROM p_fence_version
     OR fence_row.owner_job_id IS DISTINCT FROM p_job_id
     OR fence_row.owner_worker_name IS DISTINCT FROM p_worker_name THEN
    RETURN;
  END IF;

  SELECT * INTO intent FROM public.morpheuswire_storyatom_launch_intents
  WHERE id = p_intent_id AND project_id = p_project_id AND job_key = 'atom_outline'
  FOR UPDATE;
  IF NOT FOUND OR intent.owner_user_id IS DISTINCT FROM job_row.owner_user_id THEN
    RETURN;
  END IF;
  PERFORM public.assert_morpheuswire_storyatom_inputs_fresh(
    p_project_id, intent.owner_user_id, intent.source_snapshot,
    intent.confirmed_assets, intent.input_revision
  );
  -- Authorization is an at-most-once dispatch permit. There is no durable
  -- receipt that can prove whether a process started after it was issued, so
  -- a replacement fence must never make this intent claimable again.
  IF intent.state = 'invocation_authorized' THEN
    RETURN;
  END IF;
  IF intent.state = 'claimed'
     AND intent.claim_fence_token = p_fence_token
     AND intent.claim_fence_version = p_fence_version THEN
    RETURN;
  END IF;

  UPDATE public.morpheuswire_storyatom_launch_intents
  SET state = 'claimed', claim_worker = p_worker_name,
      claim_fence_token = p_fence_token, claim_fence_version = p_fence_version,
      claim_count = claim_count + 1, claimed_at = clock_timestamp()
  WHERE id = intent.id
  RETURNING * INTO intent;
  RETURN NEXT intent;
END;
$$;

CREATE OR REPLACE FUNCTION public.authorize_morpheuswire_storyatom_invocation(
  p_intent_id uuid,
  p_project_id text,
  p_job_id uuid,
  p_worker_name text,
  p_fence_token uuid,
  p_fence_version bigint
)
RETURNS SETOF public.morpheuswire_storyatom_launch_intents
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
  job_row public.morpheuswire_pipeline_jobs%ROWTYPE;
  fence_row public.morpheuswire_project_execution_fences%ROWTYPE;
  intent public.morpheuswire_storyatom_launch_intents%ROWTYPE;
BEGIN
  SELECT * INTO job_row FROM public.morpheuswire_pipeline_jobs
  WHERE id = p_job_id AND project_id = p_project_id AND job_key = 'atom_outline'
  FOR SHARE;
  SELECT * INTO fence_row FROM public.morpheuswire_project_execution_fences
  WHERE project_id = p_project_id
  FOR SHARE;
  IF NOT FOUND OR job_row.status <> 'running'
     OR job_row.worker_name IS DISTINCT FROM p_worker_name
     OR job_row.project_fence_token IS DISTINCT FROM p_fence_token
     OR job_row.project_fence_version IS DISTINCT FROM p_fence_version
     OR fence_row.status <> 'held'
     OR fence_row.expires_at <= clock_timestamp()
     OR fence_row.lease_token IS DISTINCT FROM p_fence_token
     OR fence_row.fence_version IS DISTINCT FROM p_fence_version
     OR fence_row.owner_job_id IS DISTINCT FROM p_job_id
     OR fence_row.owner_worker_name IS DISTINCT FROM p_worker_name THEN
    RETURN;
  END IF;

  SELECT * INTO intent FROM public.morpheuswire_storyatom_launch_intents
  WHERE id = p_intent_id AND project_id = p_project_id AND job_key = 'atom_outline'
  FOR UPDATE;
  IF NOT FOUND OR intent.state <> 'claimed'
     OR intent.owner_user_id IS DISTINCT FROM job_row.owner_user_id
     OR intent.claim_worker IS DISTINCT FROM p_worker_name
     OR intent.claim_fence_token IS DISTINCT FROM p_fence_token
     OR intent.claim_fence_version IS DISTINCT FROM p_fence_version THEN
    RETURN;
  END IF;

  PERFORM public.assert_morpheuswire_storyatom_inputs_fresh(
    p_project_id, intent.owner_user_id, intent.source_snapshot,
    intent.confirmed_assets, intent.input_revision
  );

  UPDATE public.morpheuswire_storyatom_launch_intents
  SET state = 'invocation_authorized', invocation_authorized_at = clock_timestamp()
  WHERE id = intent.id
  RETURNING * INTO intent;
  RETURN NEXT intent;
END;
$$;

REVOKE ALL ON FUNCTION public.create_morpheuswire_storyatom_launch_intent(text, uuid, uuid)
  FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.assert_morpheuswire_storyatom_inputs_fresh(text, uuid, jsonb, jsonb, text)
  FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.claim_morpheuswire_storyatom_launch_intent(uuid, text, uuid, text, uuid, bigint)
  FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.authorize_morpheuswire_storyatom_invocation(uuid, text, uuid, text, uuid, bigint)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.create_morpheuswire_storyatom_launch_intent(text, uuid, uuid) TO service_role;
GRANT EXECUTE ON FUNCTION public.assert_morpheuswire_storyatom_inputs_fresh(text, uuid, jsonb, jsonb, text) TO service_role;
GRANT EXECUTE ON FUNCTION public.claim_morpheuswire_storyatom_launch_intent(uuid, text, uuid, text, uuid, bigint) TO service_role;
GRANT EXECUTE ON FUNCTION public.authorize_morpheuswire_storyatom_invocation(uuid, text, uuid, text, uuid, bigint) TO service_role;

COMMIT;
