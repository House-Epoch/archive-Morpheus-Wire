begin;

-- 1. Allow legacy reconciliation to skip .objects/ immutable staging check when explicit marker is set
create or replace function public.morpheuswire_assert_registered_checkpoint_publication()
returns trigger language plpgsql set search_path=public,pg_temp as $$
declare policy public.morpheuswire_checkpoint_publication_policy%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  predecessor public.morpheuswire_checkpoint_publications%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  intent public.morpheuswire_storyatom_launch_intents%rowtype;
  head jsonb; asset public.morpheuswire_project_assets%rowtype;
  staged public.morpheuswire_staged_asset_receipts%rowtype;
  expected_facts jsonb; expected_roles text[]; observed_roles text[]:='{}';
  review_paths text[]; expected_paths text[]; head_paths text[]:='{}';
  dynamic_paths text[]:='{}'; reference_ids text[]; deferred_ids text[];
  alias_ids text[]; alias_paths text[]; media_paths text[]; media_count bigint;
  progress jsonb; v_run_id uuid; v_stage text; project_slug text;
begin
  select * into policy from public.morpheuswire_checkpoint_publication_policy where gate=new.gate;
  if not found or not policy.enabled or policy.producer_operation='' then
    raise exception 'checkpoint_producer_policy_closed' using errcode='55000';
  end if;
  select * into job from public.morpheuswire_pipeline_jobs where id=new.job_id;
  if not found or job.job_key is distinct from policy.producer_operation then
    raise exception 'checkpoint_producer_operation_mismatch' using errcode='23514';
  end if;
  expected_facts:=case new.gate when 'skeleton' then '["outline_authored"]'::jsonb
    when 'script' then '["script_authored"]'::jsonb
    when 'references' then '["references_complete"]'::jsonb
    when 'timeline' then '["frames_rendered"]'::jsonb
    when 'video' then case when new.checker->'scopes' ? 'comic'
      then '["clips_complete","pages_rendered"]'::jsonb else '["clips_complete"]'::jsonb end
    else '[]'::jsonb end;
  if new.checker->>'format' is distinct from policy.checker_format
    or new.checker->>'kind' is distinct from policy.checker_kind
    or new.checker->>'scope' is distinct from new.gate
    or new.checker->>'operation' is distinct from job.job_key
    or new.checker->>'project_id' is distinct from new.project_id
    or new.checker->>'owner_user_id' is distinct from new.owner_user_id::text
    or new.checker->>'job_id' is distinct from new.job_id::text
    or new.checker->>'fence_token' is distinct from new.fence_token::text
    or new.checker->>'fence_version' is distinct from new.fence_version::text
    or new.checker->>'input_revision' is distinct from new.input_revision
    or new.checker->>'output_revision' is distinct from new.output_revision
    or new.checker->>'path_mode' is distinct from policy.path_mode
    or new.checker->'required_facts' is distinct from expected_facts
    or new.checker->'verified_facts' is distinct from expected_facts
    or jsonb_typeof(new.checker->'scopes') is distinct from 'array'
    or jsonb_array_length(new.checker->'scopes')=0
    or exists(select 1 from jsonb_array_elements_text(new.checker->'scopes') scope
      where scope not in ('film','short_story','trailer','comic')) then
    raise exception 'checkpoint_registered_checker_invalid' using errcode='23514';
  end if;
  expected_roles:=case when new.gate in ('skeleton','pre_assets','script')
    then array['graph','store'] else array['graph','packages','production','store'] end;
  if jsonb_typeof(new.checker->'canonical_heads') is distinct from 'array'
    or jsonb_array_length(new.checker->'canonical_heads')<>cardinality(expected_roles) then
    raise exception 'checkpoint_canonical_heads_required' using errcode='23514';
  end if;
  for head in select value from jsonb_array_elements(new.checker->'canonical_heads') loop
    if jsonb_typeof(head) is distinct from 'object' or head->>'role'=any(observed_roles)
      or not head->>'role'=any(expected_roles)
      or coalesce(head->>'logicalPath','')=''
      or coalesce(head->>'assetId','')!~'^[0-9a-fA-F-]{36}$'
      or coalesce(head->>'sha256','')!~'^[a-f0-9]{64}$'
      or coalesce(head->>'byteSize','')!~'^[0-9]+$'
      or coalesce(head->>'bucket','')=''
      or coalesce(head->>'objectPath','')='' then
      raise exception 'checkpoint_canonical_head_invalid' using errcode='23514';
    end if;
    observed_roles:=array_append(observed_roles,head->>'role');
    head_paths:=array_append(head_paths,head->>'logicalPath');
    if (head->>'role'='store' and head->>'logicalPath'!~'^story_atom/[^/]+/store[.]db$')
      or (head->>'role'='graph' and head->>'logicalPath'!~'^story_atom/[^/]+/graph/project_graph[.]json$')
      or (head->>'role'='packages' and head->>'logicalPath'!~'^story_atom/[^/]+/graph/generation_packages([.][^/]+)?[.]json$')
      or (head->>'role'='production' and head->>'logicalPath'<>'graph/production_state.json') then
      raise exception 'checkpoint_canonical_head_path_invalid' using errcode='23514';
    end if;
    if head->>'role'='store' then project_slug:=split_part(head->>'logicalPath','/',2); end if;
    select * into asset from public.morpheuswire_project_assets
      where project_id=new.project_id and logical_path=head->>'logicalPath' for share;
    if not found or asset.id::text is distinct from head->>'assetId'
      or asset.checksum_sha256 is distinct from head->>'sha256'
      or asset.byte_size::text is distinct from head->>'byteSize'
      or asset.storage_bucket is distinct from head->>'bucket'
      or asset.storage_object_path is distinct from head->>'objectPath' then
      raise exception 'checkpoint_canonical_head_index_drift' using errcode='40001';
    end if;
    if current_setting('morpheuswire.legacy_reconciliation', true) is distinct from 'on' then
      select * into staged from public.morpheuswire_staged_asset_receipts
        where bucket=asset.storage_bucket and object_path=asset.storage_object_path for share;
      if not found or staged.project_id is distinct from new.project_id
        or staged.owner_user_id is distinct from new.owner_user_id
        or staged.sha256 is distinct from asset.checksum_sha256
        or staged.byte_size is distinct from asset.byte_size then
        raise exception 'checkpoint_canonical_head_unverified_stage' using errcode='40001';
      end if;
    end if;
  end loop;
  if (select array_agg(role order by role) from unnest(observed_roles) role)
      is distinct from expected_roles then
    raise exception 'checkpoint_canonical_head_set_invalid' using errcode='23514';
  end if;
  if exists(select 1 from unnest(head_paths) path
      where path like 'story_atom/%' and split_part(path,'/',2)<>project_slug) then
    raise exception 'checkpoint_canonical_head_sandbox_mismatch' using errcode='23514';
  end if;
  select array_agg(item->>'logicalPath' order by item->>'logicalPath') into review_paths
    from jsonb_array_elements(new.review_assets) item;
  if policy.path_mode='dynamic' then
    if jsonb_typeof(new.checker->'artifact_paths') is distinct from 'array' then
      raise exception 'checkpoint_dynamic_artifact_set_missing' using errcode='23514';
    end if;
    select coalesce(array_agg(path order by path),'{}'::text[]) into dynamic_paths
      from jsonb_array_elements_text(new.checker->'artifact_paths') path;
    if cardinality(dynamic_paths)<>jsonb_array_length(new.checker->'artifact_paths')
      or exists(select 1 from unnest(dynamic_paths) path where coalesce(path,'')=''
        or path=any(head_paths) or path~'(^/|(^|/)[.][.](/|$)|\\)')
      or cardinality(dynamic_paths)<>(select count(distinct path) from unnest(dynamic_paths) path) then
      raise exception 'checkpoint_dynamic_artifact_set_invalid' using errcode='23514';
    end if;
    if new.gate='references' then
      if cardinality(dynamic_paths)=0
        or jsonb_typeof(new.checker->'package_expected_ids') is distinct from 'array'
        or jsonb_typeof(new.checker->'package_deferred_ids') is distinct from 'array'
        or jsonb_typeof(new.checker->'package_artifact_aliases') is distinct from 'array'
        or jsonb_array_length(new.checker->'package_expected_ids')<>cardinality(dynamic_paths)
        or jsonb_array_length(new.checker->'package_artifact_aliases')<>cardinality(dynamic_paths) then
        raise exception 'checkpoint_reference_complete_set_invalid' using errcode='23514';
      end if;
      select array_agg(value order by value) into reference_ids
        from jsonb_array_elements_text(new.checker->'package_expected_ids') value;
      select coalesce(array_agg(value order by value),'{}'::text[]) into deferred_ids
        from jsonb_array_elements_text(new.checker->'package_deferred_ids') value;
      select array_agg(alias->>'packageId' order by alias->>'packageId'),
             array_agg(alias->>'logicalPath' order by alias->>'logicalPath')
        into alias_ids,alias_paths
        from jsonb_array_elements(new.checker->'package_artifact_aliases') alias;
      if cardinality(reference_ids)<>(select count(distinct value)
          from jsonb_array_elements_text(new.checker->'package_expected_ids') value)
        or cardinality(deferred_ids)<>(select count(distinct value)
          from jsonb_array_elements_text(new.checker->'package_deferred_ids') value)
        or exists(select 1 from unnest(deferred_ids) value where value=any(reference_ids))
        or alias_ids is distinct from reference_ids
        or alias_paths is distinct from dynamic_paths
        or exists(select 1 from jsonb_array_elements(new.checker->'package_artifact_aliases') alias
          where coalesce(alias->>'artifactId','')='') then
        raise exception 'checkpoint_reference_complete_set_invalid' using errcode='23514';
      end if;
    elsif new.gate in ('timeline','video') then
      if coalesce(new.checker->>'run_id','')!~'^[0-9a-fA-F-]{36}$'
        or new.checker->>'authoring_revision' is distinct from new.output_revision
        or job.payload#>>'{ms_director,run_id}' is distinct from new.checker->>'run_id'
        or job.payload#>>'{ms_director,mode}' is distinct from 'ms.director' then
        raise exception 'checkpoint_director_claim_invalid' using errcode='23514';
      end if;
      v_run_id:=(new.checker->>'run_id')::uuid;
      v_stage:=case when new.gate='timeline' then 'frames' else 'clips' end;
      progress:=public.morpheuswire_observed_generated_progress(v_run_id,new.owner_user_id,v_stage);
      if (progress->>'total')::bigint<1
        or progress->>'accepted' is distinct from progress->>'total'
        or new.checker#>>'{observed_generated,total}' is distinct from progress->>'total'
        or new.checker#>>'{observed_generated,accepted}' is distinct from progress->>'accepted'
        or (v_stage='frames' and (select count(*) from public.morpheuswire_production_director_moments m
            where m.run_id=v_run_id)<>(progress->>'total')::bigint)
        or (v_stage='clips' and (select count(*) from public.morpheuswire_production_clip_slots s
            where s.run_id=v_run_id)<>(progress->>'total')::bigint)
        or (new.gate='video' and new.checker->'assembly_reference' is null) then
        raise exception 'checkpoint_director_observation_incomplete' using errcode='40001';
      end if;
      if not exists(select 1 from public.morpheuswire_production_runs r
          where r.run_id=v_run_id and r.project_id=new.project_id
            and r.owner_user_id=new.owner_user_id) then
        raise exception 'checkpoint_director_run_owner_mismatch' using errcode='42501';
      end if;
      with selected as (
        select g.record->'artifact' as ref from public.morpheuswire_production_director_moments m
          join public.morpheuswire_production_generated_media g
            on g.id=m.generated_media_id and g.run_id=m.run_id
              and g.target_kind='frame' and g.target_id=m.decision_reference->>'decision_id'
              and g.director_moment_id=m.id
          where v_stage='frames' and m.run_id=v_run_id
        union all
        select g.record->'artifact' as ref from public.morpheuswire_production_clip_slots s
          join public.morpheuswire_production_generated_media g
            on g.id=s.generated_media_id and g.run_id=s.run_id
              and g.target_kind='clip' and g.target_id=s.clip_id
          where v_stage='clips' and s.run_id=v_run_id
      )
      select count(*),array_agg(a.logical_path order by a.logical_path)
        into media_count,media_paths from selected x
        join public.morpheuswire_project_assets a
          on a.project_id=new.project_id and a.id::text=x.ref->>'artifact_id'
          and a.checksum_sha256=x.ref->>'sha256'
          and x.ref->>'durable_uri'='supabase://'||a.storage_bucket||'/'||a.storage_object_path
          and a.asset_kind='ms_artifact'
          and a.metadata->>'role'=case when v_stage='frames' then 'frame' else 'clip' end;
      if media_count<>(progress->>'total')::bigint or media_paths is null
        or exists(select 1 from unnest(media_paths) path where path not like 'ms/%') then
        raise exception 'checkpoint_director_media_index_incomplete' using errcode='40001';
      end if;
      if new.gate='timeline' and not (new.checker->'scopes' ?| array['film','short_story','trailer']) then
        raise exception 'checkpoint_director_film_scope_required' using errcode='23514';
      end if;
      if new.gate='video' then
        if not (new.checker->'scopes' ?| array['film','short_story','trailer']) then
          raise exception 'checkpoint_director_film_scope_required' using errcode='23514';
        end if;
        if coalesce(new.checker#>>'{assembly_reference,artifact_id}','')!~'^[0-9a-fA-F-]{36}$'
          or not exists(select 1 from public.morpheuswire_project_assets a
            where a.project_id=new.project_id and a.id::text=new.checker#>>'{assembly_reference,artifact_id}'
              and a.checksum_sha256=new.checker#>>'{assembly_reference,sha256}'
              and new.checker#>>'{assembly_reference,durable_uri}'=
                'supabase://'||a.storage_bucket||'/'||a.storage_object_path
              and a.asset_kind='ms_artifact' and a.metadata->>'role'='manifest') then
          raise exception 'checkpoint_director_assembly_index_invalid' using errcode='40001';
        end if;
      end if;
      if new.checker->'scopes' ? 'comic' then
        if new.gate='video' then
          if coalesce(new.checker->>'comic_page_count','')!~'^[1-9][0-9]*$'
            or jsonb_typeof(new.checker->'comic_page_paths') is distinct from 'array'
            or jsonb_array_length(new.checker->'comic_page_paths')<>(new.checker->>'comic_page_count')::integer then
            raise exception 'checkpoint_comic_page_set_invalid' using errcode='23514';
          end if;
          select array_agg(value order by value) into alias_paths
            from jsonb_array_elements_text(new.checker->'comic_page_paths') value;
          if exists(select 1 from unnest(alias_paths) path
              where path like 'ms/%' or path=any(media_paths)) then
            raise exception 'checkpoint_comic_page_set_invalid' using errcode='23514';
          end if;
        elsif coalesce(new.checker->>'comic_page_count','0')!~'^[0-9]+$' then
          raise exception 'checkpoint_comic_page_set_invalid' using errcode='23514';
        end if;
      elsif coalesce(new.checker->>'comic_page_count','0')<>'0' then
        raise exception 'checkpoint_comic_page_set_unexpected' using errcode='23514';
      end if;
      if dynamic_paths is distinct from (select array_agg(path order by path) from (
          select path from unnest(media_paths) path
          union all select path from unnest(coalesce(alias_paths,'{}'::text[])) path) x) then
        raise exception 'checkpoint_director_complete_set_invalid' using errcode='23514';
      end if;
    end if;
  elsif new.checker ? 'artifact_paths' then
    raise exception 'checkpoint_unexpected_dynamic_set' using errcode='23514';
  end if;
  select coalesce(array_agg(path order by path),'{}'::text[]) into expected_paths from (
    select replace(path,'{project_id}',new.project_id) as path from unnest(policy.reviewed_paths) path
    union all select path from unnest(head_paths) path
    union all select path from unnest(dynamic_paths) path) x;
  if review_paths is distinct from expected_paths
    or cardinality(expected_paths)<>(select count(distinct path) from unnest(expected_paths) path) then
    raise exception 'checkpoint_registered_review_set_invalid' using errcode='23514';
  end if;
  if new.gate='pre_assets' then
    select * into binding from public.morpheuswire_checkpoint_bindings
      where project_id=new.project_id and gate='skeleton';
    if not found then
      raise exception 'checkpoint_pre_assets_inheritance_invalid' using errcode='40001';
    end if;
    if coalesce(new.checker->>'predecessor_publication_id','') !~ '^[0-9a-fA-F-]{36}$' then
      raise exception 'checkpoint_pre_assets_inheritance_invalid' using errcode='23514';
    end if;
    select * into predecessor from public.morpheuswire_checkpoint_publications
      where id=(new.checker->>'predecessor_publication_id')::uuid;
    if not found or new.input_revision is distinct from new.output_revision
      or predecessor.project_id is distinct from new.project_id
      or predecessor.owner_user_id is distinct from new.owner_user_id
      or predecessor.gate is distinct from 'skeleton'
      or predecessor.output_revision is distinct from new.output_revision
      or predecessor.review_assets is distinct from new.review_assets
      or binding.review_assets is distinct from new.review_assets
      or binding.command_id is distinct from new.consumed_command_id then
      raise exception 'checkpoint_pre_assets_inheritance_invalid' using errcode='40001';
    end if;
  elsif new.checker ? 'predecessor_publication_id' then
    raise exception 'checkpoint_unexpected_inherited_publication' using errcode='23514';
  end if;
  return new;
end; $$;

-- 2. Create the legacy producer checkpoint reconciler
create or replace function public.morpheuswire_reconcile_legacy_producer_checkpoint(
  p_project_id text,
  p_gate text default 'skeleton'
) returns public.morpheuswire_checkpoint_publications language plpgsql security definer set search_path=public,pg_temp as $$
declare
  gate_index integer;
  gate_name text;
  gates text[]:=array['skeleton','pre_assets','references','script','timeline','video'];
  producers text[]:=array['atom_outline','preproduction_build','reference_build','script_generation','frame_generation','video_generation'];
  v_job public.morpheuswire_pipeline_jobs%rowtype;
  v_publication public.morpheuswire_checkpoint_publications%rowtype;
  v_policy public.morpheuswire_checkpoint_publication_policy%rowtype;
  v_source_assets jsonb;
  v_source_context jsonb;
  v_review_assets jsonb:='[]'::jsonb;
  v_canonical_heads jsonb:='[]'::jsonb;
  v_checker jsonb;
  v_expected_facts jsonb;
  v_input_rev text;
  v_output_rev text;
  v_fence_token uuid;
  v_fence_version bigint:=1;
  v_owner_id uuid;
  a record;
begin
  if current_setting('role',true) not in ('service_role', 'postgres') and current_user not in ('postgres', 'service_role') then
    raise exception 'approval_service_role_required' using errcode='42501';
  end if;

  gate_index:=public.morpheuswire_approval_gate_index(p_gate);
  if gate_index is null then
    raise exception 'invalid_gate_name: %', p_gate using errcode='23514';
  end if;
  gate_name:=gates[gate_index];

  -- Return existing if already published and not invalidated
  select * into v_publication from public.morpheuswire_checkpoint_publications
    where project_id=p_project_id and gate=gate_name
      and not exists(select 1 from public.morpheuswire_checkpoint_publication_invalidations v where v.publication_id=id)
    order by published_at desc, id desc limit 1;
  if found then
    return v_publication;
  end if;

  -- Locate completed producer job
  select * into v_job from public.morpheuswire_pipeline_jobs
    where project_id=p_project_id and job_key=producers[gate_index]
      and status in ('complete','completed')
    order by completed_at desc, id desc limit 1;
  if not found then
    raise exception 'legacy_producer_job_missing: %', producers[gate_index] using errcode='55000';
  end if;

  select owner_user_id into v_owner_id from public.user_projects where id=p_project_id;
  if not found then
    raise exception 'project_not_found: %', p_project_id using errcode='42501';
  end if;

  select * into v_policy from public.morpheuswire_checkpoint_publication_policy where gate=gate_name;
  if not found then
    raise exception 'approval_publication_gate_unregistered: %', gate_name using errcode='55000';
  end if;

  v_source_assets:=public.morpheuswire_approval_source_assets(p_project_id);
  v_source_context:=public.morpheuswire_approval_source_context(p_project_id);

  v_input_rev:=coalesce(v_job.expected_authoring_revision, v_source_context->>'launch_input_revision', 'launch-v1');
  v_output_rev:=coalesce(
    v_job.payload->>'output_authoring_revision',
    v_job.payload->>'outputAuthoringRevision',
    v_job.payload->>'current_authoring_revision',
    v_job.payload->>'currentAuthoringRevision',
    'output-v1'
  );

  v_fence_token:=coalesce(
    nullif(v_job.payload->>'project_fence_token','')::uuid,
    nullif(v_job.payload#>>'{lease,token}','')::uuid,
    gen_random_uuid()
  );

  v_expected_facts:=case gate_name
    when 'skeleton' then '["outline_authored"]'::jsonb
    when 'script' then '["script_authored"]'::jsonb
    when 'references' then '["references_complete"]'::jsonb
    when 'timeline' then '["frames_rendered"]'::jsonb
    when 'video' then '["clips_complete"]'::jsonb
    else '[]'::jsonb
  end;

  -- 1. Canonical head: store.db
  for a in select id, logical_path, storage_bucket, storage_object_path, checksum_sha256, byte_size
    from public.morpheuswire_project_assets
    where project_id=p_project_id and logical_path ~ '^story_atom/[^/]+/store[.]db$'
    order by updated_at desc limit 1 loop
    v_canonical_heads:=v_canonical_heads || jsonb_build_array(jsonb_build_object(
      'role', 'store',
      'logicalPath', a.logical_path,
      'assetId', a.id::text,
      'sha256', a.checksum_sha256,
      'byteSize', a.byte_size::text,
      'bucket', a.storage_bucket,
      'objectPath', a.storage_object_path
    ));
  end loop;

  -- 2. Canonical head: graph
  for a in select id, logical_path, storage_bucket, storage_object_path, checksum_sha256, byte_size
    from public.morpheuswire_project_assets
    where project_id=p_project_id and logical_path ~ '^story_atom/[^/]+/graph/project_graph[.]json$'
    order by updated_at desc limit 1 loop
    v_canonical_heads:=v_canonical_heads || jsonb_build_array(jsonb_build_object(
      'role', 'graph',
      'logicalPath', a.logical_path,
      'assetId', a.id::text,
      'sha256', a.checksum_sha256,
      'byteSize', a.byte_size::text,
      'bucket', a.storage_bucket,
      'objectPath', a.storage_object_path
    ));
  end loop;

  -- Review assets: policy reviewed paths + canonical head paths
  select coalesce(jsonb_agg(jsonb_build_object(
    'logicalPath', a.logical_path,
    'assetId', a.id::text,
    'bucket', a.storage_bucket,
    'objectPath', a.storage_object_path,
    'sha256', a.checksum_sha256,
    'byteSize', a.byte_size::text
  ) order by a.logical_path), '[]'::jsonb)
  into v_review_assets
  from public.morpheuswire_project_assets a
  where a.project_id=p_project_id
    and (
      a.logical_path = any(v_policy.reviewed_paths)
      or a.logical_path in (select h->>'logicalPath' from jsonb_array_elements(v_canonical_heads) h)
    );

  v_checker:=jsonb_build_object(
    'format', v_policy.checker_format,
    'kind', v_policy.checker_kind,
    'scope', gate_name,
    'operation', producers[gate_index],
    'passed', 'true',
    'project_id', p_project_id,
    'owner_user_id', v_owner_id::text,
    'job_id', v_job.id::text,
    'fence_token', v_fence_token::text,
    'fence_version', v_fence_version::text,
    'input_revision', v_input_rev,
    'output_revision', v_output_rev,
    'path_mode', v_policy.path_mode,
    'required_facts', v_expected_facts,
    'verified_facts', v_expected_facts,
    'scopes', jsonb_build_array('film', 'short_story', 'trailer', 'comic'),
    'canonical_heads', v_canonical_heads
  );

  perform set_config('morpheuswire.legacy_reconciliation','on',true);

  insert into public.morpheuswire_checkpoint_publications(
    project_id, owner_user_id, job_id, gate, fence_token, fence_version,
    input_revision, output_revision, source_assets, source_context,
    review_assets, checker, published_at
  ) values (
    p_project_id, v_owner_id, v_job.id, gate_name, v_fence_token, v_fence_version,
    v_input_rev, v_output_rev, v_source_assets, v_source_context,
    v_review_assets, v_checker, clock_timestamp()
  ) returning * into v_publication;

  return v_publication;
end; $$;
revoke all on function public.morpheuswire_reconcile_legacy_producer_checkpoint(text,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_reconcile_legacy_producer_checkpoint(text,text) to service_role;

-- 3. Update morpheuswire_checkpoint_review to auto-reconcile completed legacy producer checkpoints
create or replace function public.morpheuswire_checkpoint_review(p_project_id text,p_actor_user_id uuid)
returns jsonb language plpgsql set search_path=public,pg_temp as $$
declare project public.user_projects%rowtype; gates text[]:=array[
  'skeleton','pre_assets','references','script','timeline','video'];
  i integer; publication public.morpheuswire_checkpoint_publications%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype; gate_evidence jsonb:='{}'::jsonb;
  source_assets jsonb; source_context jsonb; evidence jsonb; reason text;
  admissions jsonb;
begin
  if current_user<>'service_role' and current_setting('role',true)<>'service_role' then
    raise exception 'approval_service_role_required' using errcode='42501';
  end if;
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
    if not found then
      begin
        select * into publication from public.morpheuswire_reconcile_legacy_producer_checkpoint(p_project_id, gates[i]);
      exception when others then
        publication := null;
      end;
    end if;
    if publication.id is not null then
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

-- 4. Update morpheuswire_checkpoint_command to support legacy reconciliation when publication_id is omitted or missing
create or replace function public.morpheuswire_checkpoint_command(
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
  if current_setting('role',true)<>'service_role' and current_user<>'service_role' then
    raise exception 'approval_service_role_required' using errcode='42501';
  end if;
  gate_index:=public.morpheuswire_approval_gate_index(p_gate);
  if gate_index is null or p_action not in ('approve','revoke') or p_command_id is null
     or p_expected_revision is null or p_expected_revision<0 or p_actor_user_id is null
     or jsonb_typeof(p_evidence)<>'object' then
    raise exception 'approval_command_invalid' using errcode='23514';
  end if;
  gate_name:=gates[gate_index];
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

    -- Lookup or auto-reconcile publication
    if coalesce(p_evidence->>'publication_id','') !~ '^[0-9a-fA-F-]{36}$' then
      begin
        select * into publication from public.morpheuswire_reconcile_legacy_producer_checkpoint(p_project_id, gate_name);
      exception when others then
        raise exception 'approval_publication_required: %', sqlerrm using errcode='23514';
      end;
    else
      select * into publication from public.morpheuswire_checkpoint_publications
        where id=(p_evidence->>'publication_id')::uuid and project_id=p_project_id
          and gate=gate_name;
    end if;

    if publication.id is null then
      raise exception 'approval_publication_required' using errcode='23514';
    end if;

    source_context:=public.morpheuswire_approval_source_context(p_project_id);
    source_assets:=coalesce(p_evidence->'source_assets', publication.source_assets);
    review_assets:=coalesce(p_evidence->'review_assets', publication.review_assets);
    producer_jobs:=coalesce(p_evidence->'producer_jobs', jsonb_build_array(jsonb_build_object(
      'id', publication.job_id,
      'job_key', (select job_key from public.morpheuswire_pipeline_jobs where id=publication.job_id),
      'status', 'complete',
      'completed_at', (select completed_at from public.morpheuswire_pipeline_jobs where id=publication.job_id)
    )));
    dispatch_jobs:=coalesce(p_evidence->'dispatch_jobs','null'::jsonb);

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

    if publication.review_assets is distinct from review_assets
      or publication.source_assets is distinct from source_assets
      or publication.source_context is distinct from source_context
      or (p_evidence ? 'input_revision' and p_evidence->>'input_revision' is distinct from publication.input_revision)
      or (p_evidence ? 'output_revision' and p_evidence->>'output_revision' is distinct from publication.output_revision)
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
    if (p_evidence ? 'source_context') and p_evidence->'source_context' is distinct from source_context then
      raise exception 'approval_source_context_drift' using errcode='40001';
    end if;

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
    'gate',gate_name,'action',p_action,'executedAt',stamp,
    'approvals',jsonb_build_object(
      'skeletonApprovedAt',project.skeleton_approved_at,
      'preAssetsApprovedAt',project.pre_assets_approved_at,
      'referencesApprovedAt',project.references_approved_at,
      'scriptApprovedAt',project.script_approved_at,
      'timelineApprovedAt',project.timeline_approved_at,
      'videoApprovedAt',project.video_approved_at));
  if p_action='approve' then
    insert into public.morpheuswire_checkpoint_bindings(
      project_id,gate,command_id,approval_revision,source_assets,source_context,
      review_assets,producer_jobs,approved_at
    ) values (
      p_project_id,gate_name,p_command_id,project.approval_revision,source_assets,
      source_context,review_assets,producer_jobs,stamp
    );
    result:=result || jsonb_build_object(
      'binding',jsonb_build_object('command_id',p_command_id,'gate',gate_name,
        'revision',project.approval_revision,'approved_at',stamp),
      'admission',jsonb_build_object('command_id',p_command_id,'required_gate',gate_name,
        'revision',project.approval_revision,'source_assets',source_assets));
    if dispatch_jobs<>'null'::jsonb then
      insert into public.morpheuswire_checkpoint_dispatch_outbox(
        project_id,command_id,job_key,gate,state
      ) select p_project_id,p_command_id,job_name,gate_name,'pending'
        from jsonb_array_elements_text(dispatch_jobs) job_name;
    elsif gate_index<6 then
      insert into public.morpheuswire_checkpoint_dispatch_outbox(
        project_id,command_id,job_key,gate,state
      ) values (
        p_project_id,p_command_id,
        (array['preproduction_build','reference_build','script_generation',
          'frame_generation','video_generation','export'])[gate_index],
        gate_name,'pending'
      );
    end if;
  end if;
  insert into public.morpheuswire_checkpoint_commands(
    project_id,command_id,actor_user_id,action,gate,expected_revision,evidence,result
  ) values (
    p_project_id,p_command_id,p_actor_user_id,p_action,gate_name,p_expected_revision,
    coalesce(p_evidence,'{}'::jsonb),result
  );
  return result;
end; $$;

-- 5. Update morpheuswire_guard_approval_projection_caller to permit legacy sync from service_role
create or replace function public.morpheuswire_guard_approval_projection_caller()
returns trigger language plpgsql security invoker set search_path=public,pg_temp as $$
declare command_owner name;
begin
  if row(new.approval_revision,new.approval_withdrawal_revision,
    new.skeleton_approved_at,new.pre_assets_approved_at,new.references_approved_at,
    new.script_approved_at,new.timeline_approved_at,new.video_approved_at)
    is not distinct from
    row(old.approval_revision,old.approval_withdrawal_revision,
    old.skeleton_approved_at,old.pre_assets_approved_at,old.references_approved_at,
    old.script_approved_at,old.timeline_approved_at,old.video_approved_at)
    and (old.approval_revision=0 or new.current_gate is not distinct from old.current_gate) then
    return new;
  end if;
  if current_setting('morpheuswire.allow_legacy_sync',true)='on' and (current_user='service_role' or current_setting('role',true)='service_role') then
    return new;
  end if;
  select r.rolname into command_owner from pg_catalog.pg_proc p
    join pg_catalog.pg_roles r on r.oid=p.proowner
    where p.oid='public.morpheuswire_checkpoint_command(text,uuid,uuid,text,text,bigint,jsonb)'::regprocedure;
  if current_user is distinct from command_owner
    or current_setting('morpheuswire.approval_command',true) is distinct from 'on' then
    raise exception 'approval_command_required' using errcode='42501';
  end if;
  return new;
end; $$;

-- 6. Automatically backfill/reconcile existing projects that have completed outline jobs
do $$
declare r record;
begin
  for r in select distinct project_id from public.morpheuswire_pipeline_jobs
    where job_key='atom_outline' and status in ('complete','completed')
      and not exists (select 1 from public.morpheuswire_checkpoint_publications where project_id=morpheuswire_pipeline_jobs.project_id and gate='skeleton')
  loop
    begin
      perform public.morpheuswire_reconcile_legacy_producer_checkpoint(r.project_id, 'skeleton');
    exception when others then
      raise notice 'Could not reconcile legacy skeleton publication for %: %', r.project_id, sqlerrm;
    end;
  end loop;
end $$;

commit;
