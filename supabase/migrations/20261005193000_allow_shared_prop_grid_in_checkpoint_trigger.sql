-- Migration to allow prop variants to share a composite prop state grid path in references checkpoint assertion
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
        or jsonb_array_length(new.checker->'package_expected_ids')<cardinality(dynamic_paths)
        or jsonb_array_length(new.checker->'package_artifact_aliases')<>jsonb_array_length(new.checker->'package_expected_ids') then
        raise exception 'checkpoint_reference_complete_set_invalid' using errcode='23514';
      end if;
      select array_agg(value order by value) into reference_ids
        from jsonb_array_elements_text(new.checker->'package_expected_ids') value;
      select coalesce(array_agg(value order by value),'{}'::text[]) into deferred_ids
        from jsonb_array_elements_text(new.checker->'package_deferred_ids') value;
      select array_agg(alias->>'packageId' order by alias->>'packageId'),
             coalesce(array_agg(distinct alias->>'logicalPath' order by alias->>'logicalPath'), '{}'::text[])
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
