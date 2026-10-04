begin;

-- Immutable command receipts, not a second queue lifecycle. The checkpoint
-- outbox remains the dispatch permit and pipeline_jobs remains execution truth.
create table public.morpheuswire_native_dispatch_commands (
  project_id text not null references public.user_projects(id) on delete restrict,
  command_id uuid not null,
  actor_user_id uuid not null,
  request jsonb not null check (jsonb_typeof(request)='object'),
  request_sha256 text not null check (request_sha256 ~ '^[a-f0-9]{64}$'),
  result jsonb not null check (jsonb_typeof(result)='object'),
  created_at timestamptz not null default clock_timestamp(),
  primary key(project_id,command_id)
);
alter table public.morpheuswire_native_dispatch_commands enable row level security;
revoke all on public.morpheuswire_native_dispatch_commands from public,anon,authenticated,service_role;
grant select on public.morpheuswire_native_dispatch_commands to service_role;
create policy mw_native_dispatch_read on public.morpheuswire_native_dispatch_commands
  for select to service_role using(true);

-- Producer outputAuthoringRevision is the canonical native authored revision.
-- This is an explicit producer contract, not an inferred asset digest mapping.
create function public.morpheuswire_assert_native_publication(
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
  if not found or proof.checker->>'kind' is distinct from policy.checker_kind then
    raise exception 'native_dispatch_publication_unregistered' using errcode='55000';
  end if;
  select array_agg(value->>'logicalPath' order by value->>'logicalPath') into paths
    from jsonb_array_elements(proof.review_assets) value;
  select array_agg(replace(path,'{project_id}',p_project_id) order by replace(path,'{project_id}',p_project_id))
    into expected_paths from unnest(policy.reviewed_paths) path;
  if paths is distinct from expected_paths then
    raise exception 'native_dispatch_publication_unregistered' using errcode='55000';
  end if;
end; $$;
revoke all on function public.morpheuswire_assert_native_publication(text,uuid,uuid,text,bigint,text)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_assert_native_publication(text,uuid,uuid,text,bigint,text)
  to service_role;

create function public.morpheuswire_dispatch_production_stage(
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
        join public.morpheuswire_checkpoint_publication_policy policy on policy.gate=p.gate
          and policy.checker_kind=p.checker->>'kind'
        where c.project_id=p_project_id and c.command_id=p_approval_command_id
          and p.project_id=p_project_id and p.gate=required_gate and p.output_revision=p_authoring_revision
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
revoke all on function public.morpheuswire_dispatch_production_stage(text,uuid,uuid,uuid,bigint,uuid,bigint,text,text,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_dispatch_production_stage(text,uuid,uuid,uuid,bigint,uuid,bigint,text,text,jsonb)
  to service_role;

-- The queue itself rejects native dispatch bypass through generic upserts.
-- INVOKER is intentional: a service-role caller cannot spoof a privileged RPC
-- writer by setting the transaction marker. Worker-added lease fields remain
-- extensions; the immutable admission core stays bound to its command receipt.
create function public.morpheuswire_guard_native_dispatch_queue()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare receipt public.morpheuswire_native_dispatch_commands%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  fence public.morpheuswire_project_execution_fences%rowtype;
  production public.morpheuswire_production_runs%rowtype;
  core jsonb; old_core jsonb; required_gate text; rpc_owner text; initial_admission boolean;
begin
  if new.status not in ('queued','running') then return new; end if;
  if tg_op='UPDATE' and old.status in ('queued','running') and old.payload ? 'ms_director'
    and not (old.status='queued' and old.cancel_requested and new.status='queued' and not new.cancel_requested) then
    old_core:=jsonb_build_object('command',old.payload->'native_dispatch_command_id',
      'owner',old.owner_user_id,'project',old.project_id,'run',old.payload#>'{ms_director,run_id}',
      'mode',old.payload#>'{ms_director,mode}','operation',old.payload#>'{ms_director,operation}');
    core:=jsonb_build_object('command',new.payload->'native_dispatch_command_id',
      'owner',new.owner_user_id,'project',new.project_id,'run',new.payload#>'{ms_director,run_id}',
      'mode',new.payload#>'{ms_director,mode}','operation',new.payload#>'{ms_director,operation}');
    if core is distinct from old_core then
      raise exception 'native_dispatch_job_binding_immutable' using errcode='23514';
    end if;
  end if;
  if not (new.payload ? 'ms_director') then return new; end if;
  -- A Stop must remain possible after withdrawal; it cannot admit or spend.
  if new.cancel_requested and tg_op='UPDATE' then return new; end if;
  select pg_get_userbyid(proowner) into rpc_owner from pg_proc
    where oid='public.morpheuswire_dispatch_production_stage(text,uuid,uuid,uuid,bigint,uuid,bigint,text,text,jsonb)'::regprocedure;
  initial_admission:=tg_op='INSERT' or (tg_op='UPDATE' and old.status not in ('queued','running'))
    or (tg_op='UPDATE' and old.status='queued' and old.cancel_requested and not new.cancel_requested);
  if initial_admission then
    if new.status<>'queued' or current_user is distinct from rpc_owner
      or current_setting('morpheuswire.native_dispatch_writer',true) is distinct from new.payload->>'native_dispatch_command_id'
      or coalesce(new.payload->>'native_dispatch_command_id','')='' then
      raise exception 'native_dispatch_atomic_admission_required' using errcode='42501';
    end if;
    return new;
  end if;
  if not pg_try_advisory_xact_lock(hashtextextended(new.project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  select * into receipt from public.morpheuswire_native_dispatch_commands
    where project_id=new.project_id and command_id::text=new.payload->>'native_dispatch_command_id';
  if not found or receipt.actor_user_id is distinct from new.owner_user_id
    or receipt.result->>'jobId' is distinct from new.id::text
    or receipt.request->>'job_key' is distinct from new.job_key
    or receipt.result->'approval_authority' is distinct from new.payload->'approval_authority'
    or receipt.request->>'run_id' is distinct from new.payload#>>'{ms_director,run_id}'
    or new.payload#>>'{ms_director,mode}' is distinct from 'ms.director'
    or receipt.result#>>'{currentJob,payload,ms_director,operation}' is distinct from new.payload#>>'{ms_director,operation}' then
    raise exception 'native_dispatch_receipt_required' using errcode='55000';
  end if;
  required_gate:=receipt.result#>>'{approval_authority,required_gate}';
  select * into binding from public.morpheuswire_checkpoint_bindings
    where project_id=new.project_id and gate=required_gate;
  if not found or binding.command_id::text is distinct from receipt.request->>'approval_command_id'
    or binding.approval_revision::text is distinct from receipt.request->>'approval_revision'
    or binding.source_assets is distinct from public.morpheuswire_approval_source_assets(new.project_id)
    or binding.source_context is distinct from public.morpheuswire_approval_source_context(new.project_id)
    or not exists(select 1 from public.user_projects where id=new.project_id and owner_user_id=new.owner_user_id) then
    raise exception 'approval_authority_stale' using errcode='40001';
  end if;
  perform public.morpheuswire_assert_native_publication(new.project_id,new.owner_user_id,binding.command_id,
    required_gate,binding.approval_revision,receipt.request->>'authoring_revision');
  select * into production from public.morpheuswire_production_runs
    where run_id::text=receipt.request->>'run_id';
  if not found or production.status='closed' or production.owner_user_id is distinct from new.owner_user_id
    or production.project_id is distinct from new.project_id
    or production.context->>'authoring_revision' is distinct from receipt.request->>'authoring_revision'
    or not exists(select 1 from public.morpheuswire_production_budgets b
      where b.id=production.run_id and b.project_id=new.project_id and b.owner_user_id=new.owner_user_id and b.state='authorized') then
    raise exception 'native_dispatch_context_stale' using errcode='40001';
  end if;
  if tg_op='UPDATE' and (new.payload#>'{ms_director,context_reference}' is distinct from old.payload#>'{ms_director,context_reference}'
      or new.payload#>'{ms_director,context_version}' is distinct from old.payload#>'{ms_director,context_version}')
    and (new.payload#>'{ms_director,context_reference}' is distinct from production.context_reference
      or new.payload#>>'{ms_director,context_version}' is distinct from production.version::text) then
    raise exception 'native_dispatch_context_stale' using errcode='40001';
  end if;
  if new.status='running' then
    select * into fence from public.morpheuswire_project_execution_fences where project_id=new.project_id;
    if not found or fence.status<>'held' or fence.owner_job_id is distinct from new.id
      or fence.lease_token is distinct from new.project_fence_token
      or fence.fence_version is distinct from new.project_fence_version
      or fence.expires_at<=clock_timestamp() then
      raise exception 'native_dispatch_stale_fence' using errcode='40001';
    end if;
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_native_dispatch_queue()
  from public,anon,authenticated,service_role;
create trigger native_dispatch_queue_guard before insert or update on public.morpheuswire_pipeline_jobs
  for each row execute function public.morpheuswire_guard_native_dispatch_queue();

-- All command actions share project-scoped UUID identity, including the human
-- and compiler actions in the canonical checkpoint command journal.
create function public.morpheuswire_guard_native_command_collision()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if not pg_try_advisory_xact_lock(hashtextextended(new.project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  if (tg_table_name='morpheuswire_native_dispatch_commands' and exists(
      select 1 from public.morpheuswire_checkpoint_commands where project_id=new.project_id and command_id=new.command_id))
    or (tg_table_name='morpheuswire_checkpoint_commands' and exists(
      select 1 from public.morpheuswire_native_dispatch_commands where project_id=new.project_id and command_id=new.command_id)) then
    raise exception 'native_dispatch_command_identity_conflict' using errcode='23505';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_native_command_collision()
  from public,anon,authenticated,service_role;
create trigger native_command_identity_guard before insert on public.morpheuswire_native_dispatch_commands
  for each row execute function public.morpheuswire_guard_native_command_collision();
create trigger checkpoint_native_command_identity_guard before insert on public.morpheuswire_checkpoint_commands
  for each row execute function public.morpheuswire_guard_native_command_collision();

-- Internal human-publication participant. Historical purchased facts and their
-- selected pointers remain available for recovery; canonical closure removes
-- this context from active projections and revokes its future spend permits.
create function public.morpheuswire_invalidate_human_edit_run(
  p_project_id text,p_owner_user_id uuid,p_expected_run jsonb
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare production public.morpheuswire_production_runs%rowtype;
  budget public.morpheuswire_production_budgets%rowtype; closed jsonb;
begin
  if not pg_try_advisory_xact_lock(hashtextextended(p_project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id for share;
  if not found then
    raise exception 'approval_owner_or_project_mismatch' using errcode='42501';
  end if;
  if (select count(*) from public.morpheuswire_production_runs
      where project_id=p_project_id and status<>'closed')>1 then
    raise exception 'human_edit_native_run_ambiguous' using errcode='55000';
  end if;
  select * into production from public.morpheuswire_production_runs
    where project_id=p_project_id and status<>'closed' for update nowait;
  if not found then
    if p_expected_run is distinct from 'null'::jsonb then
      raise exception 'human_edit_native_run_stale' using errcode='40001';
    end if;
    return jsonb_build_object('status','no_active_run');
  end if;
  select * into budget from public.morpheuswire_production_budgets where id=production.run_id for update nowait;
  if production.owner_user_id is distinct from p_owner_user_id or not found
    or budget.project_id is distinct from p_project_id or budget.owner_user_id is distinct from p_owner_user_id
    or jsonb_typeof(p_expected_run) is distinct from 'object'
    or p_expected_run is distinct from jsonb_build_object('runId',production.run_id,
      'version',production.version,'revisionStamp',budget.revision_stamp) then
    raise exception 'human_edit_native_run_stale' using errcode='40001';
  end if;
  begin
    closed:=public.morpheuswire_close_production_run(production.run_id,p_owner_user_id,
      production.version,'human_reviewed_edit');
  exception when others then
    if sqlerrm in ('production_close_active_work','production_close_unsettled_usage') then
      return jsonb_build_object('status','reconciliation_required','reason',sqlerrm,'runId',production.run_id);
    end if;
    raise;
  end;
  return jsonb_build_object('status','closed','runId',production.run_id,'version',closed->'version',
    'historicalSelectionsRetained',true);
end; $$;
revoke all on function public.morpheuswire_invalidate_human_edit_run(text,uuid,jsonb)
  from public,anon,authenticated,service_role;

-- Creation and activation must participate in the same source-edit lock, so
-- an exact no-active-run observation cannot race an unbound new native run.
create function public.morpheuswire_guard_native_run_activation()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if new.status='closed' then return new; end if;
  if tg_op='UPDATE' and old.status='closed' then
    raise exception 'native_run_closed_immutable' using errcode='23514';
  end if;
  if not pg_try_advisory_xact_lock(hashtextextended(new.project_id,0)) then
    raise exception 'approval_authority_busy' using errcode='40001';
  end if;
  perform 1 from public.user_projects where id=new.project_id and owner_user_id=new.owner_user_id for share;
  if not found then
    raise exception 'approval_owner_or_project_mismatch' using errcode='42501';
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_native_run_activation()
  from public,anon,authenticated,service_role;
create trigger native_run_activation_guard before insert or update of status,project_id,owner_user_id
  on public.morpheuswire_production_runs for each row
  execute function public.morpheuswire_guard_native_run_activation();

commit;
