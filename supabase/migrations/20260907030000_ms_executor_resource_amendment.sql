-- Only a reviewed image-context resource bound may change before media starts.
-- Existing paid requests, holds, receipts, usage and wallet records stay intact.
begin;

create table public.morpheuswire_executor_resource_amendments (
  amendment_id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_runs(run_id),
  project_id text not null references public.user_projects(id),
  owner_user_id uuid not null references auth.users(id),
  expected_version bigint not null,
  resulting_version bigint not null,
  proposal_reference jsonb not null,
  proposal_body jsonb not null,
  old_context_reference jsonb not null,
  new_context_reference jsonb not null,
  budget_before jsonb not null,
  created_at timestamptz not null default now(),
  unique(run_id,expected_version)
);
alter table public.morpheuswire_executor_resource_amendments enable row level security;
revoke all on public.morpheuswire_executor_resource_amendments from public,anon,authenticated;
grant select,insert on public.morpheuswire_executor_resource_amendments to service_role;
create policy mw_executor_resource_service on public.morpheuswire_executor_resource_amendments
  for all to service_role using(true) with check(true);

create function public.morpheuswire_amend_executor_resources(
  p_owner_user_id uuid,p_proposal_reference jsonb,p_proposal_canonical text
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  proposal jsonb; review jsonb; old_config jsonb; new_config jsonb; new_context jsonb; protocol_sha text;
  budget public.morpheuswire_production_budgets%rowtype;
  current_run public.morpheuswire_production_runs%rowtype;
  previous public.morpheuswire_executor_resource_amendments%rowtype;
  old_registry public.morpheuswire_director_executor_configs%rowtype;
  new_registry public.morpheuswire_director_executor_configs%rowtype;
  result public.morpheuswire_executor_resource_amendments%rowtype;
  before_count integer; after_count integer; ref jsonb; body text;
begin
  if p_owner_user_id is null or p_proposal_canonical is null
    or octet_length(p_proposal_canonical)>2000000
    or encode(sha256(convert_to(p_proposal_canonical,'UTF8')),'hex')
      is distinct from p_proposal_reference->>'sha256' then
    raise exception 'executor_resource_proposal_invalid';
  end if;
  proposal:=p_proposal_canonical::jsonb;
  if proposal->>'format' is distinct from 'ms.executor_resource_amendment/v1'
    or proposal->>'owner_user_id' is distinct from p_owner_user_id::text
    or jsonb_typeof(proposal->'expected_version') is distinct from 'number' then
    raise exception 'executor_resource_proposal_invalid';
  end if;
  if not exists(select 1 from public.morpheuswire_production_budgets where id=(proposal->>'run_id')::uuid
      and owner_user_id=p_owner_user_id and project_id=proposal->>'project_id') then
    raise exception 'production_run_forbidden'; end if;
  -- Queue upsert and claim do not take the run/budget locks. Brief SHARE table
  -- locks serialize their INSERT/UPDATE and fence creation with this rare
  -- operator transaction. Acquire them before row locks to avoid waiting for a
  -- claim transaction while holding the budget it could need. No network work
  -- or unbounded scan runs inside this transaction. NOWAIT also refuses an
  -- in-flight claim that acquired these relations in the opposite order.
  lock table public.morpheuswire_pipeline_jobs,public.morpheuswire_project_execution_fences in share mode nowait;
  -- Same row-lock order as installed run attachment and reservation RPCs.
  select * into budget from public.morpheuswire_production_budgets
    where id=(proposal->>'run_id')::uuid for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id
    or budget.project_id is distinct from proposal->>'project_id' then
    raise exception 'production_run_forbidden';
  end if;
  select * into current_run from public.morpheuswire_production_runs where run_id=budget.id for update;
  if not found or current_run.owner_user_id is distinct from p_owner_user_id
    or current_run.project_id is distinct from budget.project_id then raise exception 'production_run_forbidden'; end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,p_proposal_reference,'manifest');
  select * into previous from public.morpheuswire_executor_resource_amendments
    where amendment_id=(proposal->>'amendment_id')::uuid;
  if found then
    if previous.run_id is distinct from budget.id or previous.owner_user_id is distinct from p_owner_user_id
      or previous.proposal_body is distinct from proposal or previous.proposal_reference is distinct from p_proposal_reference
      then raise exception 'executor_resource_replay_conflict'; end if;
    return to_jsonb(previous);
  end if;
  if current_run.status='closed' or budget.state<>'authorized'
    or current_run.version is distinct from (proposal->>'expected_version')::bigint
    or current_run.context_reference is distinct from proposal->'old_context_reference'
    or current_run.context#>'{refs,executor_config}' is distinct from proposal->'old_config_reference'
    then raise exception 'production_context_revision_conflict'; end if;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=budget.project_id
      and status in ('queued','running','cancel_requested'))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
      and status='held' and expires_at>clock_timestamp()) then raise exception 'executor_resource_active_work'; end if;
  if exists(select 1 from public.morpheuswire_production_frame_lanes where run_id=budget.id)
    or exists(select 1 from public.morpheuswire_production_clip_lanes where run_id=budget.id)
    or exists(select 1 from public.morpheuswire_production_attempts where run_id=budget.id
      and (category in ('image','video') or target_id like '%:director' or target_id like '%:observer'))
    then raise exception 'executor_resource_media_already_started'; end if;
  select * into old_registry from public.morpheuswire_director_executor_configs
    where revision=proposal->>'old_revision' for share;
  if not found then raise exception 'executor_resource_registry_missing'; end if;
  select * into new_registry from public.morpheuswire_director_executor_configs
    where revision=proposal->>'new_revision' and active for share;
  if not found then raise exception 'executor_resource_registry_missing'; end if;
  -- Every stored body below must be exactly the bytes identified by its cloud reference.
  for ref,body in select proposal->'old_config_reference',proposal->>'old_config_canonical'
    union all select proposal->'new_config_reference',proposal->>'new_config_canonical'
    union all select proposal->'new_context_reference',proposal->>'new_context_canonical'
    union all select proposal->'resource_review_reference',proposal->>'resource_review_canonical'
  loop
    perform public.morpheuswire_assert_production_artifact(budget.project_id,ref,'manifest');
    if body is null or encode(sha256(convert_to(body,'UTF8')),'hex') is distinct from ref->>'sha256'
      then raise exception 'executor_resource_body_mismatch'; end if;
  end loop;
  old_config:=(proposal->>'old_config_canonical')::jsonb;
  new_config:=(proposal->>'new_config_canonical')::jsonb;
  new_context:=(proposal->>'new_context_canonical')::jsonb;
  review:=(proposal->>'resource_review_canonical')::jsonb;
  if old_registry.config is distinct from old_config or new_registry.config is distinct from new_config
    or old_registry.sha256 is distinct from proposal#>>'{old_config_reference,sha256}'
    or new_registry.sha256 is distinct from proposal#>>'{new_config_reference,sha256}' then
    raise exception 'executor_resource_registry_mismatch';
  end if;
  if jsonb_typeof(old_config#>'{limits,images,max_images}') is distinct from 'number'
    or jsonb_typeof(new_config#>'{limits,images,max_images}') is distinct from 'number'
    or old_config#>>'{limits,images,max_images}' !~ '^[1-9][0-9]*$'
    or new_config#>>'{limits,images,max_images}' !~ '^[1-9][0-9]*$' then
    raise exception 'executor_resource_limit_invalid';
  end if;
  before_count:=(old_config#>>'{limits,images,max_images}')::integer;
  after_count:=(new_config#>>'{limits,images,max_images}')::integer;
  protocol_sha:=encode(sha256(convert_to(proposal->>'protocol_canonical','UTF8')),'hex');
  if (proposal->>'protocol_canonical')::jsonb is distinct from
      (old_config-array['revision','recorded_at','evidence_references'] #- '{limits,images,max_images}')
    or protocol_sha is distinct from review->>'protocol_sha256'
    or proposal->'bounds' is distinct from jsonb_build_object('old_max_images',before_count,
      'new_max_images',after_count,'protocol_sha256',protocol_sha)
    then raise exception 'executor_resource_protocol_proof_invalid'; end if;
  if before_count>=after_count or after_count>32
    or (old_config-array['revision','recorded_at','evidence_references'] #- '{limits,images,max_images}')
       is distinct from (new_config-array['revision','recorded_at','evidence_references'] #- '{limits,images,max_images}')
    or old_config->>'revision'=new_config->>'revision'
    or new_config->'evidence_references' is distinct from
       ((old_config->'evidence_references') || jsonb_build_array(proposal->'resource_review_reference'))
    or (old_config->>'recorded_at')::timestamptz>(new_config->>'recorded_at')::timestamptz
    or (new_config->>'recorded_at')::timestamptz>clock_timestamp()
    or (new_config->>'expires_at')::timestamptz<=clock_timestamp()
    then raise exception 'executor_resource_protocol_changed'; end if;
  if review->>'format' is distinct from 'ms.executor_resource_review/v1'
    or review->'operator_authorized' is distinct from 'true'::jsonb
    or review->>'old_revision' is distinct from old_registry.revision
    or review->>'new_revision' is distinct from new_registry.revision
    or review->>'old_config_sha256' is distinct from old_registry.sha256
    or review->'old_max_images' is distinct from to_jsonb(before_count)
    or review->'new_max_images' is distinct from to_jsonb(after_count)
    or review->>'provider_documentation' is distinct from 'https://docs.x.ai/developers/model-capabilities/images/understanding'
    or review->'provider_image_count_limit' is distinct from 'null'::jsonb
    or length(trim(coalesce(review->>'reason',''))) not between 1 and 8000
    or review->>'recorded_at' is distinct from new_config->>'recorded_at'
    then raise exception 'executor_resource_review_invalid'; end if;
  if new_context is distinct from jsonb_set(current_run.context,'{refs,executor_config}',proposal->'new_config_reference')
    then raise exception 'executor_resource_context_changed'; end if;
  insert into public.morpheuswire_executor_resource_amendments(amendment_id,run_id,project_id,owner_user_id,
    expected_version,resulting_version,proposal_reference,proposal_body,old_context_reference,new_context_reference,budget_before)
  values((proposal->>'amendment_id')::uuid,budget.id,budget.project_id,p_owner_user_id,current_run.version,
    current_run.version+1,p_proposal_reference,proposal,current_run.context_reference,proposal->'new_context_reference',to_jsonb(budget))
  returning * into result;
  update public.morpheuswire_production_runs set context=new_context,context_reference=proposal->'new_context_reference',
    version=version+1,updated_at=now() where run_id=budget.id;
  return to_jsonb(result);
end; $$;
revoke all on function public.morpheuswire_amend_executor_resources(uuid,jsonb,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_amend_executor_resources(uuid,jsonb,text) to service_role;
commit;
