-- Explicit opt-in, preparation prerequisites, and owner reviews. No provider
-- dispatch occurs in these transactions. Claims remain worker/fence owned.
begin;
create table public.morpheuswire_production_runs (
  run_id uuid primary key references public.morpheuswire_production_budgets(id) on delete restrict,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null,
  context jsonb not null,
  context_reference jsonb not null,
  version bigint not null default 1 check(version>0),
  status text not null check(status in ('pending_preparation','ready','closed')),
  close_reason text, closed_at timestamptz,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create unique index mw_production_active_project on public.morpheuswire_production_runs(project_id) where status<>'closed';
create table public.morpheuswire_production_reviews (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_runs(run_id) on delete restrict,
  stage text not null check(stage in ('frames','clips','look')),
  target_id text not null,
  revision_stamp jsonb not null,
  candidate_reference jsonb not null,
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id) on delete restrict,
  decision text not null default 'pending' check(decision in ('pending','approved','rejected')),
  reviewer_user_id uuid, reason text, decided_at timestamptz,
  created_at timestamptz not null default now()
);
alter table public.morpheuswire_production_runs enable row level security;
alter table public.morpheuswire_production_reviews enable row level security;
revoke all on public.morpheuswire_production_runs,public.morpheuswire_production_reviews from public,anon,authenticated;
grant select,insert,update on public.morpheuswire_production_runs,public.morpheuswire_production_reviews to service_role;
create policy mw_production_run_service on public.morpheuswire_production_runs for all to service_role using(true) with check(true);
create policy mw_production_review_service on public.morpheuswire_production_reviews for all to service_role using(true) with check(true);

create function public.morpheuswire_assert_production_artifact(p_project_id text,p_reference jsonb,p_role text)
returns void language plpgsql security invoker set search_path=public,pg_temp as $$
begin
  perform 1 from public.morpheuswire_project_assets where id=(p_reference->>'artifact_id')::uuid
    and project_id=p_project_id and asset_kind='ms_artifact' and metadata->>'role'=p_role
    and content_type='application/json' and byte_size>0 and checksum_sha256=p_reference->>'sha256'
    and p_reference->>'media_type'=content_type
    and p_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_artifact_unavailable'; end if;
end; $$;

create function public.morpheuswire_create_production_run(p_run_id uuid,p_project_id text,p_owner_user_id uuid,
  p_plan jsonb,p_context jsonb,p_context_reference jsonb)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare result public.morpheuswire_production_runs%rowtype;
begin
  if p_context->>'format' is distinct from 'ms.director_runtime/v1'
    or p_context->>'mode' is distinct from 'ms.director' or p_context->>'run_id' is distinct from p_run_id::text
    or p_context->>'project_id' is distinct from p_project_id
    or coalesce(p_context->>'authoring_revision','')='' or jsonb_typeof(p_context->'refs') is distinct from 'object'
    or jsonb_typeof(p_context->'prerequisites') is distinct from 'array'
    or p_context->>'review_policy' not in ('human_every_frame','automatic_clear_after_scene_opening')
    or p_context->>'review_policy' is null then raise exception 'production_context_invalid'; end if;
  perform public.morpheuswire_create_production_budget(p_run_id,p_project_id,p_owner_user_id,p_plan,p_context->'revision_stamp');
  perform public.morpheuswire_assert_production_artifact(p_project_id,p_context_reference,'manifest');
  insert into public.morpheuswire_production_runs(run_id,project_id,owner_user_id,context,context_reference,status)
    values(p_run_id,p_project_id,p_owner_user_id,p_context,p_context_reference,
      case when jsonb_array_length(p_context->'prerequisites')=0 then 'ready' else 'pending_preparation' end)
    on conflict(run_id) do nothing;
  select * into result from public.morpheuswire_production_runs where run_id=p_run_id for update;
  if result.project_id is distinct from p_project_id or result.owner_user_id is distinct from p_owner_user_id
    or result.context is distinct from p_context or result.context_reference is distinct from p_context_reference
    then raise exception 'production_run_identity_conflict'; end if;
  return to_jsonb(result);
end; $$;

create function public.morpheuswire_close_production_run(p_run_id uuid,p_owner_user_id uuid,p_expected_version bigint,p_reason text)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; result public.morpheuswire_production_runs%rowtype;
begin
  -- All reservations serialize on this same budget lock. A queued stale
  -- claimant that arrives after closure cannot reserve against paused state.
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.user_projects where id=budget.project_id and owner_user_id=p_owner_user_id for share;
  if not found then raise exception 'production_project_forbidden'; end if;
  select * into result from public.morpheuswire_production_runs where run_id=p_run_id for update;
  if not found then raise exception 'production_run_unavailable'; end if;
  if length(trim(coalesce(p_reason,''))) not between 1 and 8000 then raise exception 'production_close_reason_required'; end if;
  if result.status='closed' then
    if result.version=p_expected_version+1 and result.close_reason=trim(p_reason) then return to_jsonb(result); end if;
    raise exception 'production_close_identity_conflict';
  end if;
  if result.version<>p_expected_version then raise exception 'production_context_revision_conflict'; end if;
  -- Reserve_media_item locks its grant first. Wait for that transaction before
  -- inspecting invoices, then retain the grant lock through revocation.
  perform 1 from public.morpheuswire_media_execution_authorizations where project_id=budget.project_id
    and actor_id=p_owner_user_id and metadata->>'mode'='ms.director'
    and metadata->>'production_run_id'=p_run_id::text for update;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=budget.project_id and status in ('queued','running'))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id and status='held' and expires_at>clock_timestamp())
    then raise exception 'production_close_active_work'; end if;
  if budget.held_micro_usd<>0 or budget.state='billing_discrepancy'
    or exists(select 1 from public.morpheuswire_production_attempts where run_id=p_run_id and status not in ('complete','canceled'))
    or exists(select 1 from public.morpheuswire_production_attempts a join public.morpheuswire_usage_jobs u on u.id=a.usage_job_id
      where a.run_id=p_run_id and u.status='running')
    or exists(select 1 from public.morpheuswire_media_item_charges where project_id=budget.project_id and status in ('pending','reserved'))
    or exists(select 1 from public.morpheuswire_credit_holds where user_id=p_owner_user_id and split_part(pipeline_job_id,':',1)=budget.project_id and status='held')
    then raise exception 'production_close_unsettled_usage'; end if;
  update public.morpheuswire_production_budgets set state='paused',updated_at=now() where id=p_run_id;
  update public.morpheuswire_media_execution_authorizations set status='revoked',updated_at=now()
    where project_id=budget.project_id and actor_id=p_owner_user_id and status='authorized'
      and metadata->>'mode'='ms.director' and metadata->>'production_run_id'=p_run_id::text;
  update public.morpheuswire_production_runs set status='closed',version=version+1,close_reason=trim(p_reason),
    closed_at=now(),updated_at=now() where run_id=p_run_id returning * into result;
  return to_jsonb(result);
end; $$;

create function public.morpheuswire_validate_production_claim(p_run_id uuid,p_owner_user_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_context_reference jsonb,p_authoring_revision text)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; context public.morpheuswire_production_runs%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id or budget.state<>'authorized'
    then raise exception 'production_run_forbidden'; end if;
  select * into context from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or context.status='closed' or context.context_reference is distinct from p_context_reference
    or context.context->>'authoring_revision' is distinct from p_authoring_revision then
    raise exception 'production_context_revision_conflict'; end if;
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and project_id=budget.project_id
    and owner_user_id=p_owner_user_id and status='running';
  if not found then raise exception 'production_claim_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  return jsonb_build_object('valid',true,'run_id',p_run_id,'job_id',p_job_id);
end; $$;

create function public.morpheuswire_attach_production_context(p_run_id uuid,p_owner_user_id uuid,p_expected_version bigint,
  p_context jsonb,p_context_reference jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare result public.morpheuswire_production_runs%rowtype; budget public.morpheuswire_production_budgets%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into result from public.morpheuswire_production_runs where run_id=p_run_id for update;
  if not found or result.status='closed' or result.version<>p_expected_version then raise exception 'production_context_revision_conflict'; end if;
  if p_job_id is not null then
    perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
      result.context_reference,result.context->>'authoring_revision');
  end if;
  if (p_context-array['refs','prerequisites']) is distinct from (result.context-array['refs','prerequisites'])
    or jsonb_typeof(p_context->'refs') is distinct from 'object'
    or jsonb_typeof(p_context->'prerequisites') is distinct from 'array'
    or not ((p_context->'refs') @> (result.context->'refs'))
    then raise exception 'production_context_identity_conflict'; end if;
  if exists(select 1 from public.morpheuswire_production_frame_lanes where run_id=p_run_id)
    and (((p_context->'refs')-'clip_lane'-'clip_plan') is distinct from ((result.context->'refs')-'clip_lane'-'clip_plan'))
    then raise exception 'production_context_already_executing'; end if;
  perform public.morpheuswire_assert_production_artifact(result.project_id,p_context_reference,'manifest');
  if p_context=result.context and p_context_reference=result.context_reference then return to_jsonb(result); end if;
  update public.morpheuswire_production_runs set context=p_context,context_reference=p_context_reference,
    status=case when jsonb_array_length(p_context->'prerequisites')=0 then 'ready' else 'pending_preparation' end,
    version=version+1,updated_at=now() where run_id=p_run_id returning * into result;
  return to_jsonb(result);
end; $$;

create function public.morpheuswire_publish_production_review(p_run_id uuid,p_owner_user_id uuid,p_review_id uuid,
  p_stage text,p_target_id text,p_revision_stamp jsonb,p_candidate_reference jsonb,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare context public.morpheuswire_production_runs%rowtype; result public.morpheuswire_production_reviews%rowtype;
  budget public.morpheuswire_production_budgets%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into context from public.morpheuswire_production_runs where run_id=p_run_id;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    context.context_reference,context.context->>'authoring_revision');
  if budget.revision_stamp is distinct from p_revision_stamp then raise exception 'production_review_stale'; end if;
  if p_stage is null or p_stage not in ('frames','clips','look') or coalesce(p_target_id,'')='' then raise exception 'production_review_invalid'; end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,p_candidate_reference,'manifest');
  insert into public.morpheuswire_production_reviews(id,run_id,stage,target_id,revision_stamp,candidate_reference,job_id)
    values(p_review_id,p_run_id,p_stage,p_target_id,p_revision_stamp,p_candidate_reference,p_job_id) on conflict(id) do nothing;
  select * into result from public.morpheuswire_production_reviews where id=p_review_id;
  if result.run_id is distinct from p_run_id or result.stage is distinct from p_stage or result.target_id is distinct from p_target_id
    or result.revision_stamp is distinct from p_revision_stamp or result.candidate_reference is distinct from p_candidate_reference
    then raise exception 'production_review_identity_conflict'; end if;
  return to_jsonb(result);
end; $$;

create function public.morpheuswire_decide_production_review(p_run_id uuid,p_owner_user_id uuid,p_review_id uuid,
  p_revision_stamp jsonb,p_decision text,p_reason text)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; result public.morpheuswire_production_reviews%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into result from public.morpheuswire_production_reviews where id=p_review_id and run_id=p_run_id for update;
  if not found then raise exception 'production_review_unavailable'; end if;
  if p_decision is null or p_decision not in ('approved','rejected') or length(trim(coalesce(p_reason,''))) not between 1 and 8000
    then raise exception 'production_review_invalid'; end if;
  if result.decision<>'pending' then
    if result.decision=p_decision and result.reason=p_reason and result.reviewer_user_id=p_owner_user_id
      and result.revision_stamp=p_revision_stamp then return to_jsonb(result); end if;
    raise exception 'production_review_identity_conflict';
  end if;
  if budget.revision_stamp is distinct from p_revision_stamp or result.revision_stamp is distinct from p_revision_stamp
    then raise exception 'production_review_stale'; end if;
  update public.morpheuswire_production_reviews set decision=p_decision,reason=p_reason,
    reviewer_user_id=p_owner_user_id,decided_at=now() where id=p_review_id returning * into result;
  return to_jsonb(result);
end; $$;

revoke all on function public.morpheuswire_assert_production_artifact(text,jsonb,text),
  public.morpheuswire_create_production_run(uuid,text,uuid,jsonb,jsonb,jsonb),
  public.morpheuswire_close_production_run(uuid,uuid,bigint,text),
  public.morpheuswire_validate_production_claim(uuid,uuid,uuid,uuid,bigint,jsonb,text),
  public.morpheuswire_attach_production_context(uuid,uuid,bigint,jsonb,jsonb,uuid,uuid,bigint),
  public.morpheuswire_publish_production_review(uuid,uuid,uuid,text,text,jsonb,jsonb,uuid,uuid,bigint),
  public.morpheuswire_decide_production_review(uuid,uuid,uuid,jsonb,text,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_assert_production_artifact(text,jsonb,text),
  public.morpheuswire_create_production_run(uuid,text,uuid,jsonb,jsonb,jsonb),
  public.morpheuswire_close_production_run(uuid,uuid,bigint,text),
  public.morpheuswire_validate_production_claim(uuid,uuid,uuid,uuid,bigint,jsonb,text),
  public.morpheuswire_attach_production_context(uuid,uuid,bigint,jsonb,jsonb,uuid,uuid,bigint),
  public.morpheuswire_publish_production_review(uuid,uuid,uuid,text,text,jsonb,jsonb,uuid,uuid,bigint),
  public.morpheuswire_decide_production_review(uuid,uuid,uuid,jsonb,text,text) to service_role;
commit;
