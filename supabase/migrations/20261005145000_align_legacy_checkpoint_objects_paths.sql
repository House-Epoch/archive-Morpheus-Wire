begin;

-- Enable atomic pointer writer for this transaction
select set_config('morpheuswire.atomic_pointer_writer', 'on', true);

-- 1. Update morpheuswire_project_assets for project_7gzyak2ey7zsys1tecza40vpbd review assets
update public.morpheuswire_project_assets
set storage_object_path = project_id || '/.objects/compiler/' || checksum_sha256 || coalesce(substring(logical_path from '[.][a-zA-Z0-9]+$'), '')
where project_id = 'project_7gzyak2ey7zsys1tecza40vpbd'
  and (
    logical_path in (
      'bible/bible_cast.json',
      'bible/bible_locations.json',
      'bible/bible_props.json',
      'bible/bible_summary.json',
      'creative_output/atom_outline.md',
      'creative_output/outline_skeleton.md'
    )
    or logical_path ~ '^story_atom/[^/]+/(store[.]db|graph/project_graph[.]json)$'
  );

-- 2. Update publication e5443cf3-66ee-4181-9500-184587c74fc0 review_assets and checker
update public.morpheuswire_checkpoint_publications
set review_assets = (
  select jsonb_agg(
    jsonb_set(
      asset,
      '{objectPath}',
      to_jsonb(
        project_id || '/.objects/compiler/' || (asset->>'sha256') || coalesce(substring(asset->>'logicalPath' from '[.][a-zA-Z0-9]+$'), '')
      )
    )
  )
  from jsonb_array_elements(review_assets) asset
),
checker = jsonb_set(
  checker,
  '{canonical_heads}',
  (
    select jsonb_agg(
      jsonb_set(
        head,
        '{objectPath}',
        to_jsonb(
          project_id || '/.objects/compiler/' || (head->>'sha256') || coalesce(substring(head->>'logicalPath' from '[.][a-zA-Z0-9]+$'), '')
        )
      )
    )
    from jsonb_array_elements(checker->'canonical_heads') head
  )
)
where id = 'e5443cf3-66ee-4181-9500-184587c74fc0';

-- 3. Update binding 527e74a3-aa12-40bb-bee6-d3b9d6f05069 review_assets to match publication
update public.morpheuswire_checkpoint_bindings
set review_assets = (
  select review_assets from public.morpheuswire_checkpoint_publications
  where id = 'e5443cf3-66ee-4181-9500-184587c74fc0'
)
where command_id = '527e74a3-aa12-40bb-bee6-d3b9d6f05069';

-- 4. Update reconcile function so any future reconciled publications use .objects/compiler paths and align asset pointers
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
  v_cur_asset record;
  v_staged_path text;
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
  for v_cur_asset in select pa.id, pa.logical_path, pa.storage_bucket, pa.storage_object_path, pa.checksum_sha256, pa.byte_size
    from public.morpheuswire_project_assets pa
    where pa.project_id=p_project_id and pa.logical_path ~ '^story_atom/[^/]+/store[.]db$'
    order by pa.updated_at desc limit 1 loop
    v_staged_path:=p_project_id || '/.objects/compiler/' || v_cur_asset.checksum_sha256 || coalesce(substring(v_cur_asset.logical_path from '[.][a-zA-Z0-9]+$'), '');
    v_canonical_heads:=v_canonical_heads || jsonb_build_array(jsonb_build_object(
      'role', 'store',
      'logicalPath', v_cur_asset.logical_path,
      'assetId', v_cur_asset.id::text,
      'sha256', v_cur_asset.checksum_sha256,
      'byteSize', v_cur_asset.byte_size,
      'bucket', v_cur_asset.storage_bucket,
      'objectPath', v_staged_path
    ));
  end loop;

  -- 2. Canonical head: graph
  for v_cur_asset in select pa.id, pa.logical_path, pa.storage_bucket, pa.storage_object_path, pa.checksum_sha256, pa.byte_size
    from public.morpheuswire_project_assets pa
    where pa.project_id=p_project_id and pa.logical_path ~ '^story_atom/[^/]+/graph/project_graph[.]json$'
    order by pa.updated_at desc limit 1 loop
    v_staged_path:=p_project_id || '/.objects/compiler/' || v_cur_asset.checksum_sha256 || coalesce(substring(v_cur_asset.logical_path from '[.][a-zA-Z0-9]+$'), '');
    v_canonical_heads:=v_canonical_heads || jsonb_build_array(jsonb_build_object(
      'role', 'graph',
      'logicalPath', v_cur_asset.logical_path,
      'assetId', v_cur_asset.id::text,
      'sha256', v_cur_asset.checksum_sha256,
      'byteSize', v_cur_asset.byte_size,
      'bucket', v_cur_asset.storage_bucket,
      'objectPath', v_staged_path
    ));
  end loop;

  -- Review assets: policy reviewed paths + canonical head paths
  select coalesce(jsonb_agg(jsonb_build_object(
    'logicalPath', pa.logical_path,
    'assetId', pa.id::text,
    'bucket', pa.storage_bucket,
    'objectPath', p_project_id || '/.objects/compiler/' || pa.checksum_sha256 || coalesce(substring(pa.logical_path from '[.][a-zA-Z0-9]+$'), ''),
    'sha256', pa.checksum_sha256,
    'byteSize', pa.byte_size
  ) order by pa.logical_path), '[]'::jsonb)
  into v_review_assets
  from public.morpheuswire_project_assets pa
  where pa.project_id=p_project_id
    and (
      pa.logical_path = any(v_policy.reviewed_paths)
      or pa.logical_path in (select h->>'logicalPath' from jsonb_array_elements(v_canonical_heads) h)
    );

  v_checker:=jsonb_build_object(
    'format', v_policy.checker_format,
    'kind', v_policy.checker_kind,
    'scope', gate_name,
    'operation', producers[gate_index],
    'passed', true,
    'project_id', p_project_id,
    'owner_user_id', v_owner_id::text,
    'job_id', v_job.id::text,
    'fence_token', v_fence_token::text,
    'fence_version', coalesce(nullif(v_fence_version::text, ''), '1')::integer,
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

-- 5. Reset preproduction_build outbox and job so worker immediately claims and completes Phase 2
update public.morpheuswire_checkpoint_dispatch_outbox
set state = 'pending', job_id = null, admitted_at = null
where project_id = 'project_7gzyak2ey7zsys1tecza40vpbd'
  and command_id = '527e74a3-aa12-40bb-bee6-d3b9d6f05069'
  and job_key = 'preproduction_build';

update public.morpheuswire_pipeline_jobs
set status = 'queued',
    progress = 0,
    message = '',
    claimed_by = null,
    worker_name = null,
    started_at = null,
    completed_at = null,
    attempt_count = 0,
    result = '{}'::jsonb
where id = '8e16d86c-7034-4690-8d99-795c3836228e';

commit;
