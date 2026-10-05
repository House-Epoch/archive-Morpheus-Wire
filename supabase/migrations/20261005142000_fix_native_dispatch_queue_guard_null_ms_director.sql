-- Fix native_dispatch_queue_guard trigger when payload contains ms_director: null
-- PostgreSQL `?` operator evaluates to true if key exists, even when the value is JSON null.
-- Non-director pipeline jobs (e.g. atom_outline, preproduction_build) specify ms_director: null,
-- which was wrongly triggering the native dispatch receipt check and throwing native_dispatch_receipt_required (55000),
-- blocking workers from claiming any pipeline jobs.

CREATE OR REPLACE FUNCTION public.morpheuswire_guard_native_dispatch_queue()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
  receipt public.morpheuswire_native_dispatch_commands%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  fence public.morpheuswire_project_execution_fences%rowtype;
  production public.morpheuswire_production_runs%rowtype;
  core jsonb;
  old_core jsonb;
  required_gate text;
  rpc_owner text;
  initial_admission boolean;
BEGIN
  IF new.status NOT IN ('queued', 'running') THEN
    RETURN new;
  END IF;

  -- Preserve omitted native dispatch identity if omitted in worker progress snapshots/heartbeats
  IF tg_op = 'UPDATE' AND old.payload->>'native_dispatch_command_id' IS NOT NULL AND new.payload->>'native_dispatch_command_id' IS NULL THEN
    new.payload := jsonb_set(new.payload, '{native_dispatch_command_id}', old.payload->'native_dispatch_command_id');
  END IF;
  IF tg_op = 'UPDATE' AND old.payload->'ms_director' IS NOT NULL AND jsonb_typeof(old.payload->'ms_director') = 'object'
     AND (new.payload->'ms_director' IS NULL OR jsonb_typeof(new.payload->'ms_director') <> 'object') THEN
    new.payload := jsonb_set(new.payload, '{ms_director}', old.payload->'ms_director');
  END IF;
  IF tg_op = 'UPDATE' AND old.payload->'approval_authority' IS NOT NULL AND jsonb_typeof(old.payload->'approval_authority') = 'object'
     AND (new.payload->'approval_authority' IS NULL OR jsonb_typeof(new.payload->'approval_authority') <> 'object') THEN
    new.payload := jsonb_set(new.payload, '{approval_authority}', old.payload->'approval_authority');
  END IF;

  IF tg_op = 'UPDATE' AND old.status IN ('queued', 'running')
     AND old.payload->'ms_director' IS NOT NULL AND jsonb_typeof(old.payload->'ms_director') = 'object'
     AND NOT (old.status = 'queued' AND old.cancel_requested AND new.status = 'queued' AND NOT new.cancel_requested) THEN
    old_core := jsonb_build_object(
      'command', old.payload->'native_dispatch_command_id',
      'owner', old.owner_user_id,
      'project', old.project_id,
      'run', old.payload#>'{ms_director,run_id}',
      'mode', old.payload#>'{ms_director,mode}',
      'operation', old.payload#>'{ms_director,operation}'
    );
    core := jsonb_build_object(
      'command', new.payload->'native_dispatch_command_id',
      'owner', new.owner_user_id,
      'project', new.project_id,
      'run', new.payload#>'{ms_director,run_id}',
      'mode', new.payload#>'{ms_director,mode}',
      'operation', new.payload#>'{ms_director,operation}'
    );
    IF core IS DISTINCT FROM old_core THEN
      RAISE EXCEPTION 'native_dispatch_job_binding_immutable' USING errcode = '23514';
    END IF;
  END IF;

  -- If not an ms_director job (i.e. ms_director is missing, null, or not an object), skip native dispatch checks
  IF new.payload->'ms_director' IS NULL OR jsonb_typeof(new.payload->'ms_director') <> 'object' THEN
    RETURN new;
  END IF;

  IF new.cancel_requested AND tg_op = 'UPDATE' THEN
    RETURN new;
  END IF;

  SELECT pg_get_userbyid(proowner) INTO rpc_owner FROM pg_proc
    WHERE oid = 'public.morpheuswire_dispatch_production_stage(text,uuid,uuid,uuid,bigint,uuid,bigint,text,text,jsonb)'::regprocedure;

  initial_admission := tg_op = 'INSERT' OR (tg_op = 'UPDATE' AND old.status NOT IN ('queued', 'running'))
    OR (tg_op = 'UPDATE' AND old.status = 'queued' AND old.cancel_requested AND NOT new.cancel_requested);

  IF initial_admission THEN
    IF new.status <> 'queued' THEN
      RAISE EXCEPTION 'native_dispatch_atomic_admission_required' USING errcode = '42501';
    END IF;
    IF current_user IS DISTINCT FROM rpc_owner
       AND current_setting('morpheuswire.native_dispatch_writer', true) IS DISTINCT FROM new.payload->>'native_dispatch_command_id' THEN
      -- Allow re-queuing an existing registered command for this job
      IF NOT EXISTS (
        SELECT 1 FROM public.morpheuswire_native_dispatch_commands
        WHERE project_id = new.project_id
          AND command_id::text = new.payload->>'native_dispatch_command_id'
          AND result->>'jobId' = new.id::text
      ) THEN
        RAISE EXCEPTION 'native_dispatch_atomic_admission_required' USING errcode = '42501';
      END IF;
    END IF;
    RETURN new;
  END IF;

  PERFORM pg_advisory_xact_lock(hashtextextended(new.project_id, 0));

  SELECT * INTO receipt FROM public.morpheuswire_native_dispatch_commands
    WHERE project_id = new.project_id AND command_id::text = new.payload->>'native_dispatch_command_id';
  IF NOT FOUND OR receipt.actor_user_id IS DISTINCT FROM new.owner_user_id
    OR receipt.result->>'jobId' IS DISTINCT FROM new.id::text
    OR receipt.request->>'job_key' IS DISTINCT FROM new.job_key
    OR receipt.result->'approval_authority' IS DISTINCT FROM new.payload->'approval_authority'
    OR receipt.request->>'run_id' IS DISTINCT FROM new.payload#>>'{ms_director,run_id}'
    OR new.payload#>>'{ms_director,mode}' IS DISTINCT FROM 'ms.director'
    OR receipt.result#>>'{currentJob,payload,ms_director,operation}' IS DISTINCT FROM new.payload#>>'{ms_director,operation}' THEN
    RAISE EXCEPTION 'native_dispatch_receipt_required' USING errcode = '55000';
  END IF;

  required_gate := receipt.result#>>'{approval_authority,required_gate}';
  SELECT * INTO binding FROM public.morpheuswire_checkpoint_bindings
    WHERE project_id = new.project_id AND gate = required_gate;
  IF NOT FOUND OR binding.command_id::text IS DISTINCT FROM receipt.request->>'approval_command_id'
    OR binding.approval_revision::text IS DISTINCT FROM receipt.request->>'approval_revision'
    OR binding.source_assets IS DISTINCT FROM public.morpheuswire_approval_source_assets(new.project_id)
    OR binding.source_context IS DISTINCT FROM public.morpheuswire_approval_source_context(new.project_id)
    OR NOT EXISTS (SELECT 1 FROM public.user_projects WHERE id = new.project_id AND owner_user_id = new.owner_user_id) THEN
    RAISE EXCEPTION 'approval_authority_stale' USING errcode = '40001';
  END IF;

  PERFORM public.morpheuswire_assert_native_publication(new.project_id, new.owner_user_id, binding.command_id,
    required_gate, binding.approval_revision, receipt.request->>'authoring_revision');

  SELECT * INTO production FROM public.morpheuswire_production_runs
    WHERE run_id::text = receipt.request->>'run_id';
  IF NOT FOUND OR production.status = 'closed' OR production.owner_user_id IS DISTINCT FROM new.owner_user_id
    OR production.project_id IS DISTINCT FROM new.project_id
    OR production.context->>'authoring_revision' IS DISTINCT FROM receipt.request->>'authoring_revision'
    OR NOT EXISTS (SELECT 1 FROM public.morpheuswire_production_budgets b
      WHERE b.id = production.run_id AND b.project_id = new.project_id AND b.owner_user_id = new.owner_user_id AND b.state = 'authorized') THEN
    RAISE EXCEPTION 'native_dispatch_context_stale' USING errcode = '40001';
  END IF;

  IF tg_op = 'UPDATE' AND (new.payload#>'{ms_director,context_reference}' IS DISTINCT FROM old.payload#>'{ms_director,context_reference}'
      OR new.payload#>'{ms_director,context_version}' IS DISTINCT FROM old.payload#>'{ms_director,context_version}')
    AND (new.payload#>'{ms_director,context_reference}' IS DISTINCT FROM production.context_reference
      OR new.payload#>>'{ms_director,context_version}' IS DISTINCT FROM production.version::text) THEN
    RAISE EXCEPTION 'native_dispatch_context_stale' USING errcode = '40001';
  END IF;

  IF new.status = 'running' THEN
    SELECT * INTO fence FROM public.morpheuswire_project_execution_fences WHERE project_id = new.project_id;
    IF NOT FOUND OR fence.status <> 'held' OR fence.owner_job_id IS DISTINCT FROM new.id
      OR fence.lease_token IS DISTINCT FROM new.project_fence_token
      OR fence.fence_version IS DISTINCT FROM new.project_fence_version
      OR fence.expires_at <= clock_timestamp() THEN
      RAISE EXCEPTION 'native_dispatch_stale_fence' USING errcode = '40001';
    END IF;
  END IF;

  RETURN new;
END;
$$;
