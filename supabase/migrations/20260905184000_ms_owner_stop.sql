-- Only the live fenced worker may release a reservation that never crossed
-- the submission boundary. Submitted/uncertain attempts retain money and IDs.
begin;
alter table public.morpheuswire_production_attempts add column stopped_before_submission jsonb;

create function public.morpheuswire_request_production_stop(p_run_id uuid,p_owner_user_id uuid,p_original_job_id uuid)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  original public.morpheuswire_pipeline_jobs%rowtype; cleanup public.morpheuswire_pipeline_jobs%rowtype; hint jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.user_projects where id=budget.project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  select * into original from public.morpheuswire_pipeline_jobs where id=p_original_job_id for update;
  if not found or original.project_id is distinct from budget.project_id or original.owner_user_id is distinct from p_owner_user_id
    or original.payload#>>'{ms_director,run_id}' is distinct from p_run_id::text
    or original.payload#>>'{ms_director,mode}' is distinct from 'ms.director'
    then raise exception 'production_stop_job_forbidden'; end if;
  -- Original worker retains its claim to terminate the subprocess. Unclaimed
  -- rows park atomically with a distinct claimable, unpaid cleanup job.
  update public.morpheuswire_pipeline_jobs set cancel_requested=true,
    status=case when original.status in ('running','cancel_requested') then 'cancel_requested' else 'error' end,
    message='Stopped by user; reserved work cleanup queued',updated_at=now(),
    payload=payload||jsonb_build_object('cancel_requested',true,'cancelRequested',true) where id=p_original_job_id;
  hint:=jsonb_build_object('format','ms.director_stop/v1','run_id',p_run_id,'original_job_id',p_original_job_id,
    'original_job_key',original.job_key,'original_usage_job_id',original.payload->>'ms_director_usage_job_id',
    'requested_by',p_owner_user_id,'requested_at',clock_timestamp());
  insert into public.morpheuswire_pipeline_jobs(project_id,job_key,owner_user_id,status,target_phase,active_phase,progress,message,payload,cancel_requested)
    values(budget.project_id,'production_stop',p_owner_user_id,'queued',0,0,0,'Reconciling stopped production reservations',
      jsonb_build_object('ms_director_stop',hint),false)
    on conflict(project_id,job_key) do update set status='queued',cancel_requested=false,progress=0,
      payload=excluded.payload,result='{}',message=excluded.message,owner_user_id=excluded.owner_user_id,
      target_phase=0,active_phase=0,attempt_count=0,next_eligible_at=null,completed_at=null,updated_at=now()
      where morpheuswire_pipeline_jobs.status not in ('queued','running','cancel_requested');
  select * into cleanup from public.morpheuswire_pipeline_jobs where project_id=budget.project_id and job_key='production_stop';
  if cleanup.payload#>>'{ms_director_stop,run_id}' is distinct from p_run_id::text
    then raise exception 'production_stop_cleanup_conflict'; end if;
  return jsonb_build_object('cleanup_job_id',cleanup.id,'status',cleanup.status,'run_id',p_run_id);
end; $$;

create function public.morpheuswire_stop_unsubmitted_production(p_run_id uuid,p_owner_user_id uuid,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  wallet public.morpheuswire_media_item_charges%rowtype;
  marker jsonb; released jsonb; canceled jsonb:='[]'; wallet_count integer;
begin
  -- Same first lock as begin_submission: cancellation and POST authorization
  -- cannot both win. A canceled request never crosses the irreversible edge.
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.user_projects where id=budget.project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  perform 1 from public.morpheuswire_pipeline_jobs j where j.id=p_job_id and j.project_id=budget.project_id
    and j.owner_user_id=p_owner_user_id and (
      (j.status in ('running','cancel_requested','error') and j.cancel_requested=true)
      or (j.status='running' and j.job_key='production_stop' and j.payload#>>'{ms_director_stop,format}'='ms.director_stop/v1'
        and j.payload#>>'{ms_director_stop,run_id}'=p_run_id::text
        and j.payload#>>'{ms_director_stop,requested_by}'=p_owner_user_id::text
        and exists(select 1 from public.morpheuswire_pipeline_jobs original
          where original.id=(j.payload#>>'{ms_director_stop,original_job_id}')::uuid
            and original.project_id=budget.project_id and original.owner_user_id=p_owner_user_id and original.cancel_requested=true)));
  if not found then raise exception 'production_owner_stop_required'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id and status='held'
    and lease_token=p_fence_token and fence_version=p_fence_version and owner_job_id=p_job_id
    and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  marker:=jsonb_build_object('format','ms.owner_stop_before_submission/v1','reason','owner_stop',
    'job_id',p_job_id,'fence_token',p_fence_token,'fence_version',p_fence_version,'stopped_at',clock_timestamp());
  for attempt in select * from public.morpheuswire_production_attempts where run_id=p_run_id and status='reserved'
    order by id for update loop
    if attempt.job_id is not null or attempt.fence_token is not null or attempt.provider_request_id is not null
      or attempt.receipt is not null or attempt.response_manifest is not null or attempt.terminal_receipt is not null
      then raise exception 'production_stop_submission_uncertain'; end if;
    wallet_count:=0;
    for wallet in select * from public.morpheuswire_media_item_charges
      where metadata->>'production_attempt_id'=attempt.id::text order by id for update loop
      wallet_count:=wallet_count+1;
      if wallet_count>1 or wallet.user_id is distinct from p_owner_user_id or wallet.project_id is distinct from budget.project_id
        or wallet.metadata->>'production_run_id' is distinct from p_run_id::text or attempt.category not in ('image','video')
        or wallet.item_id is distinct from attempt.target_id or wallet.input_hash is distinct from attempt.request_digest
        or wallet.provider is distinct from attempt.tariff_snapshot->>'provider' or wallet.model is distinct from attempt.tariff_snapshot->>'model'
        or (attempt.media_wallet is not null and ((attempt.media_wallet->>'item_charge_id')::uuid is distinct from wallet.id
          or (wallet.status='reserved' and (attempt.media_wallet->>'lease_token')::uuid is distinct from wallet.lease_token)))
        or wallet.provider_request_id is not null or wallet.artifact_content_hash is not null
        or wallet.status not in ('reserved','pending','cancelled')
        then raise exception 'production_stop_wallet_uncertain'; end if;
      if wallet.status='reserved' then
        if wallet.lease_token is null then raise exception 'production_stop_wallet_uncertain'; end if;
        released:=public.economy_release_media_item(wallet.id,wallet.lease_token,'owner_stop_before_submission',marker);
        if released->>'transitioned' is distinct from 'true' then raise exception 'production_stop_wallet_release_failed'; end if;
      elsif wallet.reserved_credits<>0 or wallet.settled_credits<>0 then
        raise exception 'production_stop_wallet_uncertain';
      end if;
      update public.morpheuswire_media_item_charges set status='cancelled',updated_at=now(),
        metadata=metadata||jsonb_build_object('stopped_before_submission',marker) where id=wallet.id;
    end loop;
    if attempt.media_wallet is not null and wallet_count<>1 then raise exception 'production_stop_wallet_missing'; end if;
    perform public.morpheuswire_cancel_production_attempt(p_run_id,p_owner_user_id,attempt.id);
    update public.morpheuswire_production_attempts set stopped_before_submission=marker where id=attempt.id;
    canceled:=canceled||jsonb_build_array(attempt.id);
  end loop;
  return jsonb_build_object('canceled_attempt_ids',canceled,'unresolved_attempts',
    (select count(*) from public.morpheuswire_production_attempts where run_id=p_run_id and status not in ('complete','canceled')));
end; $$;

-- Called only after incremental wallet reconciliation. Do not strand historic
-- usage rows when a later claim settles their exact attempts; never close an
-- attribution which still owns an unsubmitted or uncertain provider request.
create function public.morpheuswire_finish_production_usage(p_run_id uuid,p_owner_user_id uuid,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_usage_job_id uuid,p_status text)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; usage public.morpheuswire_usage_jobs%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and project_id=budget.project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_claim_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences f where f.project_id=budget.project_id
    and f.fence_version=p_fence_version and (
      (f.status='held' and f.lease_token=p_fence_token and f.owner_job_id=p_job_id and f.expires_at>clock_timestamp())
      or (f.status='released' and exists(select 1 from public.morpheuswire_pipeline_jobs j where j.id=p_job_id
        and j.payload#>>'{ms_director_terminal_claim,fence_token}'=p_fence_token::text
        and j.payload#>>'{ms_director_terminal_claim,fence_version}'=p_fence_version::text
        and j.payload#>>'{ms_director_terminal_claim,job_id}'=p_job_id::text
        and j.status in ('complete','error','queued')
        and coalesce(j.payload#>>'{ms_director,run_id}',j.payload#>>'{ms_director_stop,run_id}')=p_run_id::text))) for share;
  if not found then raise exception 'production_stale_fence'; end if;
  if p_status is null or p_status not in ('succeeded','canceled') then raise exception 'production_usage_status_invalid'; end if;
  select * into usage from public.morpheuswire_usage_jobs where id=p_usage_job_id for update;
  if not found or usage.project_id is distinct from budget.project_id or usage.user_id is distinct from p_owner_user_id
    or (usage.pipeline_job_id is distinct from p_job_id and not exists(select 1 from public.morpheuswire_production_attempts
      where run_id=p_run_id and usage_job_id=p_usage_job_id)
      and not exists(select 1 from public.morpheuswire_pipeline_jobs j where j.id=p_job_id and j.job_key='production_stop'
        and j.payload#>>'{ms_director_stop,run_id}'=p_run_id::text
        and j.payload#>>'{ms_director_stop,original_job_id}'=usage.pipeline_job_id::text))
    then raise exception 'production_usage_forbidden'; end if;
  if exists(select 1 from public.morpheuswire_production_attempts where usage_job_id=p_usage_job_id and status not in ('complete','canceled'))
    or exists(select 1 from public.morpheuswire_media_item_charges where usage_job_id=p_usage_job_id and status in ('pending','reserved'))
    then return jsonb_build_object('closed',false,'reason','unresolved_attempts'); end if;
  update public.morpheuswire_usage_jobs set status=p_status,completed_at=now() where id=p_usage_job_id and status='running';
  return jsonb_build_object('closed',true,'usage_job_id',p_usage_job_id);
end; $$;
revoke all on function public.morpheuswire_request_production_stop(uuid,uuid,uuid),
  public.morpheuswire_stop_unsubmitted_production(uuid,uuid,uuid,uuid,bigint),
  public.morpheuswire_finish_production_usage(uuid,uuid,uuid,uuid,bigint,uuid,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_request_production_stop(uuid,uuid,uuid),
  public.morpheuswire_stop_unsubmitted_production(uuid,uuid,uuid,uuid,bigint),
  public.morpheuswire_finish_production_usage(uuid,uuid,uuid,uuid,bigint,uuid,text) to service_role;
commit;
