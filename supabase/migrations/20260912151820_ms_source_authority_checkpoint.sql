-- Publish the seven source-authority pointers as one fenced transaction:
-- Store, graph, intake manifest, grid JSON/text, source index and onboarding.
-- Raw uploads, paid responses and history are preserved; the existing repair
-- receipt table and worker-claim protocol remain the durable authority.
create function public.morpheuswire_publish_source_authority_repair(
  p_repair_id uuid,p_project_id text,p_owner_user_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_before jsonb,p_after jsonb,
  p_proposal_reference jsonb,p_proof_reference jsonb,p_source_inputs jsonb)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare original public.morpheuswire_project_assets%rowtype;
  replacement public.morpheuswire_project_assets%rowtype;
  prior public.morpheuswire_source_repairs%rowtype;
  claim public.morpheuswire_pipeline_jobs%rowtype;
  before_item jsonb; after_item jsonb; ref jsonb; sandbox text; role text;
begin
  perform pg_advisory_xact_lock(hashtextextended(p_project_id,0));
  perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'source_repair_forbidden'; end if;
  select * into claim from public.morpheuswire_pipeline_jobs where id=p_job_id
    and project_id=p_project_id and owner_user_id=p_owner_user_id and status='running'
    and coalesce(cancel_requested,false)=false for update;
  if not found or claim.payload#>'{source_extent_repair,proposal_reference}' is distinct from p_proposal_reference
    or claim.payload#>>'{source_extent_repair,repair_id}' is distinct from p_repair_id::text
    or claim.payload#>'{source_extent_repair,source_inputs}' is distinct from p_source_inputs
    then raise exception 'source_repair_claim_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id
    and status='held' and owner_job_id=p_job_id and lease_token=p_fence_token
    and fence_version=p_fence_version and expires_at>clock_timestamp() for update;
  if not found then raise exception 'source_repair_stale_fence'; end if;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=p_project_id
    and id<>p_job_id and status in ('queued','running','cancel_requested'))
    then raise exception 'source_repair_active_job'; end if;
  if jsonb_typeof(p_before) is distinct from 'array' or jsonb_typeof(p_after) is distinct from 'array'
    or jsonb_array_length(p_before)<>7 or jsonb_array_length(p_after)<>7
    then raise exception 'source_repair_exact_paths_required'; end if;
  if (select count(distinct item->>'asset_id') from jsonb_array_elements(p_before) item)<>7
    or (select count(distinct item->>'logical_path') from jsonb_array_elements(p_before) item)<>7
    then raise exception 'source_repair_exact_paths_required'; end if;
  for ref in select value from jsonb_array_elements(jsonb_build_array(p_proposal_reference,p_proof_reference)) loop
    perform 1 from public.morpheuswire_project_assets where id=(ref->>'artifact_id')::uuid
      and project_id=p_project_id and asset_kind='ms_artifact' and metadata->>'role'='manifest'
      and checksum_sha256=ref->>'sha256' and content_type='application/json'
      and ref->>'media_type'='application/json'
      and ref->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
    if not found then raise exception 'source_repair_proof_unavailable'; end if;
  end loop;
  select * into prior from public.morpheuswire_source_repairs where id=p_repair_id;
  if found then
    if prior.project_id<>p_project_id or prior.owner_user_id<>p_owner_user_id
      or prior.before_assets is distinct from p_before or prior.after_assets is distinct from p_after
      or prior.source_inputs is distinct from p_source_inputs
      or prior.proposal_reference is distinct from p_proposal_reference or prior.proof_reference is distinct from p_proof_reference
      then raise exception 'source_repair_identity_conflict'; end if;
    return to_jsonb(prior);
  end if;
  -- Validate every old/new pointer before any update. Deterministic row locking
  -- prevents a partial store-only or graph-only publication.
  for before_item in select value from jsonb_array_elements(p_before) order by value->>'asset_id' loop
    if before_item->>'logical_path' !~ '^(story_atom/[A-Za-z0-9][A-Za-z0-9_.-]*/(store[.]db|graph/project_graph[.]json|intake/manifest[.]json|source/grid[.](json|txt))|source_files/(source_index|onboarding_config)[.]json)$'
      then raise exception 'source_repair_exact_paths_required'; end if;
    if before_item->>'logical_path' like 'story_atom/%' then
      if sandbox is null then sandbox:=split_part(before_item->>'logical_path','/',2);
      elsif sandbox<>split_part(before_item->>'logical_path','/',2) then raise exception 'source_repair_exact_paths_required'; end if;
    end if;
    select * into original from public.morpheuswire_project_assets where id=(before_item->>'asset_id')::uuid
      and project_id=p_project_id and logical_path=before_item->>'logical_path' for update;
    if not found or original.checksum_sha256 is distinct from before_item->>'checksum_sha256'
      or original.storage_bucket is distinct from before_item->>'storage_bucket'
      or original.storage_object_path is distinct from before_item->>'storage_object_path'
      then raise exception 'source_repair_pointer_conflict'; end if;
    select value into after_item from jsonb_array_elements(p_after)
      where value->>'asset_id'=before_item->>'asset_id' and value->>'logical_path'=before_item->>'logical_path';
    if not found or (select count(*) from jsonb_array_elements(p_after)
      where value->>'asset_id'=before_item->>'asset_id')<>1 then raise exception 'source_repair_exact_paths_required'; end if;
    role:=case when right(before_item->>'logical_path',8)='store.db' then 'checkpoint'
      when before_item->>'logical_path' like '%/graph/project_graph.json' then 'graph'
      when before_item->>'logical_path' like '%/source/grid.txt' then 'source' else 'manifest' end;
    select * into replacement from public.morpheuswire_project_assets where id=(after_item->>'immutable_artifact_id')::uuid
      and project_id=p_project_id and asset_kind='ms_artifact' and metadata->>'role'=role
      and checksum_sha256=after_item->>'checksum_sha256' and storage_bucket=after_item->>'storage_bucket'
      and storage_object_path=after_item->>'storage_object_path' and byte_size=(after_item->>'byte_size')::bigint
      and content_type=after_item->>'content_type';
    if not found or replacement.byte_size<=0 or (role='graph' and replacement.content_type<>'application/json')
      or (role='checkpoint' and replacement.content_type<>'application/vnd.sqlite3')
      or (role='manifest' and replacement.content_type<>'application/json')
      or (role='source' and replacement.content_type<>'text/plain')
      then raise exception 'source_repair_artifact_unavailable'; end if;
  end loop;
  -- Original source coordinates must still refer to the exact manifest, grid
  -- and raw files reviewed by the source owner. These rows are locked/read,
  -- never rewritten by this repair.
  if jsonb_typeof(p_source_inputs) is distinct from 'array'
    or jsonb_array_length(p_source_inputs)<3 or jsonb_array_length(p_source_inputs)>128
    or (select count(distinct item->>'asset_id') from jsonb_array_elements(p_source_inputs) item)<>jsonb_array_length(p_source_inputs)
    or (select count(distinct item->>'logical_path') from jsonb_array_elements(p_source_inputs) item)<>jsonb_array_length(p_source_inputs)
    then raise exception 'source_repair_source_inputs_required'; end if;
  for before_item in select value from jsonb_array_elements(p_source_inputs) order by value->>'asset_id' loop
    if (before_item->>'logical_path' like 'story_atom/%' and split_part(before_item->>'logical_path','/',2) is distinct from sandbox)
      or before_item->>'logical_path' !~ '^(story_atom/[A-Za-z0-9][A-Za-z0-9_.-]*/(status[.]json|intake/raw/[^\\:]+)|source_files/[^/\\:]+)$'
      or before_item->>'logical_path' ~ '(^|/)[.]{1,2}(/|$)'
      then raise exception 'source_repair_source_inputs_required'; end if;
    perform 1 from public.morpheuswire_project_assets where id=(before_item->>'asset_id')::uuid
      and project_id=p_project_id and logical_path=before_item->>'logical_path'
      and checksum_sha256=before_item->>'checksum_sha256' and storage_bucket=before_item->>'storage_bucket'
      and storage_object_path=before_item->>'storage_object_path' for update;
    if not found then raise exception 'source_repair_source_pointer_conflict'; end if;
  end loop;
  if not exists(select 1 from jsonb_array_elements(p_source_inputs) item where item->>'logical_path'='story_atom/'||sandbox||'/status.json')
    or not exists(select 1 from jsonb_array_elements(p_source_inputs) item where item->>'logical_path' like 'story_atom/'||sandbox||'/intake/raw/%')
    or not exists(select 1 from jsonb_array_elements(p_source_inputs) item where item->>'logical_path' like 'source_files/%')
    then raise exception 'source_repair_source_inputs_required'; end if;
  for after_item in select value from jsonb_array_elements(p_after) loop
    update public.morpheuswire_project_assets set storage_bucket=after_item->>'storage_bucket',
      storage_object_path=after_item->>'storage_object_path',checksum_sha256=after_item->>'checksum_sha256',
      byte_size=(after_item->>'byte_size')::bigint,content_type=after_item->>'content_type',updated_at=now(),
      metadata=coalesce(metadata,'{}'::jsonb)||jsonb_build_object('source_authority_repair_id',p_repair_id,
        'immutable_artifact_id',after_item->>'immutable_artifact_id')
      where id=(after_item->>'asset_id')::uuid and project_id=p_project_id;
  end loop;
  insert into public.morpheuswire_source_repairs(id,project_id,owner_user_id,job_id,before_assets,after_assets,source_inputs,proposal_reference,proof_reference)
    values(p_repair_id,p_project_id,p_owner_user_id,p_job_id,p_before,p_after,p_source_inputs,p_proposal_reference,p_proof_reference)
    returning * into prior;
  return to_jsonb(prior);
end; $$;
revoke execute on function public.morpheuswire_publish_source_authority_repair(uuid,text,uuid,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_publish_source_authority_repair(uuid,text,uuid,uuid,uuid,bigint,jsonb,jsonb,jsonb,jsonb,jsonb) to service_role;

