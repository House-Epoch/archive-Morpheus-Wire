-- Preserve only already approved predecessor publication policy at typed cutover.
-- This migration runs after the canonical CAS/native dispatch functions and
-- before 20261004060000 replaces their gate policy rows. No publication,
-- approval, job or provider fact is created here.
begin;

create table public.morpheuswire_checkpoint_publication_policy_history (
  publication_id uuid primary key references public.morpheuswire_checkpoint_publications(id),
  project_id text not null,
  owner_user_id uuid not null,
  job_id uuid not null,
  gate text not null,
  approval_command_id uuid not null,
  checker_kind text not null,
  reviewed_paths text[] not null,
  identity_sha256 text not null check (identity_sha256 ~ '^[a-f0-9]{64}$'),
  captured_at timestamptz not null default clock_timestamp()
);
alter table public.morpheuswire_checkpoint_publication_policy_history enable row level security;
revoke all on public.morpheuswire_checkpoint_publication_policy_history
  from public,anon,authenticated,service_role;

-- Policy-version birth metadata only. An old, unapproved publication is never
-- eligible for the new typed approval contract, even if its checker strings
-- happen to collide with the registered policy. This table grants no review.
create table public.morpheuswire_checkpoint_pre_cutover_publications (
  publication_id uuid primary key references public.morpheuswire_checkpoint_publications(id),
  gate text not null,
  classified_at timestamptz not null default clock_timestamp()
);
alter table public.morpheuswire_checkpoint_pre_cutover_publications enable row level security;
revoke all on public.morpheuswire_checkpoint_pre_cutover_publications
  from public,anon,authenticated,service_role;

create function public.morpheuswire_checkpoint_historical_identity_sha256(
  p_publication public.morpheuswire_checkpoint_publications,
  p_job public.morpheuswire_pipeline_jobs,
  p_command public.morpheuswire_checkpoint_commands,
  p_binding public.morpheuswire_checkpoint_bindings,
  p_checker_kind text,p_reviewed_paths text[]
) returns text language sql stable set search_path=public,pg_temp set timezone='UTC' as $$
  select encode(sha256(convert_to(jsonb_build_object(
    'publication',to_jsonb(p_publication),
    'job',jsonb_build_object('id',p_job.id,'project_id',p_job.project_id,
      'owner_user_id',p_job.owner_user_id,'job_key',p_job.job_key,
      'status',p_job.status,'completed_at',p_job.completed_at,
      'project_fence_token',p_job.project_fence_token,
      'project_fence_version',p_job.project_fence_version,
      'checkpoint_publication_id',p_job.result->>'checkpoint_publication_id'),
    'approval_command',to_jsonb(p_command),
    'approval_binding',to_jsonb(p_binding),
    'checker_kind',p_checker_kind,'reviewed_paths',p_reviewed_paths
  )::text,'UTF8')),'hex')
$$;
revoke all on function public.morpheuswire_checkpoint_historical_identity_sha256(
  public.morpheuswire_checkpoint_publications,public.morpheuswire_pipeline_jobs,
  public.morpheuswire_checkpoint_commands,public.morpheuswire_checkpoint_bindings,text,text[])
  from public,anon,authenticated,service_role;

-- Migration-owner-only capture. The old policy is a template; only exact
-- already approved and still-current proof/command/binding/job vectors enter.
create or replace function public.morpheuswire_capture_checkpoint_policy_history(
  p_gate text,p_checker_kind text,p_reviewed_paths text[]
) returns integer language plpgsql set search_path=public,pg_temp as $$
declare proof public.morpheuswire_checkpoint_publications%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  approval public.morpheuswire_checkpoint_commands%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  project public.user_projects%rowtype;
  prior_gate text;
  captured integer:=0;
begin
  if p_gate is null or nullif(p_checker_kind,'') is null
    or p_reviewed_paths is null or cardinality(p_reviewed_paths)=0 then return 0; end if;
  prior_gate:=case p_gate when 'pre_assets' then 'skeleton'
    when 'references' then 'pre_assets' when 'script' then 'references'
    when 'timeline' then 'script' when 'video' then 'timeline' else null end;
  for proof in select * from public.morpheuswire_checkpoint_publications
      where gate=p_gate and checker->>'kind'=p_checker_kind loop
    select * into job from public.morpheuswire_pipeline_jobs where id=proof.job_id;
    select * into project from public.user_projects where id=proof.project_id;
    select * into binding from public.morpheuswire_checkpoint_bindings
      where project_id=proof.project_id and gate=proof.gate;
    if binding.command_id is not null then
      select * into approval from public.morpheuswire_checkpoint_commands
        where project_id=proof.project_id and command_id=binding.command_id;
    else
      approval:=null;
    end if;
    if project.id is null or project.owner_user_id is distinct from proof.owner_user_id
      or job.id is null or job.project_id is distinct from proof.project_id
      or job.owner_user_id is distinct from proof.owner_user_id
      or job.job_key is distinct from (case proof.gate
        when 'skeleton' then 'atom_outline' when 'pre_assets' then 'preproduction_build'
        when 'references' then 'reference_build' when 'script' then 'script_generation'
        when 'timeline' then 'frame_generation' when 'video' then 'video_generation' end)
      or job.status not in ('complete','completed') or job.completed_at is null
      or job.result->>'checkpoint_publication_id' is distinct from proof.id::text
      or approval.command_id is null or approval.action is distinct from 'approve'
      or approval.actor_user_id is distinct from proof.owner_user_id
      or approval.gate is distinct from proof.gate
      or approval.evidence->>'publication_id' is distinct from proof.id::text
      or approval.evidence->>'input_revision' is distinct from proof.input_revision
      or approval.evidence->>'output_revision' is distinct from proof.output_revision
      or approval.evidence->'source_assets' is distinct from proof.source_assets
      or approval.evidence->'source_context' is distinct from proof.source_context
      or approval.evidence->'review_assets' is distinct from proof.review_assets
      or approval.result->>'approvalRevision' is distinct from binding.approval_revision::text
      or approval.expected_revision+1 is distinct from binding.approval_revision
      or binding.source_assets is distinct from proof.source_assets
      or binding.source_context is distinct from proof.source_context
      or binding.review_assets is distinct from proof.review_assets
      or binding.producer_jobs is distinct from approval.evidence->'producer_jobs'
      or jsonb_typeof(binding.producer_jobs) is distinct from 'array'
      or jsonb_array_length(binding.producer_jobs)<>1
      or binding.producer_jobs->0->>'id' is distinct from job.id::text
      or binding.producer_jobs->0->>'job_key' is distinct from job.job_key
      or binding.producer_jobs->0->>'status' not in ('complete','completed')
      or binding.producer_jobs->0->'completed_at' is distinct from to_jsonb(job.completed_at)
      or proof.checker->>'passed' is distinct from 'true'
      or proof.source_assets is distinct from public.morpheuswire_approval_source_assets(proof.project_id)
      or proof.source_assets is distinct from public.morpheuswire_approval_launch_source_assets(proof.project_id)
      or proof.source_context is distinct from public.morpheuswire_approval_source_context(proof.project_id)
      or array(select item->>'logicalPath' from jsonb_array_elements(proof.review_assets) item
          order by item->>'logicalPath') is distinct from
        array(select replace(path,'{project_id}',proof.project_id)
          from unnest(p_reviewed_paths) path
          order by replace(path,'{project_id}',proof.project_id))
      or exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations v
          where v.publication_id=proof.id)
      or exists(select 1 from public.morpheuswire_checkpoint_publications later
          where later.project_id=proof.project_id and later.gate=proof.gate
            and (later.published_at,later.id)>(proof.published_at,proof.id))
      or (prior_gate is null and proof.consumed_command_id is not null)
      or (prior_gate is not null and proof.consumed_command_id is distinct from
        (select preceding.command_id from public.morpheuswire_checkpoint_bindings preceding
          where preceding.project_id=proof.project_id and preceding.gate=prior_gate))
      then continue; end if;
    begin
      perform public.morpheuswire_approval_validate_assets(proof.project_id,proof.source_assets);
      perform public.morpheuswire_approval_validate_assets(proof.project_id,proof.review_assets);
    exception when sqlstate '40001' or sqlstate '23514' then
      -- An already stale pointer is history to read, never active authority.
      continue;
    end;
    insert into public.morpheuswire_checkpoint_publication_policy_history
      (publication_id,project_id,owner_user_id,job_id,gate,approval_command_id,
       checker_kind,reviewed_paths,identity_sha256)
      values(proof.id,proof.project_id,proof.owner_user_id,proof.job_id,proof.gate,
        approval.command_id,p_checker_kind,p_reviewed_paths,
        public.morpheuswire_checkpoint_historical_identity_sha256(
          proof,job,approval,binding,p_checker_kind,p_reviewed_paths))
      on conflict(publication_id) do nothing;
    captured:=captured+1;
  end loop;
  return captured;
end; $$;
revoke all on function public.morpheuswire_capture_checkpoint_policy_history(text,text,text[])
  from public,anon,authenticated,service_role;

do $$ declare policy_row public.morpheuswire_checkpoint_publication_policy%rowtype;
begin
  for policy_row in select * from public.morpheuswire_checkpoint_publication_policy loop
    perform public.morpheuswire_capture_checkpoint_policy_history(
      policy_row.gate,policy_row.checker_kind,policy_row.reviewed_paths);
  end loop;
end $$;

-- An old-policy proof approved between migration commits is captured inside
-- the first typed-policy UPDATE. Later typed updates cannot add history.
create function public.morpheuswire_capture_checkpoint_policy_on_cutover()
returns trigger language plpgsql set search_path=public,pg_temp as $$
begin
  if coalesce(to_jsonb(old)->>'producer_operation','')=''
    and coalesce(to_jsonb(new)->>'producer_operation','')<>'' then
    insert into public.morpheuswire_checkpoint_pre_cutover_publications(publication_id,gate)
      select id,gate from public.morpheuswire_checkpoint_publications where gate=old.gate
      on conflict(publication_id) do nothing;
    perform public.morpheuswire_capture_checkpoint_policy_history(
      old.gate,old.checker_kind,old.reviewed_paths);
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_capture_checkpoint_policy_on_cutover()
  from public,anon,authenticated,service_role;
create trigger checkpoint_policy_historical_cutover before update
  on public.morpheuswire_checkpoint_publication_policy for each row
  execute function public.morpheuswire_capture_checkpoint_policy_on_cutover();

-- Approval locks the old policy row through COMMIT. The typed UPSERT cannot
-- overtake a binding and miss its witness; an approval that loses the race
-- sees the typed checker and rolls back rather than becoming unrecorded legacy.
create function public.morpheuswire_serialize_checkpoint_policy_binding()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare policy public.morpheuswire_checkpoint_publication_policy%rowtype;
  approval public.morpheuswire_checkpoint_commands%rowtype;
  proof public.morpheuswire_checkpoint_publications%rowtype;
  typed boolean;
begin
  select * into policy from public.morpheuswire_checkpoint_publication_policy
    where gate=new.gate for share;
  select * into approval from public.morpheuswire_checkpoint_commands
    where project_id=new.project_id and command_id=new.command_id;
  if approval.command_id is null
    or coalesce(approval.evidence->>'publication_id','') !~ '^[0-9a-fA-F-]{36}$' then
    raise exception 'checkpoint_policy_binding_unproven' using errcode='40001';
  end if;
  select * into proof from public.morpheuswire_checkpoint_publications
    where id=(approval.evidence->>'publication_id')::uuid;
  if policy.gate is null or proof.id is null
    or proof.project_id is distinct from new.project_id
    or proof.gate is distinct from new.gate
    or proof.checker->>'kind' is distinct from policy.checker_kind then
    raise exception 'checkpoint_policy_binding_cutover_retry' using errcode='40001';
  end if;
  typed:=coalesce(to_jsonb(policy)->>'producer_operation','')<>'';
  if typed then
    if exists(select 1 from public.morpheuswire_checkpoint_pre_cutover_publications
        where publication_id=proof.id and gate=proof.gate)
      or proof.checker->>'format' is distinct from to_jsonb(policy)->>'checker_format' then
      raise exception 'checkpoint_policy_binding_cutover_retry' using errcode='40001';
    end if;
  elsif array(select item->>'logicalPath' from jsonb_array_elements(proof.review_assets) item
      order by item->>'logicalPath') is distinct from
    array(select replace(path,'{project_id}',new.project_id)
      from unnest(policy.reviewed_paths) path
      order by replace(path,'{project_id}',new.project_id)) then
    raise exception 'checkpoint_policy_binding_cutover_retry' using errcode='40001';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_serialize_checkpoint_policy_binding()
  from public,anon,authenticated,service_role;
create trigger checkpoint_policy_binding_cutover_guard before insert or update
  on public.morpheuswire_checkpoint_bindings for each row
  execute function public.morpheuswire_serialize_checkpoint_policy_binding();

-- The witness is usable only while its original publication, owner, approved
-- command, binding, producer job, source and indexed review bytes still agree.
create function public.morpheuswire_historical_checkpoint_policy_matches(p_publication_id uuid)
returns boolean language plpgsql security definer set search_path=public,pg_temp as $$
declare witness public.morpheuswire_checkpoint_publication_policy_history%rowtype;
  proof public.morpheuswire_checkpoint_publications%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  approval public.morpheuswire_checkpoint_commands%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
begin
  if current_setting('role',true)<>'service_role' or p_publication_id is null then return false; end if;
  select * into witness from public.morpheuswire_checkpoint_publication_policy_history
    where publication_id=p_publication_id;
  if not found then return false; end if;
  select * into proof from public.morpheuswire_checkpoint_publications where id=p_publication_id;
  select * into job from public.morpheuswire_pipeline_jobs where id=witness.job_id;
  select * into approval from public.morpheuswire_checkpoint_commands
    where project_id=witness.project_id and command_id=witness.approval_command_id;
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=witness.project_id and gate=witness.gate;
  if proof.id is null or job.id is null or approval.command_id is null or binding.command_id is null
    or proof.project_id is distinct from witness.project_id
    or proof.owner_user_id is distinct from witness.owner_user_id
    or proof.job_id is distinct from witness.job_id
    or proof.gate is distinct from witness.gate
    or proof.checker->>'kind' is distinct from witness.checker_kind
    or binding.command_id is distinct from witness.approval_command_id
    or witness.identity_sha256 is distinct from
      public.morpheuswire_checkpoint_historical_identity_sha256(
        proof,job,approval,binding,witness.checker_kind,witness.reviewed_paths)
    or proof.source_assets is distinct from public.morpheuswire_approval_source_assets(proof.project_id)
    or proof.source_assets is distinct from public.morpheuswire_approval_launch_source_assets(proof.project_id)
    or proof.source_context is distinct from public.morpheuswire_approval_source_context(proof.project_id)
    or exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations
      where publication_id=proof.id)
    or exists(select 1 from public.morpheuswire_checkpoint_publications later
      where later.project_id=proof.project_id and later.gate=proof.gate
        and (later.published_at,later.id)>(proof.published_at,proof.id))
    or array(select item->>'logicalPath' from jsonb_array_elements(proof.review_assets) item
        order by item->>'logicalPath') is distinct from
      array(select replace(path,'{project_id}',proof.project_id)
        from unnest(witness.reviewed_paths) path
        order by replace(path,'{project_id}',proof.project_id))
    then return false; end if;
  begin
    perform public.morpheuswire_approval_validate_assets(proof.project_id,proof.source_assets);
    perform public.morpheuswire_approval_validate_assets(proof.project_id,proof.review_assets);
  exception when others then return false;
  end;
  return true;
end; $$;
revoke all on function public.morpheuswire_historical_checkpoint_policy_matches(uuid)
  from public,anon,authenticated,service_role;
grant execute on function public.morpheuswire_historical_checkpoint_policy_matches(uuid)
  to service_role;

-- The three predecessor reader functions below retain every non-policy
-- condition. Only the old policy comparison gains the frozen witness branch.
create or replace function public.morpheuswire_assert_native_publication(
  p_project_id text,p_owner_user_id uuid,p_command_id uuid,p_gate text,
  p_approval_revision bigint,p_authoring_revision text
) returns void language plpgsql security invoker set search_path=public,pg_temp as $$
declare proof public.morpheuswire_checkpoint_publications%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  approved public.morpheuswire_checkpoint_commands%rowtype;
  policy public.morpheuswire_checkpoint_publication_policy%rowtype;
  paths text[]; expected_paths text[];
begin
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=p_project_id and gate=p_gate and command_id=p_command_id;
  if not found or binding.approval_revision is distinct from p_approval_revision then
    raise exception 'approval_authority_stale' using errcode='40001';
  end if;
  select * into approved from public.morpheuswire_checkpoint_commands
    where project_id=p_project_id and command_id=p_command_id;
  select * into proof from public.morpheuswire_checkpoint_publications
    where id::text=approved.evidence->>'publication_id' and project_id=p_project_id;
  if not found or approved.action is distinct from 'approve' or approved.gate is distinct from p_gate
    or approved.actor_user_id is distinct from p_owner_user_id
    or proof.owner_user_id is distinct from p_owner_user_id or proof.gate is distinct from p_gate
    or proof.output_revision is distinct from p_authoring_revision
    or proof.source_assets is distinct from binding.source_assets
    or proof.source_context is distinct from binding.source_context
    or proof.review_assets is distinct from binding.review_assets
    or approved.evidence->>'input_revision' is distinct from proof.input_revision
    or approved.evidence->>'output_revision' is distinct from proof.output_revision
    or approved.evidence->'source_assets' is distinct from proof.source_assets
    or approved.evidence->'source_context' is distinct from proof.source_context
    or approved.evidence->'review_assets' is distinct from proof.review_assets
    or exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations
      where publication_id=proof.id) then
    raise exception 'native_dispatch_publication_stale' using errcode='40001';
  end if;
  select * into policy from public.morpheuswire_checkpoint_publication_policy where gate=p_gate;
  if (not found or proof.checker->>'kind' is distinct from policy.checker_kind)
    and not public.morpheuswire_historical_checkpoint_policy_matches(proof.id) then
    raise exception 'native_dispatch_publication_unregistered' using errcode='55000';
  end if;
  select array_agg(value->>'logicalPath' order by value->>'logicalPath') into paths
    from jsonb_array_elements(proof.review_assets) value;
  select array_agg(replace(path,'{project_id}',p_project_id) order by replace(path,'{project_id}',p_project_id))
    into expected_paths from unnest(policy.reviewed_paths) path;
  if paths is distinct from expected_paths
    and not public.morpheuswire_historical_checkpoint_policy_matches(proof.id) then
    raise exception 'native_dispatch_publication_unregistered' using errcode='55000';
  end if;
end; $$;

create or replace function public.morpheuswire_dispatch_production_stage(
  p_project_id text,p_actor_user_id uuid,p_command_id uuid,p_approval_command_id uuid,
  p_expected_approval_revision bigint,p_run_id uuid,p_expected_run_version bigint,
  p_job_key text,p_authoring_revision text,p_payload jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare project public.user_projects%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  approved public.morpheuswire_checkpoint_commands%rowtype;
  receipt public.morpheuswire_native_dispatch_commands%rowtype;
  production public.morpheuswire_production_runs%rowtype;
  budget public.morpheuswire_production_budgets%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  request jsonb; result jsonb; authority jsonb; v_payload jsonb; director_binding jsonb;
  required_gate text; phase integer; operation text; current_dispatch boolean; previous_writer text;
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'approval_service_role_required' using errcode='42501';
  end if;
  if p_command_id is null or p_approval_command_id is null or p_run_id is null
    or p_expected_approval_revision is null or p_expected_approval_revision<1
    or p_expected_run_version is null or p_expected_run_version<1
    or coalesce(p_authoring_revision,'')='' or length(p_authoring_revision)>220
    or jsonb_typeof(p_payload) is distinct from 'object' then
    raise exception 'native_dispatch_contract_invalid' using errcode='23514';
  end if;
  required_gate:=case p_job_key when 'production_prepare' then 'script'
    when 'frame_generation' then 'script' when 'video_generation' then 'timeline' else null end;
  phase:=case p_job_key when 'production_prepare' then 4 when 'frame_generation' then 5
    when 'video_generation' then 6 end;
  operation:=case p_job_key when 'production_prepare' then 'prepare' when 'frame_generation' then 'frames'
    when 'video_generation' then 'clips' end;
  if required_gate is null then
    raise exception 'native_dispatch_job_unknown' using errcode='23514';
  end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  select * into project from public.user_projects where id=p_project_id for share;
  if not found or project.owner_user_id is distinct from p_actor_user_id then
    raise exception 'approval_owner_or_project_mismatch' using errcode='42501';
  end if;
  request:=jsonb_build_object('actor_user_id',p_actor_user_id,'approval_command_id',p_approval_command_id,
    'approval_revision',p_expected_approval_revision,'run_id',p_run_id,'run_version',p_expected_run_version,
    'job_key',p_job_key,'authoring_revision',p_authoring_revision,'payload',p_payload);
  if exists(select 1 from public.morpheuswire_checkpoint_commands
      where project_id=p_project_id and command_id=p_command_id) then
    raise exception 'native_dispatch_command_identity_conflict' using errcode='23505';
  end if;
  select * into receipt from public.morpheuswire_native_dispatch_commands
    where project_id=p_project_id and command_id=p_command_id;
  if found then
    if receipt.actor_user_id is distinct from p_actor_user_id or receipt.request is distinct from request then
      raise exception 'native_dispatch_command_identity_conflict' using errcode='23505';
    end if;
    select * into job from public.morpheuswire_pipeline_jobs where id=(receipt.result->>'jobId')::uuid;
    current_dispatch:=exists(select 1 from public.morpheuswire_checkpoint_bindings b
      where b.project_id=p_project_id and b.gate=required_gate and b.command_id=p_approval_command_id
        and b.approval_revision=p_expected_approval_revision
        and b.source_assets=public.morpheuswire_approval_source_assets(p_project_id)
        and b.source_context=public.morpheuswire_approval_source_context(p_project_id))
      and job.status in ('queued','running') and not job.cancel_requested
      and job.payload->'approval_authority'=receipt.result->'approval_authority'
      and job.payload->>'native_dispatch_command_id'=receipt.command_id::text
      and exists(select 1 from public.morpheuswire_checkpoint_commands c
        join public.morpheuswire_checkpoint_publications p on p.id::text=c.evidence->>'publication_id'
        left join public.morpheuswire_checkpoint_publication_policy policy on policy.gate=p.gate
        where c.project_id=p_project_id and c.command_id=p_approval_command_id
          and p.project_id=p_project_id and p.gate=required_gate and p.output_revision=p_authoring_revision
          and (policy.checker_kind=p.checker->>'kind'
            or public.morpheuswire_historical_checkpoint_policy_matches(p.id))
          and not exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations v where v.publication_id=p.id))
      and exists(select 1 from public.morpheuswire_checkpoint_dispatch_outbox o
        where o.project_id=p_project_id and o.command_id=p_approval_command_id
          and o.job_key=p_job_key and o.state='admitted' and o.job_id=job.id);
    return receipt.result || jsonb_build_object('replayed',true,'dispatchCurrent',coalesce(current_dispatch,false),
      'currentJob',to_jsonb(job));
  end if;
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=p_project_id and gate=required_gate for share;
  if not found or binding.command_id is distinct from p_approval_command_id
    or binding.approval_revision is distinct from p_expected_approval_revision then
    raise exception 'approval_authority_stale' using errcode='40001';
  end if;
  select * into approved from public.morpheuswire_checkpoint_commands
    where project_id=p_project_id and command_id=p_approval_command_id;
  if not found or approved.action<>'approve' or approved.gate<>required_gate
    or approved.actor_user_id is distinct from p_actor_user_id then
    raise exception 'native_dispatch_approval_invalid' using errcode='42501';
  end if;
  perform public.morpheuswire_checkpoint_assert_source(p_project_id,p_actor_user_id,
    binding.source_assets,binding.source_context);
  perform public.morpheuswire_approval_validate_assets(p_project_id,binding.review_assets);
  perform public.morpheuswire_assert_native_publication(p_project_id,p_actor_user_id,p_approval_command_id,
    required_gate,p_expected_approval_revision,p_authoring_revision);
  -- Native dispatch consumes a reviewed outbox permit, never a timestamp.
  perform 1 from public.morpheuswire_checkpoint_dispatch_outbox
    where project_id=p_project_id and command_id=p_approval_command_id
      and job_key=p_job_key and gate=required_gate and state='pending' for update nowait;
  if not found then
    raise exception 'approval_dispatch_already_admitted' using errcode='40001';
  end if;
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for share nowait;
  if not found or budget.project_id is distinct from p_project_id
    or budget.owner_user_id is distinct from p_actor_user_id or budget.state<>'authorized' then
    raise exception 'native_dispatch_run_forbidden' using errcode='42501';
  end if;
  select * into production from public.morpheuswire_production_runs where run_id=p_run_id for share nowait;
  if not found or production.project_id is distinct from p_project_id
    or production.owner_user_id is distinct from p_actor_user_id or production.status='closed'
    or production.version is distinct from p_expected_run_version
    or production.context->>'authoring_revision' is distinct from p_authoring_revision
    or jsonb_typeof(production.context->'revision_stamp') is distinct from 'object'
    or (budget.revision_stamp || jsonb_build_object('board_revision',
        production.context#>'{revision_stamp,board_revision}')) is distinct from production.context->'revision_stamp'
    or (p_job_key<>'production_prepare' and (production.status<>'ready'
      or production.context->'prerequisites' is distinct from '[]'::jsonb)) then
    raise exception 'native_dispatch_context_stale' using errcode='40001';
  end if;
  if p_job_key='video_generation' then
    if not exists(select 1 from public.morpheuswire_production_director_finish where run_id=p_run_id)
      or not exists(select 1 from public.morpheuswire_production_director_moments where run_id=p_run_id)
      or exists(select 1 from public.morpheuswire_production_director_moments m
        left join public.morpheuswire_production_generated_media g on g.id=m.generated_media_id
          and g.run_id=m.run_id and g.target_kind='frame'
        where m.run_id=p_run_id and (m.generated_media_id is null or g.id is null)) then
      raise exception 'native_dispatch_frame_selection_incomplete' using errcode='55000';
    end if;
  end if;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=p_project_id
      and status in ('queued','running','cancel_requested','paused'))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id
      and status='held' and expires_at>clock_timestamp()) then
    raise exception 'native_dispatch_active_work' using errcode='55000';
  end if;
  authority:=jsonb_build_object('revision',binding.approval_revision,'required_gate',binding.gate,
    'command_id',binding.command_id,'source_assets',binding.source_assets);
  director_binding:=jsonb_build_object('mode','ms.director','run_id',production.run_id,
    'context_reference',production.context_reference,'context_version',production.version,'operation',operation);
  if (p_payload ? 'approval_authority' and p_payload->'approval_authority' is distinct from authority)
    or (p_payload ? 'ms_director' and p_payload->'ms_director' is distinct from director_binding)
    or p_payload ? 'native_dispatch_command_id' then
    raise exception 'native_dispatch_payload_authority_conflict' using errcode='23514';
  end if;
  v_payload:=(p_payload-'approval_authority'-'ms_director') || jsonb_build_object('approval_authority',authority,
    'native_dispatch_command_id',p_command_id,'authoringRevision',p_authoring_revision,
    'ms_director',director_binding);
  select * into job from public.morpheuswire_pipeline_jobs
    where project_id=p_project_id and job_key=p_job_key for update nowait;
  previous_writer:=current_setting('morpheuswire.native_dispatch_writer',true);
  perform set_config('morpheuswire.native_dispatch_writer',p_command_id::text,true);
  if job.id is not null then
    update public.morpheuswire_pipeline_jobs set owner_user_id=p_actor_user_id,status='queued',progress=0,
      message='Queued',active_phase=phase,target_phase=phase,cancel_requested=false,payload=v_payload,
      result='{}'::jsonb,worker_name=null,claimed_by=null,attempt_count=0,next_eligible_at=null,
      expected_authoring_revision=p_authoring_revision,retry_scope_revision=null,started_at=null,
      completed_at=null,project_fence_token=null,project_fence_version=null,project_fence_expires_at=null,
      updated_at=clock_timestamp() where id=job.id returning * into job;
  else
    insert into public.morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,progress,
      message,active_phase,target_phase,cancel_requested,payload,expected_authoring_revision)
      values(gen_random_uuid(),p_project_id,p_actor_user_id,p_job_key,'queued',0,'Queued',phase,phase,
        false,v_payload,p_authoring_revision) returning * into job;
  end if;
  perform set_config('morpheuswire.native_dispatch_writer',coalesce(previous_writer,''),true);
  if job.id is null then
    raise exception 'native_dispatch_queue_mutation_failed' using errcode='55000';
  end if;
  result:=jsonb_build_object('commandId',p_command_id,'jobId',job.id,'runId',p_run_id,
    'approval_authority',authority,'replayed',false,'dispatchCurrent',true,'currentJob',to_jsonb(job));
  insert into public.morpheuswire_native_dispatch_commands(project_id,command_id,actor_user_id,request,request_sha256,result)
    values(p_project_id,p_command_id,p_actor_user_id,request,encode(sha256(convert_to(request::text,'UTF8')),'hex'),result);
  return result;
end; $$;

create or replace function public.morpheuswire_publish_human_edit(
  p_project_id text,p_owner_user_id uuid,p_command_id uuid,p_expected_approval_revision bigint,
  p_expected_publication jsonb,p_expected_source_assets jsonb,p_expected_source_context jsonb,p_changes jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare project public.user_projects%rowtype; proof public.morpheuswire_checkpoint_publications%rowtype;
  receipt public.morpheuswire_checkpoint_commands%rowtype; payload jsonb; result jsonb; earliest integer; native_result jsonb; affected jsonb;
  cols text[]:=array['skeleton_approved_at','pre_assets_approved_at','references_approved_at','script_approved_at','timeline_approved_at','video_approved_at'];
  gates text[]:=array['skeleton','pre_assets','references','script','timeline','video']; i integer;
begin
  if current_setting('role',true)<>'service_role' then raise exception 'approval_service_role_required' using errcode='42501'; end if;
  if p_command_id is null or p_expected_approval_revision is null or p_expected_approval_revision<0
    or jsonb_typeof(p_expected_publication) is distinct from 'object'
    or coalesce(p_expected_publication->>'publicationId','')!~*'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    or jsonb_typeof(p_expected_source_assets) is distinct from 'array'
    or jsonb_typeof(p_expected_source_context) is distinct from 'object'
    or jsonb_typeof(p_changes) is distinct from 'array' then raise exception 'human_edit_command_invalid' using errcode='23514'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_project_id,0)) then raise exception 'approval_authority_busy' using errcode='40001'; end if;
  select * into project from public.user_projects where id=p_project_id for update;
  if not found or project.owner_user_id is distinct from p_owner_user_id then raise exception 'approval_owner_or_project_mismatch' using errcode='42501'; end if;
  payload:=jsonb_build_object('mode','human','owner',p_owner_user_id,'revision',p_expected_approval_revision,'publication',p_expected_publication,
    'source_assets',p_expected_source_assets,'source_context',p_expected_source_context,'changes',p_changes);
  select * into receipt from public.morpheuswire_checkpoint_commands where project_id=p_project_id and command_id=p_command_id;
  if found then
    if receipt.action<>'human_edit' or receipt.evidence is distinct from payload then raise exception 'human_edit_command_identity_conflict' using errcode='23514'; end if;
    return receipt.result||jsonb_build_object('replayed',true,'pointersCurrent',receipt.result->'publishedPointers'=public.morpheuswire_reviewed_pointer_snapshot(p_project_id,p_changes));
  end if;
  if project.approval_revision<>p_expected_approval_revision then raise exception 'approval_revision_conflict' using errcode='40001'; end if;
  perform public.morpheuswire_checkpoint_assert_source(p_project_id,p_owner_user_id,p_expected_source_assets,p_expected_source_context);
  select * into proof from public.morpheuswire_checkpoint_publications where project_id=p_project_id
    and id=(p_expected_publication->>'publicationId')::uuid for update;
  if not found or proof.owner_user_id is distinct from p_owner_user_id
    or exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations where publication_id=proof.id)
    or proof.input_revision is distinct from p_expected_publication->>'inputRevision'
    or proof.output_revision is distinct from p_expected_publication->>'outputRevision'
    or proof.review_assets is distinct from p_expected_publication->'reviewAssets'
    or proof.source_assets is distinct from p_expected_source_assets or proof.source_context is distinct from p_expected_source_context
    or not (exists(select 1 from public.morpheuswire_checkpoint_publication_policy q where q.gate=proof.gate
      and q.checker_kind=proof.checker->>'kind' and
        array(select a->>'logicalPath' from jsonb_array_elements(proof.review_assets) a order by a->>'logicalPath')=
        array(select replace(path,'{project_id}',p_project_id) from unnest(q.reviewed_paths) path order by replace(path,'{project_id}',p_project_id)))
      or public.morpheuswire_historical_checkpoint_policy_matches(proof.id))
    or exists(select 1 from public.morpheuswire_checkpoint_publications p where p.project_id=p_project_id
      and p.gate=proof.gate and (p.published_at,p.id)>(proof.published_at,proof.id)) then
    raise exception 'human_edit_publication_stale' using errcode='40001';
  end if;
  perform public.morpheuswire_approval_validate_assets(p_project_id,proof.review_assets);
  native_result:=public.morpheuswire_invalidate_human_edit_run(p_project_id,p_owner_user_id,coalesce(p_expected_publication->'nativeRun','null'::jsonb));
  if native_result->>'status'='reconciliation_required' then
    raise exception 'human_edit_native_reconciliation_required' using errcode='55000',detail=native_result::text; end if;
  perform set_config('morpheuswire.atomic_pointer_writer','on',true);
  earliest:=public.morpheuswire_apply_reviewed_pointer_changes(p_project_id,p_changes,'human');
  if public.morpheuswire_approval_gate_index(proof.gate)<>earliest then raise exception 'human_edit_publication_gate_mismatch' using errcode='23514'; end if;
  select coalesce(jsonb_agg(jsonb_build_object('publicationId',p.id,'gate',p.gate,
      'inputRevision',p.input_revision,'outputRevision',p.output_revision,'reviewAssets',p.review_assets)
      order by public.morpheuswire_approval_gate_index(p.gate)),'[]'::jsonb) into affected
    from (select distinct on (gate) * from public.morpheuswire_checkpoint_publications p
      where project_id=p_project_id and not exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations where publication_id=p.id)
        and public.morpheuswire_approval_gate_index(gate)>=earliest
      order by gate,published_at desc,id desc) p;
  if affected is distinct from p_expected_publication->'affectedPublications' then
    raise exception 'human_edit_affected_publication_stale' using errcode='40001'; end if;
  perform set_config('morpheuswire.approval_command','on',true);
  for i in earliest..6 loop execute format('update public.user_projects set %I=null where id=$1',cols[i]) using p_project_id; end loop;
  update public.user_projects set approval_revision=approval_revision+1,approval_withdrawal_revision=approval_revision+1,
    current_gate=gates[earliest] where id=p_project_id returning * into project;
  insert into public.morpheuswire_checkpoint_publication_invalidations(project_id,publication_id,command_id)
    select p_project_id,p.id,p_command_id from public.morpheuswire_checkpoint_publications p
      where p.project_id=p_project_id and public.morpheuswire_approval_gate_index(p.gate)>=earliest
    on conflict(publication_id) do nothing;
  delete from public.morpheuswire_checkpoint_bindings where project_id=p_project_id and public.morpheuswire_approval_gate_index(gate)>=earliest;
  update public.morpheuswire_checkpoint_dispatch_outbox set state='withdrawn' where project_id=p_project_id
    and state in ('pending','admitted') and public.morpheuswire_approval_gate_index(gate)>=earliest;
  update public.morpheuswire_pipeline_jobs set cancel_requested=true,status=case when status='queued' then 'error' else status end
    where project_id=p_project_id and status in ('queued','running') and
      (case job_key when 'atom_outline' then 1 when 'preproduction_build' then 1 when 'reference_build' then 2
       when 'script_generation' then 3 when 'frame_generation' then 4 when 'production_prepare' then 4
       when 'page_generation' then 4 when 'video_generation' then 5 when 'export' then 6 else 0 end)>=earliest;
  result:=jsonb_build_object('commandId',p_command_id,'approvalRevision',project.approval_revision,'invalidatedFrom',gates[earliest],'nativeRun',native_result,
    'publishedPointers',public.morpheuswire_reviewed_pointer_snapshot(p_project_id,p_changes),'pointersCurrent',true,'replayed',false);
  insert into public.morpheuswire_checkpoint_commands(project_id,command_id,actor_user_id,action,gate,expected_revision,evidence,payload_sha256,result)
    values(p_project_id,p_command_id,p_owner_user_id,'human_edit',proof.gate,p_expected_approval_revision,payload,encode(sha256(convert_to(payload::text,'UTF8')),'hex'),result);
  perform set_config('morpheuswire.atomic_pointer_writer','off',true);
  perform set_config('morpheuswire.approval_command','off',true);
  return result;
end; $$;

revoke all on function public.morpheuswire_assert_native_publication(text,uuid,uuid,text,bigint,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_assert_native_publication(text,uuid,uuid,text,bigint,text) to service_role;
revoke all on function public.morpheuswire_dispatch_production_stage(text,uuid,uuid,uuid,bigint,uuid,bigint,text,text,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_dispatch_production_stage(text,uuid,uuid,uuid,bigint,uuid,bigint,text,text,jsonb) to service_role;
revoke all on function public.morpheuswire_publish_human_edit(text,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_publish_human_edit(text,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb) to service_role;

commit;
