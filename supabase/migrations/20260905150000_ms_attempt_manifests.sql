-- Exact cloud input/output identities travel with the paid attempt. Additive;
-- rollback disables the new dispatcher and preserves all purchased evidence.
begin;
alter table public.morpheuswire_production_attempts add column input_manifest jsonb;
alter table public.morpheuswire_production_attempts add column response_manifest jsonb;

create function public.morpheuswire_reserve_production_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_target_id text,p_category text,p_repair boolean,
  p_request_digest text,p_tariff_snapshot jsonb,p_revision_stamp jsonb,p_maximum_micro_usd bigint,
  p_generated_ms bigint,p_purpose text,p_input_manifest jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_input_manifest->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact' and content_type='application/json'
    and metadata->>'role'='manifest' and byte_size>0
    and checksum_sha256=p_input_manifest->>'sha256'
    and p_input_manifest->>'media_type'=content_type
    and p_input_manifest->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_input_manifest_unavailable'; end if;
  -- Reservation and the input pointer become visible with the outbox event in
  -- the same transaction. A crash cannot leave a dispatchable inputless call.
  perform public.morpheuswire_reserve_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,
    p_category,p_repair,p_request_digest,p_tariff_snapshot,p_revision_stamp,p_maximum_micro_usd,p_generated_ms,p_purpose);
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if attempt.input_manifest is not null then
    if attempt.input_manifest is distinct from p_input_manifest then raise exception 'production_input_manifest_conflict'; end if;
    return to_jsonb(attempt);
  end if;
  if attempt.status <> 'reserved' then raise exception 'production_input_manifest_too_late'; end if;
  update public.morpheuswire_production_attempts set input_manifest=p_input_manifest,updated_at=now()
    where id=p_attempt_id returning * into attempt;
  return to_jsonb(attempt);
end;
$$;

create function public.morpheuswire_begin_production_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_request_digest text
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.request_digest is distinct from p_request_digest then raise exception 'production_attempt_identity_conflict'; end if;
  if attempt.input_manifest is null then raise exception 'production_input_manifest_required'; end if;
  return public.morpheuswire_begin_production_submission(p_run_id,p_owner_user_id,p_attempt_id,p_job_id,
    p_fence_token,p_fence_version,p_request_digest);
end;
$$;

create function public.morpheuswire_record_production_response(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_request_digest text,
  p_provider_request_id text,p_response_manifest jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.request_digest is distinct from p_request_digest then raise exception 'production_attempt_identity_conflict'; end if;
  if attempt.provider_request_id is null or attempt.provider_request_id is distinct from p_provider_request_id
     or attempt.input_manifest is null or attempt.status not in ('submitted','complete') then
    raise exception 'production_response_without_receipt';
  end if;
  if attempt.response_manifest is not null then
    if attempt.response_manifest is distinct from p_response_manifest then raise exception 'production_response_manifest_conflict'; end if;
    return to_jsonb(attempt);
  end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_response_manifest->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact' and content_type='application/json'
    and metadata->>'role'='observation' and byte_size>0
    and checksum_sha256=p_response_manifest->>'sha256'
    and p_response_manifest->>'media_type'=content_type
    and p_response_manifest->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_response_manifest_unavailable'; end if;
  update public.morpheuswire_production_attempts set response_manifest=p_response_manifest,updated_at=now()
    where id=p_attempt_id returning * into attempt;
  return to_jsonb(attempt);
end;
$$;

revoke all on function public.morpheuswire_reserve_production_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb),
  public.morpheuswire_begin_production_request(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_record_production_response(uuid,uuid,uuid,text,text,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_production_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb),
  public.morpheuswire_begin_production_request(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_record_production_response(uuid,uuid,uuid,text,text,jsonb) to service_role;
commit;
