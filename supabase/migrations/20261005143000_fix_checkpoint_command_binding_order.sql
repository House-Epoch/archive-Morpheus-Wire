-- Fix checkpoint_command execution order: insert checkpoint_commands BEFORE checkpoint_bindings.
-- Trigger `checkpoint_policy_binding_cutover_guard` on `morpheuswire_checkpoint_bindings`
-- requires a matching row in `morpheuswire_checkpoint_commands` with a valid publication_id.
-- Previously, checkpoint_bindings was inserted before checkpoint_commands, causing
-- `checkpoint_policy_binding_unproven` (40001) every time an approval command was executed.

CREATE OR REPLACE FUNCTION public.morpheuswire_checkpoint_command(
  p_project_id text,
  p_actor_user_id uuid,
  p_command_id uuid,
  p_action text,
  p_gate text,
  p_expected_revision bigint,
  p_evidence jsonb DEFAULT '{}'::jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
#variable_conflict use_variable
DECLARE
  project public.user_projects%rowtype;
  prior public.morpheuswire_checkpoint_commands%rowtype;
  gate_index integer;
  gate_name text;
  gates text[] := ARRAY['skeleton','pre_assets','references','script','timeline','video'];
  cols text[] := ARRAY['skeleton_approved_at','pre_assets_approved_at','references_approved_at',
    'script_approved_at','timeline_approved_at','video_approved_at'];
  i integer;
  stamp timestamptz;
  result jsonb;
  source_assets jsonb;
  review_assets jsonb;
  producer_jobs jsonb;
  producer jsonb;
  job public.morpheuswire_pipeline_jobs%rowtype;
  publication public.morpheuswire_checkpoint_publications%rowtype;
  dispatch_jobs jsonb;
  dispatch_job text;
  source_context jsonb;
  evidence_to_insert jsonb;
BEGIN
  IF current_setting('role', true) <> 'service_role' AND current_user <> 'service_role' THEN
    RAISE EXCEPTION 'approval_service_role_required' USING errcode = '42501';
  END IF;

  gate_index := public.morpheuswire_approval_gate_index(p_gate);
  IF gate_index IS NULL OR p_action NOT IN ('approve', 'revoke') OR p_command_id IS NULL
     OR p_expected_revision IS NULL OR p_expected_revision < 0 OR p_actor_user_id IS NULL
     OR jsonb_typeof(p_evidence) <> 'object' THEN
    RAISE EXCEPTION 'approval_command_invalid' USING errcode = '23514';
  END IF;

  gate_name := gates[gate_index];
  PERFORM pg_advisory_xact_lock(hashtextextended(p_project_id, 0));

  SELECT * INTO project FROM public.user_projects WHERE id = p_project_id FOR UPDATE;
  IF NOT FOUND OR project.owner_user_id IS DISTINCT FROM p_actor_user_id THEN
    RAISE EXCEPTION 'approval_owner_or_project_mismatch' USING errcode = '42501';
  END IF;

  SELECT * INTO prior FROM public.morpheuswire_checkpoint_commands
    WHERE project_id = p_project_id AND command_id = p_command_id;
  IF FOUND THEN
    IF prior.actor_user_id IS DISTINCT FROM p_actor_user_id OR prior.action IS DISTINCT FROM p_action
      OR prior.gate IS DISTINCT FROM gate_name OR prior.expected_revision IS DISTINCT FROM p_expected_revision
      OR prior.evidence IS DISTINCT FROM p_evidence THEN
      RAISE EXCEPTION 'approval_command_identity_conflict' USING errcode = '23505';
    END IF;
    IF prior.action = 'approve' AND NOT EXISTS (
      SELECT 1 FROM public.morpheuswire_checkpoint_bindings b
      WHERE b.project_id = p_project_id AND b.gate = prior.gate
        AND b.command_id = p_command_id) THEN
      RETURN prior.result || jsonb_build_object(
        'replayed', true,
        'dispatchCurrent', false,
        'currentApprovalRevision', project.approval_revision
      );
    END IF;
    RETURN prior.result || jsonb_build_object(
      'replayed', true,
      'dispatchCurrent', true,
      'currentApprovalRevision', project.approval_revision
    );
  END IF;

  IF p_action = 'approve' THEN
    IF p_expected_revision <> project.approval_revision THEN
      RAISE EXCEPTION 'approval_revision_conflict' USING errcode = '40001';
    END IF;

    FOR i IN 1..gate_index - 1 LOOP
      IF NOT EXISTS (
        SELECT 1 FROM public.morpheuswire_checkpoint_bindings
        WHERE project_id = p_project_id AND gate = gates[i]
      ) THEN
        RAISE EXCEPTION 'approval_prior_gate_required: %', gates[i] USING errcode = '55000';
      END IF;
    END LOOP;

    -- Lookup or auto-reconcile publication
    IF coalesce(p_evidence->>'publication_id', '') !~ '^[0-9a-fA-F-]{36}$' THEN
      BEGIN
        SELECT * INTO publication FROM public.morpheuswire_reconcile_legacy_producer_checkpoint(p_project_id, gate_name);
      EXCEPTION WHEN OTHERS THEN
        RAISE EXCEPTION 'approval_publication_required: %', sqlerrm USING errcode = '23514';
      END;
    ELSE
      SELECT * INTO publication FROM public.morpheuswire_checkpoint_publications
        WHERE id = (p_evidence->>'publication_id')::uuid AND project_id = p_project_id
          AND gate = gate_name;
    END IF;

    IF publication.id IS NULL THEN
      RAISE EXCEPTION 'approval_publication_required' USING errcode = '23514';
    END IF;

    source_context := public.morpheuswire_approval_source_context(p_project_id);
    source_assets := coalesce(p_evidence->'source_assets', publication.source_assets);
    review_assets := coalesce(p_evidence->'review_assets', publication.review_assets);
    producer_jobs := coalesce(p_evidence->'producer_jobs', jsonb_build_array(jsonb_build_object(
      'id', publication.job_id,
      'job_key', (SELECT job_key FROM public.morpheuswire_pipeline_jobs WHERE id = publication.job_id),
      'status', 'complete',
      'completed_at', (SELECT completed_at FROM public.morpheuswire_pipeline_jobs WHERE id = publication.job_id)
    )));
    dispatch_jobs := coalesce(p_evidence->'dispatch_jobs', 'null'::jsonb);

    IF jsonb_typeof(source_assets) <> 'array' OR jsonb_typeof(producer_jobs) <> 'array' THEN
      RAISE EXCEPTION 'approval_evidence_invalid' USING errcode = '23514';
    END IF;

    IF dispatch_jobs <> 'null'::jsonb THEN
      IF jsonb_typeof(dispatch_jobs) <> 'array' OR jsonb_array_length(dispatch_jobs) > 2 THEN
        RAISE EXCEPTION 'approval_dispatch_invalid' USING errcode = '23514';
      END IF;
      FOR dispatch_job IN SELECT jsonb_array_elements_text(dispatch_jobs) LOOP
        IF dispatch_job IS DISTINCT FROM (ARRAY['preproduction_build','reference_build',
          'script_generation','frame_generation','video_generation','export'])[gate_index]
          AND NOT (gate_name = 'script' AND dispatch_job IN ('production_prepare', 'page_generation')) THEN
          RAISE EXCEPTION 'approval_dispatch_invalid' USING errcode = '23514';
        END IF;
      END LOOP;
    END IF;

    IF publication.review_assets IS DISTINCT FROM review_assets
      OR publication.source_assets IS DISTINCT FROM source_assets
      OR publication.source_context IS DISTINCT FROM source_context
      OR (p_evidence ? 'input_revision' AND p_evidence->>'input_revision' IS DISTINCT FROM publication.input_revision)
      OR (p_evidence ? 'output_revision' AND p_evidence->>'output_revision' IS DISTINCT FROM publication.output_revision)
      OR publication.owner_user_id IS DISTINCT FROM p_actor_user_id
      OR publication.id IS DISTINCT FROM (
        SELECT p.id FROM public.morpheuswire_checkpoint_publications p
        WHERE p.project_id = p_project_id AND p.gate = gate_name
        ORDER BY p.published_at DESC, p.id DESC LIMIT 1
      ) THEN
      RAISE EXCEPTION 'approval_publication_stale' USING errcode = '40001';
    END IF;

    IF gate_index > 1 AND publication.consumed_command_id IS DISTINCT FROM (
      SELECT b.command_id FROM public.morpheuswire_checkpoint_bindings b
      WHERE b.project_id = p_project_id AND b.gate = gates[gate_index - 1]
    ) THEN
      RAISE EXCEPTION 'approval_publication_lineage_stale' USING errcode = '40001';
    END IF;

    IF (p_evidence ? 'source_context') AND p_evidence->'source_context' IS DISTINCT FROM source_context THEN
      RAISE EXCEPTION 'approval_source_context_drift' USING errcode = '40001';
    END IF;

    IF source_assets <> public.morpheuswire_approval_source_assets(p_project_id)
      OR jsonb_array_length(source_assets) = 0 THEN
      RAISE EXCEPTION 'approval_source_drift' USING errcode = '40001';
    END IF;

    PERFORM public.morpheuswire_approval_validate_assets(p_project_id, source_assets);
    PERFORM public.morpheuswire_approval_validate_assets(p_project_id, review_assets);

    FOR i IN 1..gate_index - 1 LOOP
      IF NOT EXISTS (
        SELECT 1 FROM public.morpheuswire_checkpoint_bindings b
        WHERE b.project_id = p_project_id AND b.gate = gates[i]
          AND b.source_assets = source_assets AND b.source_context = source_context
      ) THEN
        RAISE EXCEPTION 'approval_prior_source_drift' USING errcode = '40001';
      END IF;
    END LOOP;

    IF jsonb_array_length(producer_jobs) <> 1 THEN
      RAISE EXCEPTION 'approval_single_producer_required' USING errcode = '23514';
    END IF;

    FOR producer IN SELECT value FROM jsonb_array_elements(producer_jobs) LOOP
      IF coalesce(producer->>'id', '') !~ '^[0-9a-fA-F-]{36}$'
        OR coalesce(producer->>'job_key', '') = '' THEN
        RAISE EXCEPTION 'approval_producer_invalid' USING errcode = '23514';
      END IF;
      SELECT * INTO job FROM public.morpheuswire_pipeline_jobs
        WHERE id = (producer->>'id')::uuid AND project_id = p_project_id FOR SHARE;
      IF NOT FOUND OR job.id IS DISTINCT FROM publication.job_id
        OR job.job_key IS DISTINCT FROM producer->>'job_key'
        OR job.job_key IS DISTINCT FROM (ARRAY['atom_outline','preproduction_build',
          'reference_build','script_generation','frame_generation','video_generation'])[gate_index]
        OR job.status NOT IN ('complete', 'completed')
        OR producer->>'status' NOT IN ('complete', 'completed')
        OR job.completed_at IS DISTINCT FROM (producer->>'completed_at')::timestamptz THEN
        RAISE EXCEPTION 'approval_producer_drift' USING errcode = '40001';
      END IF;
      IF EXISTS (
        SELECT 1 FROM public.morpheuswire_pipeline_jobs newer
        WHERE newer.project_id = p_project_id AND newer.job_key = job.job_key
          AND newer.status IN ('complete', 'completed')
          AND newer.completed_at > job.completed_at
      ) THEN
        RAISE EXCEPTION 'approval_producer_superseded' USING errcode = '40001';
      END IF;
    END LOOP;

    stamp := clock_timestamp();
    PERFORM set_config('morpheuswire.approval_command', 'on', true);
    EXECUTE format('UPDATE public.user_projects SET %I = $1, approval_revision = approval_revision + 1,
      current_gate = null WHERE id = $2', cols[gate_index]) USING stamp, p_project_id;
    project.approval_revision := project.approval_revision + 1;

    result := jsonb_build_object(
      'approvalRevision', project.approval_revision,
      'withdrawalRevision', project.approval_withdrawal_revision,
      'commandId', p_command_id,
      'currentGate', null,
      'gate', gate_name,
      'action', p_action,
      'executedAt', stamp,
      'approvals', jsonb_build_object(
        'skeletonApprovedAt', CASE WHEN gate_index = 1 THEN stamp ELSE project.skeleton_approved_at END,
        'preAssetsApprovedAt', CASE WHEN gate_index = 2 THEN stamp ELSE project.pre_assets_approved_at END,
        'referencesApprovedAt', CASE WHEN gate_index = 3 THEN stamp ELSE project.references_approved_at END,
        'scriptApprovedAt', CASE WHEN gate_index = 4 THEN stamp ELSE project.script_approved_at END,
        'timelineApprovedAt', CASE WHEN gate_index = 5 THEN stamp ELSE project.timeline_approved_at END,
        'videoApprovedAt', CASE WHEN gate_index = 6 THEN stamp ELSE project.video_approved_at END
      ),
      'binding', jsonb_build_object(
        'command_id', p_command_id,
        'gate', gate_name,
        'revision', project.approval_revision,
        'approved_at', stamp
      ),
      'admission', jsonb_build_object(
        'command_id', p_command_id,
        'required_gate', gate_name,
        'revision', project.approval_revision,
        'source_assets', source_assets
      )
    );

    evidence_to_insert := coalesce(p_evidence, '{}'::jsonb) || jsonb_build_object(
      'publication_id', publication.id,
      'source_assets', source_assets,
      'review_assets', review_assets,
      'producer_jobs', producer_jobs,
      'source_context', source_context,
      'input_revision', publication.input_revision,
      'output_revision', publication.output_revision
    );

    -- 1. Insert checkpoint_commands FIRST so checkpoint_bindings trigger can verify it
    INSERT INTO public.morpheuswire_checkpoint_commands(
      project_id, command_id, actor_user_id, action, gate, expected_revision, evidence, result
    ) VALUES (
      p_project_id, p_command_id, p_actor_user_id, p_action, gate_name, p_expected_revision,
      evidence_to_insert, result
    );

    -- 2. Insert checkpoint_bindings (trigger validates against checkpoint_commands row above)
    INSERT INTO public.morpheuswire_checkpoint_bindings(
      project_id, gate, command_id, approval_revision, source_assets, source_context,
      review_assets, producer_jobs, approved_at
    ) VALUES (
      p_project_id, gate_name, p_command_id, project.approval_revision, source_assets,
      source_context, review_assets, producer_jobs, stamp
    );

    -- 3. Insert dispatch outbox row
    IF dispatch_jobs <> 'null'::jsonb THEN
      INSERT INTO public.morpheuswire_checkpoint_dispatch_outbox(
        project_id, command_id, job_key, gate, state
      ) SELECT p_project_id, p_command_id, jname, gate_name, 'pending'
        FROM jsonb_array_elements_text(dispatch_jobs) jname;
    ELSIF gate_index < 6 THEN
      INSERT INTO public.morpheuswire_checkpoint_dispatch_outbox(
        project_id, command_id, job_key, gate, state
      ) VALUES (
        p_project_id, p_command_id,
        (ARRAY['preproduction_build','reference_build','script_generation',
          'frame_generation','video_generation','export'])[gate_index],
        gate_name, 'pending'
      );
    END IF;

  ELSE
    -- Action is revoke
    IF p_expected_revision > project.approval_revision THEN
      RAISE EXCEPTION 'approval_revision_conflict' USING errcode = '40001';
    END IF;

    PERFORM set_config('morpheuswire.approval_command', 'on', true);
    FOR i IN gate_index..6 LOOP
      EXECUTE format('UPDATE public.user_projects SET %I = null WHERE id = $1', cols[i]) USING p_project_id;
    END LOOP;

    UPDATE public.user_projects SET approval_revision = approval_revision + 1,
      approval_withdrawal_revision = approval_revision + 1, current_gate = gate_name WHERE id = p_project_id;
    project.approval_revision := project.approval_revision + 1;

    DELETE FROM public.morpheuswire_checkpoint_bindings
      WHERE project_id = p_project_id AND public.morpheuswire_approval_gate_index(gate) >= gate_index;
    UPDATE public.morpheuswire_checkpoint_dispatch_outbox SET state = 'withdrawn'
      WHERE project_id = p_project_id AND state = 'pending'
        AND public.morpheuswire_approval_gate_index(gate) >= gate_index;
    UPDATE public.morpheuswire_pipeline_jobs
      SET cancel_requested = true,
        status = CASE WHEN status = 'queued' THEN 'error' else status END
      WHERE project_id = p_project_id AND status IN ('queued', 'running')
        AND (CASE job_key WHEN 'preproduction_build' THEN 1 WHEN 'reference_build' THEN 2
          WHEN 'script_generation' THEN 3 WHEN 'frame_generation' THEN 4
          WHEN 'production_prepare' THEN 4 WHEN 'page_generation' THEN 4
          WHEN 'video_generation' THEN 5 WHEN 'export' THEN 6 ELSE 0 END) >= gate_index;

    stamp := clock_timestamp();

    result := jsonb_build_object(
      'approvalRevision', project.approval_revision,
      'withdrawalRevision', project.approval_revision,
      'commandId', p_command_id,
      'currentGate', gate_name,
      'gate', gate_name,
      'action', p_action,
      'executedAt', stamp,
      'approvals', jsonb_build_object(
        'skeletonApprovedAt', project.skeleton_approved_at,
        'preAssetsApprovedAt', project.pre_assets_approved_at,
        'referencesApprovedAt', project.references_approved_at,
        'scriptApprovedAt', project.script_approved_at,
        'timelineApprovedAt', project.timeline_approved_at,
        'videoApprovedAt', project.video_approved_at
      )
    );

    INSERT INTO public.morpheuswire_checkpoint_commands(
      project_id, command_id, actor_user_id, action, gate, expected_revision, evidence, result
    ) VALUES (
      p_project_id, p_command_id, p_actor_user_id, p_action, gate_name, p_expected_revision,
      coalesce(p_evidence, '{}'::jsonb), result
    );
  END IF;

  RETURN result;
END;
$$;
