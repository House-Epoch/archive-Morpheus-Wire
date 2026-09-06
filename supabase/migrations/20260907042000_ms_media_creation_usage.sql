-- New media reservations carry their original usage from the first transaction.
-- Historical rows without this journal retain the separate041000 repair path.
begin;
create table public.morpheuswire_media_creation_usages (
  attempt_id uuid primary key references public.morpheuswire_production_attempts(id) deferrable initially deferred,
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  project_id text not null, owner_user_id uuid not null,
  usage_job_id uuid not null references public.morpheuswire_usage_jobs(id),
  original_job_id uuid not null references public.morpheuswire_pipeline_jobs(id),
  original_fence_token uuid not null, original_fence_version bigint not null check(original_fence_version>0),
  category text not null check(category in ('image','video')), request_digest text not null,
  usage_snapshot jsonb not null check(jsonb_typeof(usage_snapshot)='object'),
  created_at timestamptz not null default clock_timestamp()
);
alter table public.morpheuswire_media_creation_usages enable row level security;
revoke all on public.morpheuswire_media_creation_usages from public,anon,authenticated,service_role;
grant select on public.morpheuswire_media_creation_usages to service_role;
create policy service_read on public.morpheuswire_media_creation_usages for select to service_role using(true);

create function public.morpheuswire_guard_media_creation_usage() returns trigger
language plpgsql security definer set search_path=public,pg_temp as $$
declare binding public.morpheuswire_media_creation_usages%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
begin
  select * into binding from public.morpheuswire_media_creation_usages
    where attempt_id=case when TG_OP='UPDATE' then OLD.id else NEW.id end;
  if not found then
    if TG_OP='INSERT' and NEW.category in ('image','video')
      then raise exception 'production_media_creation_usage_required'; end if;
    if TG_OP='UPDATE' and NEW.category in ('image','video') and OLD.category is distinct from NEW.category
      then raise exception 'production_media_creation_usage_required'; end if;
    return NEW;
  end if;
  if NEW.id is distinct from binding.attempt_id or NEW.run_id is distinct from binding.run_id
    or NEW.category is distinct from binding.category or NEW.request_digest is distinct from binding.request_digest
    then raise exception 'production_media_creation_identity_immutable'; end if;
  if TG_OP='INSERT' then
    if NEW.status<>'reserved' or (NEW.usage_job_id is not null and NEW.usage_job_id<>binding.usage_job_id)
      then raise exception 'production_media_creation_usage_conflict'; end if;
    NEW.usage_job_id:=binding.usage_job_id;
    -- These existing fields prove submission began. Preserve their NULL
    -- reservation shape so installed owner Stop can prove no POST occurred.
    if NEW.job_id is not null or NEW.fence_token is not null or NEW.fence_version is not null
      then raise exception 'production_media_creation_submission_too_early'; end if;
  elsif NEW.usage_job_id is distinct from binding.usage_job_id then
    raise exception 'production_media_creation_usage_immutable';
  end if;
  if NEW.media_wallet is not null then
    select * into wallet from public.morpheuswire_media_item_charges where id=(NEW.media_wallet->>'item_charge_id')::uuid;
    if not found or wallet.usage_job_id is distinct from binding.usage_job_id
      or wallet.user_id is distinct from binding.owner_user_id or wallet.project_id is distinct from binding.project_id
      or wallet.metadata->>'production_attempt_id' is distinct from NEW.id::text
      then raise exception 'production_media_creation_wallet_usage_conflict'; end if;
  end if;
  -- Protect the lower-level generic submission RPC too. A caller cannot skip
  -- the media wallet/usage/claim guards by choosing an older function name.
  if TG_OP='UPDATE' and OLD.status='reserved' and NEW.status='submitting' then
    if NEW.media_wallet is null or wallet.status<>'reserved'
      or wallet.lease_token is distinct from (NEW.media_wallet->>'lease_token')::uuid
      then raise exception 'production_media_creation_wallet_required'; end if;
    perform 1 from public.morpheuswire_pipeline_jobs j where j.id=NEW.job_id
      and j.project_id=binding.project_id and j.owner_user_id=binding.owner_user_id and j.status='running'
      and j.job_key=(case when binding.category='image' then 'frame_generation' else 'video_generation' end)
      and j.payload->'ms_director'->>'run_id'=binding.run_id::text
      and coalesce(to_jsonb(j)->>'cancel_requested','false')='false' for share nowait;
    if not found then raise exception 'production_media_creation_claim_required'; end if;
    perform 1 from public.morpheuswire_project_execution_fences f where f.project_id=binding.project_id
      and f.status='held' and f.owner_job_id=NEW.job_id and f.lease_token=NEW.fence_token
      and f.fence_version=NEW.fence_version and f.expires_at>clock_timestamp() for share nowait;
    if not found then raise exception 'production_stale_fence'; end if;
    perform 1 from public.morpheuswire_media_execution_authorizations a
      where a.id=wallet.authorization_id and a.actor_id=binding.owner_user_id and a.project_id=binding.project_id
      and a.status='authorized' and a.stage=wallet.stage and a.authoring_revision=NEW.revision_stamp->>'story_revision'
      and a.metadata->>'mode'='ms.director' and a.metadata->>'production_run_id'=binding.run_id::text
      and a.metadata->>'budget_revision'=NEW.revision_stamp->>'budget_revision' for share nowait;
    if not found then raise exception 'production_media_wallet_authorization_expired'; end if;
  end if;
  return NEW;
end; $$;
create trigger media_creation_usage before insert or update on public.morpheuswire_production_attempts
  for each row execute function public.morpheuswire_guard_media_creation_usage();
revoke all on function public.morpheuswire_guard_media_creation_usage() from public,anon,authenticated,service_role;

create function public.morpheuswire_guard_media_wallet_creation_usage() returns trigger
language plpgsql security definer set search_path=public,pg_temp as $$
declare binding public.morpheuswire_media_creation_usages%rowtype; identity_text text;
begin
  identity_text:=case when TG_OP='UPDATE' then OLD.metadata->>'production_attempt_id' else NEW.metadata->>'production_attempt_id' end;
  select * into binding from public.morpheuswire_media_creation_usages
    where attempt_id=(case when identity_text ~ '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
      then identity_text::uuid else null end);
  if not found then
    identity_text:=NEW.metadata->>'production_attempt_id';
    select * into binding from public.morpheuswire_media_creation_usages
      where attempt_id=(case when identity_text ~ '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
        then identity_text::uuid else null end);
  end if;
  if found and (NEW.usage_job_id is distinct from binding.usage_job_id
    or NEW.project_id is distinct from binding.project_id or NEW.user_id is distinct from binding.owner_user_id
    or NEW.metadata->>'production_attempt_id' is distinct from binding.attempt_id::text
    or NEW.metadata->>'production_run_id' is distinct from binding.run_id::text) then
    raise exception 'production_media_wallet_original_usage_immutable';
  end if;
  return NEW;
end; $$;
create trigger media_wallet_creation_usage before insert or update on public.morpheuswire_media_item_charges
  for each row execute function public.morpheuswire_guard_media_wallet_creation_usage();
revoke all on function public.morpheuswire_guard_media_wallet_creation_usage() from public,anon,authenticated,service_role;

create function public.morpheuswire_reserve_media_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_target_id text,p_category text,p_repair boolean,
  p_request_digest text,p_tariff_snapshot jsonb,p_revision_stamp jsonb,p_maximum_micro_usd bigint,
  p_generated_ms bigint,p_purpose text,p_input_manifest jsonb,
  p_usage_job_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  binding public.morpheuswire_media_creation_usages%rowtype;
  usage_row public.morpheuswire_usage_jobs%rowtype; expected_stage text;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if p_category is null or p_category not in ('image','video') then raise exception 'production_media_category_required'; end if;
  expected_stage:=case when p_category='image' then 'frame_generation' else 'video_generation' end;
  -- Never wait on a heartbeat/job/fence while holding the budget lock. A
  -- transient conflict is safe to recover by this exact reservation identity.
  perform 1 from public.morpheuswire_pipeline_jobs j where j.id=p_job_id and j.project_id=budget.project_id
    and j.owner_user_id=p_owner_user_id and j.status='running' and j.job_key=expected_stage
    and j.payload->'ms_director'->>'run_id'=p_run_id::text
    and coalesce(to_jsonb(j)->>'cancel_requested','false')='false' for share nowait;
  if not found then raise exception 'production_media_creation_claim_required'; end if;
  perform 1 from public.morpheuswire_project_execution_fences f where f.project_id=budget.project_id
    and f.status='held' and f.owner_job_id=p_job_id and f.lease_token=p_fence_token
    and f.fence_version=p_fence_version and f.expires_at>clock_timestamp() for share nowait;
  if not found then raise exception 'production_stale_fence'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  select * into binding from public.morpheuswire_media_creation_usages where attempt_id=p_attempt_id;
  if found then
    if binding.run_id is distinct from p_run_id or binding.owner_user_id is distinct from p_owner_user_id
      or binding.usage_job_id is distinct from p_usage_job_id or binding.request_digest is distinct from p_request_digest
      or binding.category is distinct from p_category then raise exception 'production_media_creation_usage_conflict'; end if;
  else
    if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id)
      then raise exception 'production_media_creation_historical_attempt'; end if;
    select * into usage_row from public.morpheuswire_usage_jobs u where u.id=p_usage_job_id
      and u.project_id=budget.project_id and u.user_id=p_owner_user_id and u.pipeline_job_id=p_job_id
      and u.job_type='pipeline_run' and u.run_id=expected_stage and u.status='running'
      and u.started_at is not null and u.started_at<=clock_timestamp() and u.completed_at is null
      and u.created_at<=clock_timestamp() for share nowait;
    if not found then raise exception 'production_media_creation_current_usage_required'; end if;
    perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and payload->>'ms_director_usage_job_id'=p_usage_job_id::text;
    if not found then raise exception 'production_media_creation_current_usage_required'; end if;
    insert into public.morpheuswire_media_creation_usages(attempt_id,run_id,project_id,owner_user_id,usage_job_id,
      original_job_id,original_fence_token,original_fence_version,category,request_digest,usage_snapshot)
      values(p_attempt_id,p_run_id,budget.project_id,p_owner_user_id,p_usage_job_id,p_job_id,p_fence_token,p_fence_version,
        p_category,p_request_digest,to_jsonb(usage_row));
  end if;
  return public.morpheuswire_reserve_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,p_category,p_repair,
    p_request_digest,p_tariff_snapshot,p_revision_stamp,p_maximum_micro_usd,p_generated_ms,p_purpose,p_input_manifest);
end; $$;
revoke all on function public.morpheuswire_reserve_media_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid,uuid,uuid,bigint)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_media_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid,uuid,uuid,bigint) to service_role;

-- Fresh media uses the immutable creation binding. Historical records retain
-- the installed040000 check, without granting service access to its private core.
alter function public.morpheuswire_begin_media_request(uuid,uuid,uuid,uuid,uuid,bigint,text)
  rename to morpheuswire_begin_media_request_before_creation_usage;
revoke all on function public.morpheuswire_begin_media_request_before_creation_usage(uuid,uuid,uuid,uuid,uuid,bigint,text)
  from public,anon,authenticated,service_role;
create function public.morpheuswire_begin_media_request(p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_request_digest text) returns jsonb
language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if exists(select 1 from public.morpheuswire_media_creation_usages where attempt_id=p_attempt_id and run_id=p_run_id) then
    -- The row transition trigger enforces original wallet usage plus the exact
    -- current claim; the original pre040000 core retains all media grant checks.
    return public.morpheuswire_begin_media_request_before_usage_guard(p_run_id,p_owner_user_id,p_attempt_id,
      p_job_id,p_fence_token,p_fence_version,p_request_digest);
  end if;
  return public.morpheuswire_begin_media_request_before_creation_usage(p_run_id,p_owner_user_id,p_attempt_id,
    p_job_id,p_fence_token,p_fence_version,p_request_digest);
end; $$;
revoke all on function public.morpheuswire_begin_media_request(uuid,uuid,uuid,uuid,uuid,bigint,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_begin_media_request(uuid,uuid,uuid,uuid,uuid,bigint,text) to service_role;
commit;
