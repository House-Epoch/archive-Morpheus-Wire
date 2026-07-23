-- Fenced, transactional stage completion for the hosted workflow ledger.

alter table if exists public.morpheuswire_stage_runs
  add column if not exists fence_version bigint not null default 0,
  add column if not exists lease_token uuid,
  add column if not exists lease_expires_at timestamptz,
  add column if not exists contract_hash text,
  add column if not exists commit_id uuid;

alter table if exists public.morpheuswire_artifacts
  add column if not exists object_path text,
  add column if not exists commit_id uuid;

create table if not exists public.morpheuswire_stage_leases (
  run_id uuid not null references public.morpheuswire_pipeline_runs(id) on delete cascade,
  stage_key text not null,
  fence_version bigint not null,
  lease_token uuid not null,
  owner text not null,
  status text not null check (status in ('held', 'released', 'committed', 'expired')),
  acquired_at timestamptz not null default timezone('utc', now()),
  heartbeat_at timestamptz not null default timezone('utc', now()),
  expires_at timestamptz not null,
  primary key (run_id, stage_key)
);

create table if not exists public.morpheuswire_stage_commits (
  id uuid primary key default gen_random_uuid(),
  run_id uuid not null references public.morpheuswire_pipeline_runs(id) on delete cascade,
  stage_run_id uuid not null references public.morpheuswire_stage_runs(id) on delete cascade,
  stage_key text not null,
  fence_version bigint not null,
  input_hash text not null,
  contract_hash text not null,
  manifest_path text not null,
  manifest_sha256 text not null,
  manifest jsonb not null,
  committed_at timestamptz not null default timezone('utc', now()),
  unique (run_id, stage_key, fence_version)
);

create index if not exists idx_mw_stage_commits_run_stage
  on public.morpheuswire_stage_commits(run_id, stage_key, committed_at desc);

alter table public.morpheuswire_stage_leases enable row level security;
alter table public.morpheuswire_stage_commits enable row level security;

drop policy if exists mw_stage_leases_service_role_all on public.morpheuswire_stage_leases;
create policy mw_stage_leases_service_role_all
  on public.morpheuswire_stage_leases for all to service_role
  using (true) with check (true);

drop policy if exists mw_stage_commits_service_role_all on public.morpheuswire_stage_commits;
create policy mw_stage_commits_service_role_all
  on public.morpheuswire_stage_commits for all to service_role
  using (true) with check (true);

create or replace function public.morpheuswire_acquire_stage_lease(
  p_run_id uuid,
  p_stage_key text,
  p_owner text,
  p_ttl_seconds integer default 120
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  acquired public.morpheuswire_stage_leases%rowtype;
begin
  if not exists (
    select 1 from public.morpheuswire_stage_runs
    where run_id = p_run_id and stage_key = p_stage_key
  ) then
    raise exception 'stage_run_missing';
  end if;

  insert into public.morpheuswire_stage_leases(
    run_id, stage_key, fence_version, lease_token, owner, status,
    acquired_at, heartbeat_at, expires_at
  ) values (
    p_run_id,
    p_stage_key,
    1,
    gen_random_uuid(),
    left(coalesce(nullif(p_owner, ''), 'unknown'), 200),
    'held',
    timezone('utc', now()),
    timezone('utc', now()),
    timezone('utc', now()) + make_interval(secs => greatest(15, p_ttl_seconds))
  )
  on conflict (run_id, stage_key) do update set
    fence_version = public.morpheuswire_stage_leases.fence_version + 1,
    lease_token = gen_random_uuid(),
    owner = excluded.owner,
    status = 'held',
    acquired_at = excluded.acquired_at,
    heartbeat_at = excluded.heartbeat_at,
    expires_at = excluded.expires_at
  where public.morpheuswire_stage_leases.status <> 'held'
     or public.morpheuswire_stage_leases.expires_at <= timezone('utc', now())
  returning * into acquired;

  if acquired.run_id is null then
    raise exception 'stage_lease_held' using errcode = '55P03';
  end if;

  update public.morpheuswire_stage_runs
  set fence_version = acquired.fence_version,
      lease_token = acquired.lease_token,
      lease_expires_at = acquired.expires_at,
      status = 'running',
      updated_at = timezone('utc', now())
  where run_id = p_run_id and stage_key = p_stage_key;

  return jsonb_build_object(
    'run_id', acquired.run_id,
    'stage_key', acquired.stage_key,
    'fence_version', acquired.fence_version,
    'lease_token', acquired.lease_token,
    'expires_at', acquired.expires_at
  );
end;
$$;

create or replace function public.morpheuswire_begin_stage(
  p_run_id uuid,
  p_project_id text,
  p_job_id uuid,
  p_stage_key text,
  p_phase_number integer,
  p_label text,
  p_owner text,
  p_ttl_seconds integer,
  p_input_hash text,
  p_contract_hash text,
  p_metadata jsonb default '{}'::jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  stage_uuid uuid;
  item_row public.morpheuswire_work_items%rowtype;
  attempt_uuid uuid := gen_random_uuid();
  lease jsonb;
  now_utc timestamptz := timezone('utc', now());
begin
  if p_run_id is null
     or nullif(p_project_id, '') is null
     or nullif(p_stage_key, '') is null
     or nullif(p_input_hash, '') is null
     or nullif(p_contract_hash, '') is null then
    raise exception 'invalid_stage_begin_request' using errcode = '22023';
  end if;

  insert into public.morpheuswire_pipeline_runs(
    id, project_id, job_id, status, configured_mode, effective_mode,
    claim_authority, start_phase, end_phase, started_at, finished_at,
    metadata, created_at, updated_at
  ) values (
    p_run_id, p_project_id, p_job_id, 'running', 'shadow', 'shadow',
    'jobs', p_phase_number, p_phase_number, now_utc, null,
    coalesce(p_metadata, '{}'::jsonb), now_utc, now_utc
  )
  on conflict (id) do update set
    project_id = excluded.project_id,
    job_id = coalesce(excluded.job_id, public.morpheuswire_pipeline_runs.job_id),
    status = 'running',
    configured_mode = 'shadow',
    effective_mode = 'shadow',
    claim_authority = 'jobs',
    start_phase = excluded.start_phase,
    end_phase = excluded.end_phase,
    started_at = coalesce(public.morpheuswire_pipeline_runs.started_at, excluded.started_at),
    finished_at = null,
    metadata = public.morpheuswire_pipeline_runs.metadata || excluded.metadata,
    updated_at = excluded.updated_at;

  insert into public.morpheuswire_stage_runs(
    run_id, stage_key, phase_number, label, status, input_hash,
    contract_hash, started_at, finished_at, error_type, error_message,
    metadata, created_at, updated_at
  ) values (
    p_run_id, p_stage_key, p_phase_number, p_label, 'running', p_input_hash,
    p_contract_hash, now_utc, null, null, null,
    coalesce(p_metadata, '{}'::jsonb), now_utc, now_utc
  )
  on conflict (run_id, stage_key) do update set
    phase_number = excluded.phase_number,
    label = excluded.label,
    status = 'running',
    input_hash = excluded.input_hash,
    contract_hash = excluded.contract_hash,
    started_at = excluded.started_at,
    finished_at = null,
    duration_seconds = null,
    error_type = null,
    error_message = null,
    metadata = public.morpheuswire_stage_runs.metadata || excluded.metadata,
    updated_at = excluded.updated_at
  returning id into stage_uuid;

  insert into public.morpheuswire_work_items(
    run_id, stage_key, entity_key, input_hash, status, attempt_count,
    result_artifact_ids, error_code, error_message, metadata, created_at, updated_at
  ) values (
    p_run_id, p_stage_key, '__stage__', p_input_hash, 'running', 1,
    '[]'::jsonb, null, null, coalesce(p_metadata, '{}'::jsonb), now_utc, now_utc
  )
  on conflict (run_id, stage_key, entity_key, input_hash) do update set
    status = 'running',
    attempt_count = public.morpheuswire_work_items.attempt_count + 1,
    result_artifact_ids = '[]'::jsonb,
    error_code = null,
    error_message = null,
    metadata = public.morpheuswire_work_items.metadata || excluded.metadata,
    updated_at = excluded.updated_at
  returning * into item_row;

  insert into public.morpheuswire_work_attempts(
    id, work_item_id, attempt_no, status, started_at, finished_at,
    duration_seconds, error_code, error_type, error_message, diagnostics
  ) values (
    attempt_uuid, item_row.id, item_row.attempt_count, 'running', now_utc, null,
    null, null, null, null, '{}'::jsonb
  );

  lease := public.morpheuswire_acquire_stage_lease(
    p_run_id, p_stage_key, p_owner, p_ttl_seconds
  );
  return lease || jsonb_build_object(
    'stage_run_id', stage_uuid,
    'work_item_id', item_row.id,
    'attempt_id', attempt_uuid,
    'attempt_no', item_row.attempt_count,
    'input_hash', p_input_hash,
    'contract_hash', p_contract_hash
  );
end;
$$;

create or replace function public.morpheuswire_commit_stage(
  p_run_id uuid,
  p_stage_key text,
  p_lease_token uuid,
  p_fence_version bigint,
  p_contract_hash text,
  p_manifest_path text,
  p_manifest_sha256 text,
  p_manifest jsonb,
  p_artifacts jsonb default '[]'::jsonb
)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  current_lease public.morpheuswire_stage_leases%rowtype;
  current_stage public.morpheuswire_stage_runs%rowtype;
  current_item public.morpheuswire_work_items%rowtype;
  current_attempt public.morpheuswire_work_attempts%rowtype;
  existing_commit public.morpheuswire_stage_commits%rowtype;
  commit_uuid uuid := gen_random_uuid();
  artifact jsonb;
  artifact_id text;
  artifact_ids jsonb := '[]'::jsonb;
  now_utc timestamptz := timezone('utc', now());
begin
  if p_lease_token is null
     or p_fence_version is null
     or p_fence_version < 1
     or p_contract_hash is null
     or p_contract_hash !~ '^[a-f0-9]{64}$'
     or p_manifest_sha256 is null
     or p_manifest_sha256 !~ '^[a-f0-9]{64}$'
     or nullif(p_manifest_path, '') is null
     or p_manifest_path like '/%'
     or p_manifest_path ~ '(^|/)\.\.(/|$)'
     or p_manifest is null
     or jsonb_typeof(p_manifest) <> 'object'
     or jsonb_typeof(coalesce(p_artifacts, '[]'::jsonb)) <> 'array'
     or p_manifest ->> 'run_id' is distinct from p_run_id::text
     or p_manifest ->> 'stage_key' is distinct from p_stage_key
     or p_manifest ->> 'contract_hash' is distinct from p_contract_hash
     or coalesce(p_manifest ->> 'fence_version', '') !~ '^[0-9]+$'
     or (p_manifest ->> 'fence_version')::bigint <> p_fence_version then
    raise exception 'invalid_stage_commit_request' using errcode = '22023';
  end if;

  select * into current_lease
  from public.morpheuswire_stage_leases
  where run_id = p_run_id and stage_key = p_stage_key
  for update;

  if current_lease.run_id is null
     or current_lease.lease_token is distinct from p_lease_token
     or current_lease.fence_version is distinct from p_fence_version then
    raise exception 'stage_fence_lost' using errcode = '40001';
  end if;

  if current_lease.status = 'committed' then
    select * into existing_commit
    from public.morpheuswire_stage_commits
    where run_id = p_run_id
      and stage_key = p_stage_key
      and fence_version = p_fence_version;
    if existing_commit.id is not null
       and existing_commit.contract_hash = p_contract_hash
       and existing_commit.manifest_path = p_manifest_path
       and existing_commit.manifest_sha256 = p_manifest_sha256
       and existing_commit.manifest = p_manifest then
      return existing_commit.id;
    end if;
    raise exception 'stage_fence_committed_different_evidence' using errcode = '23505';
  end if;

  if current_lease.status <> 'held'
     or current_lease.expires_at <= timezone('utc', now()) then
    raise exception 'stage_fence_lost' using errcode = '40001';
  end if;

  select * into current_stage
  from public.morpheuswire_stage_runs
  where run_id = p_run_id and stage_key = p_stage_key
  for update;
  if current_stage.id is null then
    raise exception 'stage_run_missing';
  end if;
  if current_stage.contract_hash is distinct from p_contract_hash then
    raise exception 'stage_contract_changed' using errcode = '40001';
  end if;

  select * into current_item
  from public.morpheuswire_work_items
  where run_id = p_run_id
    and stage_key = p_stage_key
    and entity_key = '__stage__'
    and input_hash = current_stage.input_hash
  for update;
  if current_item.id is null then
    raise exception 'stage_work_item_missing';
  end if;

  select * into current_attempt
  from public.morpheuswire_work_attempts
  where work_item_id = current_item.id
    and attempt_no = current_item.attempt_count
  for update;
  if current_attempt.id is null then
    raise exception 'stage_work_attempt_missing';
  end if;

  insert into public.morpheuswire_stage_commits(
    id, run_id, stage_run_id, stage_key, fence_version, input_hash,
    contract_hash, manifest_path, manifest_sha256, manifest
  ) values (
    commit_uuid, p_run_id, current_stage.id, p_stage_key, p_fence_version,
    current_stage.input_hash, p_contract_hash, p_manifest_path,
    p_manifest_sha256, p_manifest
  )
  returning id into commit_uuid;

  for artifact in select value from jsonb_array_elements(coalesce(p_artifacts, '[]'::jsonb)) loop
    if nullif(artifact ->> 'logical_path', '') is null
       or (artifact ->> 'logical_path') like '/%'
       or (artifact ->> 'logical_path') ~ '(^|/)\.\.(/|$)'
       or nullif(artifact ->> 'object_path', '') is null
       or (artifact ->> 'object_path') like '/%'
       or (artifact ->> 'object_path') ~ '(^|/)\.\.(/|$)'
       or coalesce(artifact ->> 'sha256', '') !~ '^[a-f0-9]{64}$'
       or coalesce(artifact ->> 'size_bytes', '') !~ '^[0-9]+$' then
      raise exception 'invalid_stage_artifact_evidence' using errcode = '22023';
    end if;
    artifact_id := 'art_' || substr(
      encode(digest(
        p_run_id::text || E'\037' || p_stage_key || E'\037output\037' ||
        coalesce(artifact ->> 'logical_path', ''),
        'sha256'
      ), 'hex'),
      1,
      32
    );
    insert into public.morpheuswire_artifacts(
      id, run_id, stage_run_id, stage_key, role, logical_path,
      artifact_kind, content_sha256, hash_state, size_bytes, exists_now,
      object_path, commit_id, metadata, created_at, updated_at
    ) values (
      artifact_id,
      p_run_id,
      current_stage.id,
      p_stage_key,
      'output',
      artifact ->> 'logical_path',
      coalesce(artifact ->> 'kind', 'project_file'),
      artifact ->> 'sha256',
      'full',
      coalesce((artifact ->> 'size_bytes')::bigint, 0),
      true,
      artifact ->> 'object_path',
      commit_uuid,
      jsonb_build_object('contractName', artifact ->> 'contract_name'),
      timezone('utc', now()),
      timezone('utc', now())
    )
    on conflict (run_id, stage_key, role, logical_path) do update set
      stage_run_id = excluded.stage_run_id,
      artifact_kind = excluded.artifact_kind,
      content_sha256 = excluded.content_sha256,
      hash_state = 'full',
      size_bytes = excluded.size_bytes,
      exists_now = true,
      object_path = excluded.object_path,
      commit_id = excluded.commit_id,
      metadata = excluded.metadata,
      updated_at = timezone('utc', now());
    artifact_ids := artifact_ids || jsonb_build_array(artifact_id);
  end loop;

  update public.morpheuswire_stage_runs
  set status = 'completed',
      output_artifact_count = jsonb_array_length(coalesce(p_artifacts, '[]'::jsonb)),
      fence_version = p_fence_version,
      lease_token = p_lease_token,
      contract_hash = p_contract_hash,
      commit_id = commit_uuid,
      cas_version = cas_version + 1,
      finished_at = now_utc,
      duration_seconds = greatest(0, extract(epoch from (now_utc - current_stage.started_at))),
      updated_at = now_utc
  where id = current_stage.id;

  update public.morpheuswire_work_items
  set status = 'succeeded',
      result_artifact_ids = artifact_ids,
      error_code = null,
      error_message = null,
      updated_at = now_utc
  where id = current_item.id;

  update public.morpheuswire_work_attempts
  set status = 'succeeded',
      finished_at = now_utc,
      duration_seconds = greatest(0, extract(epoch from (now_utc - current_attempt.started_at))),
      error_code = null,
      error_type = null,
      error_message = null
  where id = current_attempt.id;

  update public.morpheuswire_stage_leases
  set status = 'committed', heartbeat_at = timezone('utc', now())
  where run_id = p_run_id
    and stage_key = p_stage_key
    and lease_token = p_lease_token
    and fence_version = p_fence_version
    and status = 'held';

  update public.morpheuswire_pipeline_runs
  set status = 'completed',
      finished_at = now_utc,
      duration_seconds = greatest(0, extract(epoch from (now_utc - started_at))),
      error_type = null,
      error_message = null,
      updated_at = now_utc
  where id = p_run_id;

  insert into public.morpheuswire_outbox_events(run_id, stage_key, event_type, payload)
  values (
    p_run_id,
    p_stage_key,
    'stage.committed',
    jsonb_build_object(
      'commitId', commit_uuid,
      'contractHash', p_contract_hash,
      'fenceVersion', p_fence_version,
      'artifactCount', jsonb_array_length(coalesce(p_artifacts, '[]'::jsonb)),
      'workItemId', current_item.id,
      'attemptId', current_attempt.id
    )
  );

  return commit_uuid;
end;
$$;

create or replace function public.morpheuswire_heartbeat_stage_lease(
  p_run_id uuid,
  p_stage_key text,
  p_lease_token uuid,
  p_fence_version bigint,
  p_ttl_seconds integer default 180
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  touched integer;
begin
  update public.morpheuswire_stage_leases
  set heartbeat_at = timezone('utc', now()),
      expires_at = timezone('utc', now()) + make_interval(secs => greatest(30, p_ttl_seconds))
  where run_id = p_run_id
    and stage_key = p_stage_key
    and lease_token = p_lease_token
    and fence_version = p_fence_version
    and status = 'held'
    and expires_at > timezone('utc', now());
  get diagnostics touched = row_count;
  return touched = 1;
end;
$$;

create or replace function public.morpheuswire_release_stage_lease(
  p_run_id uuid,
  p_stage_key text,
  p_lease_token uuid,
  p_fence_version bigint
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  touched integer;
  stage_row public.morpheuswire_stage_runs%rowtype;
  item_row public.morpheuswire_work_items%rowtype;
  now_utc timestamptz := timezone('utc', now());
begin
  update public.morpheuswire_stage_leases
  set status = 'released', heartbeat_at = now_utc
  where run_id = p_run_id
    and stage_key = p_stage_key
    and lease_token = p_lease_token
    and fence_version = p_fence_version
    and status = 'held';
  get diagnostics touched = row_count;
  if touched = 1 then
    select * into stage_row
    from public.morpheuswire_stage_runs
    where run_id = p_run_id and stage_key = p_stage_key
    for update;

    if stage_row.id is not null and stage_row.status <> 'completed' then
      update public.morpheuswire_stage_runs
      set status = 'failed',
          error_type = 'stage_released_without_commit',
          error_message = 'Stage ended without an authoritative commit.',
          finished_at = now_utc,
          duration_seconds = greatest(0, extract(epoch from (now_utc - stage_row.started_at))),
          updated_at = now_utc
      where id = stage_row.id;

      select * into item_row
      from public.morpheuswire_work_items
      where run_id = p_run_id
        and stage_key = p_stage_key
        and entity_key = '__stage__'
        and input_hash = stage_row.input_hash
      for update;
      if item_row.id is not null then
        update public.morpheuswire_work_items
        set status = 'failed',
            error_code = 'stage_released_without_commit',
            error_message = 'Stage ended without an authoritative commit.',
            updated_at = now_utc
        where id = item_row.id;
        update public.morpheuswire_work_attempts
        set status = 'failed',
            error_code = 'stage_released_without_commit',
            error_type = 'StageCommitMissing',
            error_message = 'Stage ended without an authoritative commit.',
            finished_at = now_utc,
            duration_seconds = greatest(0, extract(epoch from (now_utc - started_at)))
        where work_item_id = item_row.id
          and attempt_no = item_row.attempt_count
          and status = 'running';
      end if;

      update public.morpheuswire_pipeline_runs
      set status = 'failed',
          error_type = 'StageCommitMissing',
          error_message = 'Stage ended without an authoritative commit.',
          finished_at = now_utc,
          updated_at = now_utc
      where id = p_run_id;

      insert into public.morpheuswire_outbox_events(run_id, stage_key, event_type, payload)
      values (
        p_run_id,
        p_stage_key,
        'stage.aborted',
        jsonb_build_object(
          'fenceVersion', p_fence_version,
          'errorCode', 'stage_released_without_commit'
        )
      );
    end if;
  end if;
  return touched = 1;
end;
$$;

revoke all on function public.morpheuswire_acquire_stage_lease(uuid, text, text, integer)
  from public, anon, authenticated;
revoke all on function public.morpheuswire_begin_stage(
  uuid, text, uuid, text, integer, text, text, integer, text, text, jsonb
) from public, anon, authenticated;
revoke all on function public.morpheuswire_commit_stage(uuid, text, uuid, bigint, text, text, text, jsonb, jsonb)
  from public, anon, authenticated;
revoke all on function public.morpheuswire_heartbeat_stage_lease(uuid, text, uuid, bigint, integer)
  from public, anon, authenticated;
revoke all on function public.morpheuswire_release_stage_lease(uuid, text, uuid, bigint)
  from public, anon, authenticated;
grant execute on function public.morpheuswire_acquire_stage_lease(uuid, text, text, integer)
  to service_role;
grant execute on function public.morpheuswire_begin_stage(
  uuid, text, uuid, text, integer, text, text, integer, text, text, jsonb
) to service_role;
grant execute on function public.morpheuswire_commit_stage(uuid, text, uuid, bigint, text, text, text, jsonb, jsonb)
  to service_role;
grant execute on function public.morpheuswire_heartbeat_stage_lease(uuid, text, uuid, bigint, integer)
  to service_role;
grant execute on function public.morpheuswire_release_stage_lease(uuid, text, uuid, bigint)
  to service_role;

-- Claim/requeue SECURITY DEFINER functions are worker controls, not public API.
-- PostgreSQL grants function execution to PUBLIC by default unless explicitly
-- revoked, so harden every currently installed overload (including legacy
-- compatibility wrappers) in one migration-safe pass.
do $$
declare
  candidate record;
begin
  for candidate in
    select n.nspname, p.proname, pg_get_function_identity_arguments(p.oid) as arguments
    from pg_proc p
    join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public'
      and p.proname in (
        'claim_morpheuswire_pipeline_job',
        'claim_screenwire_pipeline_job',
        'claim_job_queue',
        'requeue_stale_job_queue'
      )
  loop
    execute format(
      'revoke all on function %I.%I(%s) from public, anon, authenticated',
      candidate.nspname,
      candidate.proname,
      candidate.arguments
    );
    execute format(
      'grant execute on function %I.%I(%s) to service_role',
      candidate.nspname,
      candidate.proname,
      candidate.arguments
    );
  end loop;
end;
$$;
