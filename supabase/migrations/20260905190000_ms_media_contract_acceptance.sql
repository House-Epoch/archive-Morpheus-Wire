-- Decoded provider contract evidence is distinct from visual owner approval.
-- Existing bought requests can register their immutable diagnostic on GET-only
-- recovery. Missing or warning-bearing proof can never create an acceptance.
begin;
create table public.morpheuswire_media_contract_checks (
  attempt_id uuid primary key references public.morpheuswire_production_attempts(id),
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  request_digest text not null,
  output_reference jsonb not null,
  diagnostic_reference jsonb not null,
  contract_warnings jsonb not null check (jsonb_typeof(contract_warnings)='array'),
  created_at timestamptz not null default now()
);
alter table public.morpheuswire_media_contract_checks enable row level security;
revoke all on public.morpheuswire_media_contract_checks from public,anon,authenticated,service_role;
grant select on public.morpheuswire_media_contract_checks to service_role;
create policy mw_media_contract_service on public.morpheuswire_media_contract_checks for select to service_role using (true);

create function public.morpheuswire_record_media_contract(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_request_digest text,
  p_output_reference jsonb,p_diagnostic_reference jsonb,p_contract_warnings jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  prior public.morpheuswire_media_contract_checks%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if not found or attempt.request_digest is distinct from p_request_digest or attempt.category not in ('image','video')
    or attempt.status not in ('submitted','complete','reconcile_required') or attempt.provider_request_id is null
    or not (attempt.diagnostic_manifests @> jsonb_build_array(p_diagnostic_reference))
    then raise exception 'production_media_contract_attempt_conflict'; end if;
  if jsonb_typeof(p_contract_warnings) is distinct from 'array'
    then raise exception 'production_media_contract_invalid'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_diagnostic_reference->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact' and content_type='application/json'
    and metadata->>'role'='observation' and byte_size>0 and checksum_sha256=p_diagnostic_reference->>'sha256'
    and p_diagnostic_reference->>'media_type'=content_type
    and p_diagnostic_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_media_contract_diagnostic_unavailable'; end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_output_reference->>'artifact_id')::uuid
    and project_id=budget.project_id and asset_kind='ms_artifact'
    and metadata->>'role'=case when attempt.category='image' then 'frame' else 'clip' end
    and byte_size>0 and checksum_sha256=p_output_reference->>'sha256' and content_type=p_output_reference->>'media_type'
    and p_output_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found or (attempt.status='complete' and attempt.artifact_id is distinct from (p_output_reference->>'artifact_id')::uuid)
    then raise exception 'production_media_contract_output_unavailable'; end if;
  select * into prior from public.morpheuswire_media_contract_checks where attempt_id=p_attempt_id;
  if found then
    if prior.run_id is distinct from p_run_id or prior.request_digest is distinct from p_request_digest
      or prior.output_reference is distinct from p_output_reference or prior.diagnostic_reference is distinct from p_diagnostic_reference
      or prior.contract_warnings is distinct from p_contract_warnings
      then raise exception 'production_media_contract_identity_conflict'; end if;
    return to_jsonb(prior);
  end if;
  insert into public.morpheuswire_media_contract_checks(attempt_id,run_id,request_digest,output_reference,diagnostic_reference,contract_warnings)
    values(p_attempt_id,p_run_id,p_request_digest,p_output_reference,p_diagnostic_reference,p_contract_warnings) returning * into prior;
  return to_jsonb(prior);
end; $$;
revoke execute on function public.morpheuswire_record_media_contract(uuid,uuid,uuid,text,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_record_media_contract(uuid,uuid,uuid,text,jsonb,jsonb,jsonb) to service_role;

create function public.morpheuswire_require_clean_media_acceptance()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare attempt_key uuid; attempt public.morpheuswire_production_attempts%rowtype;
  proof public.morpheuswire_media_contract_checks%rowtype;
begin
  if tg_table_name='morpheuswire_production_clip_acceptances' then
    attempt_key:=(new.record->>'video_attempt_id')::uuid;
  elsif new.record->>'operation'='reuse' then
    -- Reuse inherits the original paid bytes and their contract, including
    -- pre-migration history. It cannot launder an unresolved format warning.
    select (record->>'image_attempt_id')::uuid into attempt_key
      from public.morpheuswire_production_frame_acceptances
      where run_id=new.run_id and record->'artifact'=new.record->'artifact'
        and record->>'image_attempt_id' is not null order by created_at limit 1;
  else attempt_key:=(new.record->>'image_attempt_id')::uuid; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=attempt_key and run_id=new.run_id for update;
  if not found or attempt.status<>'complete' or attempt.outcome<>'delivered'
    or attempt.artifact_id is distinct from (new.record#>>'{artifact,artifact_id}')::uuid
    then raise exception 'production_media_contract_attempt_unsettled'; end if;
  select * into proof from public.morpheuswire_media_contract_checks where attempt_id=attempt_key and run_id=new.run_id;
  if not found or proof.request_digest is distinct from attempt.request_digest
    or proof.output_reference is distinct from new.record->'artifact'
    or not (attempt.diagnostic_manifests @> jsonb_build_array(proof.diagnostic_reference))
    then raise exception 'production_media_contract_proof_required'; end if;
  if proof.contract_warnings<>'[]'::jsonb then raise exception 'production_media_contract_warning_unresolved'; end if;
  return new;
end; $$;
revoke execute on function public.morpheuswire_require_clean_media_acceptance() from public,anon,authenticated;
create trigger mw_frame_media_contract before insert on public.morpheuswire_production_frame_acceptances
  for each row execute function public.morpheuswire_require_clean_media_acceptance();
create trigger mw_clip_media_contract before insert on public.morpheuswire_production_clip_acceptances
  for each row execute function public.morpheuswire_require_clean_media_acceptance();
commit;
