-- Normalize only an exact outer JSON code fence from a settled AV receipt.
begin;
create table public.morpheuswire_av_report_normalizations (
 attempt_id uuid primary key references public.morpheuswire_production_attempts(id),
 run_id uuid not null references public.morpheuswire_production_budgets(id),
 original_reference jsonb not null, report_reference jsonb not null,
 response_reference jsonb not null, actor text not null check(actor='machine'),
 created_at timestamptz not null default now()
);
alter table public.morpheuswire_av_report_normalizations enable row level security;
revoke all on public.morpheuswire_av_report_normalizations from public,anon,authenticated,service_role;
grant select on public.morpheuswire_av_report_normalizations to service_role;
create trigger av_report_normalization_immutable before update or delete
 on public.morpheuswire_av_report_normalizations for each row execute function public.morpheuswire_av_authorization_immutable();

create function public.morpheuswire_record_av_report_normalization(
 p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_original_reference jsonb,
 p_original_canonical text,p_response_canonical text,p_report_reference jsonb,p_report_canonical text,
 p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns void language plpgsql security definer set search_path=public,pg_temp as $$
declare b public.morpheuswire_production_budgets%rowtype;
 a public.morpheuswire_production_attempts%rowtype;
 old_report jsonb; new_report jsonb; response jsonb; body text; findings jsonb;
 prior public.morpheuswire_av_report_normalizations%rowtype;
begin
 select * into b from public.morpheuswire_production_budgets where id=p_run_id and owner_user_id=p_owner_user_id for update;
 if not found then raise exception 'production_run_forbidden'; end if;
 perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
 select * into a from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for share;
 if not found or a.status<>'complete' or a.outcome<>'delivered' or a.actual_micro_usd is null
   or a.artifact_id is distinct from (p_original_reference->>'artifact_id')::uuid
   or a.tariff_snapshot->>'operation' is distinct from 'av_observation' then raise exception 'av_settled_report_required'; end if;
 old_report:=public.morpheuswire_automatic_document(b.project_id,p_original_reference,p_original_canonical,'observation');
 new_report:=public.morpheuswire_automatic_document(b.project_id,p_report_reference,p_report_canonical,'observation');
 response:=public.morpheuswire_automatic_document(b.project_id,a.response_manifest,p_response_canonical,'observation');
 if response->>'id' is distinct from a.provider_request_id or response->>'status' is distinct from 'succeeded'
   or old_report->'provider_response_reference' is distinct from a.response_manifest
   or old_report->>'request_digest' is distinct from a.request_digest
   or old_report->>'format' is distinct from 'ms.operator_av_report/v1'
   or old_report->'findings' is distinct from 'null'::jsonb
   or jsonb_typeof(old_report->'contract_warnings') is distinct from 'array'
   or jsonb_array_length(old_report->'contract_warnings')=0
   or jsonb_typeof(response->'output') is distinct from 'array'
   then raise exception 'av_exact_wrapped_report_required'; end if;
 if exists(select 1 from jsonb_array_elements(response->'output') v where jsonb_typeof(v)<>'string')
   then raise exception 'av_exact_wrapped_report_required'; end if;
 select btrim(string_agg(v,'' order by n), E' \t\r\n') into body
   from jsonb_array_elements_text(response->'output') with ordinality as chunks(v,n);
 if left(body,8)<>E'```json\n' or right(body,4)<>E'\n```' then raise exception 'av_exact_wrapped_report_required'; end if;
 findings:=substring(body from 9 for length(body)-12)::jsonb;
 if jsonb_typeof(findings) is distinct from 'object'
   or findings->>'source_sha256' is distinct from old_report#>>'{source_reference,sha256}'
   or findings->'automatic_acceptance' is distinct from 'false'::jsonb
   or jsonb_typeof(findings->'visual_findings') is distinct from 'array'
   or jsonb_typeof(findings->'dialogue') is distinct from 'array'
   or jsonb_typeof(findings->'speaker_matches') is distinct from 'array'
   or jsonb_typeof(findings->'uncertainties') is distinct from 'array'
   or jsonb_array_length(findings->'uncertainties')=0
   or new_report is distinct from old_report||jsonb_build_object('findings',findings,'contract_warnings','[]'::jsonb)
   then raise exception 'av_normalization_changed_findings'; end if;
 select * into prior from public.morpheuswire_av_report_normalizations where attempt_id=p_attempt_id;
 if found then
   if prior.run_id is distinct from p_run_id or prior.original_reference is distinct from p_original_reference
     or prior.report_reference is distinct from p_report_reference or prior.response_reference is distinct from a.response_manifest
     then raise exception 'av_normalization_conflict'; end if;
   return;
 end if;
 insert into public.morpheuswire_av_report_normalizations(attempt_id,run_id,original_reference,report_reference,response_reference,actor)
 values(p_attempt_id,p_run_id,p_original_reference,p_report_reference,a.response_manifest,'machine');
end; $$;
revoke all on function public.morpheuswire_record_av_report_normalization(uuid,uuid,uuid,jsonb,text,text,jsonb,text,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_record_av_report_normalization(uuid,uuid,uuid,jsonb,text,text,jsonb,text,uuid,uuid,bigint) to service_role;
CREATE OR REPLACE FUNCTION public.morpheuswire_require_clip_av_evidence(p_run_id uuid, p_owner_user_id uuid, p_source jsonb, p_evidence jsonb)
 RETURNS void
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  report jsonb; proof jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_run_forbidden'; end if;
  proof:=p_evidence->'av_observation';
  if proof is null or p_evidence->'source' is distinct from p_source then raise exception 'machine_full_av_required'; end if;
  report:=public.morpheuswire_automatic_document(budget.project_id,proof->'report_reference',
    p_evidence->>'full_av_report_canonical','observation');
  select * into attempt from public.morpheuswire_production_attempts
    where id=(proof->>'attempt_id')::uuid and run_id=p_run_id for share;
  if not found or attempt.category is distinct from 'agent' or attempt.status is distinct from 'complete'
    or attempt.outcome is distinct from 'delivered' or attempt.actual_micro_usd is null
    or attempt.provider_request_id is null or attempt.terminal_receipt is null
    or (attempt.artifact_id is distinct from (proof#>>'{report_reference,artifact_id}')::uuid
      and not exists(select 1 from public.morpheuswire_av_report_normalizations n
        where n.attempt_id=attempt.id and n.run_id=p_run_id
          and n.original_reference->>'artifact_id'=attempt.artifact_id::text
          and n.report_reference=proof->'report_reference' and n.response_reference=attempt.response_manifest))
    or attempt.target_id is distinct from (p_source->>'artifact_id')||':av_audit'
    or report->>'format' is distinct from 'ms.operator_av_report/v1'
    or report->>'request_profile_id' is distinct from 'gemini31_av_24fps_v1'
    or report->'source_reference' is distinct from p_source or report->'contract_warnings' is distinct from '[]'::jsonb
    or report#>>'{findings,source_sha256}' is distinct from p_source->>'sha256'
    or report->>'request_digest' is distinct from attempt.request_digest
    or report->>'provider_request_id' is distinct from attempt.provider_request_id
    or report->'provider_response_reference' is distinct from attempt.response_manifest
    or report is distinct from p_evidence->'full_av_report'
    or not exists(select 1 from public.morpheuswire_av_observation_authorizations a
      where a.attempt_id=attempt.id and a.run_id=p_run_id and a.approval->'source_reference'=p_source)
    or not exists(select 1 from public.morpheuswire_token_usage u where u.id=attempt.id
      and u.usage_job_id=attempt.usage_job_id and u.user_id=p_owner_user_id and u.project_id=budget.project_id)
    then raise exception 'machine_full_av_settlement_mismatch'; end if;
end; $function$;
commit;
