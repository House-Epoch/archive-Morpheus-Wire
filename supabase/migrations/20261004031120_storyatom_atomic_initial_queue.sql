-- Publish the one initial Story Atom job under the same locks as its worker claim.
-- The web process may prepare an intent and a payload, but a stale read never
-- grants permission to replace a running or completed worker row.
BEGIN;

CREATE OR REPLACE FUNCTION public.publish_morpheuswire_initial_storyatom_job(
  p_project_id text, p_owner_user_id uuid, p_launch_request_id uuid,
  p_intent_id uuid, p_payload jsonb, p_message text,
  p_progress integer, p_active_phase integer, p_owner_email text DEFAULT NULL,
  p_expected_authoring_revision text DEFAULT NULL
)
RETURNS TABLE(outcome text, job jsonb, reason text)
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
  current_job public.morpheuswire_pipeline_jobs%ROWTYPE;
  current_intent public.morpheuswire_storyatom_launch_intents%ROWTYPE;
  current_fence public.morpheuswire_project_execution_fences%ROWTYPE;
BEGIN
  IF p_project_id IS NULL OR p_project_id NOT LIKE 'project\_%' ESCAPE '\'
     OR p_owner_user_id IS NULL OR p_launch_request_id IS NULL OR p_intent_id IS NULL
     OR jsonb_typeof(p_payload) IS DISTINCT FROM 'object'
     OR p_payload->>'storyatom_launch_intent_id' IS DISTINCT FROM p_intent_id::text
     OR p_payload->'phaseNumbers' IS DISTINCT FROM '[1]'::jsonb
     OR p_payload->>'skeletonOnly' IS DISTINCT FROM 'true'
     OR coalesce(p_payload->>'worker_origin', '') = ''
     OR coalesce(p_payload->>'dispatch_revision', '') = ''
     OR p_progress IS NULL OR p_progress NOT BETWEEN 0 AND 100
     OR p_active_phase IS NULL OR p_active_phase NOT BETWEEN 0 AND 1
     OR coalesce(btrim(p_message), '') = '' THEN
    RAISE EXCEPTION 'storyatom_initial_publication_invalid'
      USING ERRCODE = '23514';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.user_projects p
                 WHERE p.id = p_project_id AND p.owner_user_id = p_owner_user_id) THEN
    RAISE EXCEPTION 'storyatom_initial_publication_owner_mismatch'
      USING ERRCODE = '42501';
  END IF;

  -- Other publishers share this lock. Worker claim/launch uses job -> fence
  -- -> intent, so acquire row locks in that order. A new job is invisible to
  -- workers until this transaction commits.
  PERFORM pg_advisory_xact_lock(20261004, hashtext(p_project_id));
  SELECT * INTO current_job FROM public.morpheuswire_pipeline_jobs
  WHERE project_id = p_project_id AND job_key = 'atom_outline' FOR UPDATE;
  SELECT * INTO current_fence FROM public.morpheuswire_project_execution_fences
  WHERE project_id = p_project_id FOR SHARE;
  SELECT * INTO current_intent FROM public.morpheuswire_storyatom_launch_intents
  WHERE id = p_intent_id AND project_id = p_project_id
    AND owner_user_id = p_owner_user_id AND launch_request_id = p_launch_request_id
    AND job_key = 'atom_outline' AND contract_version = 'morpheus.storyatom_launch/v1'
  FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'storyatom_initial_publication_intent_mismatch'
      USING ERRCODE = '42501';
  END IF;

  IF current_job.id IS NOT NULL AND (
       current_job.owner_user_id IS DISTINCT FROM p_owner_user_id
       OR (current_job.payload ? 'storyatom_launch_intent_id'
           AND current_job.payload->>'storyatom_launch_intent_id' IS DISTINCT FROM p_intent_id::text)
     ) THEN
    RETURN QUERY SELECT 'blocked'::text, to_jsonb(current_job), 'job_identity_mismatch'::text;
    RETURN;
  END IF;
  IF current_intent.state <> 'accepted' THEN
    RETURN QUERY SELECT 'worker_owned'::text, to_jsonb(current_job), current_intent.state::text;
    RETURN;
  END IF;
  IF current_job.id IS NOT NULL AND current_job.status = 'queued' THEN
    IF current_job.payload->>'storyatom_launch_intent_id' = p_intent_id::text
       AND NOT current_job.cancel_requested
       AND coalesce((current_job.payload->>'cancelRequested')::boolean, false) = false
       AND coalesce((current_job.payload->>'cancel_requested')::boolean, false) = false
       AND coalesce((current_job.payload->>'dead_lettered')::boolean, false) = false THEN
      RETURN QUERY SELECT 'replayed'::text, to_jsonb(current_job), NULL::text;
    ELSE
      RETURN QUERY SELECT 'blocked'::text, to_jsonb(current_job), 'queued_job_identity_or_stop'::text;
    END IF;
    RETURN;
  END IF;
  IF current_job.id IS NOT NULL AND current_job.status <> 'error' THEN
    RETURN QUERY SELECT 'worker_owned'::text, to_jsonb(current_job), current_job.status::text;
    RETURN;
  END IF;
  IF current_job.id IS NOT NULL AND (
       current_job.cancel_requested
       OR coalesce((current_job.payload->>'cancelRequested')::boolean, false)
       OR coalesce((current_job.payload->>'cancel_requested')::boolean, false)
       OR coalesce((current_job.payload->>'dead_lettered')::boolean, false)
       OR current_job.project_fence_token IS NOT NULL
       OR current_job.project_fence_version IS NOT NULL
     ) THEN
    RETURN QUERY SELECT 'blocked'::text, to_jsonb(current_job), 'stopped_or_fenced_error'::text;
    RETURN;
  END IF;
  IF current_fence.project_id IS NOT NULL AND current_fence.status = 'held'
     AND current_fence.expires_at > clock_timestamp() THEN
    RETURN QUERY SELECT 'blocked'::text, to_jsonb(current_job), 'project_fence_held'::text;
    RETURN;
  END IF;

  IF current_job.id IS NULL THEN
    INSERT INTO public.morpheuswire_pipeline_jobs (
      project_id, job_key, owner_user_id, owner_email, status, progress,
      message, active_phase, target_phase, cancel_requested, payload,
      result, worker_name, claimed_by, attempt_count, next_eligible_at,
      expected_authoring_revision
    ) VALUES (
      p_project_id, 'atom_outline', p_owner_user_id, p_owner_email, 'queued',
      p_progress, p_message, p_active_phase, 1, false, p_payload,
      '{}'::jsonb, NULL, NULL, 0, NULL, p_expected_authoring_revision
    ) RETURNING * INTO current_job;
  ELSE
    UPDATE public.morpheuswire_pipeline_jobs SET
      status = 'queued', progress = p_progress, message = p_message,
      active_phase = p_active_phase, target_phase = 1, cancel_requested = false,
      payload = p_payload, result = '{}'::jsonb, worker_name = NULL,
      claimed_by = NULL, attempt_count = 0, next_eligible_at = NULL,
      started_at = NULL, completed_at = NULL, updated_at = clock_timestamp(),
      owner_email = coalesce(p_owner_email, current_job.owner_email),
      expected_authoring_revision = p_expected_authoring_revision
    WHERE id = current_job.id RETURNING * INTO current_job;
  END IF;
  RETURN QUERY SELECT 'published'::text, to_jsonb(current_job), NULL::text;
END;
$$;

REVOKE ALL ON FUNCTION public.publish_morpheuswire_initial_storyatom_job(
  text, uuid, uuid, uuid, jsonb, text, integer, integer, text, text
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.publish_morpheuswire_initial_storyatom_job(
  text, uuid, uuid, uuid, jsonb, text, integer, integer, text, text
) TO service_role;

COMMIT;
