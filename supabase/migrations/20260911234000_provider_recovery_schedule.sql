-- A bounded unavailable-response schedule independent of disposable workers.
begin;
alter table public.morpheuswire_provider_recovery drop constraint morpheuswire_provider_recovery_status_check;
alter table public.morpheuswire_provider_recovery add constraint morpheuswire_provider_recovery_status_check
  check(status in ('waiting','response_unavailable','recovered','reconciliation_required'));

create function public.morpheuswire_provider_recovery_step(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,
  p_action text,p_observation jsonb default '{}'::jsonb)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare claim jsonb; attempt jsonb; saved public.morpheuswire_provider_recovery;
  t timestamptz:=clock_timestamp(); first_seen timestamptz; prior_status text; delay integer; reason text;
begin
  claim:=public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  select to_jsonb(x) into attempt from public.morpheuswire_production_attempts x where id=p_attempt_id and run_id=p_run_id;
  if attempt->>'provider_request_id' is null then raise exception 'provider_recovery_identity_missing'; end if;
  select * into saved from public.morpheuswire_provider_recovery where attempt_id=p_attempt_id for update;
  prior_status:=saved.status;
  if saved.attempt_id is not null and (saved.trace_id<>p_run_id or saved.owner_user_id<>p_owner_user_id
    or saved.provider_request_id<>attempt->>'provider_request_id') then raise exception 'provider_recovery_identity_conflict'; end if;
  if p_action='claim' then
    if saved.attempt_id is null then return jsonb_build_object('check_allowed',true); end if;
    if saved.status<>'waiting' then return to_jsonb(saved)||jsonb_build_object('check_allowed',saved.status='recovered'); end if;
    if saved.next_check_at>t or saved.check_lease_expires_at>t then
      return to_jsonb(saved)||jsonb_build_object('check_allowed',false,'next_check_at',greatest(saved.next_check_at,saved.check_lease_expires_at));
    end if;
    update public.morpheuswire_provider_recovery set check_token=gen_random_uuid(),check_lease_expires_at=t+interval '90 seconds',updated_at=t
      where attempt_id=p_attempt_id returning * into saved;
    return to_jsonb(saved)||jsonb_build_object('check_allowed',true);
  elsif p_action='unavailable' then
    if not coalesce(attempt->'diagnostic_manifests','[]'::jsonb) @> jsonb_build_array(p_observation->'diagnostic_reference')
      or p_observation->>'provider_request_id' is distinct from attempt->>'provider_request_id'
      or p_observation->>'request_digest' is distinct from attempt->>'request_digest' then
      raise exception 'provider_recovery_evidence_mismatch';
    end if;
    first_seen:=(p_observation->>'first_unavailable_at')::timestamptz;
    if first_seen is null or first_seen>t then raise exception 'provider_recovery_time_invalid'; end if;
    if saved.status in ('response_unavailable','reconciliation_required') then return to_jsonb(saved); end if;
    if saved.check_token is not null and saved.check_token::text is distinct from p_observation->>'check_token' then
      raise exception 'provider_recovery_stale_check';
    end if;
    insert into public.morpheuswire_provider_recovery(attempt_id,trace_id,project_id,owner_user_id,provider_request_id,
      status,first_unavailable_at,last_checked_at,next_check_at,expires_at,check_count,diagnostic_reference)
    values(p_attempt_id,p_run_id,claim->>'project_id',p_owner_user_id,attempt->>'provider_request_id','waiting',
      first_seen,t,least(t+interval '120 seconds',first_seen+interval '10 minutes'),first_seen+interval '10 minutes',1,p_observation->'diagnostic_reference')
    on conflict(attempt_id) do update set last_checked_at=t,check_count=morpheuswire_provider_recovery.check_count+1,
      diagnostic_reference=excluded.diagnostic_reference,check_token=null,check_lease_expires_at=null,updated_at=t
    returning * into saved;
    delay:=least(240,120*saved.check_count);
    if t>=saved.expires_at and p_observation->>'failure_class'='provider_response_unavailable' then
      update public.morpheuswire_provider_recovery set status='response_unavailable',next_check_at=null,updated_at=t
        where attempt_id=p_attempt_id returning * into saved;
    else
      update public.morpheuswire_provider_recovery set next_check_at=least(t+make_interval(secs=>delay),expires_at),updated_at=t
        where attempt_id=p_attempt_id returning * into saved;
    end if;
  elsif p_action in ('recovered','check_failed') then
    if saved.attempt_id is null then return '{}'::jsonb; end if;
    if saved.check_token is not null and saved.check_token::text is distinct from p_observation->>'check_token' then
      raise exception 'provider_recovery_stale_check';
    end if;
    if p_action='recovered' and attempt->>'response_manifest' is null then raise exception 'provider_recovery_response_not_persisted'; end if;
    update public.morpheuswire_provider_recovery set
      status=case when p_action='recovered' then 'recovered' when t>=expires_at then 'reconciliation_required' else status end,
      last_checked_at=t,check_count=check_count+1,check_token=null,check_lease_expires_at=null,
      next_check_at=case when p_action='recovered' or t>=expires_at then null else least(t+interval '240 seconds',expires_at) end,updated_at=t
      where attempt_id=p_attempt_id returning * into saved;
  else raise exception 'provider_recovery_action_invalid'; end if;
  reason:=case saved.status when 'response_unavailable' then 'provider_response_unavailable'
    when 'reconciliation_required' then 'provider_recovery_window_exhausted'
    when 'recovered' then 'provider_response_recovered' else 'provider_recovery_window_active' end;
  -- The outbox projects this committed recovery state. Telemetry never gates it.
  return to_jsonb(saved)||jsonb_build_object('reason_code',reason);
end $$;
revoke all on function public.morpheuswire_provider_recovery_step(uuid,uuid,uuid,uuid,uuid,bigint,text,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_provider_recovery_step(uuid,uuid,uuid,uuid,uuid,bigint,text,jsonb) to service_role;
commit;
