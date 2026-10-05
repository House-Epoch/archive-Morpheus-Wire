-- Patch native dispatch queue guard and approval paid submission guard
-- Fixes:
-- 1. Preserves omitted native dispatch identity fields on UPDATE in morpheuswire_guard_native_dispatch_queue
-- 2. Uses correct schema for morpheuswire_native_dispatch_commands (actor_user_id, request, result)
-- 3. Recognizes 'production_prepare' (and 'page_generation', 'export') in morpheuswire_guard_approval_paid_submission
-- 4. Allows requeue of admitted jobs from 'error' in morpheuswire_guard_approval_admission
-- 5. Uses pg_advisory_xact_lock to wait gracefully instead of failing on transient lock contention

BEGIN;

CREATE OR REPLACE FUNCTION public.morpheuswire_guard_approval_admission()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  required_gate text;
  authority jsonb;
  project public.user_projects%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  fresh_requeue boolean;
BEGIN
  fresh_requeue := tg_op='UPDATE' AND old.status='queued' AND old.cancel_requested
    AND new.status='queued' AND NOT new.cancel_requested;
  IF tg_op='UPDATE' AND old.status IN ('queued','running') AND new.status IN ('queued','running')
    AND NOT fresh_requeue
    AND old.payload->'approval_authority' IS DISTINCT FROM new.payload->'approval_authority' THEN
    RAISE EXCEPTION 'approval_job_binding_immutable' USING errcode='23514';
  END IF;
  IF NOT ((tg_op='INSERT' AND new.status IN ('queued','running'))
    OR (tg_op='UPDATE' AND new.status IN ('queued','running')
      AND (old.status IS DISTINCT FROM new.status OR fresh_requeue))) THEN
    RETURN new;
  END IF;
  required_gate := CASE new.job_key
    WHEN 'preproduction_build' THEN 'skeleton'
    WHEN 'reference_build' THEN 'pre_assets'
    WHEN 'script_generation' THEN 'references'
    WHEN 'frame_generation' THEN 'script'
    WHEN 'production_prepare' THEN 'script'
    WHEN 'page_generation' THEN 'script'
    WHEN 'video_generation' THEN 'timeline'
    WHEN 'export' THEN 'video'
    ELSE NULL
  END;
  IF required_gate IS NULL THEN
    IF new.job_key IN ('production_stop','stop','cancel') THEN RETURN new; END IF;
    IF coalesce(new.target_phase,0) >= 2 THEN
      RAISE EXCEPTION 'approval_job_gate_unknown' USING errcode='23514';
    END IF;
    RETURN new;
  END IF;
  IF new.cancel_requested THEN RAISE EXCEPTION 'approval_job_canceled' USING errcode='55000'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(new.project_id,0));
  authority := new.payload->'approval_authority';
  SELECT * INTO project FROM public.user_projects WHERE id=new.project_id FOR SHARE;
  SELECT * INTO binding FROM public.morpheuswire_checkpoint_bindings
    WHERE project_id=new.project_id AND morpheuswire_checkpoint_bindings.gate=required_gate FOR SHARE;
  IF NOT FOUND
    OR authority->>'required_gate' IS DISTINCT FROM required_gate
    OR coalesce(authority->>'revision','') !~ '^[0-9]+$'
    OR (authority->>'revision')::bigint IS DISTINCT FROM binding.approval_revision
    OR authority->>'command_id' IS DISTINCT FROM binding.command_id::text
    OR authority->'source_assets' IS DISTINCT FROM binding.source_assets
    OR binding.source_assets IS DISTINCT FROM public.morpheuswire_approval_source_assets(new.project_id)
    OR binding.source_context IS DISTINCT FROM public.morpheuswire_approval_source_context(new.project_id) THEN
    RAISE EXCEPTION 'approval_authority_stale' USING errcode='40001';
  END IF;
  IF new.status='queued' AND (tg_op='INSERT' OR old.status IS DISTINCT FROM new.status OR fresh_requeue) THEN
    UPDATE public.morpheuswire_checkpoint_dispatch_outbox
      SET state='admitted',job_id=new.id,admitted_at=clock_timestamp()
      WHERE project_id=new.project_id AND command_id=binding.command_id
        AND job_key=new.job_key AND state='pending';
    IF NOT FOUND AND NOT (tg_op='UPDATE' AND old.status IN ('running','error') AND exists(
      SELECT 1 FROM public.morpheuswire_checkpoint_dispatch_outbox o
      WHERE o.project_id=new.project_id AND o.command_id=binding.command_id
        AND o.job_key=new.job_key AND o.state='admitted' AND o.job_id=new.id)) THEN
      RAISE EXCEPTION 'approval_dispatch_already_admitted' USING errcode='40001';
    END IF;
  END IF;
  PERFORM public.morpheuswire_approval_validate_assets(new.project_id,binding.review_assets);
  RETURN new;
END;
$$;

CREATE OR REPLACE FUNCTION public.morpheuswire_guard_approval_job_identity_revision()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  gate_consuming boolean;
  admission_event boolean;
  owner_mutation boolean;
  key_mutation boolean;
  project_mutation boolean;
  authority_mutation boolean;
  project_owner uuid;
BEGIN
  gate_consuming := new.job_key IN ('preproduction_build','reference_build',
    'script_generation','frame_generation','production_prepare','page_generation',
    'video_generation','export') OR new.payload ? 'approval_authority';
  IF tg_op = 'UPDATE' THEN
    gate_consuming := gate_consuming OR old.job_key IN ('preproduction_build','reference_build',
      'script_generation','frame_generation','production_prepare','page_generation',
      'video_generation','export') OR old.payload ? 'approval_authority';
    admission_event := new.status IN ('queued','running') AND (
      old.status IS DISTINCT FROM new.status OR
      (old.status='queued' AND old.cancel_requested AND new.status='queued' AND NOT new.cancel_requested));
    owner_mutation := old.status IN ('queued','running') AND new.owner_user_id IS DISTINCT FROM old.owner_user_id;
    key_mutation := old.status IN ('queued','running') AND new.job_key IS DISTINCT FROM old.job_key;
    project_mutation := old.status IN ('queued','running') AND new.project_id IS DISTINCT FROM old.project_id;
    authority_mutation := new.status IN ('queued','running') AND old.status IN ('queued','running')
      AND old.payload->'approval_authority' IS DISTINCT FROM new.payload->'approval_authority';
  ELSE
    admission_event := new.status IN ('queued','running');
  END IF;
  IF NOT gate_consuming OR NOT (admission_event OR owner_mutation OR authority_mutation
    OR key_mutation OR project_mutation) THEN
    RETURN new;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(new.project_id,0));
  SELECT owner_user_id INTO project_owner FROM public.user_projects
    WHERE id=new.project_id FOR SHARE;
  IF NOT FOUND OR new.owner_user_id IS DISTINCT FROM project_owner THEN
    RAISE EXCEPTION 'approval_job_owner_mismatch' USING errcode='42501';
  END IF;
  IF owner_mutation THEN
    RAISE EXCEPTION 'approval_job_owner_immutable' USING errcode='23514';
  END IF;
  IF key_mutation THEN
    RAISE EXCEPTION 'approval_job_key_immutable' USING errcode='23514';
  END IF;
  IF project_mutation THEN
    RAISE EXCEPTION 'approval_job_project_immutable' USING errcode='23514';
  END IF;
  IF (admission_event OR authority_mutation) AND NOT
    public.morpheuswire_approval_revision_is_bigint(new.payload->'approval_authority') THEN
    RAISE EXCEPTION 'approval_authority_revision_invalid' USING errcode='23514';
  END IF;
  RETURN new;
END;
$$;

CREATE OR REPLACE FUNCTION public.morpheuswire_guard_approval_paid_identity_revision()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  job public.morpheuswire_pipeline_jobs%rowtype;
  project_owner uuid;
BEGIN
  IF old.status <> 'reserved' OR new.status <> 'submitting' THEN RETURN new; END IF;
  IF new.job_id IS NULL THEN RETURN new; END IF;
  SELECT * INTO job FROM public.morpheuswire_pipeline_jobs WHERE id=new.job_id FOR SHARE NOWAIT;
  IF NOT FOUND THEN RETURN new; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(job.project_id,0));
  SELECT owner_user_id INTO project_owner FROM public.user_projects
    WHERE id=job.project_id FOR SHARE;
  IF NOT FOUND OR job.owner_user_id IS DISTINCT FROM project_owner THEN
    RAISE EXCEPTION 'approval_paid_job_owner_mismatch' USING errcode='42501';
  END IF;
  IF NOT public.morpheuswire_approval_revision_is_bigint(job.payload->'approval_authority') THEN
    RAISE EXCEPTION 'approval_paid_revision_invalid' USING errcode='23514';
  END IF;
  RETURN new;
END;
$$;

CREATE OR REPLACE FUNCTION public.morpheuswire_guard_approval_paid_submission()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  job public.morpheuswire_pipeline_jobs%rowtype;
  project public.user_projects%rowtype;
  required_gate text;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  authority jsonb;
BEGIN
  IF tg_op <> 'UPDATE' OR old.status <> 'reserved' OR new.status <> 'submitting' THEN
    RETURN new;
  END IF;
  IF new.job_id IS NULL THEN RAISE EXCEPTION 'approval_paid_job_required' USING errcode='55000'; END IF;
  SELECT * INTO job FROM public.morpheuswire_pipeline_jobs WHERE id=new.job_id FOR SHARE NOWAIT;
  IF NOT FOUND OR job.status <> 'running' OR job.cancel_requested THEN
    RAISE EXCEPTION 'approval_paid_job_inactive' USING errcode='55000';
  END IF;
  required_gate := CASE job.job_key
    WHEN 'production_prepare' THEN 'script'
    WHEN 'frame_generation' THEN 'script'
    WHEN 'page_generation' THEN 'script'
    WHEN 'video_generation' THEN 'timeline'
    WHEN 'export' THEN 'video'
    ELSE NULL
  END;
  IF required_gate IS NULL THEN RAISE EXCEPTION 'approval_paid_gate_unknown' USING errcode='55000'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(job.project_id,0));
  authority := job.payload->'approval_authority';
  SELECT * INTO project FROM public.user_projects WHERE id=job.project_id FOR SHARE;
  SELECT * INTO binding FROM public.morpheuswire_checkpoint_bindings
    WHERE project_id=job.project_id AND morpheuswire_checkpoint_bindings.gate=required_gate FOR SHARE;
  IF NOT FOUND
    OR authority->>'required_gate' IS DISTINCT FROM required_gate
    OR coalesce(authority->>'revision','') !~ '^[0-9]+$'
    OR (authority->>'revision')::bigint IS DISTINCT FROM binding.approval_revision
    OR authority->>'command_id' IS DISTINCT FROM binding.command_id::text
    OR binding.source_assets IS DISTINCT FROM public.morpheuswire_approval_source_assets(job.project_id)
    OR binding.source_context IS DISTINCT FROM public.morpheuswire_approval_source_context(job.project_id) THEN
    RAISE EXCEPTION 'approval_paid_authority_stale' USING errcode='40001';
  END IF;
  RETURN new;
END;
$$;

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
  IF tg_op = 'UPDATE' AND old.payload ? 'native_dispatch_command_id' AND NOT (new.payload ? 'native_dispatch_command_id') THEN
    new.payload := jsonb_set(new.payload, '{native_dispatch_command_id}', old.payload->'native_dispatch_command_id');
  END IF;
  IF tg_op = 'UPDATE' AND old.payload ? 'ms_director' AND NOT (new.payload ? 'ms_director') THEN
    new.payload := jsonb_set(new.payload, '{ms_director}', old.payload->'ms_director');
  END IF;
  IF tg_op = 'UPDATE' AND old.payload ? 'approval_authority' AND NOT (new.payload ? 'approval_authority') THEN
    new.payload := jsonb_set(new.payload, '{approval_authority}', old.payload->'approval_authority');
  END IF;

  IF tg_op = 'UPDATE' AND old.status IN ('queued', 'running') AND old.payload ? 'ms_director'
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

  IF NOT (new.payload ? 'ms_director') THEN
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

COMMIT;
