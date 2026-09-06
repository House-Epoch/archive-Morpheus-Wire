-- Failed HTTP outcomes are durable evidence; they never authorize a new POST.
begin;
alter table public.morpheuswire_production_attempts add column diagnostic_manifests jsonb not null default '[]';
create function public.morpheuswire_record_production_diagnostic(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_request_digest text,p_diagnostic_manifest jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.request_digest is distinct from p_request_digest then raise exception 'production_attempt_identity_conflict'; end if;
  if attempt.status not in ('submitting','reconcile_required','submitted','complete') then raise exception 'production_diagnostic_without_submission'; end if;
  if attempt.diagnostic_manifests @> jsonb_build_array(p_diagnostic_manifest) then return to_jsonb(attempt); end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_diagnostic_manifest->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact' and content_type='application/json'
    and metadata->>'role'='observation' and byte_size>0 and checksum_sha256=p_diagnostic_manifest->>'sha256'
    and p_diagnostic_manifest->>'media_type'=content_type
    and p_diagnostic_manifest->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_diagnostic_unavailable'; end if;
  update public.morpheuswire_production_attempts set diagnostic_manifests=diagnostic_manifests||jsonb_build_array(p_diagnostic_manifest),updated_at=now()
    where id=p_attempt_id returning * into attempt;
  return to_jsonb(attempt);
end;
$$;
revoke all on function public.morpheuswire_record_production_diagnostic(uuid,uuid,uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_record_production_diagnostic(uuid,uuid,uuid,text,jsonb) to service_role;
commit;
