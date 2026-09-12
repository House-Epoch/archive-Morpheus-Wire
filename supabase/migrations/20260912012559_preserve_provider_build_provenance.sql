-- Exact claim evidence; deferred observability remains non-authoritative.
begin;

CREATE OR REPLACE FUNCTION public.claim_morpheuswire_pipeline_job_with_capabilities(
  target_worker text,
  p_worker_origin text,
  p_worker_revision text,
  p_capabilities text[]
)
RETURNS SETOF public.morpheuswire_pipeline_jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  claimed_id uuid;
  candidate_project_id text;
  candidate_prior_dispatch_revision text;
  candidate_claim_kind text;
  acquired_token uuid := gen_random_uuid();
  acquired_version bigint;
  acquired_expiry timestamptz := timezone('utc', now()) + interval '5 minutes';
  normalized_worker_revision text := left(coalesce(nullif(p_worker_revision, ''), 'dev'), 12);
BEGIN
  SELECT
    job.id,
    job.project_id,
    (case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end),
    CASE
      WHEN job.status = 'queued'
        AND (
          coalesce(nullif((case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end), ''), 'dev') = 'dev'
          OR (
            normalized_worker_revision <> 'dev'
            AND (case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end) = normalized_worker_revision
          )
        ) THEN 'strict_queued'
      WHEN job.status = 'queued'
        AND normalized_worker_revision <> 'dev'
        AND coalesce(nullif((case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end), ''), 'dev') <> 'dev'
        AND (case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end) <> normalized_worker_revision
        AND (
          coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
          OR NOT EXISTS (
            SELECT 1
            FROM public.worker_health_signals live_worker
            WHERE live_worker.service_name = 'worker'
              AND left(coalesce(live_worker.version, ''), 12)
                = (case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end)
              AND live_worker.updated_at >= timezone('utc', now()) - interval '3 minutes'
          )
        )
        THEN 'stale_queued_revision'
      ELSE 'stale_running'
    END
  INTO claimed_id, candidate_project_id, candidate_prior_dispatch_revision, candidate_claim_kind
  FROM public.morpheuswire_pipeline_jobs job
  WHERE job.cancel_requested = false
    AND (job.job_key <> 'operator_av_audit' OR (p_worker_origin = 'railway-prod'
      AND normalized_worker_revision <> 'dev' AND coalesce('operator_av_audit/v1' = ANY(p_capabilities), false)))
    AND coalesce(nullif((job.payload->>'dead_lettered')::text, '')::boolean, false) = false
    AND coalesce(
      nullif((job.payload->>'prelaunch_pending')::text, '')::boolean,
      nullif((job.payload->>'prelaunchPending')::text, '')::boolean,
      false
    ) = false
    -- One name per lane. An untagged row is production because that is what
    -- the web service stamps when it has no explicit origin.
    AND (
      p_worker_origin IS NULL
      OR coalesce(job.payload->>'worker_origin', job.payload->>'workerOrigin', 'railway-prod') = p_worker_origin
    )
    AND (
      job.attempt_count IS NULL
      OR job.attempt_count < 5
      OR (
        job.status = 'running'
        AND job.updated_at < timezone('utc', now()) - interval '30 minutes'
      )
    )
    AND (job.next_eligible_at IS NULL OR job.next_eligible_at <= timezone('utc', now()))
    AND (
      (
        job.status = 'queued'
        AND (
          coalesce(nullif((case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end), ''), 'dev') = 'dev'
          OR (
            normalized_worker_revision <> 'dev'
            AND (case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end) = normalized_worker_revision
          )
        )
      )
      OR (
        job.status = 'queued'
        AND normalized_worker_revision <> 'dev'
        AND coalesce(nullif((case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end), ''), 'dev') <> 'dev'
        AND (case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end) <> normalized_worker_revision
        AND (
          coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
          OR NOT EXISTS (
            SELECT 1
            FROM public.worker_health_signals live_worker
            WHERE live_worker.service_name = 'worker'
              AND left(coalesce(live_worker.version, ''), 12)
                = (case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end)
              AND live_worker.updated_at >= timezone('utc', now()) - interval '3 minutes'
          )
        )
      )
      OR (
        job.status = 'running'
        AND normalized_worker_revision <> 'dev'
        AND job.updated_at < timezone('utc', now()) - interval '30 minutes'
      )
    )
    -- A queued sibling never leapfrogs any running operation for the project,
    -- even if that operation predates the fence and has no lease row.
    AND (
      job.status = 'running'
      OR NOT EXISTS (
        SELECT 1
        FROM public.morpheuswire_pipeline_jobs running
        WHERE running.project_id = job.project_id
          AND running.status IN ('running', 'cancel_requested')
      )
    )
    -- Where the fence-less window left multiple running rows, reclaim at most
    -- one stale row and never race a still-heartbeating sibling.
    AND (
      job.status <> 'running'
      OR NOT EXISTS (
        SELECT 1
        FROM public.morpheuswire_pipeline_jobs sibling
        WHERE sibling.project_id = job.project_id
          AND sibling.id <> job.id
          AND sibling.status IN ('running', 'cancel_requested')
          AND (
            sibling.updated_at >= timezone('utc', now()) - interval '30 minutes'
            OR (
              sibling.updated_at < timezone('utc', now()) - interval '30 minutes'
              AND (coalesce(sibling.updated_at, sibling.created_at), sibling.id)
                  < (coalesce(job.updated_at, job.created_at), job.id)
            )
          )
      )
    )
    AND NOT EXISTS (
      SELECT 1
      FROM public.morpheuswire_project_execution_fences fence
      WHERE fence.project_id = job.project_id
        AND fence.status = 'held'
        AND fence.expires_at > timezone('utc', now())
    )
  ORDER BY
    CASE
      WHEN job.status = 'queued'
        AND (
          coalesce(nullif((case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end), ''), 'dev') = 'dev'
          OR (
            normalized_worker_revision <> 'dev'
            AND (case when job.payload->>'dispatch_revision_pin_released'='true' then 'dev' else left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) end) = normalized_worker_revision
          )
        ) THEN 0
      WHEN job.status = 'queued' THEN 1
      ELSE 2
    END,
    job.created_at ASC
  FOR UPDATE OF job SKIP LOCKED
  LIMIT 1;

  IF claimed_id IS NULL THEN
    RETURN;
  END IF;

  -- Two workers can row-lock two sibling job keys. The project advisory lock
  -- makes only one of them eligible to upsert the unique lease row this poll.
  IF NOT pg_try_advisory_xact_lock(hashtextextended(candidate_project_id, 0)) THEN
    RETURN;
  END IF;

  INSERT INTO public.morpheuswire_project_execution_fences AS fence (
    project_id, fence_version, lease_token, owner_job_id, owner_job_key,
    owner_worker_name, status, acquired_at, heartbeat_at, expires_at,
    released_at, updated_at
  )
  SELECT
    candidate_project_id, 1, acquired_token, claimed_id, job.job_key,
    target_worker, 'held', timezone('utc', now()), timezone('utc', now()),
    acquired_expiry, NULL, timezone('utc', now())
  FROM public.morpheuswire_pipeline_jobs job
  WHERE job.id = claimed_id
  ON CONFLICT (project_id) DO UPDATE
  SET fence_version = fence.fence_version + 1,
      lease_token = EXCLUDED.lease_token,
      owner_job_id = EXCLUDED.owner_job_id,
      owner_job_key = EXCLUDED.owner_job_key,
      owner_worker_name = EXCLUDED.owner_worker_name,
      status = 'held',
      acquired_at = EXCLUDED.acquired_at,
      heartbeat_at = EXCLUDED.heartbeat_at,
      expires_at = EXCLUDED.expires_at,
      released_at = NULL,
      updated_at = EXCLUDED.updated_at
  WHERE fence.status <> 'held'
     OR fence.expires_at <= timezone('utc', now())
  RETURNING fence_version INTO acquired_version;

  IF acquired_version IS NULL THEN
    RETURN;
  END IF;

  UPDATE public.morpheuswire_pipeline_jobs job
  SET status = 'running',
      claimed_by = target_worker,
      worker_name = target_worker,
      started_at = coalesce(job.started_at, timezone('utc', now())),
      updated_at = timezone('utc', now()),
      attempt_count = coalesce(job.attempt_count, 0) + 1,
      next_eligible_at = timezone('utc', now()) + interval '1 second' * least(300, 30 * power(2, coalesce(job.attempt_count, 0))),
      project_fence_token = acquired_token,
      project_fence_version = acquired_version,
      project_fence_expires_at = acquired_expiry,
      payload = (CASE
        WHEN candidate_claim_kind = 'stale_queued_revision' THEN
          (
            coalesce(job.payload, '{}'::jsonb)
            - 'required_worker_revision'
            - 'requiredWorkerRevision'
          ) || jsonb_build_object(
            'queued_revision_rescue_claimed_at', timezone('utc', now())::text,
            'queued_revision_rescue_claimed_by', target_worker,
            'queued_revision_rescue_prior_dispatch_revision', nullif(candidate_prior_dispatch_revision, ''),
            'queued_revision_rescue_worker_revision', normalized_worker_revision
          )
        ELSE coalesce(job.payload,'{}'::jsonb)
      END) || jsonb_build_object(
        'worker_build_revision', nullif(normalized_worker_revision,'dev'),
        'worker_claim_kind',candidate_claim_kind,
        'last_worker_name',target_worker,
        'worker_build_claimed_at',timezone('utc',now())::text)
  WHERE job.id = claimed_id;

  RETURN QUERY
  SELECT * FROM public.morpheuswire_pipeline_jobs WHERE id = claimed_id;
END;
$$;



create or replace function public.morpheuswire_enqueue_execution_projection() returns trigger
language plpgsql security definer set search_path=pg_catalog,public as $$
declare n jsonb:=to_jsonb(new); o jsonb:=case when tg_op='UPDATE' then to_jsonb(old) else '{}'::jsonb end;
  run uuid; project text; owner uuid; kind text; identity text; before_state text; after_state text;
  reason text; reference jsonb; facts jsonb; job_payload jsonb; occurred timestamptz;
begin
  -- Tiny bounded facts only. No prompts, provider bodies, credentials or fences.
  if tg_table_name='morpheuswire_pipeline_jobs' then
    if n#>>'{payload,ms_director,run_id}' is null then return new; end if;
    run:=(n#>>'{payload,ms_director,run_id}')::uuid; kind:='pipeline_job'; identity:=n->>'id';
    before_state:=o->>'status'; after_state:=n->>'status';
    reference:=coalesce(n#>'{result,diagnostic_reference}',n#>'{payload,ms_director_result,diagnostic_reference}');
    facts:=jsonb_build_object('job_key',n->>'job_key','operation',n#>>'{payload,ms_director,operation}',
      'result_status',coalesce(n#>>'{result,status}',n#>>'{payload,ms_director_result,status}'),
      'dispatch_revision',n#>>'{payload,dispatch_revision}','worker_build_revision',n#>>'{payload,worker_build_revision}',
      'web_build_revision',n#>>'{payload,web_build_revision}',
      'build_snapshot_version',1);
    if tg_op='UPDATE' and n->'status' is not distinct from o->'status' and n->'result' is not distinct from o->'result'
      and n->'payload' is not distinct from o->'payload' then return new; end if;
  elsif tg_table_name='morpheuswire_provider_recovery' then
    run:=(n->>'trace_id')::uuid; kind:='provider_recovery'; identity:=n->>'attempt_id';
    before_state:=o->>'status'; after_state:=n->>'status'; reference:=n->'diagnostic_reference';
    facts:=jsonb_build_object('provider_request_id',n->>'provider_request_id','next_check_at',n->'next_check_at',
      'expires_at',n->'expires_at','check_count',n->'check_count');
  elsif tg_table_name='morpheuswire_reasoning_replacements' then
    run:=(n->>'run_id')::uuid; kind:='reasoning_replacement'; identity:=n->>'original_attempt_id';
    after_state:='authorized'; reference:=n->'proof_reference';
    facts:=jsonb_build_object('authorization_id',n->>'authorization_id','original_attempt_id',n->>'original_attempt_id',
      'replacement_attempt_id',n->>'replacement_attempt_id','original_provider_request_id',n->>'original_provider_request_id',
      'original_maximum_micro_usd',n->'original_maximum_micro_usd');
  elsif tg_table_name='morpheuswire_production_runs' then
    run:=(n->>'run_id')::uuid; kind:='production_run'; identity:=run::text;
    before_state:=o->>'status'; after_state:=n->>'status'; reference:=n->'context_reference';
    facts:=jsonb_build_object('version',n->'version','closed_at',n->'closed_at');
  elsif tg_table_name='morpheuswire_production_attempts' then
    run:=(n->>'run_id')::uuid; kind:='production_attempt'; identity:=n->>'id';
    before_state:=case when o->>'response_manifest' is not null and o->>'status'='submitted' then 'response_received' else o->>'status' end;
    after_state:=case when n->>'response_manifest' is not null and n->>'status'='submitted' then 'response_received' else n->>'status' end;
    reference:=n->'diagnostic_manifests'->-1;
    facts:=jsonb_build_object('provider_request_id',n->>'provider_request_id','job_id',n->>'job_id',
      'maximum_micro_usd',n->'maximum_micro_usd','actual_micro_usd',n->'actual_micro_usd',
      'response_reference',n->'response_manifest','artifact_id',n->>'artifact_id');
    select payload into job_payload from public.morpheuswire_pipeline_jobs where id=(n->>'job_id')::uuid;
    facts:=facts||jsonb_build_object('build_snapshot_version',1,
      'dispatch_revision',job_payload->>'dispatch_revision',
      'worker_build_revision',job_payload->>'worker_build_revision',
      'web_build_revision',job_payload->>'web_build_revision');
    if tg_op='UPDATE' and n is not distinct from o then return new; end if;
  else return new; end if;
  select project_id,owner_user_id into project,owner from public.morpheuswire_production_budgets where id=run;
  if project is null then return new; end if;
  if kind in ('pipeline_job','production_attempt') and facts->>'web_build_revision' is null then
    facts:=facts||jsonb_build_object('web_build_revision',(select context->>'web_build_revision'
      from public.morpheuswire_production_runs where run_id=run));
  end if;
  reason:=case kind when 'reasoning_replacement' then 'provider_replacement_authorized'
    when 'provider_recovery' then case after_state when 'waiting' then 'provider_recovery_window_active'
      when 'response_unavailable' then 'provider_response_unavailable' when 'recovered' then 'provider_response_recovered'
      else 'provider_recovery_window_exhausted' end
    else kind||'_'||after_state end;
  -- Source occurrence and projector observation are separate facts. Unknown
  -- source time stays null; enqueue time never impersonates lifecycle time.
  occurred:=case kind
    when 'provider_recovery' then case when tg_op='INSERT' then (n->>'first_unavailable_at')::timestamptz
      when n->'check_count' is distinct from o->'check_count' or n->'status' is distinct from o->'status'
        then coalesce((n->>'last_checked_at')::timestamptz,(n->>'updated_at')::timestamptz)
      else (n->>'updated_at')::timestamptz end
    when 'reasoning_replacement' then (n->>'created_at')::timestamptz
    when 'pipeline_job' then case
      when after_state in ('complete','error','canceled','cancelled') then coalesce((n->>'completed_at')::timestamptz,(n->>'updated_at')::timestamptz)
      when after_state='running' and before_state is distinct from after_state then coalesce((n->>'started_at')::timestamptz,(n->>'updated_at')::timestamptz)
      else coalesce((n->>'updated_at')::timestamptz,(n->>'created_at')::timestamptz) end
    else coalesce((n->>'updated_at')::timestamptz,(n->>'created_at')::timestamptz) end;
  insert into public.morpheuswire_execution_outbox(production_run_id,project_id,owner_user_id,entity_type,entity_id,
    from_state,to_state,reason_code,reason_reference,facts,occurred_at)
  values(run,project,owner,kind,identity,before_state,after_state,reason,reference,facts,occurred);
  return new;
exception when others then
  -- Deliberately no SQLERRM: it may contain sensitive row data. A later
  -- reconciliation sweep repairs missing projections from canonical rows.
  raise warning 'execution_outbox_enqueue_failed sqlstate=%',SQLSTATE;
  return new;
end $$;

-- This guard runs ONLY on the read model. It cannot abort paid transactions.
-- The first execution event (including an explicit unknown) is immutable.
create function public.morpheuswire_preserve_execution_build() returns trigger
language plpgsql security definer set search_path=pg_catalog,public as $$
declare facts jsonb; evidence uuid; captured boolean:=false; prior_metadata jsonb:='{}';
begin
  if tg_op='UPDATE' then prior_metadata:=old.metadata; end if;
  if prior_metadata->>'execution_build_captured'='true' then
    new.build_revision:=old.build_revision;
    new.worker_build_revision:=old.worker_build_revision;
    new.dispatch_revision:=old.dispatch_revision;
    new.web_build_revision:=old.web_build_revision;
    new.metadata:=new.metadata||jsonb_build_object('execution_build_captured',true,
      'execution_build_revision',old.worker_build_revision,
      'execution_build_evidence',prior_metadata->'execution_build_evidence');
    return new;
  end if;
  if new.metadata->>'historical_projection'='true' then
    facts:='{}'; captured:=true;
  elsif new.attempt_id is not null then
    select id,e.facts into evidence,facts from public.morpheuswire_execution_outbox e
      where entity_type='production_attempt' and entity_id=new.attempt_id::text
        and production_run_id=new.production_run_id
        and to_state in ('submitting','submitted','response_received','complete','reconcile_required')
      order by sequence limit 1;
    captured:=found;
    -- Events predating the snapshot contract cannot prove an executing build.
    if facts->>'build_snapshot_version' is distinct from '1' then facts:='{}'; end if;
  elsif new.pipeline_job_id is not null or new.operation='production_run' then
    select id,e.facts into evidence,facts from public.morpheuswire_execution_outbox e
      where entity_type='pipeline_job' and production_run_id=new.production_run_id
        and (new.pipeline_job_id is null or entity_id=new.pipeline_job_id::text)
        and to_state='running'
      order by sequence limit 1;
    captured:=found;
    if facts->>'build_snapshot_version' is distinct from '1' then facts:='{}'; end if;
  else
    -- Explicit SDK creation without a projected attempt/job has its own evidence.
    facts:=jsonb_build_object('worker_build_revision',new.worker_build_revision,
      'dispatch_revision',new.dispatch_revision,'web_build_revision',new.web_build_revision);
    captured:=new.status<>'pending';
  end if;
  new.worker_build_revision:=nullif(facts->>'worker_build_revision','dev');
  new.build_revision:=new.worker_build_revision;
  new.dispatch_revision:=facts->>'dispatch_revision';
  new.web_build_revision:=facts->>'web_build_revision';
  if captured then
    new.metadata:=new.metadata||jsonb_build_object('execution_build_captured',true,
      'execution_build_revision',new.worker_build_revision,'execution_build_evidence',evidence);
  end if;
  return new;
end $$;
revoke all on function public.morpheuswire_preserve_execution_build() from public,anon,authenticated;
create trigger execution_build_provenance before insert or update on public.morpheuswire_execution_spans
  for each row execute function public.morpheuswire_preserve_execution_build();
create index execution_outbox_build_evidence on public.morpheuswire_execution_outbox(entity_type,entity_id,sequence);


create or replace function public.morpheuswire_refresh_run_diagnostic(p_project_id text,p_owner_user_id uuid,p_run_id uuid)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare r jsonb; b jsonb; j jsonb; a jsonb; recovery jsonb; replacement jsonb; active jsonb;
  result jsonb; state text; stage text; reason text; last_success text; action text; snapshot jsonb;
  saved public.morpheuswire_run_diagnostics;
begin
  select to_jsonb(x) into r from public.morpheuswire_production_runs x
    where run_id=p_run_id and project_id=p_project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'execution_run_unavailable'; end if;
  select to_jsonb(x) into b from public.morpheuswire_production_budgets x where id=p_run_id;
  j:=public.morpheuswire_current_execution_job(p_project_id,p_owner_user_id,p_run_id);
  result:=coalesce(j#>'{payload,ms_director_result}',j->'result','{}'::jsonb);
  stage:=coalesce(result->>'stage',j#>>'{payload,ms_director,operation}','prepare');
  state:=case when r->>'status'='closed' then 'canceled' when j->>'status'='running' then 'running'
    when j->>'status'='queued' and result->>'status' in ('awaiting_provider','awaiting_reservation') then 'waiting'
    when j->>'status'='queued' then 'pending' when j->>'status'='error' then 'blocked'
    when j->>'status'='complete' then 'complete' else 'pending' end;
  reason:=coalesce(case when state in ('blocked','waiting') then nullif(result->>'reason','') end,case state when 'blocked' then 'production_input_required'
    when 'waiting' then 'provider_wait' when 'canceled' then 'owner_stop' else 'execution_'||state end);
  select jsonb_build_object('span_id',span_id,'operation',operation,'actor_type',actor_type,'actor_name',actor_name,
      'status',status,'attempt_id',attempt_id,'provider_request_id',provider_request_id,'build_revision',build_revision,
      'wait_kind',wait_kind,'wait_target',wait_target,'next_action_at',next_action_at,'timeout_at',timeout_at)
    into active from public.morpheuswire_execution_spans where production_run_id=p_run_id
      and status in ('running','waiting','failed','blocked') and parent_span_id is not null
    order by updated_at desc,id desc limit 1;
  select operation into last_success from public.morpheuswire_execution_spans
    where production_run_id=p_run_id and status='complete' and output_reference is not null
    order by ended_at desc,id desc limit 1;
  select to_jsonb(x) into a from public.morpheuswire_production_attempts x where run_id=p_run_id
    order by (status in ('submitted','submitting','reconcile_required') and not exists(
      select 1 from public.morpheuswire_reasoning_replacements rr where rr.original_attempt_id=x.id)) desc,
      (job_id=(j->>'id')::uuid) desc nulls last,updated_at desc,id desc limit 1;
  if last_success is null then
    select case category when 'image' then 'image_generation' when 'video' then 'video_generation' else 'agent_response' end
      into last_success from public.morpheuswire_production_attempts where run_id=p_run_id and status='complete'
      order by updated_at desc,id desc limit 1;
  end if;
  if a is not null then
    select to_jsonb(x) into recovery from public.morpheuswire_provider_recovery x where attempt_id=(a->>'id')::uuid;
    select to_jsonb(x) into replacement from public.morpheuswire_reasoning_replacements x
      where run_id=p_run_id and original_attempt_id=(a->>'id')::uuid limit 1;
  end if;
  if state='blocked' and recovery->>'status'='response_unavailable'
    and recovery->>'provider_request_id'=a->>'provider_request_id'
    and a->>'status'='submitted' and a->>'actual_micro_usd' is null then
    reason:='provider_response_unavailable';
    if b->>'state'='authorized' and r#>>'{context,review_policy}'='automatic_clear' then
      action:=case when replacement is null then 'authorize_replacement' else 'resume_authorized_replacement' end;
    end if;
  end if;
  snapshot:=jsonb_build_object('status',state,'stage',stage,'reason_code',reason,
    'last_successful_stage',last_success,'active_span',active,
    'attempt',case when a is null then null else jsonb_build_object('id',a->'id','provider_request_id',a->'provider_request_id',
      'status',a->'status','maximum_micro_usd',a->'maximum_micro_usd','actual_micro_usd',a->'actual_micro_usd',
      'financial_liability',case when a->>'actual_micro_usd' is not null then 'settled'
        when a->>'status' in ('submitted','submitting','reconcile_required') then 'unresolved' else 'reserved' end,
      'response_persisted',a->>'response_manifest' is not null,'artifact_id',a->'artifact_id') end,
    'recovery',jsonb_build_object('action_required',action,'window',recovery,
      'replacement_attempt_id',replacement->'replacement_attempt_id',
      'replacement_status',case when replacement is not null then 'authorized' when action='authorize_replacement' then 'required' end),
    'spend',jsonb_build_object('committed_micro_usd',b->'committed_micro_usd','held_micro_usd',b->'held_micro_usd','state',b->'state'),
    'job_updated_at',j->'updated_at',
    'builds',jsonb_build_object('dispatch_revision',j#>>'{payload,dispatch_revision}',
      'worker_build_revision',j#>>'{payload,worker_build_revision}',
      'web_build_revision',coalesce(j#>>'{payload,web_build_revision}',r#>>'{context,web_build_revision}')),
    'build_alignment',case
      when nullif(j#>>'{payload,dispatch_revision}','dev') is null
        or nullif(j#>>'{payload,worker_build_revision}','dev') is null then 'attribution_unknown'
      when j#>>'{payload,dispatch_revision}'<>j#>>'{payload,worker_build_revision}' then 'execution_revision_mismatch'
      when nullif(coalesce(j#>>'{payload,web_build_revision}',r#>>'{context,web_build_revision}'),'dev') is null then 'attribution_unknown'
      else 'aligned' end);
  insert into public.morpheuswire_run_diagnostics(production_run_id,trace_id,project_id,owner_user_id,pipeline_job_id,
    status,stage,reason_code,last_successful_stage,active_span_id,diagnostic_reference,snapshot)
  values(p_run_id,p_run_id,p_project_id,p_owner_user_id,(j->>'id')::uuid,state,stage,reason,last_success,
    (active->>'span_id')::uuid,case when state in ('blocked','waiting') then result->'diagnostic_reference' end,snapshot)
  on conflict(production_run_id) do update set pipeline_job_id=excluded.pipeline_job_id,status=excluded.status,stage=excluded.stage,
    reason_code=excluded.reason_code,last_successful_stage=excluded.last_successful_stage,active_span_id=excluded.active_span_id,
    diagnostic_reference=excluded.diagnostic_reference,snapshot=excluded.snapshot,updated_at=clock_timestamp()
  returning * into saved;
  return to_jsonb(saved);
end $$;

create or replace function public.morpheuswire_check_execution_invariants(p_run_id uuid)
returns integer language plpgsql security definer set search_path=pg_catalog,public as $$
declare b public.morpheuswire_production_budgets; violation record; count_found integer:=0;
begin
  select * into b from public.morpheuswire_production_budgets where id=p_run_id;
  if not found then return 0; end if;
  update public.morpheuswire_observability_anomalies set resolved_at=clock_timestamp()
    where trace_id=p_run_id and details->>'detector'='runtime_invariants' and resolved_at is null;
  for violation in
    select 'production_attempt' kind,a.id::text identity,'submitted_provider_request_id_missing' reason,'error' severity
      from public.morpheuswire_production_attempts a where run_id=p_run_id and status='submitted' and provider_request_id is null
    union all select 'provider_recovery',rec.attempt_id::text,'provider_recovery_attempt_state_mismatch','error'
      from public.morpheuswire_provider_recovery rec join public.morpheuswire_production_attempts a on a.id=rec.attempt_id
      where rec.trace_id=p_run_id and rec.status<>'recovered' and a.status not in ('submitted','submitting','reconcile_required')
    union all select 'reasoning_replacement',rr.original_attempt_id::text,'replacement_original_identity_mismatch','critical'
      from public.morpheuswire_reasoning_replacements rr join public.morpheuswire_production_attempts a on a.id=rr.original_attempt_id
      where rr.run_id=p_run_id and (rr.original_provider_request_id is distinct from a.provider_request_id
        or rr.original_request_digest is distinct from a.request_digest or rr.original_maximum_micro_usd is distinct from a.maximum_micro_usd)
    union all select 'reasoning_replacement',rr.original_attempt_id::text,'replacement_original_liability_overwritten','critical'
      from public.morpheuswire_reasoning_replacements rr join public.morpheuswire_production_attempts a on a.id=rr.original_attempt_id
      where rr.run_id=p_run_id and a.actual_micro_usd is null and (a.status='canceled' or b.held_micro_usd<a.maximum_micro_usd)
    union all select 'execution_span',s.id::text,'native_execution_build_missing','warning'
      from public.morpheuswire_execution_spans s where production_run_id=p_run_id
        and actor_type in ('worker','agent','provider') and status<>'pending'
        and metadata->>'historical_projection' is distinct from 'true'
        and nullif(worker_build_revision,'dev') is null
    union all select 'execution_span',s.id::text,'execution_revision_mismatch','warning'
      from public.morpheuswire_execution_spans s where production_run_id=p_run_id
        and nullif(worker_build_revision,'dev') is not null and nullif(dispatch_revision,'dev') is not null
        and worker_build_revision<>dispatch_revision
    union all select 'execution_span',s.id::text,'complete_span_missing_end_time','error'
      from public.morpheuswire_execution_spans s where production_run_id=p_run_id and status='complete' and ended_at is null
    union all select 'execution_span',s.id::text,'complete_root_has_active_children','error'
      from public.morpheuswire_execution_spans s where production_run_id=p_run_id and parent_span_id is null and status='complete'
      and exists(select 1 from public.morpheuswire_execution_spans child where child.trace_id=s.trace_id and child.parent_span_id is not null
        and child.status in ('running','waiting','pending'))
    union all select 'run_diagnostic',d.production_run_id::text,'complete_diagnostic_has_active_recovery','error'
      from public.morpheuswire_run_diagnostics d where production_run_id=p_run_id and status='complete'
      and exists(select 1 from public.morpheuswire_provider_recovery rec where rec.trace_id=p_run_id
        and rec.status in ('waiting','response_unavailable','reconciliation_required')
        and not exists(select 1 from public.morpheuswire_reasoning_replacements rr where rr.original_attempt_id=rec.attempt_id))
  loop
    count_found:=count_found+1;
    insert into public.morpheuswire_observability_anomalies(trace_id,project_id,owner_user_id,production_run_id,
      entity_type,entity_id,reason_code,severity,details)
    values(p_run_id,b.project_id,b.owner_user_id,p_run_id,violation.kind,violation.identity,violation.reason,violation.severity,
      jsonb_build_object('detector','runtime_invariants'))
    on conflict(trace_id,entity_type,entity_id,reason_code) do update set last_seen_at=clock_timestamp(),resolved_at=null;
  end loop;
  return count_found;
end $$;

commit;
