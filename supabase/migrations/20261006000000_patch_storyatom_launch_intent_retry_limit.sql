-- Allow up to 50 claims/retries on invocation_authorized launch intents so legitimate retries from checkpoint are not blocked.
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
SECURITY DEFINER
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
    -- Allow the active running job to re-claim within bounds (e.g. recovering from a transient timeout or retrying from checkpoint)
    IF job_row.id = fence_row.owner_job_id AND intent.claim_count < 50 THEN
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

REVOKE ALL ON FUNCTION public.claim_morpheuswire_storyatom_launch_intent(uuid, text, uuid, text, uuid, bigint)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_morpheuswire_storyatom_launch_intent(uuid, text, uuid, text, uuid, bigint) TO service_role;
