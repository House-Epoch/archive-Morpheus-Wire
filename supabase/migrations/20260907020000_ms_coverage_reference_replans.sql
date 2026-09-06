-- Explicit pre-media coverage-reference revision. No request, reservation,
-- wallet, source, look, catalog or financial authority is rewritten here.
begin;

create table public.morpheuswire_coverage_replans (
  authorization_id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_runs(run_id) on delete restrict,
  project_id text not null references public.user_projects(id) on delete restrict,
  owner_user_id uuid not null references auth.users(id) on delete restrict,
  previous_context_reference jsonb not null,
  previous_coverage_reference jsonb not null,
  authorization_manifest jsonb not null,
  authorization_reference jsonb not null,
  context jsonb not null,
  context_reference jsonb not null,
  created_at timestamptz not null default now()
);
alter table public.morpheuswire_coverage_replans enable row level security;
revoke all on public.morpheuswire_coverage_replans from public,anon,authenticated,service_role;
grant select on public.morpheuswire_coverage_replans to service_role;
create policy mw_coverage_replan_read on public.morpheuswire_coverage_replans for select to service_role using(true);

create function public.morpheuswire_authorize_coverage_replan(
  p_project_id text,p_owner_user_id uuid,p_run_id uuid,p_expected_version bigint,
  p_authorization_canonical text,p_authorization_reference jsonb,
  p_previous_coverage_canonical text,p_context_canonical text,p_context_reference jsonb
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  prior public.morpheuswire_coverage_replans%rowtype;
  ancestor public.morpheuswire_coverage_replans%rowtype;
  proof jsonb; coverage jsonb; next_context jsonb; expected jsonb; original_stamp jsonb; previous_ref jsonb;
  identity uuid;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.project_id is distinct from p_project_id or budget.owner_user_id is distinct from p_owner_user_id
    then raise exception 'coverage_replan_forbidden'; end if;
  perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id for update nowait;
  if not found then raise exception 'coverage_replan_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id for update;
  if not found or run.owner_user_id is distinct from p_owner_user_id or run.project_id is distinct from p_project_id
    then raise exception 'coverage_replan_forbidden'; end if;
  if p_authorization_canonical is null or octet_length(p_authorization_canonical)>2097152
    or p_previous_coverage_canonical is null or octet_length(p_previous_coverage_canonical)>16777216
    or p_context_canonical is null or octet_length(p_context_canonical)>2097152
    then raise exception 'coverage_replan_proof_invalid'; end if;
  proof:=p_authorization_canonical::jsonb; coverage:=p_previous_coverage_canonical::jsonb; next_context:=p_context_canonical::jsonb;
  identity:=(proof->>'authorization_id')::uuid;
  perform public.morpheuswire_assert_production_artifact(p_project_id,p_authorization_reference,'manifest');
  perform public.morpheuswire_assert_production_artifact(p_project_id,p_context_reference,'manifest');
  if encode(sha256(convert_to(p_authorization_canonical,'UTF8')),'hex') is distinct from p_authorization_reference->>'sha256'
    or encode(sha256(convert_to(p_context_canonical,'UTF8')),'hex') is distinct from p_context_reference->>'sha256'
    or proof->>'format' is distinct from 'ms.coverage_replan_authorization/v1'
    or proof->>'project_id' is distinct from p_project_id or proof->>'owner_user_id' is distinct from p_owner_user_id::text
    or proof->>'run_id' is distinct from p_run_id::text or proof->'context_version' is distinct from to_jsonb(p_expected_version)
    or proof->>'purpose' is distinct from 'semantic_replan'
    or proof->>'allowed_change' is distinct from 'ordered_optional_eligible_variant_narrowing_only'
    or proof->'automatic_dispatch' is distinct from 'false'::jsonb
    or length(trim(coalesce(proof->>'reason',''))) not between 1 and 8000
    or proof->>'reason' is distinct from trim(proof->>'reason')
    or proof-array['format','authorization_id','run_id','project_id','owner_user_id','context_version',
      'previous_context_reference','previous_coverage_reference','previous_revision_stamp','revision_stamp',
      'authorized_revision_stamp','parent_revision','purpose','allowed_change','automatic_dispatch','reason',
      'capacity_evidence','previous_authorization_reference'] <> '{}'::jsonb
    then raise exception 'coverage_replan_proof_invalid'; end if;
  select * into prior from public.morpheuswire_coverage_replans where authorization_id=identity;
  if found then
    if prior.run_id is distinct from p_run_id or prior.owner_user_id is distinct from p_owner_user_id
      or prior.authorization_manifest is distinct from proof or prior.authorization_reference is distinct from p_authorization_reference
      or prior.context is distinct from next_context or prior.context_reference is distinct from p_context_reference
      then raise exception 'coverage_replan_identity_conflict'; end if;
    return to_jsonb(run);
  end if;
  if budget.state<>'authorized' or run.status='closed' or run.version is distinct from p_expected_version
    or run.context_reference is distinct from proof->'previous_context_reference'
    or budget.revision_stamp is distinct from run.context->'revision_stamp'
    or proof->'previous_revision_stamp' is distinct from budget.revision_stamp
    then raise exception 'coverage_replan_context_conflict'; end if;
  if exists(select 1 from public.morpheuswire_production_frame_lanes where run_id=p_run_id)
    or exists(select 1 from public.morpheuswire_production_clip_lanes where run_id=p_run_id)
    or exists(select 1 from public.morpheuswire_production_attempts where run_id=p_run_id
      and (category<>'agent' or target_id not like '%:owner'))
    or run.context->'refs' ?| array['clip_plan','clip_lane']
    then raise exception 'coverage_replan_media_started'; end if;
  perform 1 from public.morpheuswire_pipeline_jobs where project_id=p_project_id for update nowait;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id for update nowait;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=p_project_id
      and status in ('queued','running','cancel_requested'))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=p_project_id
      and status='held' and expires_at>clock_timestamp())
    then raise exception 'coverage_replan_active_work'; end if;
  if exists(select 1 from public.morpheuswire_production_attempts a where a.run_id=p_run_id
      and a.status not in ('complete','canceled') and not exists(
        select 1 from public.morpheuswire_reasoning_replacements r where r.run_id=p_run_id and r.original_attempt_id=a.id))
    then raise exception 'coverage_replan_unsettled_owner'; end if;
  if coalesce((budget.plan->>'repair_hold_micro_usd')::bigint,0)<=0
    or (select count(*) from public.morpheuswire_production_attempts where run_id=p_run_id
      and category='agent' and purpose='semantic_replan' and status<>'canceled')>=coalesce((budget.plan->>'semantic_replan_cap')::bigint,0)
    then raise exception 'production_run_purpose_limit'; end if;
  original_stamp:=run.context->'revision_stamp';
  previous_ref:=run.context->'refs'->'coverage';
  if run.context->'refs' ? 'coverage_replan' then
    select * into ancestor from public.morpheuswire_coverage_replans where run_id=p_run_id
      and authorization_reference=run.context->'refs'->'coverage_replan';
    if not found or ancestor.authorization_manifest->'revision_stamp' is distinct from budget.revision_stamp
      then raise exception 'coverage_replan_ancestor_conflict'; end if;
    if previous_ref is null and not exists(select 1 from public.morpheuswire_production_attempts where run_id=p_run_id
      and revision_stamp=budget.revision_stamp and status in ('complete','canceled'))
      then raise exception 'coverage_replan_awaiting_preparation'; end if;
    original_stamp:=ancestor.authorization_manifest->'authorized_revision_stamp';
    previous_ref:=coalesce(previous_ref,ancestor.previous_coverage_reference);
  end if;
  if previous_ref is null or proof->'previous_coverage_reference' is distinct from previous_ref
    or proof->'authorized_revision_stamp' is distinct from original_stamp
    or proof->'previous_authorization_reference' is distinct from coalesce(run.context->'refs'->'coverage_replan','null'::jsonb)
    or encode(sha256(convert_to(p_previous_coverage_canonical,'UTF8')),'hex') is distinct from previous_ref->>'sha256'
    or proof->>'parent_revision' is distinct from coverage->>'coverage_revision'
    or jsonb_typeof(coverage->'frame_intents') is distinct from 'array'
    or (proof->'revision_stamp')-'coverage_revision' is distinct from budget.revision_stamp-'coverage_revision'
    or proof->'revision_stamp'->>'coverage_revision' is distinct from 'coverage-replan-'||identity::text
    or proof->'revision_stamp'->>'coverage_revision' is not distinct from budget.revision_stamp->>'coverage_revision'
    or proof->'capacity_evidence'->>'format' is distinct from 'ms.coverage_observer_capacity/v1'
    or proof->'capacity_evidence'->'blocked' is distinct from 'true'::jsonb
    or proof->'capacity_evidence'->>'coverage_sha256' is distinct from previous_ref->>'sha256'
    then raise exception 'coverage_replan_scope_invalid'; end if;
  perform public.morpheuswire_assert_production_artifact(p_project_id,previous_ref,'intent');
  expected:=jsonb_set(run.context,'{revision_stamp}',proof->'revision_stamp');
  expected:=jsonb_set(expected,'{authorized_revision_stamp}',original_stamp);
  expected:=jsonb_set(expected,'{refs}',((run.context->'refs')-'coverage')||jsonb_build_object('coverage_replan',p_authorization_reference));
  expected:=jsonb_set(expected,'{prerequisites}','["coverage"]'::jsonb);
  if next_context is distinct from expected then raise exception 'coverage_replan_context_invalid'; end if;
  insert into public.morpheuswire_coverage_replans(authorization_id,run_id,project_id,owner_user_id,
    previous_context_reference,previous_coverage_reference,authorization_manifest,authorization_reference,context,context_reference)
    values(identity,p_run_id,p_project_id,p_owner_user_id,run.context_reference,previous_ref,proof,p_authorization_reference,next_context,p_context_reference);
  update public.morpheuswire_production_budgets set revision_stamp=proof->'revision_stamp',updated_at=now() where id=p_run_id;
  update public.morpheuswire_production_runs set context=next_context,context_reference=p_context_reference,
    status='pending_preparation',version=version+1,updated_at=now() where run_id=p_run_id returning * into run;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,'coverage','production.coverage_replan_authorized',jsonb_build_object(
      'authorization_id',identity,'authorization_reference',p_authorization_reference,
      'previous_context_reference',proof->'previous_context_reference','context_reference',p_context_reference));
  return to_jsonb(run);
end; $$;
revoke all on function public.morpheuswire_authorize_coverage_replan(text,uuid,uuid,bigint,text,jsonb,text,text,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_authorize_coverage_replan(text,uuid,uuid,bigint,text,jsonb,text,text,jsonb) to service_role;
commit;
