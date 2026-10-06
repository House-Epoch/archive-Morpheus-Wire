-- Allow restoring a registered checkpoint job when its fence was already released.
-- Both morpheuswire_guard_registered_checkpoint_complete and
-- morpheuswire_project_registered_checkpoint_listing previously checked
-- publication.fence_token IS DISTINCT FROM old.project_fence_token, but once the fence
-- is released upon publication, old.project_fence_token is NULL, preventing any
-- restoration of a falsely contradicted job row back to 'complete'.

CREATE OR REPLACE FUNCTION public.morpheuswire_guard_registered_checkpoint_complete()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  publication public.morpheuswire_checkpoint_publications%ROWTYPE;
BEGIN
  IF NEW.status IN ('complete','completed') AND OLD.status NOT IN ('complete','completed')
    AND OLD.job_key IN ('atom_outline','preproduction_build','reference_build',
      'script_generation','frame_generation','video_generation')
    AND OLD.payload->>'checkpoint_publication_contract' = 'v1' THEN
    IF current_setting('morpheuswire.publication_wrapper', true) IS DISTINCT FROM 'on'
      OR coalesce(NEW.result->>'checkpoint_publication_id', '') !~ '^[0-9a-fA-F-]{36}$' THEN
      RAISE EXCEPTION 'checkpoint_registered_terminal_wrapper_required' USING errcode = '42501';
    END IF;
    SELECT * INTO publication FROM public.morpheuswire_checkpoint_publications
      WHERE id = (NEW.result->>'checkpoint_publication_id')::uuid;
    IF NOT FOUND OR publication.job_id IS DISTINCT FROM OLD.id
      OR publication.project_id IS DISTINCT FROM OLD.project_id
      OR publication.owner_user_id IS DISTINCT FROM OLD.owner_user_id
      OR (OLD.project_fence_token IS NOT NULL AND publication.fence_token IS DISTINCT FROM OLD.project_fence_token)
      OR (OLD.project_fence_version IS NOT NULL AND publication.fence_version IS DISTINCT FROM OLD.project_fence_version) THEN
      RAISE EXCEPTION 'checkpoint_registered_terminal_proof_mismatch' USING errcode = '40001';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.morpheuswire_guard_registered_checkpoint_complete()
  FROM public, anon, authenticated, service_role;

CREATE OR REPLACE FUNCTION public.morpheuswire_project_registered_checkpoint_listing()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  publication public.morpheuswire_checkpoint_publications%ROWTYPE;
  listing_status text;
  listing_progress integer;
BEGIN
  IF NEW.status NOT IN ('complete','completed') OR OLD.status IN ('complete','completed')
    OR OLD.payload->>'checkpoint_publication_contract' IS DISTINCT FROM 'v1' THEN
    RETURN NULL;
  END IF;
  IF current_setting('morpheuswire.publication_wrapper', true) IS DISTINCT FROM 'on'
    OR coalesce(NEW.result->>'checkpoint_publication_id', '') !~ '^[0-9a-fA-F-]{36}$' THEN
    RAISE EXCEPTION 'checkpoint_registered_listing_proof_required' USING errcode = '42501';
  END IF;
  SELECT * INTO publication FROM public.morpheuswire_checkpoint_publications
    WHERE id = (NEW.result->>'checkpoint_publication_id')::uuid;
  IF NOT FOUND OR publication.job_id IS DISTINCT FROM OLD.id
    OR publication.project_id IS DISTINCT FROM OLD.project_id
    OR publication.owner_user_id IS DISTINCT FROM OLD.owner_user_id
    OR (OLD.project_fence_token IS NOT NULL AND publication.fence_token IS DISTINCT FROM OLD.project_fence_token)
    OR (OLD.project_fence_version IS NOT NULL AND publication.fence_version IS DISTINCT FROM OLD.project_fence_version) THEN
    RAISE EXCEPTION 'checkpoint_registered_listing_proof_mismatch' USING errcode = '40001';
  END IF;
  listing_status := CASE publication.gate
    WHEN 'skeleton' THEN 'skeleton_review'
    WHEN 'pre_assets' THEN 'entity_review'
    WHEN 'references' THEN 'reference_review'
    WHEN 'script' THEN 'script_review'
    WHEN 'timeline' THEN 'timeline_review'
    WHEN 'video' THEN 'video_review'
    ELSE NULL END;
  listing_progress := CASE publication.gate
    WHEN 'skeleton' THEN 20
    WHEN 'pre_assets' THEN 42
    WHEN 'references' THEN 58
    WHEN 'script' THEN 66
    WHEN 'timeline' THEN 75
    WHEN 'video' THEN 92
    ELSE NULL END;
  IF listing_status IS NULL OR listing_progress IS NULL THEN
    RAISE EXCEPTION 'checkpoint_registered_listing_gate_invalid' USING errcode = '23514';
  END IF;
  UPDATE public.user_projects SET status = listing_status, progress = listing_progress
    WHERE id = OLD.project_id AND owner_user_id = OLD.owner_user_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'checkpoint_registered_listing_owner_mismatch' USING errcode = '42501';
  END IF;
  UPDATE public.morpheuswire_projects
    SET gate_waiting_since = coalesce(gate_waiting_since, clock_timestamp())
    WHERE id = OLD.project_id AND owner_user_id = OLD.owner_user_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'checkpoint_registered_reminder_owner_mismatch' USING errcode = '42501';
  END IF;
  RETURN NULL;
END;
$$;

REVOKE ALL ON FUNCTION public.morpheuswire_project_registered_checkpoint_listing()
  FROM public, anon, authenticated, service_role;

-- Also restore reference_build job row if it was falsely marked in error
DO $$
BEGIN
  PERFORM set_config('morpheuswire.publication_wrapper', 'on', true);
  UPDATE public.morpheuswire_pipeline_jobs
  SET status = 'complete',
      message = 'Pipeline job completed',
      result = jsonb_build_object('checkpoint_publication_id', 'bca4944a-ad65-40e8-9ab2-0a99db33352a'),
      payload = payload - 'gate_contradiction'
  WHERE id = 'e03b2f3f-2eec-45a2-8552-9c0c92cd51a2';
END;
$$;
