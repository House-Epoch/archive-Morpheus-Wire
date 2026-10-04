begin;

-- Typed policy metadata. The earlier publication RPC still enforces an exact
-- fixed path set; dynamic gates intentionally remain unregistered until its
-- indexed-set transaction is installed. No wildcard path can be admitted.
do $$
declare c record;
begin
  for c in select conname from pg_constraint
    where conrelid='public.morpheuswire_checkpoint_publication_policy'::regclass
      and contype='c' and pg_get_constraintdef(oid) like '%cardinality(reviewed_paths)%'
  loop
    execute format('alter table public.morpheuswire_checkpoint_publication_policy drop constraint %I',c.conname);
  end loop;
end $$;

alter table public.morpheuswire_checkpoint_publication_policy
  add column path_mode text not null default 'fixed'
    check (path_mode in ('fixed','inherited','dynamic')),
  add column producer_operation text not null default ''
    check (producer_operation in ('','atom_outline','preproduction_build','reference_build',
      'script_generation','frame_generation','video_generation')),
  add column checker_format text not null default 'morpheuswire.registered_checkpoint_checker/v1',
  add column enabled boolean not null default false;
alter table public.morpheuswire_checkpoint_publication_policy
  add constraint checkpoint_policy_typed_paths check (
    (path_mode in ('fixed','inherited') and cardinality(reviewed_paths)>0)
    or (path_mode='dynamic' and cardinality(reviewed_paths)=0));

-- All six producer operations have explicit typed policy rows. Every row
-- remains disabled at this cutover: canonical Store/graph/package indexed
-- current heads and the terminal worker bridge must be installed together.
insert into public.morpheuswire_checkpoint_publication_policy
  (gate,checker_kind,reviewed_paths,path_mode,producer_operation)
values
  ('skeleton','outline_stage1_v1',array[
    'creative_output/atom_outline.md','creative_output/outline_skeleton.md',
    'bible/bible_cast.json','bible/bible_locations.json',
    'bible/bible_props.json','bible/bible_summary.json'], 'fixed','atom_outline'),
  ('pre_assets','pre_assets_park_v1',array[
    'creative_output/atom_outline.md','creative_output/outline_skeleton.md',
    'bible/bible_cast.json','bible/bible_locations.json',
    'bible/bible_props.json','bible/bible_summary.json'], 'inherited','preproduction_build'),
  ('script','script_stage3_v1',array['creative_output/creative_output.md'],
    'fixed','script_generation'),
  ('references','reference_packages_v1',array[]::text[],
    'dynamic','reference_build'),
  ('timeline','observed_frames_v1',array[]::text[],
    'dynamic','frame_generation'),
  ('video','observed_clips_or_pages_v1',array[]::text[],
    'dynamic','video_generation')
on conflict (gate) do update set
  checker_kind=excluded.checker_kind, reviewed_paths=excluded.reviewed_paths,
  path_mode=excluded.path_mode, producer_operation=excluded.producer_operation,
  checker_format=excluded.checker_format, enabled=false;

-- Preserve the frozen CAS RPC invariants; replace only its static review-set
-- test with the typed registered trigger below.
create or replace function public.morpheuswire_record_checkpoint_publication(
  p_project_id text,p_owner_user_id uuid,p_job_id uuid,p_fence_token uuid,
  p_fence_version bigint,p_gate text,p_input_revision text,p_output_revision text,
  p_artifacts jsonb,p_checker jsonb,p_consumed_command_id uuid
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare job public.morpheuswire_pipeline_jobs%rowtype;
  fence public.morpheuswire_project_execution_fences%rowtype;
  project public.user_projects%rowtype; binding public.morpheuswire_checkpoint_bindings%rowtype;
  intent public.morpheuswire_storyatom_launch_intents%rowtype;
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
  -- The registered before-insert trigger checks the complete typed set,
  -- canonical heads, and indexed immutable staging receipts. All other
  -- owner/claim/source/fence/consumed-authority checks below are unchanged.
  if not publication_policy.enabled then
    raise exception 'checkpoint_producer_policy_closed' using errcode='55000';
  end if;
  if p_checker->>'kind' is distinct from publication_policy.checker_kind then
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
  else
    select * into intent from public.morpheuswire_storyatom_launch_intents
      where id=(job.payload->>'storyatom_launch_intent_id')::uuid
        and project_id=p_project_id and owner_user_id=p_owner_user_id for share;
    if not found then
      raise exception 'approval_initial_launch_lineage_stale' using errcode='40001';
    end if;
    perform public.assert_morpheuswire_storyatom_inputs_fresh(
      p_project_id,p_owner_user_id,intent.source_snapshot,
      intent.confirmed_assets,intent.input_revision);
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

create function public.morpheuswire_assert_registered_checkpoint_publication()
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
    select * into staged from public.morpheuswire_staged_asset_receipts
      where bucket=asset.storage_bucket and object_path=asset.storage_object_path for share;
    if not found or staged.project_id is distinct from new.project_id
      or staged.owner_user_id is distinct from new.owner_user_id
      or staged.sha256 is distinct from asset.checksum_sha256
      or staged.byte_size is distinct from asset.byte_size then
      raise exception 'checkpoint_canonical_head_unverified_stage' using errcode='40001';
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
revoke all on function public.morpheuswire_assert_registered_checkpoint_publication()
  from public,anon,authenticated,service_role;
create trigger checkpoint_registered_publication_guard
  before insert on public.morpheuswire_checkpoint_publications
  for each row execute function public.morpheuswire_assert_registered_checkpoint_publication();

-- Activation marks newly queued jobs, direct running inserts, and
-- queued-to-running claims. Already
-- running legacy jobs retain their historical contract; a marked job cannot
-- lose the marker through a later payload heartbeat or retry transition.
create function public.morpheuswire_mark_registered_checkpoint_job()
returns trigger language plpgsql set search_path=public,pg_temp as $$
declare gate_name text; policy_enabled boolean; claimed_from_queue boolean:=false;
begin
  gate_name:=case new.job_key when 'atom_outline' then 'skeleton'
    when 'preproduction_build' then 'pre_assets' when 'reference_build' then 'references'
    when 'script_generation' then 'script' when 'frame_generation' then 'timeline'
    when 'video_generation' then 'video' else null end;
  if gate_name is null then return new; end if;
  if tg_op='UPDATE' then
    claimed_from_queue:=old.status='queued' and new.status='running';
    if old.payload->>'checkpoint_publication_contract'='v1' then
      new.payload:=jsonb_set(coalesce(new.payload,'{}'::jsonb),
        '{checkpoint_publication_contract}','"v1"'::jsonb,true);
      return new;
    end if;
  end if;
  select enabled into policy_enabled from public.morpheuswire_checkpoint_publication_policy
    where gate=gate_name;
  if policy_enabled and (new.status='queued' or claimed_from_queue
      or (tg_op='INSERT' and new.status='running')) then
    new.payload:=jsonb_set(coalesce(new.payload,'{}'::jsonb),
      '{checkpoint_publication_contract}','"v1"'::jsonb,true);
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_mark_registered_checkpoint_job()
  from public,anon,authenticated,service_role;
create trigger checkpoint_registered_queue_marker before insert or update
  on public.morpheuswire_pipeline_jobs for each row
  execute function public.morpheuswire_mark_registered_checkpoint_job();

create function public.morpheuswire_guard_registered_checkpoint_complete()
returns trigger language plpgsql set search_path=public,pg_temp as $$
declare publication public.morpheuswire_checkpoint_publications%rowtype;
begin
  if new.status in ('complete','completed') and old.status not in ('complete','completed')
    and old.job_key in ('atom_outline','preproduction_build','reference_build',
      'script_generation','frame_generation','video_generation')
    and old.payload->>'checkpoint_publication_contract'='v1' then
    if current_setting('morpheuswire.publication_wrapper',true) is distinct from 'on'
      or coalesce(new.result->>'checkpoint_publication_id','') !~ '^[0-9a-fA-F-]{36}$' then
      raise exception 'checkpoint_registered_terminal_wrapper_required' using errcode='42501';
    end if;
    select * into publication from public.morpheuswire_checkpoint_publications
      where id=(new.result->>'checkpoint_publication_id')::uuid;
    if not found or publication.job_id is distinct from old.id
      or publication.project_id is distinct from old.project_id
      or publication.owner_user_id is distinct from old.owner_user_id
      or publication.fence_token is distinct from old.project_fence_token
      or publication.fence_version is distinct from old.project_fence_version then
      raise exception 'checkpoint_registered_terminal_proof_mismatch' using errcode='40001';
    end if;
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_guard_registered_checkpoint_complete()
  from public,anon,authenticated,service_role;
create trigger checkpoint_registered_terminal_guard before update on public.morpheuswire_pipeline_jobs
  for each row execute function public.morpheuswire_guard_registered_checkpoint_complete();

-- A registered terminal transition is already inside the source/fence/owner
-- transaction that inserted its proof. Publish only the directory listing
-- projection there, from the verified gate. These exact status/progress pairs
-- mirror web.workspace_progress_storyatom.STATUS_PROGRESS for ready gates.
-- Approval stamps/revisions and current_gate remain command-owned.
create function public.morpheuswire_project_registered_checkpoint_listing()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare publication public.morpheuswire_checkpoint_publications%rowtype;
  listing_status text; listing_progress integer;
begin
  if new.status not in ('complete','completed') or old.status in ('complete','completed')
    or old.payload->>'checkpoint_publication_contract' is distinct from 'v1' then
    return null;
  end if;
  if current_setting('morpheuswire.publication_wrapper',true) is distinct from 'on'
    or coalesce(new.result->>'checkpoint_publication_id','') !~ '^[0-9a-fA-F-]{36}$' then
    raise exception 'checkpoint_registered_listing_proof_required' using errcode='42501';
  end if;
  select * into publication from public.morpheuswire_checkpoint_publications
    where id=(new.result->>'checkpoint_publication_id')::uuid;
  if not found or publication.job_id is distinct from old.id
    or publication.project_id is distinct from old.project_id
    or publication.owner_user_id is distinct from old.owner_user_id
    or publication.fence_token is distinct from old.project_fence_token
    or publication.fence_version is distinct from old.project_fence_version then
    raise exception 'checkpoint_registered_listing_proof_mismatch' using errcode='40001';
  end if;
  listing_status:=case publication.gate when 'skeleton' then 'skeleton_review'
    when 'pre_assets' then 'entity_review' when 'references' then 'reference_review'
    when 'script' then 'script_review' when 'timeline' then 'timeline_review'
    when 'video' then 'video_review' else null end;
  listing_progress:=case publication.gate when 'skeleton' then 20
    when 'pre_assets' then 42 when 'references' then 58
    when 'script' then 66 when 'timeline' then 75 when 'video' then 92 else null end;
  if listing_status is null or listing_progress is null then
    raise exception 'checkpoint_registered_listing_gate_invalid' using errcode='23514';
  end if;
  update public.user_projects set status=listing_status,progress=listing_progress
    where id=old.project_id and owner_user_id=old.owner_user_id;
  if not found then
    raise exception 'checkpoint_registered_listing_owner_mismatch' using errcode='42501';
  end if;
  update public.morpheuswire_projects
    set gate_waiting_since=coalesce(gate_waiting_since,clock_timestamp())
    where id=old.project_id and owner_user_id=old.owner_user_id;
  if not found then
    raise exception 'checkpoint_registered_reminder_owner_mismatch' using errcode='42501';
  end if;
  return null;
end; $$;
revoke all on function public.morpheuswire_project_registered_checkpoint_listing()
  from public,anon,authenticated,service_role;
create trigger checkpoint_registered_listing_projection
  after update of status on public.morpheuswire_pipeline_jobs
  for each row execute function public.morpheuswire_project_registered_checkpoint_listing();

-- A child carries only identifiers. The sidecar must ask this service-only
-- validator before every registered /internal/* provider call. Its response
-- is not a transferable path or a new lifecycle fact: the sidecar derives the
-- cold tree from the verified job/fence tuple. Local output revision may move
-- while the child authors; only the admitted input revision is compared here.
create function public.morpheuswire_validate_registered_internal_claim(
  p_job_id uuid,p_project_id text,p_owner_user_id uuid,p_fence_token uuid,
  p_fence_version bigint,p_input_revision text,p_usage_job_id uuid,p_billing_item_id uuid
) returns boolean language plpgsql security definer set search_path=public,pg_temp as $$
declare job public.morpheuswire_pipeline_jobs%rowtype;
  fence public.morpheuswire_project_execution_fences%rowtype;
  project public.user_projects%rowtype;
  binding public.morpheuswire_checkpoint_bindings%rowtype;
  intent public.morpheuswire_storyatom_launch_intents%rowtype;
  usage public.morpheuswire_usage_jobs%rowtype;
  billing public.morpheuswire_media_item_charges%rowtype;
  gate_name text; consumed_gate text; source_assets jsonb; source_context jsonb;
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'registered_claim_service_role_required' using errcode='42501';
  end if;
  if p_job_id is null or p_project_id is null or p_owner_user_id is null
    or p_fence_token is null or p_fence_version is null or p_fence_version<=0
    or nullif(p_input_revision,'') is null or p_usage_job_id is null then return false; end if;
  select * into job from public.morpheuswire_pipeline_jobs where id=p_job_id for share;
  if not found or job.project_id is distinct from p_project_id
    or job.owner_user_id is distinct from p_owner_user_id
    or job.status<>'running' or job.cancel_requested
    or job.project_fence_token is distinct from p_fence_token
    or job.project_fence_version is distinct from p_fence_version
    or job.payload->>'checkpoint_publication_contract' is distinct from 'v1' then
    return false;
  end if;
  gate_name:=case job.job_key when 'atom_outline' then 'skeleton'
    when 'preproduction_build' then 'pre_assets' when 'reference_build' then 'references'
    when 'script_generation' then 'script' when 'frame_generation' then 'timeline'
    when 'video_generation' then 'video' else null end;
  if gate_name is null or not exists(select 1 from public.morpheuswire_checkpoint_publication_policy
    where gate=gate_name and enabled) then return false; end if;
  select * into fence from public.morpheuswire_project_execution_fences
    where project_id=p_project_id for share;
  if not found or fence.status<>'held' or fence.owner_job_id is distinct from p_job_id
    or fence.lease_token is distinct from p_fence_token
    or fence.fence_version is distinct from p_fence_version
    or fence.expires_at<=clock_timestamp() then return false; end if;
  select * into project from public.user_projects where id=p_project_id for share;
  if not found or project.owner_user_id is distinct from p_owner_user_id then return false; end if;
  select * into usage from public.morpheuswire_usage_jobs where id=p_usage_job_id for share;
  if not found or usage.pipeline_job_id is distinct from p_job_id
    or usage.project_id is distinct from p_project_id
    or usage.user_id is distinct from p_owner_user_id
    or usage.status<>'running' then return false; end if;
  if p_billing_item_id is not null then
    select * into billing from public.morpheuswire_media_item_charges
      where id=p_billing_item_id for share;
    if not found or billing.status<>'reserved'
      or billing.usage_job_id is distinct from p_usage_job_id
      or billing.project_id is distinct from p_project_id
      or billing.user_id is distinct from p_owner_user_id
      or billing.pipeline_job_id is null
      or billing.pipeline_job_id not in (p_job_id::text,p_project_id||':'||job.job_key)
      then return false; end if;
  end if;
  source_assets:=public.morpheuswire_approval_source_assets(p_project_id);
  source_context:=public.morpheuswire_approval_source_context(p_project_id);
  if source_assets='[]'::jsonb or source_assets is distinct from
    public.morpheuswire_approval_launch_source_assets(p_project_id) then return false; end if;
  if gate_name='skeleton' then
    if job.payload->>'storyatom_launch_intent_id' is distinct from source_context->>'launch_intent_id'
      or p_input_revision is distinct from source_context->>'launch_input_revision'
      or (nullif(job.expected_authoring_revision,'') is not null and
        job.expected_authoring_revision is distinct from p_input_revision) then return false; end if;
    select * into intent from public.morpheuswire_storyatom_launch_intents
      where id=(job.payload->>'storyatom_launch_intent_id')::uuid
        and project_id=p_project_id and owner_user_id=p_owner_user_id for share;
    if not found then return false; end if;
    begin
      perform public.assert_morpheuswire_storyatom_inputs_fresh(
        p_project_id,p_owner_user_id,intent.source_snapshot,
        intent.confirmed_assets,intent.input_revision);
    exception when sqlstate '55000' then return false;
    end;
  else
    consumed_gate:=(array['skeleton','pre_assets','references','script','timeline'])[
      public.morpheuswire_approval_gate_index(gate_name)-1];
    select * into binding from public.morpheuswire_checkpoint_bindings
      where project_id=p_project_id and gate=consumed_gate for share;
    if not found or job.expected_authoring_revision is distinct from p_input_revision
      or job.payload#>>'{approval_authority,command_id}' is distinct from binding.command_id::text
      or job.payload#>>'{approval_authority,revision}' is distinct from binding.approval_revision::text
      or binding.source_assets is distinct from source_assets
      or binding.source_context is distinct from source_context then return false; end if;
    -- Revision truth belongs to the publication approved by this exact command.
    -- The binding stores its snapshot and human revision, not an output revision.
    if not exists (
      select 1 from public.morpheuswire_checkpoint_commands command
      join public.morpheuswire_checkpoint_publications publication
        on publication.id::text=lower(command.evidence->>'publication_id')
      where command.project_id=binding.project_id and command.command_id=binding.command_id
        and command.action='approve' and command.gate=binding.gate
        and command.actor_user_id=p_owner_user_id
        and publication.project_id=command.project_id and publication.gate=command.gate
        and publication.owner_user_id=command.actor_user_id
        and command.evidence->>'input_revision'=publication.input_revision
        and command.evidence->>'output_revision'=publication.output_revision
        and command.evidence->'source_assets'=binding.source_assets
        and command.evidence->'source_context'=binding.source_context
        and command.evidence->'review_assets'=binding.review_assets
        and command.evidence->'producer_jobs'=binding.producer_jobs
        and publication.source_assets=binding.source_assets
        and publication.source_context=binding.source_context
        and publication.review_assets=binding.review_assets
        and command.result->>'approvalRevision'=binding.approval_revision::text
        and publication.output_revision=p_input_revision
    ) then return false; end if;
  end if;
  return true;
end; $$;
revoke all on function public.morpheuswire_validate_registered_internal_claim(uuid,text,uuid,uuid,bigint,text,uuid,uuid)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_validate_registered_internal_claim(uuid,text,uuid,uuid,bigint,text,uuid,uuid)
  to service_role;

create function public.morpheuswire_registered_internal_usage_requires_claim(p_usage_job_id uuid)
returns boolean language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'registered_claim_service_role_required' using errcode='42501';
  end if;
  return exists(
    select 1 from public.morpheuswire_usage_jobs usage
      join public.morpheuswire_pipeline_jobs job on job.id=usage.pipeline_job_id
      where usage.id=p_usage_job_id
        and job.payload->>'checkpoint_publication_contract'='v1');
end; $$;
revoke all on function public.morpheuswire_registered_internal_usage_requires_claim(uuid)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_registered_internal_usage_requires_claim(uuid)
  to service_role;

create function public.morpheuswire_registered_internal_project_requires_claim(p_project_id text)
returns boolean language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if current_setting('role',true)<>'service_role' then
    raise exception 'registered_claim_service_role_required' using errcode='42501';
  end if;
  if nullif(p_project_id,'') is null then return true; end if;
  return exists(
    select 1 from public.morpheuswire_pipeline_jobs job
      where job.project_id=p_project_id and job.status in ('queued','running')
        and job.payload->>'checkpoint_publication_contract'='v1');
end; $$;
revoke all on function public.morpheuswire_registered_internal_project_requires_claim(text)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_registered_internal_project_requires_claim(text)
  to service_role;

commit;
