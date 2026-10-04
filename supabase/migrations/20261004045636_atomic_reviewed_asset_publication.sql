begin;
grant select on public.morpheuswire_checkpoint_publication_policy to service_role;

-- Storage bytes are written create-only and read back by the trusted service
-- verifier before this receipt is registered. SQL never claims to hash remote
-- bytes. Metadata guards prevent replacing or deleting that object afterward.
create table public.morpheuswire_staged_asset_receipts (
  bucket text not null, object_path text not null, object_id uuid not null,
  project_id text not null references public.user_projects(id), owner_user_id uuid not null,
  sha256 text not null check(sha256~'^[a-f0-9]{64}$'), byte_size bigint not null check(byte_size>0),
  primary key(bucket,object_path)
);
alter table public.morpheuswire_staged_asset_receipts enable row level security;
revoke all on public.morpheuswire_staged_asset_receipts from public,anon,authenticated,service_role;

create function public.morpheuswire_guard_immutable_staged_object()
returns trigger language plpgsql set search_path=public,pg_temp as $$
begin
  if old.name~'^[^/]+/[.]objects/(human|compiler)/[a-f0-9]{64}([.][a-zA-Z0-9]+)?$' then
    raise exception 'human_edit_staged_object_immutable' using errcode='42501';
  end if;
  if tg_op='DELETE' then return old; end if;
  return new;
end; $$;
create trigger immutable_reviewed_staged_object before update or delete on storage.objects
  for each row execute function public.morpheuswire_guard_immutable_staged_object();

create function public.morpheuswire_record_verified_staged_asset(
  p_project_id text,p_owner_user_id uuid,p_bucket text,p_object_path text,p_sha256 text,p_byte_size bigint
) returns void language plpgsql security definer set search_path=public,pg_temp as $$
declare object_id uuid; prior public.morpheuswire_staged_asset_receipts%rowtype; prefix text;
begin
  if current_setting('role',true)<>'service_role' then raise exception 'approval_service_role_required' using errcode='42501'; end if;
  if not exists(select 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id) then
    raise exception 'approval_owner_or_project_mismatch' using errcode='42501'; end if;
  prefix:=p_project_id||'/.objects/';
  if coalesce(p_sha256,'')!~'^[a-f0-9]{64}$' or p_byte_size is null or p_byte_size<=0
    or left(p_object_path,length(prefix)) is distinct from prefix
    or substring(p_object_path from length(prefix)+1)!~('^(human|compiler)/'||p_sha256||'([.][a-zA-Z0-9]+)?$') then
    raise exception 'human_edit_staged_identity_invalid' using errcode='23514'; end if;
  select id into object_id from storage.objects where bucket_id=p_bucket and name=p_object_path
    and metadata->>'size'=p_byte_size::text for share;
  if not found then raise exception 'human_edit_staged_object_missing' using errcode='55000'; end if;
  select * into prior from public.morpheuswire_staged_asset_receipts where bucket=p_bucket and object_path=p_object_path;
  if found and (prior.object_id is distinct from object_id or prior.project_id is distinct from p_project_id
    or prior.owner_user_id is distinct from p_owner_user_id or prior.sha256 is distinct from p_sha256 or prior.byte_size is distinct from p_byte_size) then
    raise exception 'human_edit_staged_receipt_conflict' using errcode='23514'; end if;
  insert into public.morpheuswire_staged_asset_receipts values(p_bucket,p_object_path,object_id,p_project_id,p_owner_user_id,p_sha256,p_byte_size)
    on conflict(bucket,object_path) do nothing;
end; $$;
revoke all on function public.morpheuswire_record_verified_staged_asset(text,uuid,text,text,text,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_record_verified_staged_asset(text,uuid,text,text,text,bigint) to service_role;

-- Reviewed registrations are installed by a separately reviewed integration.
-- The caller cannot choose which gate a changed fact invalidates.
create table public.morpheuswire_human_edit_policy (
  path_pattern text primary key check (left(path_pattern,1)='^' and right(path_pattern,1)='$'),
  asset_kind text not null,
  storage_bucket text not null,
  gate text not null check (gate in ('skeleton','pre_assets','references','script','timeline','video'))
);
alter table public.morpheuswire_human_edit_policy enable row level security;
revoke all on public.morpheuswire_human_edit_policy from public,anon,authenticated,service_role;
grant select on public.morpheuswire_human_edit_policy to service_role;
create policy human_edit_policy_read on public.morpheuswire_human_edit_policy for select to service_role using(true);

-- One project command identity namespace. Human and compiler receipts extend
-- the existing immutable journal rather than creating a parallel command truth.
alter table public.morpheuswire_checkpoint_commands drop constraint morpheuswire_checkpoint_commands_action_check;
alter table public.morpheuswire_checkpoint_commands
  add constraint morpheuswire_checkpoint_commands_action_check check(action in ('approve','revoke','human_edit','compiler_publish')),
  add column payload_sha256 text check(payload_sha256 is null or payload_sha256~'^[a-f0-9]{64}$');

-- Eligibility withdrawal is appended; historical publication proof rows retain
-- their exact producer, source, output and checker identities forever.
create table public.morpheuswire_checkpoint_publication_invalidations (
  project_id text not null,
  publication_id uuid primary key references public.morpheuswire_checkpoint_publications(id),
  command_id uuid not null,
  created_at timestamptz not null default clock_timestamp(),
  foreign key(project_id,command_id) references public.morpheuswire_checkpoint_commands(project_id,command_id) deferrable initially deferred
);
alter table public.morpheuswire_checkpoint_publication_invalidations enable row level security;
revoke all on public.morpheuswire_checkpoint_publication_invalidations from public,anon,authenticated,service_role;
grant select on public.morpheuswire_checkpoint_publication_invalidations to service_role;
create policy checkpoint_invalidation_read on public.morpheuswire_checkpoint_publication_invalidations for select to service_role using(true);

-- This trigger is intentionally INVOKER. A service caller cannot spoof the
-- function owner's current_user by setting a transaction-local marker.
create function public.morpheuswire_guard_reviewed_asset_pointer()
returns trigger language plpgsql set search_path=public,pg_temp as $$
declare pid text; path text; guarded boolean;
begin
  if tg_op='UPDATE' and new.project_id is distinct from old.project_id then
    raise exception 'human_edit_project_identity_immutable' using errcode='23514';
  end if;
  if tg_op='UPDATE' and new is not distinct from old then return new; end if;
  pid:=case when tg_op='DELETE' then old.project_id else new.project_id end;
  path:=case when tg_op='DELETE' then old.logical_path else new.logical_path end;
  guarded:=exists(select 1 from public.morpheuswire_human_edit_policy p where path~p.path_pattern)
    or exists(select 1 from public.morpheuswire_checkpoint_publication_policy p,
      unnest(p.reviewed_paths) x where path=replace(x,'{project_id}',pid))
    or exists(select 1 from public.morpheuswire_checkpoint_publications p,
      jsonb_array_elements(p.review_assets) x where p.project_id=pid and x->>'logicalPath'=path)
    or (path like 'source_files/%' and exists(select 1 from public.morpheuswire_storyatom_launch_intents where project_id=pid));
  if tg_op='UPDATE' and old.logical_path is distinct from new.logical_path then
    raise exception 'human_edit_logical_identity_immutable' using errcode='23514';
  end if;
  if guarded and (current_user <> pg_get_userbyid((select proowner from pg_proc
      where oid='public.morpheuswire_publish_human_edit(text,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb)'::regprocedure))
      or current_setting('morpheuswire.atomic_pointer_writer',true) is distinct from 'on') then
    raise exception 'human_edit_atomic_publication_required' using errcode='42501';
  end if;
  if tg_op='DELETE' then return old; end if;
  return new;
end; $$;

-- Internal bounded index writer. Prior identities include a null for a new
-- logical path; deletion has next=null. No cache or local graph is authority.
create function public.morpheuswire_apply_reviewed_pointer_changes(p_project_id text,p_changes jsonb,p_mode text)
returns integer language plpgsql set search_path=public,pg_temp as $$
declare change jsonb; prior jsonb; staged jsonb; actual jsonb; path text;
  seen text[]:='{}'; policy public.morpheuswire_human_edit_policy%rowtype;
  earliest integer:=7; kind text; object_prefix text;
begin
  if jsonb_typeof(p_changes) is distinct from 'array' or jsonb_array_length(p_changes)=0
    or jsonb_array_length(p_changes)>100 then
    raise exception 'human_edit_changes_invalid' using errcode='23514';
  end if;
  for change in select value from jsonb_array_elements(p_changes) loop
    path:=change->>'logicalPath'; prior:=change->'prior'; staged:=change->'next';
    if coalesce(path,'')='' or path=any(seen) or path like 'source_files/%'
      or path~'(^/|(^|/)\.\.(/|$)|\\)' or not (change ? 'prior' and change ? 'next')
      or (prior='null'::jsonb and staged='null'::jsonb) then
      raise exception 'human_edit_identity_invalid' using errcode='23514';
    end if;
    seen:=array_append(seen,path);
    select jsonb_build_object('logicalPath',a.logical_path,'assetId',a.id,'bucket',a.storage_bucket,
      'objectPath',a.storage_object_path,'sha256',a.checksum_sha256,'byteSize',a.byte_size)
      into actual from public.morpheuswire_project_assets a
      where a.project_id=p_project_id and a.logical_path=path for update;
    if coalesce(actual,'null'::jsonb) is distinct from prior then
      raise exception 'human_edit_prior_pointer_stale' using errcode='40001';
    end if;
    if p_mode='human' then
      if (select count(*) from public.morpheuswire_human_edit_policy where path~path_pattern)<>1 then
        raise exception 'human_edit_path_unregistered' using errcode='55000';
      end if;
      select * into policy from public.morpheuswire_human_edit_policy where path~path_pattern;
      earliest:=least(earliest,public.morpheuswire_approval_gate_index(policy.gate));
      kind:=policy.asset_kind;
    elsif p_mode='compiler' then
      kind:=staged->>'assetKind';
    else raise exception 'human_edit_writer_unknown' using errcode='23514';
    end if;
    if staged<>'null'::jsonb then
      object_prefix:=p_project_id||'/.objects/'||p_mode||'/'||coalesce(staged->>'sha256','');
      if jsonb_typeof(staged) is distinct from 'object'
        or staged->>'logicalPath' is distinct from path
        or coalesce(staged->>'sha256','')!~'^[a-f0-9]{64}$'
        or coalesce(staged->>'byteSize','')!~'^[0-9]+$' or (staged->>'byteSize')::bigint<=0
        or coalesce(staged->>'bucket','')='' or staged->>'assetKind' is distinct from kind
        or (p_mode='human' and staged->>'bucket' is distinct from policy.storage_bucket)
        or left(staged->>'objectPath',length(object_prefix)) is distinct from object_prefix
        or substring(staged->>'objectPath' from length(object_prefix)+1)!~'^([.][a-zA-Z0-9]+)?$'
        or coalesce(staged->>'fileName','')='' then
        raise exception 'human_edit_staged_identity_invalid' using errcode='23514';
      end if;
      if not exists(select 1 from storage.objects o join public.morpheuswire_staged_asset_receipts s
          on s.object_id=o.id and s.bucket=o.bucket_id and s.object_path=o.name
        where o.bucket_id=staged->>'bucket' and o.name=staged->>'objectPath'
          and s.project_id=p_project_id and s.sha256=staged->>'sha256' and s.byte_size::text=staged->>'byteSize'
          and o.metadata->>'size'=staged->>'byteSize') then
        raise exception 'human_edit_staged_object_missing' using errcode='55000';
      end if;
      if actual is not null and staged ? 'assetId' and staged->>'assetId' is distinct from actual->>'assetId' then
        raise exception 'human_edit_asset_identity_immutable' using errcode='23514'; end if;
      insert into public.morpheuswire_project_assets
        (id,project_id,logical_path,storage_bucket,storage_object_path,asset_kind,file_name,content_type,
          byte_size,checksum_sha256,metadata)
        values(coalesce((actual->>'assetId')::uuid,(staged->>'assetId')::uuid,gen_random_uuid()),p_project_id,path,staged->>'bucket',staged->>'objectPath',kind,
          staged->>'fileName',staged->>'contentType',(staged->>'byteSize')::bigint,
          staged->>'sha256',coalesce(staged->'metadata','{}'::jsonb))
        on conflict(project_id,logical_path) do update set storage_bucket=excluded.storage_bucket,
          storage_object_path=excluded.storage_object_path,asset_kind=excluded.asset_kind,
          file_name=excluded.file_name,content_type=excluded.content_type,byte_size=excluded.byte_size,
          checksum_sha256=excluded.checksum_sha256,metadata=excluded.metadata,updated_at=clock_timestamp();
    else
      delete from public.morpheuswire_project_assets where project_id=p_project_id and logical_path=path;
    end if;
  end loop;
  return earliest;
end; $$;
revoke all on function public.morpheuswire_apply_reviewed_pointer_changes(text,jsonb,text)
  from public,anon,authenticated,service_role;

create function public.morpheuswire_reviewed_pointer_snapshot(p_project_id text,p_changes jsonb)
returns jsonb language sql stable set search_path=public,pg_temp as $$
  select jsonb_agg(jsonb_build_object('logicalPath',c->>'logicalPath','pointer',
      (select jsonb_build_object('logicalPath',a.logical_path,'assetId',a.id,'bucket',a.storage_bucket,
        'objectPath',a.storage_object_path,'sha256',a.checksum_sha256,'byteSize',a.byte_size)
        from public.morpheuswire_project_assets a where a.project_id=p_project_id and a.logical_path=c->>'logicalPath')) order by position)
    from jsonb_array_elements(p_changes) with ordinality x(c,position)
$$;
revoke all on function public.morpheuswire_reviewed_pointer_snapshot(text,jsonb) from public,anon,authenticated,service_role;

create function public.morpheuswire_publish_human_edit(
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
    or not exists(select 1 from public.morpheuswire_checkpoint_publication_policy q where q.gate=proof.gate
      and q.checker_kind=proof.checker->>'kind' and
        array(select a->>'logicalPath' from jsonb_array_elements(proof.review_assets) a order by a->>'logicalPath')=
        array(select replace(path,'{project_id}',p_project_id) from unnest(q.reviewed_paths) path order by replace(path,'{project_id}',p_project_id)))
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
revoke all on function public.morpheuswire_publish_human_edit(text,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_publish_human_edit(text,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb) to service_role;

create trigger reviewed_asset_pointer_guard before insert or update or delete on public.morpheuswire_project_assets
  for each row execute function public.morpheuswire_guard_reviewed_asset_pointer();

-- An immutable obsolete proof cannot be approved again after pointer deletion
-- or byte-identical re-upload. This validates the actual binding mutation.
create function public.morpheuswire_guard_human_invalidated_binding()
returns trigger language plpgsql set search_path=public,pg_temp as $$
begin
  if not exists(select 1 from public.morpheuswire_checkpoint_commands c
      join public.morpheuswire_checkpoint_publications p on p.id=(c.evidence->>'publication_id')::uuid
      where c.project_id=new.project_id and c.command_id=new.command_id
        and p.project_id=new.project_id and p.gate=new.gate
        and not exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations where publication_id=p.id)) then
    raise exception 'human_edit_publication_invalidated' using errcode='40001';
  end if;
  return new;
end; $$;
create trigger human_invalidated_binding_guard before insert or update on public.morpheuswire_checkpoint_bindings
  for each row execute function public.morpheuswire_guard_human_invalidated_binding();

create function public.morpheuswire_complete_checkpoint_pointer_publication(
  p_command_id uuid,p_transition jsonb,p_publication jsonb,p_expected_source_assets jsonb,p_expected_source_context jsonb,p_changes jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare proof jsonb; v_project_id text:=p_publication->>'p_project_id'; payload jsonb;
  owner_id uuid:=(p_publication->>'p_owner_user_id')::uuid; receipt public.morpheuswire_checkpoint_commands%rowtype;
begin
  if current_setting('role',true)<>'service_role' then raise exception 'approval_service_role_required' using errcode='42501'; end if;
  if p_command_id is null then raise exception 'human_edit_command_invalid' using errcode='23514'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(v_project_id,0)) then raise exception 'approval_authority_busy' using errcode='40001'; end if;
  if not exists(select 1 from public.user_projects where id=v_project_id and owner_user_id=owner_id) then raise exception 'approval_owner_or_project_mismatch' using errcode='42501'; end if;
  payload:=jsonb_build_object('mode','compiler','transition',p_transition,'publication',p_publication,
    'source_assets',p_expected_source_assets,'source_context',p_expected_source_context,'changes',p_changes);
  select * into receipt from public.morpheuswire_checkpoint_commands c where c.project_id=v_project_id and c.command_id=p_command_id;
  if found then
    if receipt.action<>'compiler_publish' or receipt.evidence is distinct from payload then raise exception 'human_edit_command_identity_conflict' using errcode='23514'; end if;
    return receipt.result||jsonb_build_object('replayed',true,'pointersCurrent',receipt.result->'publishedPointers'=public.morpheuswire_reviewed_pointer_snapshot(v_project_id,p_changes));
  end if;
  perform public.morpheuswire_checkpoint_assert_source(v_project_id,(p_publication->>'p_owner_user_id')::uuid,p_expected_source_assets,p_expected_source_context);
  if exists(select 1 from jsonb_array_elements(p_changes) c where not exists(
    select 1 from jsonb_array_elements(p_publication->'p_artifacts') a where a->>'logicalPath'=c->>'logicalPath'
      and a->>'bucket'=c#>>'{next,bucket}' and a->>'objectPath'=c#>>'{next,objectPath}'
      and a->>'sha256'=c#>>'{next,sha256}' and a->>'byteSize'=c#>>'{next,byteSize}')) then
    raise exception 'human_edit_compiler_artifact_unregistered' using errcode='23514';
  end if;
  perform set_config('morpheuswire.atomic_pointer_writer','on',true);
  perform public.morpheuswire_apply_reviewed_pointer_changes(v_project_id,p_changes,'compiler');
  proof:=public.morpheuswire_complete_checkpoint_publication(p_transition,p_publication);
  proof:=proof||jsonb_build_object('pointersCurrent',true,'publishedPointers',public.morpheuswire_reviewed_pointer_snapshot(v_project_id,p_changes));
  insert into public.morpheuswire_checkpoint_commands(project_id,command_id,actor_user_id,action,gate,expected_revision,evidence,payload_sha256,result)
    values(v_project_id,p_command_id,owner_id,'compiler_publish',proof->>'gate',
      (select approval_revision from public.user_projects where id=v_project_id),payload,encode(sha256(convert_to(payload::text,'UTF8')),'hex'),proof);
  perform set_config('morpheuswire.atomic_pointer_writer','off',true);
  return proof;
end; $$;
revoke all on function public.morpheuswire_complete_checkpoint_pointer_publication(uuid,jsonb,jsonb,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_complete_checkpoint_pointer_publication(uuid,jsonb,jsonb,jsonb,jsonb,jsonb) to service_role;

create function public.morpheuswire_human_edit_snapshot(p_project_id text,p_owner_user_id uuid)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare project public.user_projects%rowtype; proofs jsonb; native_run jsonb;
begin
  if current_setting('role',true)<>'service_role' then raise exception 'approval_service_role_required' using errcode='42501'; end if;
  if not pg_try_advisory_xact_lock(hashtextextended(p_project_id,0)) then raise exception 'approval_authority_busy' using errcode='40001'; end if;
  select * into project from public.user_projects where id=p_project_id for share;
  if not found or project.owner_user_id is distinct from p_owner_user_id then raise exception 'approval_owner_or_project_mismatch' using errcode='42501'; end if;
  select coalesce(jsonb_agg(jsonb_build_object('publicationId',p.id,'gate',p.gate,'inputRevision',p.input_revision,
      'outputRevision',p.output_revision,'reviewAssets',p.review_assets)
      order by public.morpheuswire_approval_gate_index(p.gate)),'[]'::jsonb) into proofs
    from (select distinct on (gate) * from public.morpheuswire_checkpoint_publications p
      where project_id=p_project_id and not exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations where publication_id=p.id)
      order by gate,published_at desc,id desc) p;
  if (select count(*) from public.morpheuswire_production_runs where project_id=p_project_id and status<>'closed')>1 then
    raise exception 'human_edit_native_run_ambiguous' using errcode='55000'; end if;
  select jsonb_build_object('runId',r.run_id,'version',r.version,'revisionStamp',b.revision_stamp) into native_run
    from public.morpheuswire_production_runs r join public.morpheuswire_production_budgets b on b.id=r.run_id
    where r.project_id=p_project_id and r.status<>'closed';
  return jsonb_build_object('approvalRevision',project.approval_revision,'publications',proofs,
    'nativeRun',coalesce(native_run,'null'::jsonb),
    'sourceAssets',public.morpheuswire_approval_source_assets(p_project_id),
    'sourceContext',public.morpheuswire_approval_source_context(p_project_id));
end; $$;
revoke all on function public.morpheuswire_human_edit_snapshot(text,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_human_edit_snapshot(text,uuid) to service_role;

-- Frozen CAS read projection with only append-only eligibility filtering.
create or replace function public.morpheuswire_checkpoint_review(p_project_id text,p_actor_user_id uuid)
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
        and not exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations v where v.publication_id=p.id)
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
        'evidence',null,'reconciliationNeeded',case when exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations v join public.morpheuswire_checkpoint_publications hp on hp.id=v.publication_id where hp.project_id=p_project_id and hp.gate=gates[i]) then 'human_edit_revalidation_required' else 'checkpoint_publication_missing' end));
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
commit;
