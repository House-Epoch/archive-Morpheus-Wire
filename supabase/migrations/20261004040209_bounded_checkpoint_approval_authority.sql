begin;

-- The command is the authority. Legacy timestamp columns remain a projection for
-- existing readers; a later gate never implies an unobserved earlier approval.
alter table public.user_projects
  add column approval_revision bigint not null default 0 check (approval_revision >= 0),
  add column approval_withdrawal_revision bigint not null default 0
    check (approval_withdrawal_revision >= 0);

create table public.morpheuswire_checkpoint_commands (
  project_id text not null references public.user_projects(id) on delete cascade,
  command_id uuid not null,
  actor_user_id uuid not null,
  action text not null check (action in ('approve','revoke')),
  gate text not null check (gate in ('skeleton','pre_assets','references','script','timeline','video')),
  expected_revision bigint not null check (expected_revision >= 0),
  evidence jsonb not null check (jsonb_typeof(evidence) = 'object'),
  result jsonb not null check (jsonb_typeof(result) = 'object'),
  created_at timestamptz not null default clock_timestamp(),
  primary key (project_id,command_id)
);
alter table public.morpheuswire_checkpoint_commands enable row level security;
revoke all on public.morpheuswire_checkpoint_commands from public,anon,authenticated;
grant select on public.morpheuswire_checkpoint_commands to service_role;
create policy mw_checkpoint_commands_service on public.morpheuswire_checkpoint_commands
  for all to service_role using (true) with check (true);

create table public.morpheuswire_checkpoint_bindings (
  project_id text not null references public.user_projects(id) on delete cascade,
  gate text not null check (gate in ('skeleton','pre_assets','references','script','timeline','video')),
  command_id uuid not null,
  approval_revision bigint not null,
  source_assets jsonb not null check (jsonb_typeof(source_assets) = 'array'),
  source_context jsonb not null check (jsonb_typeof(source_context) = 'object'),
  review_assets jsonb not null check (jsonb_typeof(review_assets) = 'array'),
  producer_jobs jsonb not null check (jsonb_typeof(producer_jobs) = 'array'),
  approved_at timestamptz not null,
  primary key (project_id,gate),
  foreign key (project_id,command_id) references public.morpheuswire_checkpoint_commands(project_id,command_id)
);
alter table public.morpheuswire_checkpoint_bindings enable row level security;
revoke all on public.morpheuswire_checkpoint_bindings from public,anon,authenticated;
grant select on public.morpheuswire_checkpoint_bindings to service_role;
create policy mw_checkpoint_bindings_service on public.morpheuswire_checkpoint_bindings
  for all to service_role using (true) with check (true);

create function public.morpheuswire_approval_gate_index(p_gate text)
returns integer language sql immutable set search_path=public,pg_temp as $$
  select case lower(btrim(p_gate))
    when 'outline' then 1 when 'skeleton' then 1
    when 'entity' then 2 when 'entity_review' then 2 when 'pre_asset' then 2 when 'pre_assets' then 2
    when 'reference' then 3 when 'references' then 3
    when 'script' then 4 when 'script_review' then 4
    when 'timeline' then 5 when 'video' then 6 else null end
$$;
revoke all on function public.morpheuswire_approval_gate_index(text) from public,anon,authenticated;
grant execute on function public.morpheuswire_approval_gate_index(text) to service_role;

create function public.morpheuswire_approval_source_assets(p_project_id text)
returns jsonb language sql stable set search_path=public,pg_temp as $$
  select coalesce(jsonb_agg(jsonb_build_object(
    'logicalPath',a.logical_path,'assetId',a.id,'bucket',a.storage_bucket,
    'objectPath',a.storage_object_path,'sha256',a.checksum_sha256,'byteSize',a.byte_size
  ) order by a.logical_path),'[]'::jsonb)
  from public.morpheuswire_project_assets a
  where a.project_id=p_project_id and a.asset_kind='source_file'
    and a.logical_path like 'source_files/%'
    and (not exists (select 1 from public.morpheuswire_storyatom_launch_intents li
      where li.project_id=p_project_id)
      or a.logical_path in (select item->>'logicalPath'
        from jsonb_array_elements((select li.confirmed_assets
          from public.morpheuswire_storyatom_launch_intents li
          where li.project_id=p_project_id order by li.accepted_at desc,li.id desc limit 1)) item
        where item->>'logicalPath'<>'project_manifest.json'))
$$;
revoke all on function public.morpheuswire_approval_source_assets(text) from public,anon,authenticated;
grant execute on function public.morpheuswire_approval_source_assets(text) to service_role;

create function public.morpheuswire_approval_source_context(p_project_id text)
returns jsonb language sql stable set search_path=public,pg_temp as $$
  select jsonb_build_object('concept',coalesce(p.concept,'{}'::jsonb),
    'creation_contract',coalesce(p.manifest_summary->'creationContract','{}'::jsonb),
    'creation_inputs',coalesce(p.manifest_summary#>'{creationContract,inputs}','{}'::jsonb),
    'launch_intent_id',(select li.id from public.morpheuswire_storyatom_launch_intents li
      where li.project_id=p_project_id order by li.accepted_at desc,li.id desc limit 1),
    'launch_input_revision',(select li.input_revision from public.morpheuswire_storyatom_launch_intents li
      where li.project_id=p_project_id order by li.accepted_at desc,li.id desc limit 1))
  from public.user_projects p where p.id=p_project_id
$$;
revoke all on function public.morpheuswire_approval_source_context(text) from public,anon,authenticated;
grant execute on function public.morpheuswire_approval_source_context(text) to service_role;

create function public.morpheuswire_approval_launch_source_assets(p_project_id text)
returns jsonb language sql stable set search_path=public,pg_temp as $$
  select coalesce(jsonb_agg(item order by item->>'logicalPath'),'[]'::jsonb)
  from jsonb_array_elements((select li.confirmed_assets
    from public.morpheuswire_storyatom_launch_intents li
    where li.project_id=p_project_id order by li.accepted_at desc,li.id desc limit 1)) item
  where item->>'logicalPath' like 'source_files/%'
$$;
revoke all on function public.morpheuswire_approval_launch_source_assets(text) from public,anon,authenticated;
grant execute on function public.morpheuswire_approval_launch_source_assets(text) to service_role;

create function public.morpheuswire_approval_validate_assets(p_project_id text,p_assets jsonb)
returns void language plpgsql set search_path=public,pg_temp as $$
declare entry jsonb; asset public.morpheuswire_project_assets%rowtype; seen text[]:='{}'; path text;
begin
  if jsonb_typeof(p_assets)<>'array' or jsonb_array_length(p_assets)=0 then
    raise exception 'approval_review_assets_required' using errcode='23514';
  end if;
  for entry in select value from jsonb_array_elements(p_assets) loop
    path:=entry->>'logicalPath';
    if coalesce(path,'')='' or path=any(seen)
      or coalesce(entry->>'assetId','') !~ '^[0-9a-fA-F-]{36}$'
      or coalesce(entry->>'sha256','') !~ '^[a-f0-9]{64}$'
      or coalesce(entry->>'byteSize','') !~ '^[0-9]+$'
      or coalesce(entry->>'bucket','')=''
      or coalesce(entry->>'objectPath','')='' then
      raise exception 'approval_asset_identity_invalid' using errcode='23514';
    end if;
    seen:=array_append(seen,path);
    select * into asset from public.morpheuswire_project_assets
      where project_id=p_project_id and logical_path=path for share;
    if not found or asset.id::text is distinct from entry->>'assetId'
      or asset.storage_bucket is distinct from entry->>'bucket'
      or asset.storage_object_path is distinct from entry->>'objectPath'
      or asset.checksum_sha256 is distinct from entry->>'sha256'
      or asset.byte_size::text is distinct from entry->>'byteSize' then
      raise exception 'approval_asset_drift' using errcode='40001';
    end if;
  end loop;
end; $$;
revoke all on function public.morpheuswire_approval_validate_assets(text,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_approval_validate_assets(text,jsonb) to service_role;

create function public.morpheuswire_checkpoint_assert_source(
  p_project_id text,p_owner_user_id uuid,p_expected_source_assets jsonb,
  p_expected_source_context jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare project public.user_projects%rowtype; actual_assets jsonb; actual_context jsonb;
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'approval_service_role_required' using errcode='42501';
  end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  select * into project from public.user_projects where id=p_project_id for share;
  if not found or project.owner_user_id is distinct from p_owner_user_id then
    raise exception 'approval_owner_or_project_mismatch' using errcode='42501';
  end if;
  actual_assets:=public.morpheuswire_approval_source_assets(p_project_id);
  actual_context:=public.morpheuswire_approval_source_context(p_project_id);
  if actual_assets='[]'::jsonb
    or actual_assets is distinct from public.morpheuswire_approval_launch_source_assets(p_project_id)
    or actual_assets is distinct from p_expected_source_assets
    or actual_context is distinct from p_expected_source_context then
    raise exception 'approval_source_drift' using errcode='40001';
  end if;
  perform public.morpheuswire_approval_validate_assets(p_project_id,actual_assets);
  return jsonb_build_object('source_assets',actual_assets,'source_context',actual_context);
end; $$;
revoke all on function public.morpheuswire_checkpoint_assert_source(text,uuid,jsonb,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_checkpoint_assert_source(text,uuid,jsonb,jsonb)
  to service_role;

-- A role with direct UPDATE permission still cannot replace the whole approval
-- map. The command RPC sets this transaction-local marker for its own update.
create function public.morpheuswire_guard_checkpoint_projection()
returns trigger language plpgsql set search_path=public,pg_temp as $$
begin
  if (row(new.approval_revision,new.approval_withdrawal_revision,
    new.skeleton_approved_at,new.pre_assets_approved_at,new.references_approved_at,
    new.script_approved_at,new.timeline_approved_at,new.video_approved_at)
    is distinct from
    row(old.approval_revision,old.approval_withdrawal_revision,
    old.skeleton_approved_at,old.pre_assets_approved_at,old.references_approved_at,
    old.script_approved_at,old.timeline_approved_at,old.video_approved_at)
    or (old.approval_revision>0 and new.current_gate is distinct from old.current_gate))
    and current_setting('morpheuswire.approval_command',true) is distinct from 'on' then
    raise exception 'approval_command_required' using errcode='42501';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_checkpoint_projection() from public,anon,authenticated,service_role;
create trigger approval_projection_guard before update on public.user_projects
  for each row execute function public.morpheuswire_guard_checkpoint_projection();

create table public.morpheuswire_checkpoint_publications (
  id uuid primary key default gen_random_uuid(),
  project_id text not null references public.user_projects(id) on delete cascade,
  owner_user_id uuid not null,
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id),
  gate text not null check (gate in ('skeleton','pre_assets','references','script','timeline','video')),
  fence_token uuid not null,
  fence_version bigint not null check (fence_version>0),
  input_revision text not null,
  output_revision text not null,
  source_assets jsonb not null check (jsonb_typeof(source_assets)='array'),
  source_context jsonb not null check (jsonb_typeof(source_context)='object'),
  review_assets jsonb not null check (jsonb_typeof(review_assets)='array'),
  checker jsonb not null check (jsonb_typeof(checker)='object'
    and checker->>'passed'='true' and nullif(checker->>'kind','') is not null
    and nullif(checker->>'scope','') is not null),
  consumed_command_id uuid,
  published_at timestamptz not null default clock_timestamp(),
  unique(project_id,job_id,fence_version)
);
create index mw_checkpoint_publications_latest
  on public.morpheuswire_checkpoint_publications(project_id,gate,published_at desc);
alter table public.morpheuswire_checkpoint_publications enable row level security;
revoke all on public.morpheuswire_checkpoint_publications from public,anon,authenticated;
grant select on public.morpheuswire_checkpoint_publications to service_role;
create policy mw_checkpoint_publications_service on public.morpheuswire_checkpoint_publications
  for all to service_role using(true) with check(true);

-- Gate publication stays closed until a producer-specific terminal checker and
-- its complete reviewed path set are registered by a reviewed migration.
create table public.morpheuswire_checkpoint_publication_policy (
  gate text primary key check (gate in ('skeleton','pre_assets','references','script','timeline','video')),
  checker_kind text not null check (checker_kind<>''),
  reviewed_paths text[] not null check (cardinality(reviewed_paths)>0),
  created_at timestamptz not null default clock_timestamp()
);
revoke all on public.morpheuswire_checkpoint_publication_policy from public,anon,authenticated,service_role;

create table public.morpheuswire_checkpoint_dispatch_outbox (
  project_id text not null,
  command_id uuid not null,
  job_key text not null,
  gate text not null,
  state text not null default 'pending' check (state in ('pending','admitted','withdrawn')),
  job_id uuid,
  created_at timestamptz not null default clock_timestamp(),
  admitted_at timestamptz,
  primary key(project_id,command_id,job_key),
  foreign key(project_id,command_id) references public.morpheuswire_checkpoint_commands(project_id,command_id)
);
create index mw_checkpoint_dispatch_pending on public.morpheuswire_checkpoint_dispatch_outbox(project_id,state,created_at);
alter table public.morpheuswire_checkpoint_dispatch_outbox enable row level security;
revoke all on public.morpheuswire_checkpoint_dispatch_outbox from public,anon,authenticated;
grant select on public.morpheuswire_checkpoint_dispatch_outbox to service_role;
create policy mw_checkpoint_dispatch_service on public.morpheuswire_checkpoint_dispatch_outbox
  for all to service_role using(true) with check(true);

create function public.morpheuswire_record_checkpoint_publication(
  p_project_id text,p_owner_user_id uuid,p_job_id uuid,p_fence_token uuid,
  p_fence_version bigint,p_gate text,p_input_revision text,p_output_revision text,
  p_artifacts jsonb,p_checker jsonb,p_consumed_command_id uuid
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare job public.morpheuswire_pipeline_jobs%rowtype;
  fence public.morpheuswire_project_execution_fences%rowtype;
  project public.user_projects%rowtype; binding public.morpheuswire_checkpoint_bindings%rowtype;
  gate_name text; expected_gate text; consumed_gate text; publication_id uuid;
  source_assets jsonb; source_context jsonb;
  publication_policy public.morpheuswire_checkpoint_publication_policy%rowtype;
  artifact_paths text[]; expected_paths text[];
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'approval_service_role_required' using errcode='42501';
  end if;
  if current_setting('morpheuswire.publication_wrapper',true) is distinct from 'on' then
    raise exception 'approval_atomic_terminal_required' using errcode='42501';
  end if;
  select * into job from public.morpheuswire_pipeline_jobs where id=p_job_id for update;
  if not found or job.project_id is distinct from p_project_id
    or job.owner_user_id is distinct from p_owner_user_id or job.status<>'running'
    or job.cancel_requested then
    raise exception 'approval_publication_job_invalid' using errcode='55000';
  end if;
  expected_gate:=case job.job_key
    when 'atom_outline' then 'skeleton' when 'preproduction_build' then 'pre_assets'
    when 'reference_build' then 'references' when 'script_generation' then 'script'
    when 'frame_generation' then 'timeline' when 'video_generation' then 'video' else null end;
  gate_name:=(array['skeleton','pre_assets','references','script','timeline','video'])[
    public.morpheuswire_approval_gate_index(p_gate)];
  if expected_gate is null or gate_name is distinct from expected_gate
    or p_fence_token is null or p_fence_version is null or p_fence_version<=0
    or coalesce(p_input_revision,'')='' or coalesce(p_output_revision,'')=''
    or jsonb_typeof(p_checker) is distinct from 'object'
    or p_checker->>'passed' is distinct from 'true'
    or nullif(p_checker->>'kind','') is null
    or nullif(p_checker->>'scope','') is null then
    raise exception 'approval_publication_contract_invalid' using errcode='23514';
  end if;
  select * into publication_policy from public.morpheuswire_checkpoint_publication_policy
    where gate=gate_name;
  if not found then
    raise exception 'approval_publication_gate_unregistered' using errcode='55000';
  end if;
  select array_agg(value->>'logicalPath' order by value->>'logicalPath')
    into artifact_paths from jsonb_array_elements(p_artifacts) value;
  select array_agg(replace(path,'{project_id}',p_project_id) order by
      replace(path,'{project_id}',p_project_id))
    into expected_paths from unnest(publication_policy.reviewed_paths) path;
  if p_checker->>'kind' is distinct from publication_policy.checker_kind
    or artifact_paths is distinct from expected_paths then
    raise exception 'approval_publication_policy_mismatch' using errcode='23514';
  end if;
  if nullif(job.expected_authoring_revision,'') is not null
    and job.expected_authoring_revision is distinct from p_input_revision then
    raise exception 'approval_publication_input_revision_drift' using errcode='40001';
  end if;
  select * into fence from public.morpheuswire_project_execution_fences
    where project_id=p_project_id for update;
  if not found or fence.status<>'held' or fence.owner_job_id is distinct from p_job_id
    or fence.lease_token is distinct from p_fence_token
    or fence.fence_version is distinct from p_fence_version
    or fence.expires_at<=clock_timestamp() then
    raise exception 'approval_publication_stale_fence' using errcode='40001';
  end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  select * into project from public.user_projects where id=p_project_id for share;
  if not found or project.owner_user_id is distinct from p_owner_user_id then
    raise exception 'approval_publication_owner_mismatch' using errcode='42501';
  end if;
  source_assets:=public.morpheuswire_approval_source_assets(p_project_id);
  source_context:=public.morpheuswire_approval_source_context(p_project_id);
  if source_assets='[]'::jsonb or source_assets is distinct from
    public.morpheuswire_approval_launch_source_assets(p_project_id) then
    raise exception 'approval_publication_source_drift' using errcode='40001';
  end if;
  if expected_gate<>'skeleton' then
    consumed_gate:=(array['skeleton','pre_assets','references','script','timeline'])[
      public.morpheuswire_approval_gate_index(expected_gate)-1];
    select * into binding from public.morpheuswire_checkpoint_bindings
      where project_id=p_project_id and gate=consumed_gate for share;
    if not found or binding.command_id is distinct from p_consumed_command_id
      or job.payload#>>'{approval_authority,command_id}' is distinct from p_consumed_command_id::text
      or job.payload#>>'{approval_authority,revision}' is distinct from binding.approval_revision::text
      or binding.source_assets is distinct from source_assets
      or binding.source_context is distinct from source_context then
      raise exception 'approval_publication_consumed_authority_stale' using errcode='40001';
    end if;
  elsif p_consumed_command_id is not null then
    raise exception 'approval_initial_publication_has_consumer' using errcode='23514';
  elsif job.payload->>'storyatom_launch_intent_id' is distinct from source_context->>'launch_intent_id'
    or p_input_revision is distinct from source_context->>'launch_input_revision' then
    raise exception 'approval_initial_launch_lineage_stale' using errcode='40001';
  end if;
  perform public.morpheuswire_approval_validate_assets(p_project_id,p_artifacts);
  insert into public.morpheuswire_checkpoint_publications
    (project_id,owner_user_id,job_id,gate,fence_token,fence_version,input_revision,
      output_revision,source_assets,source_context,review_assets,checker,consumed_command_id)
    values(p_project_id,p_owner_user_id,p_job_id,gate_name,p_fence_token,p_fence_version,
      p_input_revision,p_output_revision,source_assets,source_context,p_artifacts,p_checker,p_consumed_command_id)
    returning id into publication_id;
  return jsonb_build_object('publicationId',publication_id,'jobId',p_job_id,
    'gate',gate_name,'outputRevision',p_output_revision);
end; $$;
revoke all on function public.morpheuswire_record_checkpoint_publication(
  text,uuid,uuid,uuid,bigint,text,text,text,jsonb,jsonb,uuid)
  from public,anon,authenticated,service_role;

-- The existing fenced transition remains the sole job lifecycle writer. This
-- wrapper records the proof and calls it in one transaction; a false terminal
-- transition raises, rolling the publication back as well.
create function public.morpheuswire_complete_checkpoint_publication(
  p_transition jsonb,p_publication jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare proof jsonb; transitioned boolean; job public.morpheuswire_pipeline_jobs%rowtype;
  transition_payload jsonb;
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'approval_service_role_required' using errcode='42501';
  end if;
  if jsonb_typeof(p_transition)<>'object' or jsonb_typeof(p_publication)<>'object'
    or p_transition->>'p_status'<>'complete'
    or p_transition->>'p_project_id' is distinct from p_publication->>'p_project_id'
    or p_transition->>'p_lease_token' is distinct from p_publication->>'p_fence_token'
    or p_transition->>'p_fence_version' is distinct from p_publication->>'p_fence_version' then
    raise exception 'approval_terminal_contract_invalid' using errcode='23514';
  end if;
  select * into job from public.morpheuswire_pipeline_jobs
    where id=(p_publication->>'p_job_id')::uuid for update;
  if not found or job.project_id is distinct from p_transition->>'p_project_id'
    or job.job_key is distinct from p_transition->>'p_job_key' then
    raise exception 'approval_terminal_job_mismatch' using errcode='23514';
  end if;
  perform set_config('morpheuswire.publication_wrapper','on',true);
  proof:=public.morpheuswire_record_checkpoint_publication(
    p_publication->>'p_project_id',(p_publication->>'p_owner_user_id')::uuid,
    (p_publication->>'p_job_id')::uuid,(p_publication->>'p_fence_token')::uuid,
    (p_publication->>'p_fence_version')::bigint,p_publication->>'p_gate',
    p_publication->>'p_input_revision',p_publication->>'p_output_revision',
    p_publication->'p_artifacts',p_publication->'p_checker',
    nullif(p_publication->>'p_consumed_command_id','')::uuid);
  transition_payload:=coalesce(p_transition->'p_payload',job.payload);
  transitioned:=public.transition_morpheuswire_pipeline_job(
    p_transition->>'p_project_id',p_transition->>'p_job_key',p_transition->>'p_worker_name',
    (p_transition->>'p_lease_token')::uuid,(p_transition->>'p_fence_version')::bigint,
    'complete',(p_transition->>'p_progress')::integer,p_transition->>'p_message',
    (p_transition->>'p_active_phase')::integer,(p_transition->>'p_target_phase')::integer,
    (p_transition->>'p_cancel_requested')::boolean,
    transition_payload,
    coalesce(p_transition->'p_result','{}'::jsonb) || jsonb_build_object(
      'checkpoint_publication_id',proof->>'publicationId'),
    (p_transition->>'p_attempt_count')::integer,
    (p_transition->>'p_next_eligible_at')::timestamptz,
    coalesce((p_transition->>'p_set_next_eligible_at')::boolean,false),
    p_transition->>'p_expected_authoring_revision',
    p_transition->>'p_retry_scope_revision');
  if not transitioned then raise exception 'approval_terminal_transition_failed' using errcode='40001'; end if;
  return proof;
end; $$;
revoke all on function public.morpheuswire_complete_checkpoint_publication(jsonb,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_complete_checkpoint_publication(jsonb,jsonb) to service_role;

create function public.morpheuswire_checkpoint_command(
  p_project_id text,p_actor_user_id uuid,p_command_id uuid,p_action text,p_gate text,
  p_expected_revision bigint,p_evidence jsonb default '{}'::jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
#variable_conflict use_variable
declare project public.user_projects%rowtype; prior public.morpheuswire_checkpoint_commands%rowtype;
  gate_index integer; gate_name text; gates text[]:=array['skeleton','pre_assets','references','script','timeline','video'];
  cols text[]:=array['skeleton_approved_at','pre_assets_approved_at','references_approved_at',
    'script_approved_at','timeline_approved_at','video_approved_at'];
  i integer; stamp timestamptz; result jsonb; source_assets jsonb; review_assets jsonb;
  producer_jobs jsonb; producer jsonb; job public.morpheuswire_pipeline_jobs%rowtype;
  publication public.morpheuswire_checkpoint_publications%rowtype;
  dispatch_jobs jsonb; dispatch_job text;
  source_context jsonb;
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'approval_service_role_required' using errcode='42501';
  end if;
  gate_index:=public.morpheuswire_approval_gate_index(p_gate);
  if gate_index is null or p_action not in ('approve','revoke') or p_command_id is null
     or p_expected_revision is null or p_expected_revision<0 or p_actor_user_id is null
     or jsonb_typeof(p_evidence)<>'object' then
    raise exception 'approval_command_invalid' using errcode='23514';
  end if;
  gate_name:=gates[gate_index];
  -- Same project advisory namespace as launch and execution fences. Queue and
  -- paid-submission triggers use try-lock after their row lock to avoid cycles.
  perform pg_advisory_xact_lock(hashtextextended(p_project_id,0));
  select * into project from public.user_projects where id=p_project_id for update;
  if not found or project.owner_user_id is distinct from p_actor_user_id then
    raise exception 'approval_owner_or_project_mismatch' using errcode='42501';
  end if;
  select * into prior from public.morpheuswire_checkpoint_commands
    where project_id=p_project_id and command_id=p_command_id;
  if found then
    if prior.actor_user_id is distinct from p_actor_user_id or prior.action is distinct from p_action
      or prior.gate is distinct from gate_name or prior.expected_revision is distinct from p_expected_revision
      or prior.evidence is distinct from p_evidence then
      raise exception 'approval_command_identity_conflict' using errcode='23505';
    end if;
    if prior.action='approve' and not exists(
      select 1 from public.morpheuswire_checkpoint_bindings b
      where b.project_id=p_project_id and b.gate=prior.gate
        and b.command_id=p_command_id) then
      return prior.result || jsonb_build_object('replayed',true,
        'dispatchCurrent',false,
        'currentApprovalRevision',project.approval_revision);
    end if;
    return prior.result || jsonb_build_object('replayed',true,'dispatchCurrent',true,
      'currentApprovalRevision',project.approval_revision);
  end if;
  if p_action='approve' then
    if p_expected_revision<>project.approval_revision then
      raise exception 'approval_revision_conflict' using errcode='40001';
    end if;
    for i in 1..gate_index-1 loop
      if not exists (select 1 from public.morpheuswire_checkpoint_bindings
          where project_id=p_project_id and gate=gates[i]) then
        raise exception 'approval_prior_gate_required: %',gates[i] using errcode='55000';
      end if;
    end loop;
    source_assets:=p_evidence->'source_assets';
    review_assets:=p_evidence->'review_assets';
    producer_jobs:=p_evidence->'producer_jobs';
    dispatch_jobs:=coalesce(p_evidence->'dispatch_jobs','null'::jsonb);
    source_context:=public.morpheuswire_approval_source_context(p_project_id);
    if jsonb_typeof(source_assets)<>'array' or jsonb_typeof(producer_jobs)<>'array' then
      raise exception 'approval_evidence_invalid' using errcode='23514';
    end if;
    if dispatch_jobs<>'null'::jsonb then
      if jsonb_typeof(dispatch_jobs)<>'array' or jsonb_array_length(dispatch_jobs)>2 then
        raise exception 'approval_dispatch_invalid' using errcode='23514';
      end if;
      for dispatch_job in select jsonb_array_elements_text(dispatch_jobs) loop
        if dispatch_job is distinct from (array['preproduction_build','reference_build',
          'script_generation','frame_generation','video_generation','export'])[gate_index]
          and not (gate_name='script' and dispatch_job in ('production_prepare','page_generation')) then
          raise exception 'approval_dispatch_invalid' using errcode='23514';
        end if;
      end loop;
    end if;
    if coalesce(p_evidence->>'publication_id','') !~ '^[0-9a-fA-F-]{36}$' then
      raise exception 'approval_publication_required' using errcode='23514';
    end if;
    select * into publication from public.morpheuswire_checkpoint_publications
      where id=(p_evidence->>'publication_id')::uuid and project_id=p_project_id
        and gate=gate_name;
    if not found or publication.review_assets is distinct from review_assets
      or publication.source_assets is distinct from source_assets
      or publication.source_context is distinct from source_context
      or p_evidence->>'input_revision' is distinct from publication.input_revision
      or p_evidence->>'output_revision' is distinct from publication.output_revision
      or publication.owner_user_id is distinct from p_actor_user_id
      or publication.id is distinct from (select p.id
        from public.morpheuswire_checkpoint_publications p
        where p.project_id=p_project_id and p.gate=gate_name
        order by p.published_at desc,p.id desc limit 1) then
      raise exception 'approval_publication_stale' using errcode='40001';
    end if;
    if gate_index>1 and publication.consumed_command_id is distinct from
      (select b.command_id from public.morpheuswire_checkpoint_bindings b
        where b.project_id=p_project_id and b.gate=gates[gate_index-1]) then
      raise exception 'approval_publication_lineage_stale' using errcode='40001';
    end if;
    if p_evidence->'source_context' is distinct from source_context then
      raise exception 'approval_source_context_drift' using errcode='40001';
    end if;
    -- Every current source file must be represented. The mutable generated
    -- project manifest is intentionally outside this identity set.
    if source_assets<>public.morpheuswire_approval_source_assets(p_project_id)
      or jsonb_array_length(source_assets)=0 then
      raise exception 'approval_source_drift' using errcode='40001';
    end if;
    perform public.morpheuswire_approval_validate_assets(p_project_id,source_assets);
    perform public.morpheuswire_approval_validate_assets(p_project_id,review_assets);
    for i in 1..gate_index-1 loop
      if not exists (select 1 from public.morpheuswire_checkpoint_bindings b
          where b.project_id=p_project_id and b.gate=gates[i]
            and b.source_assets=source_assets and b.source_context=source_context) then
        raise exception 'approval_prior_source_drift' using errcode='40001';
      end if;
    end loop;
    if jsonb_array_length(producer_jobs)<>1 then
      raise exception 'approval_single_producer_required' using errcode='23514';
    end if;
    for producer in select value from jsonb_array_elements(producer_jobs) loop
      if coalesce(producer->>'id','') !~ '^[0-9a-fA-F-]{36}$'
        or coalesce(producer->>'job_key','')='' then
        raise exception 'approval_producer_invalid' using errcode='23514';
      end if;
      select * into job from public.morpheuswire_pipeline_jobs
        where id=(producer->>'id')::uuid and project_id=p_project_id for share;
      if not found or job.id is distinct from publication.job_id
        or job.job_key is distinct from producer->>'job_key'
        or job.job_key is distinct from (array['atom_outline','preproduction_build',
          'reference_build','script_generation','frame_generation','video_generation'])[gate_index]
        or job.status not in ('complete','completed')
        or producer->>'status' not in ('complete','completed')
        or job.completed_at is distinct from (producer->>'completed_at')::timestamptz then
        raise exception 'approval_producer_drift' using errcode='40001';
      end if;
      if exists (select 1 from public.morpheuswire_pipeline_jobs newer
          where newer.project_id=p_project_id and newer.job_key=job.job_key
            and newer.status in ('complete','completed')
            and newer.completed_at>job.completed_at) then
        raise exception 'approval_producer_superseded' using errcode='40001';
      end if;
    end loop;
    stamp:=clock_timestamp();
    perform set_config('morpheuswire.approval_command','on',true);
    execute format('update public.user_projects set %I=$1, approval_revision=approval_revision+1,
      current_gate=null where id=$2',cols[gate_index]) using stamp,p_project_id;
    project.approval_revision:=project.approval_revision+1;
  else
    -- Withdrawal wins over any stale in-flight approve that was based on an
    -- earlier revision. A future expected revision remains invalid.
    if p_expected_revision>project.approval_revision then
      raise exception 'approval_revision_conflict' using errcode='40001';
    end if;
    perform set_config('morpheuswire.approval_command','on',true);
    for i in gate_index..6 loop
      execute format('update public.user_projects set %I=null where id=$1',cols[i]) using p_project_id;
    end loop;
    update public.user_projects set approval_revision=approval_revision+1,
      approval_withdrawal_revision=approval_revision+1,current_gate=gate_name where id=p_project_id;
    project.approval_revision:=project.approval_revision+1;
    delete from public.morpheuswire_checkpoint_bindings
      where project_id=p_project_id and public.morpheuswire_approval_gate_index(gate)>=gate_index;
    update public.morpheuswire_checkpoint_dispatch_outbox set state='withdrawn'
      where project_id=p_project_id and state='pending'
        and public.morpheuswire_approval_gate_index(gate)>=gate_index;
    -- A queued cancellation must leave the active queue so the next command
    -- can reuse its unique (project_id,job_key) row. Running work is only
    -- flagged; the owned fenced worker remains its terminal lifecycle writer.
    update public.morpheuswire_pipeline_jobs
      set cancel_requested=true,
        status=case when status='queued' then 'error' else status end
      where project_id=p_project_id and status in ('queued','running')
        and (case job_key when 'preproduction_build' then 1 when 'reference_build' then 2
          when 'script_generation' then 3 when 'frame_generation' then 4
          when 'production_prepare' then 4 when 'page_generation' then 4
          when 'video_generation' then 5 when 'export' then 6 else 0 end)>=gate_index;
    stamp:=clock_timestamp();
  end if;
  result:=jsonb_build_object('approvalRevision',project.approval_revision,
    'withdrawalRevision',case when p_action='revoke' then project.approval_revision
       else project.approval_withdrawal_revision end,
    'commandId',p_command_id,'currentGate',case when p_action='revoke' then gate_name else null end,
    'admission',case when p_action='approve' then jsonb_build_object(
      'revision',project.approval_revision,'required_gate',gate_name,
      'command_id',p_command_id,'source_assets',source_assets) else null end,
    'approvals',(select jsonb_build_object(
      'skeletonApprovedAt',skeleton_approved_at,'preAssetsApprovedAt',pre_assets_approved_at,
      'referencesApprovedAt',references_approved_at,'scriptApprovedAt',script_approved_at,
      'timelineApprovedAt',timeline_approved_at,'videoApprovedAt',video_approved_at)
      from public.user_projects where id=p_project_id),'replayed',false);
  insert into public.morpheuswire_checkpoint_commands
    (project_id,command_id,actor_user_id,action,gate,expected_revision,evidence,result)
    values(p_project_id,p_command_id,p_actor_user_id,p_action,gate_name,p_expected_revision,p_evidence,result);
  if p_action='approve' then
    insert into public.morpheuswire_checkpoint_bindings
      (project_id,gate,command_id,approval_revision,source_assets,source_context,review_assets,producer_jobs,approved_at)
      values(p_project_id,gate_name,p_command_id,project.approval_revision,source_assets,source_context,review_assets,producer_jobs,stamp)
      on conflict (project_id,gate) do update set command_id=excluded.command_id,
        approval_revision=excluded.approval_revision,source_assets=excluded.source_assets,
        source_context=excluded.source_context,
        review_assets=excluded.review_assets,producer_jobs=excluded.producer_jobs,approved_at=excluded.approved_at;
    if dispatch_jobs='null'::jsonb then
      insert into public.morpheuswire_checkpoint_dispatch_outbox(project_id,command_id,job_key,gate)
        values(p_project_id,p_command_id,
          (array['preproduction_build','reference_build','script_generation',
            'frame_generation','video_generation','export'])[gate_index],gate_name);
    else
      for dispatch_job in select distinct jsonb_array_elements_text(dispatch_jobs) loop
        insert into public.morpheuswire_checkpoint_dispatch_outbox(project_id,command_id,job_key,gate)
          values(p_project_id,p_command_id,dispatch_job,gate_name);
      end loop;
    end if;
  end if;
  return result;
end; $$;
revoke all on function public.morpheuswire_checkpoint_command(text,uuid,uuid,text,text,bigint,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_checkpoint_command(text,uuid,uuid,text,text,bigint,jsonb)
  to service_role;

create function public.morpheuswire_checkpoint_review(p_project_id text,p_actor_user_id uuid)
returns jsonb language plpgsql set search_path=public,pg_temp as $$
declare project public.user_projects%rowtype; gates text[]:=array[
  'skeleton','pre_assets','references','script','timeline','video'];
  i integer; publication public.morpheuswire_checkpoint_publications%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype; gate_evidence jsonb:='{}'::jsonb;
  source_assets jsonb; source_context jsonb; evidence jsonb; reason text;
  admissions jsonb;
begin
  if current_user<>'service_role' then raise exception 'approval_service_role_required' using errcode='42501'; end if;
  select * into project from public.user_projects where id=p_project_id;
  if not found or project.owner_user_id is distinct from p_actor_user_id then
    raise exception 'approval_owner_or_project_mismatch' using errcode='42501';
  end if;
  source_assets:=public.morpheuswire_approval_source_assets(p_project_id);
  source_context:=public.morpheuswire_approval_source_context(p_project_id);
  for i in 1..6 loop
    select * into publication from public.morpheuswire_checkpoint_publications p
      where p.project_id=p_project_id and p.gate=gates[i]
      order by p.published_at desc,p.id desc limit 1;
    if found then
      select * into job from public.morpheuswire_pipeline_jobs where id=publication.job_id;
      evidence:=jsonb_build_object('publication_id',publication.id,
        'input_revision',publication.input_revision,
        'output_revision',publication.output_revision,
        'source_assets',source_assets,'source_context',source_context,
        'review_assets',publication.review_assets,
        'producer_jobs',jsonb_build_array(jsonb_build_object(
          'id',job.id,'job_key',job.job_key,'status',job.status,
          'completed_at',job.completed_at)));
      gate_evidence:=gate_evidence || jsonb_build_object(gates[i],jsonb_build_object(
        'evidence',evidence,'publicationId',publication.id,'publishedAt',publication.published_at,
        'inputRevision',publication.input_revision,'outputRevision',publication.output_revision));
    else
      gate_evidence:=gate_evidence || jsonb_build_object(gates[i],jsonb_build_object(
        'evidence',null,'reconciliationNeeded','checkpoint_publication_missing'));
    end if;
  end loop;
  if exists(select 1 from (values
      (1,'skeleton',project.skeleton_approved_at),(2,'pre_assets',project.pre_assets_approved_at),
      (3,'references',project.references_approved_at),(4,'script',project.script_approved_at),
      (5,'timeline',project.timeline_approved_at),(6,'video',project.video_approved_at)
    ) v(position,gate,stamp) where v.stamp>clock_timestamp()) then
    reason:='legacy_future_timestamp';
  elsif (project.pre_assets_approved_at is not null and project.skeleton_approved_at is null)
    or (project.references_approved_at is not null and project.pre_assets_approved_at is null)
    or (project.script_approved_at is not null and project.references_approved_at is null)
    or (project.timeline_approved_at is not null and project.script_approved_at is null)
    or (project.video_approved_at is not null and project.timeline_approved_at is null) then
    reason:='legacy_nonprefix_approval';
  elsif exists(select 1 from (values
      ('skeleton',project.skeleton_approved_at),('pre_assets',project.pre_assets_approved_at),
      ('references',project.references_approved_at),('script',project.script_approved_at),
      ('timeline',project.timeline_approved_at),('video',project.video_approved_at)
    ) v(gate,stamp) where v.stamp is not null and not exists(
      select 1 from public.morpheuswire_checkpoint_bindings b
      where b.project_id=p_project_id and b.gate=v.gate)) then
    reason:='legacy_approval_without_binding';
  elsif source_assets='[]'::jsonb then reason:='source_assets_missing';
  end if;
  select coalesce(jsonb_object_agg(o.job_key,jsonb_build_object(
    'state',o.state,'commandId',o.command_id,'jobId',o.job_id,
    'admission',jsonb_build_object('revision',b.approval_revision,
      'required_gate',b.gate,'command_id',b.command_id,
      'source_assets',b.source_assets))),'{}'::jsonb) into admissions
    from public.morpheuswire_checkpoint_dispatch_outbox o
    join public.morpheuswire_checkpoint_bindings b
      on b.project_id=o.project_id and b.command_id=o.command_id and b.gate=o.gate
    where o.project_id=p_project_id and o.state in ('pending','admitted');
  return jsonb_build_object('approvalRevision',project.approval_revision,
    'withdrawalRevision',project.approval_withdrawal_revision,
    'approvals',jsonb_build_object(
      'skeletonApprovedAt',project.skeleton_approved_at,
      'preAssetsApprovedAt',project.pre_assets_approved_at,
      'referencesApprovedAt',project.references_approved_at,
      'scriptApprovedAt',project.script_approved_at,
      'timelineApprovedAt',project.timeline_approved_at,
      'videoApprovedAt',project.video_approved_at),
    'currentGate',project.current_gate,'gates',gate_evidence,'admissions',admissions,
    'reconciliationNeeded',reason);
end; $$;
revoke all on function public.morpheuswire_checkpoint_review(text,uuid)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_checkpoint_review(text,uuid) to service_role;

create function public.morpheuswire_checkpoint_dispatch_pending(p_project_id text,p_actor_user_id uuid)
returns jsonb language plpgsql set search_path=public,pg_temp as $$
declare result jsonb;
begin
  if current_user<>'service_role' then raise exception 'approval_service_role_required' using errcode='42501'; end if;
  if not exists(select 1 from public.user_projects
      where id=p_project_id and owner_user_id=p_actor_user_id) then
    raise exception 'approval_owner_or_project_mismatch' using errcode='42501';
  end if;
  select coalesce(jsonb_agg(jsonb_build_object('commandId',o.command_id,
    'jobKey',o.job_key,'gate',o.gate,'createdAt',o.created_at,
    'admission',jsonb_build_object('revision',b.approval_revision,
      'required_gate',b.gate,'command_id',b.command_id,
      'source_assets',b.source_assets)) order by o.created_at,o.job_key),'[]'::jsonb)
    into result from public.morpheuswire_checkpoint_dispatch_outbox o
    join public.morpheuswire_checkpoint_bindings b
      on b.project_id=o.project_id and b.command_id=o.command_id and b.gate=o.gate
    where o.project_id=p_project_id and o.state='pending';
  return result;
end; $$;
revoke all on function public.morpheuswire_checkpoint_dispatch_pending(text,uuid)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_checkpoint_dispatch_pending(text,uuid) to service_role;

create function public.morpheuswire_guard_approval_admission()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare required_gate text; authority jsonb; project public.user_projects%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  fresh_requeue boolean;
begin
  fresh_requeue := tg_op='UPDATE' and old.status='queued' and old.cancel_requested
    and new.status='queued' and not new.cancel_requested;
  if tg_op='UPDATE' and old.status in ('queued','running') and new.status in ('queued','running')
    and not fresh_requeue
    and old.payload->'approval_authority' is distinct from new.payload->'approval_authority' then
    raise exception 'approval_job_binding_immutable' using errcode='23514';
  end if;
  if not ((tg_op='INSERT' and new.status in ('queued','running'))
    or (tg_op='UPDATE' and new.status in ('queued','running')
      and (old.status is distinct from new.status or fresh_requeue))) then
    return new;
  end if;
  required_gate:=case new.job_key
    when 'preproduction_build' then 'skeleton'
    when 'reference_build' then 'pre_assets'
    when 'script_generation' then 'references'
    when 'frame_generation' then 'script'
    when 'production_prepare' then 'script'
    when 'page_generation' then 'script'
    when 'video_generation' then 'timeline'
    when 'export' then 'video' else null end;
  if required_gate is null then
    if new.job_key in ('production_stop','stop','cancel') then return new; end if;
    if coalesce(new.target_phase,0)>=2 then
      raise exception 'approval_job_gate_unknown' using errcode='23514';
    end if;
    return new;
  end if;
  if new.cancel_requested then raise exception 'approval_job_canceled' using errcode='55000'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(new.project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  authority:=new.payload->'approval_authority';
  select * into project from public.user_projects where id=new.project_id for share;
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=new.project_id and morpheuswire_checkpoint_bindings.gate=required_gate for share;
  if not found
    or authority->>'required_gate' is distinct from required_gate
    or coalesce(authority->>'revision','') !~ '^[0-9]+$'
    or (authority->>'revision')::bigint is distinct from binding.approval_revision
    or authority->>'command_id' is distinct from binding.command_id::text
    or authority->'source_assets' is distinct from binding.source_assets
    or binding.source_assets is distinct from public.morpheuswire_approval_source_assets(new.project_id)
    or binding.source_context is distinct from public.morpheuswire_approval_source_context(new.project_id) then
    raise exception 'approval_authority_stale' using errcode='40001';
  end if;
  if new.status='queued' and (tg_op='INSERT' or old.status is distinct from new.status or fresh_requeue) then
    update public.morpheuswire_checkpoint_dispatch_outbox
      set state='admitted',job_id=new.id,admitted_at=clock_timestamp()
      where project_id=new.project_id and command_id=binding.command_id
        and job_key=new.job_key and state='pending';
    if not found and not (tg_op='UPDATE' and old.status='running' and exists(
      select 1 from public.morpheuswire_checkpoint_dispatch_outbox o
      where o.project_id=new.project_id and o.command_id=binding.command_id
        and o.job_key=new.job_key and o.state='admitted' and o.job_id=new.id)) then
      raise exception 'approval_dispatch_already_admitted' using errcode='40001';
    end if;
  end if;
  -- Only the next job from this gate needs the still-current reviewed pointer.
  -- Older gates retain immutable snapshots while legitimate compiler output grows.
  perform public.morpheuswire_approval_validate_assets(new.project_id,binding.review_assets);
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_approval_admission() from public,anon,authenticated,service_role;
create trigger approval_admission_guard before insert or update on public.morpheuswire_pipeline_jobs
  for each row execute function public.morpheuswire_guard_approval_admission();

create function public.morpheuswire_guard_approval_paid_submission()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare job public.morpheuswire_pipeline_jobs%rowtype; project public.user_projects%rowtype;
  required_gate text; binding public.morpheuswire_checkpoint_bindings%rowtype; authority jsonb;
begin
  if tg_op<>'UPDATE' or old.status<>'reserved' or new.status<>'submitting' then
    return new;
  end if;
  if new.job_id is null then raise exception 'approval_paid_job_required' using errcode='55000'; end if;
  select * into job from public.morpheuswire_pipeline_jobs where id=new.job_id for share nowait;
  if not found or job.status<>'running' or job.cancel_requested then
    raise exception 'approval_paid_job_inactive' using errcode='55000';
  end if;
  required_gate:=case job.job_key when 'frame_generation' then 'script'
    when 'video_generation' then 'timeline' else null end;
  if required_gate is null then raise exception 'approval_paid_gate_unknown' using errcode='55000'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(job.project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  authority:=job.payload->'approval_authority';
  select * into project from public.user_projects where id=job.project_id for share;
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=job.project_id and morpheuswire_checkpoint_bindings.gate=required_gate for share;
  if not found
    or authority->>'required_gate' is distinct from required_gate
    or coalesce(authority->>'revision','') !~ '^[0-9]+$'
    or (authority->>'revision')::bigint is distinct from binding.approval_revision
    or authority->>'command_id' is distinct from binding.command_id::text
    or binding.source_assets is distinct from public.morpheuswire_approval_source_assets(job.project_id)
    or binding.source_context is distinct from public.morpheuswire_approval_source_context(job.project_id) then
    raise exception 'approval_paid_authority_stale' using errcode='40001';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_approval_paid_submission() from public,anon,authenticated,service_role;
create trigger approval_paid_submission_guard
  before update of status on public.morpheuswire_production_attempts
  for each row execute function public.morpheuswire_guard_approval_paid_submission();

-- Website per-item billing can return an existing lease without a row change.
-- Fence the reserve RPC before even its already-reserved/settled return.
create function public.morpheuswire_assert_checkpoint_media_authority(
  p_project_id text,p_user_id uuid,p_pipeline_job_id text,p_stage text,p_metadata jsonb
) returns void language plpgsql security definer set search_path=public,pg_temp as $$
declare job public.morpheuswire_pipeline_jobs%rowtype;
  fence public.morpheuswire_project_execution_fences%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  project public.user_projects%rowtype; required_gate text; authority jsonb;
begin
  if p_stage not in ('references','frames','pages','clips','restyle') then
    raise exception 'approval_media_stage_unknown' using errcode='23514';
  end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  select * into job from public.morpheuswire_pipeline_jobs
    where project_id=p_project_id and job_key=split_part(p_pipeline_job_id,':',2)
      and p_pipeline_job_id=project_id||':'||job_key for share nowait;
  required_gate:=case job.job_key when 'reference_build' then 'pre_assets'
    when 'frame_generation' then 'script' when 'page_generation' then 'script'
    when 'video_generation' then 'timeline' when 'media_restyle' then 'video'
    else null end;
  if not found or required_gate is null or job.status<>'running' or job.cancel_requested
    or job.owner_user_id is distinct from p_user_id
    or not ((job.job_key='reference_build' and p_stage='references')
      or (job.job_key='frame_generation' and p_stage in ('references','frames'))
      or (job.job_key='page_generation' and p_stage in ('references','pages'))
      or (job.job_key='video_generation' and p_stage in ('references','frames','pages','clips'))
      or (job.job_key='media_restyle' and p_stage='restyle')) then
    raise exception 'approval_media_job_inactive' using errcode='55000';
  end if;
  select * into fence from public.morpheuswire_project_execution_fences
    where project_id=p_project_id for share nowait;
  if not found or fence.status<>'held' or fence.owner_job_id is distinct from job.id
    or fence.lease_token::text is distinct from p_metadata->>'fence_token'
    or job.project_fence_token is distinct from fence.lease_token
    or job.project_fence_version is distinct from fence.fence_version
    or fence.expires_at<=clock_timestamp() then
    raise exception 'approval_media_stale_fence' using errcode='40001';
  end if;
  select * into project from public.user_projects where id=p_project_id for share;
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=p_project_id and gate=required_gate for share;
  authority:=job.payload->'approval_authority';
  if not found or project.owner_user_id is distinct from p_user_id
    or authority->>'required_gate' is distinct from required_gate
    or authority->>'command_id' is distinct from binding.command_id::text
    or authority->>'revision' is distinct from binding.approval_revision::text
    or binding.source_assets is distinct from public.morpheuswire_approval_source_assets(p_project_id)
    or binding.source_context is distinct from public.morpheuswire_approval_source_context(p_project_id) then
    raise exception 'approval_media_authority_stale' using errcode='40001';
  end if;
end; $$;
revoke all on function public.morpheuswire_assert_checkpoint_media_authority(text,uuid,text,text,jsonb)
  from public,anon,authenticated,service_role;

alter function public.economy_reserve_media_item(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb)
  rename to economy_reserve_media_item_unchecked;
revoke all on function public.economy_reserve_media_item_unchecked(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb)
  from public,anon,authenticated,service_role;
create function public.economy_reserve_media_item(
  p_authorization_id uuid,p_user_id uuid,p_pipeline_job_id text,p_stage text,
  p_item_id text,p_input_hash text,p_provider text,p_model text,
  p_max_cost_usd numeric,p_reserved_credits numeric,p_tier_id text,
  p_api_markup_rate numeric,p_usage_job_id uuid default null,p_metadata jsonb default '{}'::jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
begin
  perform public.morpheuswire_assert_checkpoint_media_authority(
    split_part(p_pipeline_job_id,':',1),p_user_id,p_pipeline_job_id,p_stage,p_metadata);
  return public.economy_reserve_media_item_unchecked(
    p_authorization_id,p_user_id,p_pipeline_job_id,p_stage,p_item_id,p_input_hash,
    p_provider,p_model,p_max_cost_usd,p_reserved_credits,p_tier_id,p_api_markup_rate,
    p_usage_job_id,p_metadata);
end; $$;
revoke all on function public.economy_reserve_media_item(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb)
  from public,anon,authenticated;
grant execute on function public.economy_reserve_media_item(uuid,uuid,text,text,text,text,text,text,numeric,numeric,text,numeric,uuid,jsonb)
  to service_role;

create function public.morpheuswire_guard_checkpoint_media_item()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if new.status='reserved' and (tg_op='INSERT' or old.status is distinct from new.status) then
    perform public.morpheuswire_assert_checkpoint_media_authority(
      new.project_id,new.user_id,new.pipeline_job_id,new.stage,new.metadata);
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_checkpoint_media_item()
  from public,anon,authenticated,service_role;
create trigger approval_media_item_guard before insert or update of status
  on public.morpheuswire_media_item_charges
  for each row execute function public.morpheuswire_guard_checkpoint_media_item();

commit;
