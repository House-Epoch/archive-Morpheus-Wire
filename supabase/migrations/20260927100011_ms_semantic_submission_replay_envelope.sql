-- This additive evidence is scoped only to Story Atom's semantic submission
-- journal. It does not describe payment or provider-attempt semantics.
alter table public.morpheuswire_semantic_submissions
  add column semantic_validation_envelope_reference jsonb;

create function public.morpheuswire_guard_semantic_validation_envelope_immutable()
returns trigger language plpgsql set search_path=public,pg_temp as $$
begin
 if old.semantic_validation_envelope_reference is not null
   and new.semantic_validation_envelope_reference is distinct from old.semantic_validation_envelope_reference
   then raise exception 'semantic_validation_envelope_immutable'; end if;
 return new;
end $$;
create trigger semantic_validation_envelope_immutable
 before update of semantic_validation_envelope_reference on public.morpheuswire_semantic_submissions
 for each row execute function public.morpheuswire_guard_semantic_validation_envelope_immutable();

create table public.morpheuswire_semantic_validation_evidence (
 id uuid primary key,
 submission_id uuid not null references public.morpheuswire_semantic_submissions(id),
 recorded_by_job_id uuid not null references public.morpheuswire_pipeline_jobs(id),
 event_type text not null check(event_type in
   ('validation_result_observed','call_agent_exception_after_response','envelope_write_failed')),
 evidence jsonb not null,
 created_at timestamptz not null default clock_timestamp()
);
alter table public.morpheuswire_semantic_validation_evidence enable row level security;
revoke all on public.morpheuswire_semantic_validation_evidence from public,anon,authenticated;
grant select on public.morpheuswire_semantic_validation_evidence to service_role;

create function public.morpheuswire_guard_semantic_validation_evidence_immutable()
returns trigger language plpgsql set search_path=public,pg_temp as $$
begin raise exception 'semantic_validation_evidence_immutable'; end $$;
create trigger semantic_validation_evidence_immutable
 before update or delete on public.morpheuswire_semantic_validation_evidence
 for each row execute function public.morpheuswire_guard_semantic_validation_evidence_immutable();

create function public.morpheuswire_record_semantic_validation_envelope(
 p_project_id text,p_owner_user_id uuid,p_job_key text,p_fence_token uuid,p_fence_version bigint,
 p_id uuid,p_reference jsonb)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare s public.morpheuswire_semantic_submissions%rowtype;
 j public.morpheuswire_pipeline_jobs%rowtype;
begin
 perform pg_advisory_xact_lock(hashtextextended(p_project_id,0));
 perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id;
 if not found then raise exception 'semantic_submission_forbidden'; end if;
 select * into j from public.morpheuswire_pipeline_jobs where project_id=p_project_id
   and owner_user_id=p_owner_user_id and job_key=p_job_key for update;
 if not found or j.status<>'running' or coalesce(j.cancel_requested,false)
   then raise exception 'semantic_validation_job_stopped'; end if;
 perform 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id
   and status='held' and owner_job_id=j.id and lease_token=p_fence_token
   and fence_version=p_fence_version and expires_at>clock_timestamp() for update;
 if not found then raise exception 'semantic_validation_stale_fence'; end if;
 select * into s from public.morpheuswire_semantic_submissions where id=p_id
   and project_id=p_project_id and owner_user_id=p_owner_user_id for update;
 if not found or s.state not in ('response_received','validated','accepted')
   then raise exception 'semantic_validation_response_required'; end if;
 perform 1 from public.morpheuswire_project_assets where id=(p_reference->>'artifact_id')::uuid
   and project_id=p_project_id and asset_kind='ms_artifact'
   and metadata->>'namespace'='semantic-submissions'
   and metadata->>'role'='semantic-validation-envelope'
   and checksum_sha256=p_reference->>'sha256' and content_type='application/json'
   and p_reference->>'media_type'=content_type and byte_size>0
   and p_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
 if not found then raise exception 'semantic_validation_envelope_unavailable'; end if;
 if s.semantic_validation_envelope_reference is not null then
   if s.semantic_validation_envelope_reference is distinct from p_reference
     then raise exception 'semantic_validation_envelope_immutable'; end if;
   return to_jsonb(s);
 end if;
 update public.morpheuswire_semantic_submissions set
   semantic_validation_envelope_reference=p_reference where id=p_id returning * into s;
 return to_jsonb(s);
end $$;
revoke all on function public.morpheuswire_record_semantic_validation_envelope(text,uuid,text,uuid,bigint,uuid,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_record_semantic_validation_envelope(text,uuid,text,uuid,bigint,uuid,jsonb)
  to service_role;

create function public.morpheuswire_record_semantic_validation_evidence(
 p_project_id text,p_owner_user_id uuid,p_job_key text,p_fence_token uuid,p_fence_version bigint,
 p_id uuid,p_event_type text,p_evidence_id uuid,p_evidence jsonb)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare s public.morpheuswire_semantic_submissions%rowtype;
 j public.morpheuswire_pipeline_jobs%rowtype;
begin
 perform pg_advisory_xact_lock(hashtextextended(p_project_id,0));
 perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id;
 if not found then raise exception 'semantic_submission_forbidden'; end if;
 select * into j from public.morpheuswire_pipeline_jobs where project_id=p_project_id
   and owner_user_id=p_owner_user_id and job_key=p_job_key for update;
 if not found or j.status<>'running' or coalesce(j.cancel_requested,false)
   then raise exception 'semantic_validation_job_stopped'; end if;
 perform 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id
   and status='held' and owner_job_id=j.id and lease_token=p_fence_token
   and fence_version=p_fence_version and expires_at>clock_timestamp() for update;
 if not found then raise exception 'semantic_validation_stale_fence'; end if;
 select * into s from public.morpheuswire_semantic_submissions where id=p_id
   and project_id=p_project_id and owner_user_id=p_owner_user_id for update;
 if not found or s.state not in ('response_received','validated','accepted')
   then raise exception 'semantic_validation_response_required'; end if;
 if p_event_type not in ('validation_result_observed','call_agent_exception_after_response','envelope_write_failed')
   then raise exception 'semantic_validation_event_type_invalid'; end if;
 if p_event_type='validation_result_observed' and (
   coalesce(p_evidence->>'outcome','') not in ('complete','incomplete','unparsed')
   or p_evidence->>'sequence' is distinct from s.identity->>'sequence'
   or p_evidence->>'receipt_hash' is distinct from s.identity->>'receipt_hash')
   then raise exception 'semantic_validation_result_evidence_invalid'; end if;
 if p_event_type='call_agent_exception_after_response' and (
   s.state<>'response_received' or coalesce(p_evidence->>'phase','')<>'storyatom_call_agent'
   or coalesce(p_evidence->>'exception_type','') !~ '^[A-Za-z_][A-Za-z0-9_.]{0,159}$'
   or p_evidence->>'sequence' is distinct from s.identity->>'sequence')
   then raise exception 'semantic_validation_exception_evidence_invalid'; end if;
 if p_event_type='envelope_write_failed' and (
   coalesce(p_evidence->>'phase','') not in ('envelope_materialization','storage_artifact_write','journal_reference_write')
   or coalesce(p_evidence->>'error_type','') !~ '^[A-Za-z_][A-Za-z0-9_.]{0,159}$')
   then raise exception 'semantic_validation_write_failure_evidence_invalid'; end if;
 insert into public.morpheuswire_semantic_validation_evidence
   (id,submission_id,recorded_by_job_id,event_type,evidence)
 values(p_evidence_id,s.id,j.id,p_event_type,p_evidence);
 return jsonb_build_object('id',p_evidence_id,'submission_id',s.id,'event_type',p_event_type,
   'evidence',p_evidence,'created_at',clock_timestamp());
end $$;
revoke all on function public.morpheuswire_record_semantic_validation_evidence(text,uuid,text,uuid,bigint,uuid,text,uuid,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_record_semantic_validation_evidence(text,uuid,text,uuid,bigint,uuid,text,uuid,jsonb)
  to service_role;
