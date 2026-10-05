-- Patch semantic submission and Story Atom launch intent resilience
-- 1. Allows morpheuswire_semantic_submission to re-enter retrieval_started when recovering or retrying.
-- 2. Allows claim_morpheuswire_storyatom_launch_intent and authorize_morpheuswire_storyatom_invocation
--    to idempotently return an authorized intent for the current active job rather than returning empty.

BEGIN;

CREATE OR REPLACE FUNCTION public.morpheuswire_semantic_submission(
  p_project_id text,
  p_owner_user_id uuid,
  p_job_key text,
  p_fence_token uuid,
  p_fence_version bigint,
  p_id uuid,
  p_operation text,
  p_version bigint,
  p_data jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  s public.morpheuswire_semantic_submissions%ROWTYPE;
  j public.morpheuswire_pipeline_jobs%ROWTYPE;
  old public.morpheuswire_project_assets%ROWTYPE;
  replacement public.morpheuswire_project_assets%ROWTYPE;
  ref jsonb;
  reference_key text;
  next_state text;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(p_project_id, 0));
  PERFORM 1 FROM public.user_projects WHERE id = p_project_id AND owner_user_id = p_owner_user_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'semantic_submission_forbidden'; END IF;

  SELECT * INTO j FROM public.morpheuswire_pipeline_jobs WHERE project_id = p_project_id
    AND owner_user_id = p_owner_user_id AND job_key = p_job_key FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'semantic_submission_job_required'; END IF;

  SELECT * INTO s FROM public.morpheuswire_semantic_submissions WHERE id = p_id FOR UPDATE;
  IF FOUND AND (s.project_id <> p_project_id OR s.owner_user_id <> p_owner_user_id) THEN
    RAISE EXCEPTION 'semantic_submission_identity_conflict';
  END IF;

  IF p_operation IN ('provider_acknowledged', 'response_received') AND s.transport_job_id = j.id THEN
    NULL;
  ELSE
    IF j.status <> 'running' OR coalesce(j.cancel_requested, false) THEN
      RAISE EXCEPTION 'semantic_submission_job_stopped';
    END IF;
    PERFORM 1 FROM public.morpheuswire_project_execution_fences WHERE project_id = p_project_id
      AND status = 'held' AND owner_job_id = j.id AND lease_token = p_fence_token
      AND fence_version = p_fence_version AND expires_at > clock_timestamp() FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'semantic_submission_stale_fence'; END IF;
  END IF;

  IF p_operation = 'prepare' THEN
    IF s.id IS NOT NULL THEN
      IF s.identity IS DISTINCT FROM p_data->'identity'
        OR s.request_fingerprint IS DISTINCT FROM p_data->>'request_fingerprint'
        OR s.request_reference IS DISTINCT FROM p_data->'request_reference'
        OR s.capability IS DISTINCT FROM p_data->'capability'
        OR s.provider IS DISTINCT FROM p_data->>'provider'
        OR s.model IS DISTINCT FROM p_data->>'model'
        OR s.conversation_id IS DISTINCT FROM p_data->>'conversation_id' THEN
        RAISE EXCEPTION 'semantic_submission_identity_conflict';
      END IF;
      RETURN to_jsonb(s);
    END IF;

    IF p_data#>>'{identity,attempt_id}' IS DISTINCT FROM p_id::text
      OR coalesce(p_data#>>'{identity,sequence}', '') !~ '^[1-9][0-9]*$' THEN
      RAISE EXCEPTION 'semantic_submission_intent_required';
    END IF;

    FOREACH reference_key IN ARRAY ARRAY['request_reference', 'checkpoint_reference'] LOOP
      ref := p_data->reference_key;
      PERFORM 1 FROM public.morpheuswire_project_assets WHERE id = (ref->>'artifact_id')::uuid
        AND project_id = p_project_id AND asset_kind = 'ms_artifact'
        AND metadata->>'namespace' = 'semantic-submissions'
        AND metadata->>'role' = CASE WHEN reference_key = 'checkpoint_reference' THEN 'checkpoint' ELSE 'manifest' END
        AND checksum_sha256 = ref->>'sha256' AND content_type = ref->>'media_type' AND byte_size > 0
        AND ref->>'durable_uri' = 'supabase://' || storage_bucket || '/' || storage_object_path;
      IF NOT FOUND THEN RAISE EXCEPTION 'semantic_submission_artifact_unavailable'; END IF;
    END LOOP;

    SELECT * INTO old FROM public.morpheuswire_project_assets WHERE id = (p_data#>>'{before,id}')::uuid
      AND project_id = p_project_id AND logical_path = 'story_atom/' || (p_data#>>'{identity,project}') || '/store.db' FOR UPDATE;
    IF NOT FOUND OR old.checksum_sha256 IS DISTINCT FROM p_data#>>'{before,checksum_sha256}'
      OR old.storage_bucket IS DISTINCT FROM p_data#>>'{before,storage_bucket}'
      OR old.storage_object_path IS DISTINCT FROM p_data#>>'{before,storage_object_path}' THEN
      RAISE EXCEPTION 'semantic_submission_checkpoint_conflict';
    END IF;

    SELECT * INTO replacement FROM public.morpheuswire_project_assets
      WHERE id = (p_data#>>'{checkpoint_reference,artifact_id}')::uuid;
    IF replacement.content_type <> 'application/vnd.sqlite3' THEN
      RAISE EXCEPTION 'semantic_submission_checkpoint_required';
    END IF;

    INSERT INTO public.morpheuswire_semantic_submissions(
      id, project_id, owner_user_id, job_id, identity, request_reference,
      checkpoint_reference, request_fingerprint, capability, provider, model, conversation_id, state
    ) VALUES (
      p_id, p_project_id, p_owner_user_id, j.id, p_data->'identity', p_data->'request_reference',
      p_data->'checkpoint_reference', p_data->>'request_fingerprint', p_data->'capability',
      p_data->>'provider', p_data->>'model', p_data->>'conversation_id', 'prepared'
    ) RETURNING * INTO s;

    UPDATE public.morpheuswire_project_assets SET
      storage_bucket = replacement.storage_bucket,
      storage_object_path = replacement.storage_object_path,
      checksum_sha256 = replacement.checksum_sha256,
      byte_size = replacement.byte_size,
      content_type = replacement.content_type,
      updated_at = clock_timestamp(),
      metadata = coalesce(metadata, '{}') || jsonb_build_object('immutable_artifact_id', replacement.id)
    WHERE id = old.id;

    INSERT INTO public.morpheuswire_semantic_submission_events VALUES (s.id, 0, 'prepared', '{}', clock_timestamp());
    RETURN to_jsonb(s);
  END IF;

  IF s.id IS NULL OR s.version IS DISTINCT FROM p_version THEN
    RAISE EXCEPTION 'semantic_submission_cas_conflict';
  END IF;

  next_state := p_operation;
  IF NOT (
    (s.state = 'prepared' AND next_state = 'submission_started')
    OR (s.state = 'submission_started' AND next_state = 'provider_acknowledged')
    OR (s.state IN ('provider_acknowledged', 'retrieval_started') AND next_state = 'retrieval_started'
        AND s.capability->>'retrieval' = 'single_use'
        AND s.created_at + make_interval(secs => (s.capability->>'retention_seconds')::int) > clock_timestamp())
    OR (s.state = 'retrieval_started' AND next_state = 'provider_acknowledged' AND p_data->'pending' = 'true'::jsonb)
    OR (s.state IN ('provider_acknowledged', 'retrieval_started') AND next_state = 'response_received')
    OR (s.state = 'response_received' AND next_state = 'validated')
    OR (s.state = 'validated' AND next_state = 'accepted')
  ) THEN
    RAISE EXCEPTION 'semantic_submission_transition_forbidden';
  END IF;

  IF next_state = 'provider_acknowledged' AND s.state = 'submission_started'
    AND s.capability->>'retrieval' = 'single_use' AND coalesce(p_data->>'provider_request_id', '') !~ '^[A-Za-z0-9_-]+$' THEN
    RAISE EXCEPTION 'semantic_submission_retrieval_identity_required';
  END IF;

  IF next_state = 'response_received' THEN
    ref := p_data->'response_reference';
    PERFORM 1 FROM public.morpheuswire_project_assets WHERE id = (ref->>'artifact_id')::uuid
      AND project_id = p_project_id AND asset_kind = 'ms_artifact' AND metadata->>'namespace' = 'semantic-submissions'
      AND metadata->>'role' = 'manifest' AND checksum_sha256 = ref->>'sha256'
      AND content_type = 'application/octet-stream' AND ref->>'media_type' = content_type AND byte_size > 0
      AND ref->>'durable_uri' = 'supabase://' || storage_bucket || '/' || storage_object_path;
    IF NOT FOUND THEN RAISE EXCEPTION 'semantic_submission_response_unavailable'; END IF;
  END IF;

  UPDATE public.morpheuswire_semantic_submissions SET
    state = next_state,
    version = version + 1,
    updated_at = clock_timestamp(),
    transport_job_id = CASE WHEN next_state IN ('submission_started', 'retrieval_started') THEN j.id ELSE transport_job_id END,
    provider_request_id = CASE WHEN s.state = 'submission_started' THEN p_data->>'provider_request_id' ELSE provider_request_id END,
    response_reference = CASE WHEN next_state = 'response_received' THEN p_data->'response_reference' ELSE response_reference END,
    provider_response_id = CASE WHEN next_state = 'response_received' THEN p_data->>'provider_response_id' ELSE provider_response_id END
  WHERE id = p_id RETURNING * INTO s;

  INSERT INTO public.morpheuswire_semantic_submission_events VALUES (s.id, s.version, s.state, p_data, clock_timestamp());
  RETURN to_jsonb(s);
END;
$$;

REVOKE ALL ON FUNCTION public.morpheuswire_semantic_submission(text, uuid, text, uuid, bigint, uuid, text, bigint, jsonb) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.morpheuswire_semantic_submission(text, uuid, text, uuid, bigint, uuid, text, bigint, jsonb) TO service_role;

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
    OR (OLD.state = 'invocation_authorized' AND NEW.state = 'invocation_authorized')
  ) THEN
    RAISE EXCEPTION 'storyatom_launch_invalid_transition: % -> %', OLD.state, NEW.state
      USING ERRCODE = '23514';
  END IF;
  NEW.updated_at := clock_timestamp();
  RETURN NEW;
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

  -- If this intent is already in invocation_authorized:
  IF intent.state = 'invocation_authorized' THEN
    IF intent.claim_fence_token = p_fence_token AND intent.claim_fence_version = p_fence_version THEN
      RETURN NEXT intent;
      RETURN;
    END IF;
    -- Allow the active running job to re-claim within bounds (e.g. recovering from a transient timeout)
    IF job_row.id = fence_row.owner_job_id AND intent.claim_count < 5 THEN
      UPDATE public.morpheuswire_storyatom_launch_intents
      SET claim_worker = p_worker_name, claim_fence_token = p_fence_token,
          claim_fence_version = p_fence_version, claim_count = claim_count + 1,
          updated_at = clock_timestamp()
      WHERE id = intent.id
      RETURNING * INTO intent;
      RETURN NEXT intent;
      RETURN;
    END IF;
    RETURN;
  END IF;

  IF intent.state = 'claimed'
     AND intent.claim_fence_token = p_fence_token
     AND intent.claim_fence_version = p_fence_version THEN
    RETURN NEXT intent;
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
  IF NOT FOUND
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

  IF intent.state = 'invocation_authorized' THEN
    RETURN NEXT intent;
    RETURN;
  END IF;

  UPDATE public.morpheuswire_storyatom_launch_intents
  SET state = 'invocation_authorized', invocation_authorized_at = clock_timestamp()
  WHERE id = intent.id
  RETURNING * INTO intent;
  RETURN NEXT intent;
END;
$$;

REVOKE ALL ON FUNCTION public.claim_morpheuswire_storyatom_launch_intent(uuid, text, uuid, text, uuid, bigint)
  FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.authorize_morpheuswire_storyatom_invocation(uuid, text, uuid, text, uuid, bigint)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_morpheuswire_storyatom_launch_intent(uuid, text, uuid, text, uuid, bigint) TO service_role;
GRANT EXECUTE ON FUNCTION public.authorize_morpheuswire_storyatom_invocation(uuid, text, uuid, text, uuid, bigint) TO service_role;

COMMIT;
