-- Explicit one-budget automatic production. Human reviews remain separate facts.
-- No financial row, source reference, or historical paid request is rewritten.
begin;

create table public.morpheuswire_production_policy_amendments (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_runs(run_id),
  project_id text not null references public.user_projects(id),
  owner_user_id uuid not null references auth.users(id),
  expected_version bigint not null,
  resulting_version bigint not null,
  proposal_reference jsonb not null,
  proposal jsonb not null,
  original_context jsonb not null,
  original_context_reference jsonb not null,
  resulting_context_reference jsonb not null,
  budget_before jsonb not null,
  created_at timestamptz not null default now(),
  unique(run_id,expected_version)
);
create table public.morpheuswire_machine_take_verdicts (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_runs(run_id),
  project_id text not null references public.user_projects(id),
  owner_user_id uuid not null references auth.users(id),
  stage text not null check(stage in ('frames','clips')),
  target_id text not null,
  revision_stamp jsonb not null,
  candidate_reference jsonb not null,
  candidate jsonb not null,
  observation_reference jsonb not null,
  observation jsonb not null,
  verdict_reference jsonb not null,
  verdict jsonb not null,
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id),
  fence_token uuid not null,
  fence_version bigint not null,
  created_at timestamptz not null default now(),
  unique(run_id,candidate_reference)
);
create table public.morpheuswire_automatic_continuations (
  id uuid primary key,
  run_id uuid not null references public.morpheuswire_production_runs(run_id),
  project_id text not null references public.user_projects(id),
  owner_user_id uuid not null references auth.users(id),
  from_stage text not null check(from_stage in ('authorization','prepare','frames','clips')),
  next_stage text not null check(next_stage in ('prepare','frames','clips','export')),
  revision_stamp jsonb not null,
  context_reference jsonb not null,
  source_job_id uuid references public.morpheuswire_pipeline_jobs(id),
  source_usage_job_id uuid references public.morpheuswire_usage_jobs(id),
  source_fence_token uuid,
  source_fence_version bigint,
  created_at timestamptz not null default now(),
  unique(run_id,from_stage)
);
create table public.morpheuswire_automatic_dispatches (
  intent_id uuid primary key references public.morpheuswire_automatic_continuations(id),
  run_id uuid not null references public.morpheuswire_production_runs(run_id),
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id),
  job_before jsonb,
  grant_id uuid references public.morpheuswire_media_execution_authorizations(id),
  dispatch_revision text not null,
  created_at timestamptz not null default now()
);
alter table public.morpheuswire_production_policy_amendments enable row level security;
alter table public.morpheuswire_machine_take_verdicts enable row level security;
alter table public.morpheuswire_automatic_continuations enable row level security;
alter table public.morpheuswire_automatic_dispatches enable row level security;
revoke all on public.morpheuswire_production_policy_amendments,public.morpheuswire_machine_take_verdicts,
  public.morpheuswire_automatic_continuations,public.morpheuswire_automatic_dispatches from public,anon,authenticated,service_role;
grant select on public.morpheuswire_production_policy_amendments,public.morpheuswire_machine_take_verdicts,
  public.morpheuswire_automatic_continuations,public.morpheuswire_automatic_dispatches to service_role;
create policy mw_policy_history_read on public.morpheuswire_production_policy_amendments for select to service_role using(true);
create policy mw_machine_verdict_read on public.morpheuswire_machine_take_verdicts for select to service_role using(true);
create policy mw_automatic_intent_read on public.morpheuswire_automatic_continuations for select to service_role using(true);
create policy mw_automatic_dispatch_read on public.morpheuswire_automatic_dispatches for select to service_role using(true);

create function public.morpheuswire_automatic_document(p_project_id text,p_reference jsonb,p_canonical text,p_role text)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if p_canonical is null or octet_length(p_canonical)>16000000
    or p_reference-array['artifact_id','sha256','media_type','durable_uri']<>'{}'::jsonb
    or encode(sha256(convert_to(p_canonical,'UTF8')),'hex') is distinct from p_reference->>'sha256'
    then raise exception 'automatic_document_hash_mismatch'; end if;
  perform public.morpheuswire_assert_production_artifact(p_project_id,p_reference,p_role);
  perform 1 from public.morpheuswire_project_assets where id=(p_reference->>'artifact_id')::uuid
    and metadata->>'namespace'='production' and byte_size=octet_length(p_canonical);
  if not found then raise exception 'automatic_document_namespace_mismatch'; end if;
  if jsonb_typeof(p_canonical::jsonb) is distinct from 'object' then raise exception 'automatic_document_invalid'; end if;
  return p_canonical::jsonb;
end; $$;

create function public.morpheuswire_record_machine_take_verdict(
  p_run_id uuid,p_owner_user_id uuid,p_verdict_id uuid,p_stage text,p_target_id text,p_revision_stamp jsonb,
  p_candidate_reference jsonb,p_candidate_canonical text,p_observation_canonical text,
  p_observer_request_canonical text,p_observer_input_canonical text,
  p_verdict_reference jsonb,p_verdict_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  result public.morpheuswire_machine_take_verdicts%rowtype;
  observer public.morpheuswire_production_attempts%rowtype;
  candidate jsonb; observation jsonb; verdict jsonb; acceptance jsonb; decision text; reason text;
  observer_request jsonb; observer_input jsonb; observer_task jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.owner_user_id is distinct from p_owner_user_id or run.project_id is distinct from budget.project_id
    or run.status='closed' or run.context->>'review_policy' is distinct from 'automatic_clear'
    then raise exception 'automatic_policy_required'; end if;
  candidate:=public.morpheuswire_automatic_document(budget.project_id,p_candidate_reference,p_candidate_canonical,'manifest');
  observation:=public.morpheuswire_automatic_document(budget.project_id,candidate->'observation_reference',p_observation_canonical,'observation');
  verdict:=public.morpheuswire_automatic_document(budget.project_id,p_verdict_reference,p_verdict_canonical,'observation');
  select * into result from public.morpheuswire_machine_take_verdicts where id=p_verdict_id
    or (run_id=p_run_id and candidate_reference=p_candidate_reference);
  if found then
    if result.id is distinct from p_verdict_id or result.run_id is distinct from p_run_id
      or result.owner_user_id is distinct from p_owner_user_id or result.stage is distinct from p_stage
      or result.target_id is distinct from p_target_id or result.revision_stamp is distinct from p_revision_stamp
      or result.candidate_reference is distinct from p_candidate_reference or result.candidate is distinct from candidate
      or result.observation is distinct from observation or result.verdict is distinct from verdict
      or result.verdict_reference is distinct from p_verdict_reference then raise exception 'machine_verdict_replay_conflict'; end if;
    return to_jsonb(result);
  end if;
  if budget.state<>'authorized' or budget.revision_stamp is distinct from p_revision_stamp
    or p_stage is distinct from 'frames' then raise exception 'machine_verdict_stage_or_revision'; end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    run.context_reference,run.context->>'authoring_revision');
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and not cancel_requested
    and job_key='frame_generation' and payload#>>'{ms_director,run_id}'=p_run_id::text;
  if not found then raise exception 'machine_verdict_claim_invalid'; end if;
  acceptance:=candidate->'acceptance';
  if candidate->>'format' is distinct from 'ms.director_review/v1' or candidate->>'stage' is distinct from p_stage
    or candidate->>'target_id' is distinct from p_target_id or candidate->'revision_stamp' is distinct from p_revision_stamp
    or acceptance->>'frame_id' is distinct from p_target_id or acceptance->'expected_revision_stamp' is distinct from p_revision_stamp
    or acceptance->'artifact_reference' is distinct from candidate->'artifact_reference'
    or acceptance->'observation_reference' is distinct from candidate->'observation_reference'
    or observation->>'modality' is distinct from 'still' or observation->>'intent_id' is distinct from p_target_id
    or observation->>'artifact_id' is distinct from candidate#>>'{artifact_reference,artifact_id}'
    or jsonb_typeof(observation->'differences') is distinct from 'array'
    or jsonb_typeof(observation->'uncertainties') is distinct from 'array'
    or jsonb_typeof(observation->'evidence') is distinct from 'array'
    or not exists(select 1 from jsonb_array_elements(observation->'evidence') e
      where e->>'artifact_id'=candidate#>>'{artifact_reference,artifact_id}')
    then raise exception 'machine_verdict_observation_mismatch'; end if;
  select * into observer from public.morpheuswire_production_attempts where id=(acceptance->>'observer_attempt_id')::uuid and run_id=p_run_id for share;
  if not found or observer.category is distinct from 'agent' or observer.target_id is distinct from p_target_id||':observer'
    or observer.status is distinct from 'complete' or observer.outcome is distinct from 'delivered'
    or observer.revision_stamp is distinct from p_revision_stamp
    or observer.artifact_id is distinct from (candidate#>>'{observation_reference,artifact_id}')::uuid
    or observer.actual_micro_usd is null or observer.terminal_receipt is null or observer.response_manifest is null
    or observer.terminal_receipt->>'response_digest' is distinct from observer.response_manifest->>'sha256'
    or not exists(select 1 from public.morpheuswire_token_usage where id=observer.id and usage_job_id=observer.usage_job_id
      and user_id=p_owner_user_id and project_id=budget.project_id
      and metadata->>'production_attempt_id'=observer.id::text)
    then raise exception 'machine_verdict_settled_observer_required'; end if;
  observer_request:=public.morpheuswire_automatic_document(budget.project_id,observer.input_manifest,p_observer_request_canonical,'manifest');
  observer_input:=public.morpheuswire_automatic_document(budget.project_id,observer_request->'input_reference',p_observer_input_canonical,'manifest');
  observer_task:=(observer_input->>'task_json')::jsonb;
  if observer_request->>'format' is distinct from 'morpheus.paid_observer/v1'
    or observer_request->>'request_digest' is distinct from observer.request_digest
    or observer_request->>'target_id' is distinct from observer.target_id
    or observer_request->'revision_stamp' is distinct from observer.revision_stamp
    or observer_input->>'format' is distinct from 'morpheus.observer_input/v1'
    or observer_task->'director_input_reference' is distinct from acceptance->'input_reference'
    or observer_task#>'{TARGET,artifact}' is distinct from candidate->'artifact_reference'
    or observer_task#>>'{TARGET,intent_id}' is distinct from p_target_id
    or observer_task#>>'{TARGET,observation_id}' is distinct from observation->>'observation_id'
    or observer_task#>>'{CALL,context_manifest,context_manifest_id}' is distinct from observation->>'context_manifest_id'
    then raise exception 'machine_verdict_input_mismatch'; end if;
  decision:=case when exists(select 1 from jsonb_array_elements(observation->'differences') d where d->>'severity'='blocking')
    then 'repair' else 'accept' end;
  reason:=case when decision='repair' then 'Blocking story, continuity or visual-contract differences require a bounded repair from the saved observation.'
    else 'No blocking differences were observed; retain the exact nonblocking details for subsequent direction.' end;
  if verdict is distinct from jsonb_build_object('format','ms.machine_take_verdict/v1','verdict_id',p_verdict_id,
      'run_id',p_run_id,'owner_user_id',p_owner_user_id,'project_id',budget.project_id,'stage',p_stage,'target_id',p_target_id,
      'revision_stamp',p_revision_stamp,'candidate_reference',p_candidate_reference,'observation_reference',candidate->'observation_reference',
      'observer_attempt_id',observer.id,'policy','automatic_clear','decision',decision,'actor','machine','reviewer_user_id',null,
      'reason',reason,'retained_differences',observation->'differences','retained_uncertainties',observation->'uncertainties')
    then raise exception 'machine_verdict_body_mismatch'; end if;
  insert into public.morpheuswire_machine_take_verdicts(id,run_id,project_id,owner_user_id,stage,target_id,revision_stamp,
    candidate_reference,candidate,observation_reference,observation,verdict_reference,verdict,job_id,fence_token,fence_version)
    values(p_verdict_id,p_run_id,budget.project_id,p_owner_user_id,p_stage,p_target_id,p_revision_stamp,p_candidate_reference,candidate,
      candidate->'observation_reference',observation,p_verdict_reference,verdict,p_job_id,p_fence_token,p_fence_version)
    returning * into result;
  return to_jsonb(result);
end; $$;

create function public.morpheuswire_require_machine_frame_acceptance()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
declare proof public.morpheuswire_machine_take_verdicts%rowtype; policy text; body jsonb;
begin
  select review_policy into policy from public.morpheuswire_production_frame_lanes where run_id=new.run_id;
  if new.record#>>'{review,mode}'<>'automatic' or policy<>'automatic_clear' then return new; end if;
  select * into proof from public.morpheuswire_machine_take_verdicts where run_id=new.run_id
    and verdict_reference=new.record#>'{review,machine_verdict_reference}';
  body:=proof.candidate->'acceptance';
  if not found or proof.stage<>'frames' or proof.target_id is distinct from new.frame_id
    or proof.revision_stamp is distinct from new.previous_revision_stamp or proof.verdict->>'decision' is distinct from 'accept'
    or new.record#>'{review,reviewer_user_id}' is distinct from 'null'::jsonb
    or new.record->'artifact' is distinct from body->'artifact_reference'
    or new.record->'input' is distinct from body->'input_reference'
    or new.record->'direction' is distinct from body->'direction_reference'
    or new.record->'observation' is distinct from body->'observation_reference'
    or new.record->>'image_attempt_id' is distinct from body->>'image_attempt_id'
    or new.record->>'director_attempt_id' is distinct from body->>'director_attempt_id'
    or new.record->>'observer_attempt_id' is distinct from body->>'observer_attempt_id'
    then raise exception 'machine_accept_verdict_required'; end if;
  return new;
end; $$;
create trigger mw_machine_frame_acceptance before insert on public.morpheuswire_production_frame_acceptances
  for each row execute function public.morpheuswire_require_machine_frame_acceptance();

create function public.morpheuswire_request_automatic_continuation(
  p_run_id uuid,p_owner_user_id uuid,p_stage text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  result public.morpheuswire_automatic_continuations%rowtype;
  next_stage text; usage_id uuid;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.status='closed' or run.context->>'review_policy' is distinct from 'automatic_clear'
    or budget.state<>'authorized' then raise exception 'automatic_policy_required'; end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    run.context_reference,run.context->>'authoring_revision');
  select * into job from public.morpheuswire_pipeline_jobs where id=p_job_id and not cancel_requested
    and payload#>>'{ms_director,run_id}'=p_run_id::text
    and job_key=(case p_stage when 'prepare' then 'production_prepare' when 'frames' then 'frame_generation' when 'clips' then 'video_generation' end);
  if not found then raise exception 'automatic_continuation_claim_invalid'; end if;
  usage_id:=(job.payload->>'ms_director_usage_job_id')::uuid;
  perform 1 from public.morpheuswire_usage_jobs where id=usage_id and pipeline_job_id=p_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id and status='running';
  if not found then raise exception 'automatic_continuation_usage_required'; end if;
  if p_stage='prepare' then
    if run.status<>'ready' or run.context->'prerequisites'<>'[]'::jsonb then raise exception 'automatic_preparation_incomplete'; end if;
    next_stage:='frames';
  elsif p_stage='frames' then
    if not exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id)
      or exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id and accepted_take_id is null)
      then raise exception 'automatic_frames_incomplete'; end if;
    next_stage:='clips';
  elsif p_stage='clips' then
    if not exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id)
      or exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id and accepted_take_id is null)
      then raise exception 'automatic_clips_incomplete'; end if;
    next_stage:='export';
  else raise exception 'automatic_continuation_stage_invalid'; end if;
  select * into result from public.morpheuswire_automatic_continuations where run_id=p_run_id and from_stage=p_stage;
  if found then
    if result.source_job_id is distinct from p_job_id or result.revision_stamp is distinct from budget.revision_stamp
      or result.context_reference is distinct from run.context_reference or result.next_stage is distinct from next_stage
      then raise exception 'automatic_continuation_replay_conflict'; end if;
    return to_jsonb(result);
  end if;
  insert into public.morpheuswire_automatic_continuations(id,run_id,project_id,owner_user_id,from_stage,next_stage,
    revision_stamp,context_reference,source_job_id,source_usage_job_id,source_fence_token,source_fence_version)
    values(extensions.uuid_generate_v5(p_run_id,'automatic-continuation:'||p_stage),p_run_id,budget.project_id,p_owner_user_id,
      p_stage,next_stage,budget.revision_stamp,run.context_reference,p_job_id,usage_id,p_fence_token,p_fence_version)
    returning * into result;
  return to_jsonb(result);
end; $$;

create function public.morpheuswire_advance_automatic_continuation(p_intent_id uuid,p_worker_revision text)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  intent public.morpheuswire_automatic_continuations%rowtype;
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  source_job public.morpheuswire_pipeline_jobs%rowtype;
  target_job public.morpheuswire_pipeline_jobs%rowtype;
  prior public.morpheuswire_automatic_dispatches%rowtype;
  target_key text; phase integer; queue_id uuid; grant_id uuid; payload jsonb; before_row jsonb;
begin
  if p_worker_revision is null or p_worker_revision !~ '^[a-f0-9]{7,40}$' then raise exception 'automatic_cloud_revision_required'; end if;
  select * into intent from public.morpheuswire_automatic_continuations where id=p_intent_id;
  if not found then raise exception 'automatic_continuation_unavailable'; end if;
  -- Serialize the short admission with independent queue upsert/claim paths.
  -- NOWAIT avoids a reverse-order queue/fence holder waiting for our budget.
  lock table public.morpheuswire_pipeline_jobs,public.morpheuswire_project_execution_fences in share row exclusive mode nowait;
  select * into budget from public.morpheuswire_production_budgets where id=intent.run_id for update;
  select * into run from public.morpheuswire_production_runs where run_id=intent.run_id for update;
  if not found or budget.owner_user_id is distinct from intent.owner_user_id or budget.project_id is distinct from intent.project_id
    or run.owner_user_id is distinct from intent.owner_user_id or run.project_id is distinct from intent.project_id
    then raise exception 'production_run_forbidden'; end if;
  perform 1 from public.user_projects where id=intent.project_id and owner_user_id=intent.owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  select * into prior from public.morpheuswire_automatic_dispatches where intent_id=p_intent_id;
  if found then return jsonb_build_object('status','queued','dispatch',to_jsonb(prior),'replayed',true); end if;
  if run.status='closed' or budget.state<>'authorized' or run.context->>'review_policy' is distinct from 'automatic_clear'
    or run.context_reference is distinct from intent.context_reference or budget.revision_stamp is distinct from intent.revision_stamp
    then raise exception 'automatic_continuation_context_changed'; end if;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=intent.project_id and status in ('queued','running','cancel_requested','paused'))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=intent.project_id
      and status='held' and expires_at>clock_timestamp()) then return jsonb_build_object('status','waiting','reason','active_work'); end if;
  if intent.source_job_id is not null then
    select * into source_job from public.morpheuswire_pipeline_jobs where id=intent.source_job_id;
    if source_job.status is distinct from 'complete' or source_job.cancel_requested
      or source_job.project_id is distinct from intent.project_id or source_job.owner_user_id is distinct from intent.owner_user_id
      or source_job.payload#>>'{ms_director,run_id}' is distinct from intent.run_id::text
      or source_job.payload#>>'{ms_director_result,status}' is distinct from 'complete'
      or source_job.payload#>>'{ms_director_result,stage}' is distinct from intent.from_stage
      then return jsonb_build_object('status','waiting','reason','source_not_complete'); end if;
    if not exists(select 1 from public.morpheuswire_usage_jobs where id=intent.source_usage_job_id
      and user_id=intent.owner_user_id and project_id=intent.project_id and pipeline_job_id=intent.source_job_id
      and status='succeeded' and completed_at is not null)
      then return jsonb_build_object('status','waiting','reason','usage_not_finalized'); end if;
  end if;
  if intent.next_stage in ('clips','export') then
    -- The existing human clip guard remains in force until the separately
    -- reviewed full-video + audio machine authority is composed here.
    return jsonb_build_object('status','waiting','reason','automatic_clip_integration_required');
  end if;
  if intent.next_stage='frames' and (run.status<>'ready' or run.context->'prerequisites'<>'[]'::jsonb)
    then raise exception 'automatic_preparation_incomplete'; end if;
  target_key:=case intent.next_stage when 'prepare' then 'production_prepare' when 'frames' then 'frame_generation'
    when 'clips' then 'video_generation' else 'export' end;
  phase:=case intent.next_stage when 'prepare' then 4 when 'frames' then 5 when 'clips' then 6 else 7 end;
  select * into target_job from public.morpheuswire_pipeline_jobs where project_id=intent.project_id and job_key=target_key for update;
  if found then before_row:=to_jsonb(target_job); queue_id:=target_job.id;
  else queue_id:=extensions.uuid_generate_v5(p_intent_id,'automatic-queue'); end if;
  if intent.next_stage in ('frames','clips') then
    grant_id:=extensions.uuid_generate_v5(p_intent_id,'automatic-stage-grant');
    insert into public.morpheuswire_media_execution_authorizations(id,project_id,stage,authoring_revision,actor_id,
      estimated_max_usd,defer_authoring_binding,idempotency_key,status,metadata)
      values(grant_id,intent.project_id,intent.next_stage,run.context->>'authoring_revision',intent.owner_user_id,
        0,false,'ms:automatic:'||p_intent_id::text,'authorized',jsonb_build_object('mode','ms.director',
          'production_run_id',intent.run_id,'budget_revision',budget.revision_stamp->>'budget_revision','automatic_intent_id',p_intent_id));
  end if;
  payload:=jsonb_build_object('worker_origin','railway-prod','dispatch_revision',p_worker_revision,
    'authoring_revision',run.context->>'authoring_revision','authoringRevision',run.context->>'authoring_revision',
    'ms_director',jsonb_build_object('mode','ms.director','run_id',intent.run_id,'context_reference',run.context_reference,
      'context_version',run.version,'operation',intent.next_stage),'ms_director_usage_job_id',null,
    'automatic_continuation_id',p_intent_id,'mediaOnly',intent.next_stage='frames','media_only',intent.next_stage='frames',
    'skipAuthoringOnce',false,'skip_authoring_once',false);
  insert into public.morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,progress,target_phase,cancel_requested,payload)
    values(queue_id,intent.project_id,intent.owner_user_id,target_key,'queued',0,phase,false,payload)
    on conflict(project_id,job_key) do update set owner_user_id=excluded.owner_user_id,status='queued',progress=0,
      target_phase=excluded.target_phase,active_phase=null,cancel_requested=false,payload=excluded.payload,result='{}'::jsonb,
      message='Automatic production is queued within the approved budget.',worker_name=null,claimed_by=null,
      started_at=null,completed_at=null,updated_at=now(),claim_count=0,next_eligible_at=null,
      project_fence_token=null,project_fence_version=null;
  insert into public.morpheuswire_automatic_dispatches(intent_id,run_id,job_id,job_before,grant_id,dispatch_revision)
    values(p_intent_id,intent.run_id,queue_id,before_row,grant_id,p_worker_revision) returning * into prior;
  return jsonb_build_object('status','queued','dispatch',to_jsonb(prior),'replayed',false);
end; $$;

-- Remaining policy/create functions and final ACL block follow.

alter table public.morpheuswire_production_frame_lanes drop constraint morpheuswire_production_frame_lanes_review_policy_check;
alter table public.morpheuswire_production_frame_lanes add constraint morpheuswire_production_frame_lanes_review_policy_check check(review_policy in ('human_every_frame','automatic_clear_after_scene_opening','automatic_clear'));

create function public.morpheuswire_create_production_run_automatic_core(p_run_id uuid,p_project_id text,p_owner_user_id uuid,
  p_plan jsonb,p_context jsonb,p_context_reference jsonb)
returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare result public.morpheuswire_production_runs%rowtype;
begin
  if p_context->>'format' is distinct from 'ms.director_runtime/v1'
    or p_context->>'mode' is distinct from 'ms.director' or p_context->>'run_id' is distinct from p_run_id::text
    or p_context->>'project_id' is distinct from p_project_id
    or coalesce(p_context->>'authoring_revision','')='' or jsonb_typeof(p_context->'refs') is distinct from 'object'
    or jsonb_typeof(p_context->'prerequisites') is distinct from 'array'
    or p_context->>'review_policy' not in ('human_every_frame','automatic_clear_after_scene_opening','automatic_clear')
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

create or replace function public.morpheuswire_register_frame_lane(
  p_run_id uuid,p_owner_user_id uuid,p_revision_stamp jsonb,p_coverage_reference jsonb,
  p_slots jsonb,p_review_policy text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  lane public.morpheuswire_production_frame_lanes%rowtype;
  indexed_slots jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into lane from public.morpheuswire_production_frame_lanes where run_id=p_run_id;
  if found then
    select jsonb_agg(jsonb_build_object('frame_id',frame_id,'scene_id',scene_id,'intent_sha256',intent_sha256) order by position)
      into indexed_slots from public.morpheuswire_production_frame_slots where run_id=p_run_id;
    if lane.coverage_reference is distinct from p_coverage_reference or lane.initial_revision_stamp is distinct from p_revision_stamp
       or lane.review_policy is distinct from p_review_policy or indexed_slots is distinct from p_slots then
      raise exception 'production_frame_lane_identity_conflict';
    end if;
    return to_jsonb(lane);
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  if coalesce(p_revision_stamp->>'board_revision','') = '' or coalesce(p_revision_stamp->>'coverage_revision','') = ''
     or p_review_policy is null or p_review_policy not in ('human_every_frame','automatic_clear_after_scene_opening','automatic_clear')
     or jsonb_typeof(p_slots) is distinct from 'array' then raise exception 'production_frame_lane_invalid'; end if;
  if p_review_policy='automatic_clear' and not exists(select 1 from public.morpheuswire_production_runs where run_id=p_run_id and context->>'review_policy'='automatic_clear' and status<>'closed') then raise exception 'automatic_policy_required'; end if;
  if jsonb_array_length(p_slots) < 1 or jsonb_array_length(p_slots) > (budget.plan->>'upper_frames')::bigint
     or exists(select 1 from jsonb_array_elements(p_slots) s where jsonb_typeof(s) <> 'object'
       or s - array['frame_id','scene_id','intent_sha256'] <> '{}'::jsonb
       or coalesce(s->>'frame_id','') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,219}$'
       or coalesce(s->>'scene_id','') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,239}$'
       or coalesce(s->>'intent_sha256','') !~ '^[a-f0-9]{64}$')
     or (select count(distinct s->>'frame_id') from jsonb_array_elements(p_slots) s) <> jsonb_array_length(p_slots) then
    raise exception 'production_frame_lane_invalid';
  end if;
  perform 1 from public.morpheuswire_project_assets where id=(p_coverage_reference->>'artifact_id')::uuid
    and project_id=budget.project_id and checksum_sha256=p_coverage_reference->>'sha256'
    and asset_kind='ms_artifact' and metadata->>'role'='intent' and content_type='application/json'
    and byte_size>0 and p_coverage_reference->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
  if not found then raise exception 'production_coverage_artifact_unavailable'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  insert into public.morpheuswire_production_frame_lanes(run_id,coverage_reference,initial_revision_stamp,review_policy)
    values(p_run_id,p_coverage_reference,p_revision_stamp,p_review_policy) returning * into lane;
  insert into public.morpheuswire_production_frame_slots(run_id,frame_id,scene_id,intent_sha256,position)
    select p_run_id,s->>'frame_id',s->>'scene_id',s->>'intent_sha256',ordinality::integer
    from jsonb_array_elements(p_slots) with ordinality as source(s,ordinality);
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,'frames','ms_frame_lane_registered',jsonb_build_object('project_id',budget.project_id,
      'coverage_reference',p_coverage_reference,'revision_stamp',p_revision_stamp,'slot_count',jsonb_array_length(p_slots)));
  return to_jsonb(lane);
end;
$$;

create or replace function public.morpheuswire_commit_frame_acceptance(
  p_run_id uuid,p_owner_user_id uuid,p_acceptance_id uuid,p_frame_id text,p_expected_revision_stamp jsonb,
  p_board_revision text,p_predecessor_take_id uuid,p_record jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  slot public.morpheuswire_production_frame_slots%rowtype;
  accepted public.morpheuswire_production_frame_acceptances%rowtype;
  prior_take uuid;
  invalidated jsonb;
  policy text;
  role_key text;
  attempt_key text;
  artifact_key text;
begin
  -- Same lock order as submission: budget then execution fence. A board
  -- replacement and paid dispatch therefore cannot both win from an old stamp.
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into accepted from public.morpheuswire_production_frame_acceptances where id=p_acceptance_id;
  if found then
    if accepted.run_id <> p_run_id or accepted.frame_id is distinct from p_frame_id
       or accepted.previous_revision_stamp is distinct from p_expected_revision_stamp
       or accepted.board_revision is distinct from p_board_revision or accepted.predecessor_take_id is distinct from p_predecessor_take_id
       or accepted.record is distinct from p_record then raise exception 'production_acceptance_identity_conflict'; end if;
    return jsonb_build_object('acceptance',to_jsonb(accepted),'current_revision_stamp',budget.revision_stamp,'replayed',true);
  end if;
  if budget.state <> 'authorized' or budget.revision_stamp is distinct from p_expected_revision_stamp then
    raise exception 'production_revision_or_state_conflict';
  end if;
  if coalesce(p_board_revision,'') !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$'
     or p_board_revision=budget.revision_stamp->>'board_revision'
     or exists(select 1 from public.morpheuswire_production_frame_lanes where run_id=p_run_id
       and initial_revision_stamp->>'board_revision'=p_board_revision) then raise exception 'production_board_revision_reused'; end if;
  select * into slot from public.morpheuswire_production_frame_slots where run_id=p_run_id and frame_id=p_frame_id;
  if not found then raise exception 'production_frame_slot_unavailable'; end if;
  if exists(select 1 from public.morpheuswire_production_frame_slots where run_id=p_run_id
     and position<slot.position and accepted_take_id is null) then raise exception 'production_frame_dependency_unaccepted'; end if;
  select accepted_take_id into prior_take from public.morpheuswire_production_frame_slots
    where run_id=p_run_id and position=slot.position-1;
  if prior_take is distinct from p_predecessor_take_id then raise exception 'production_frame_predecessor_changed'; end if;
  if jsonb_typeof(p_record) is distinct from 'object' or p_record->>'format' is distinct from 'morpheus.frame_acceptance/v1'
     or p_record->>'intent_sha256' is distinct from slot.intent_sha256
     or coalesce(p_record->>'operation','') not in ('generate','edit','reuse')
     or jsonb_typeof(p_record->'review') is distinct from 'object'
     or coalesce(p_record#>>'{review,mode}','') not in ('human','automatic')
     or coalesce(p_record#>>'{review,reason}','') = '' then raise exception 'production_acceptance_invalid'; end if;
  select review_policy into policy from public.morpheuswire_production_frame_lanes where run_id=p_run_id;
  if p_record#>>'{review,mode}'='human' then
    if p_record#>>'{review,reviewer_user_id}' is distinct from p_owner_user_id::text then raise exception 'production_review_forbidden'; end if;
  elsif p_record#>'{review,reviewer_user_id}' is distinct from 'null'::jsonb then
    raise exception 'production_machine_reviewer_invalid';
  elsif policy='human_every_frame' or (policy='automatic_clear_after_scene_opening' and not exists(select 1 from public.morpheuswire_production_frame_slots
     where run_id=p_run_id and scene_id=slot.scene_id and position<slot.position and accepted_take_id is not null)) then
    raise exception 'production_frame_human_review_required';
  end if;
  -- Python has verified the exact cloud bytes and SDK evidence. SQL still
  -- enforces tenant identity and settled provenance for every paid operation.
  foreach artifact_key in array array['artifact','input','direction','observation'] loop
    role_key := case artifact_key when 'artifact' then 'frame' when 'input' then 'manifest' else 'observation' end;
    perform 1 from public.morpheuswire_project_assets where id=(p_record->artifact_key->>'artifact_id')::uuid
      and project_id=budget.project_id and asset_kind='ms_artifact' and metadata->>'role'=role_key
      and checksum_sha256=p_record->artifact_key->>'sha256' and byte_size>0
      and content_type=p_record->artifact_key->>'media_type'
      and p_record->artifact_key->>'durable_uri'='supabase://'||storage_bucket||'/'||storage_object_path;
    if not found then raise exception 'production_acceptance_artifact_unavailable: %',artifact_key; end if;
  end loop;
  foreach attempt_key in array array['director','observer','image'] loop
    if attempt_key='image' and p_record->>'operation'='reuse' then
      if p_record->>'image_attempt_id' is not null or not exists(
        select 1 from public.morpheuswire_production_frame_slots s join public.morpheuswire_production_frame_acceptances a
        on a.id=s.accepted_take_id where s.run_id=p_run_id and s.position<slot.position
        and a.record->'artifact'=p_record->'artifact') then raise exception 'production_reuse_not_accepted'; end if;
      continue;
    end if;
    artifact_key := case attempt_key when 'director' then 'direction' when 'observer' then 'observation' else 'artifact' end;
    perform 1 from public.morpheuswire_production_attempts where id=(p_record->>(attempt_key||'_attempt_id'))::uuid
      and run_id=p_run_id and target_id=p_frame_id||case when attempt_key='image' then '' else ':'||attempt_key end
      and category=case when attempt_key='image' then 'image' else 'agent' end
      and status='complete' and outcome='delivered' and revision_stamp=p_expected_revision_stamp
      and artifact_id=(p_record->artifact_key->>'artifact_id')::uuid;
    if not found then raise exception 'production_acceptance_attempt_unsettled: %',attempt_key; end if;
  end loop;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id
    and status='held' and lease_token=p_fence_token and fence_version=p_fence_version
    and owner_job_id=p_job_id and expires_at>clock_timestamp() for share;
  if not found then raise exception 'production_stale_fence'; end if;
  select coalesce(jsonb_agg(frame_id order by position),'[]'::jsonb) into invalidated
    from public.morpheuswire_production_frame_slots where run_id=p_run_id and position>slot.position and accepted_take_id is not null;
  insert into public.morpheuswire_production_frame_acceptances(id,run_id,frame_id,previous_revision_stamp,board_revision,
      predecessor_take_id,record,invalidated_frame_ids,job_id,fence_token,fence_version)
    values(p_acceptance_id,p_run_id,p_frame_id,p_expected_revision_stamp,p_board_revision,p_predecessor_take_id,
      p_record,invalidated,p_job_id,p_fence_token,p_fence_version) returning * into accepted;
  update public.morpheuswire_production_frame_slots set accepted_take_id=null where run_id=p_run_id and position>slot.position;
  update public.morpheuswire_production_frame_slots set accepted_take_id=p_acceptance_id where run_id=p_run_id and frame_id=p_frame_id;
  update public.morpheuswire_production_budgets set revision_stamp=jsonb_set(revision_stamp,'{board_revision}',to_jsonb(p_board_revision)),
    updated_at=now() where id=p_run_id returning * into budget;
  insert into public.morpheuswire_outbox_events(run_id,stage_key,event_type,payload)
    values(p_run_id,p_frame_id,'ms_frame_accepted',jsonb_build_object('project_id',budget.project_id,'acceptance_id',p_acceptance_id,
      'revision_stamp',budget.revision_stamp,'invalidated_frame_ids',invalidated));
  return jsonb_build_object('acceptance',to_jsonb(accepted),'current_revision_stamp',budget.revision_stamp,'replayed',false);
end;
$$;


create or replace function public.morpheuswire_create_production_run(p_run_id uuid,p_project_id text,p_owner_user_id uuid,
  p_plan jsonb,p_context jsonb,p_context_reference jsonb)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if p_context->>'review_policy'='automatic_clear' then raise exception 'automatic_atomic_start_required'; end if;
  return public.morpheuswire_create_production_run_automatic_core(p_run_id,p_project_id,p_owner_user_id,p_plan,p_context,p_context_reference);
end; $$;

create function public.morpheuswire_create_automatic_run(p_run_id uuid,p_project_id text,p_owner_user_id uuid,
  p_plan jsonb,p_context_canonical text,p_context_reference jsonb,p_worker_revision text)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare context jsonb; run jsonb; intent_id uuid; dispatched jsonb; existing public.morpheuswire_automatic_continuations%rowtype;
begin
  if p_worker_revision is null or p_worker_revision !~ '^[a-f0-9]{7,40}$' then raise exception 'automatic_cloud_revision_required'; end if;
  perform 1 from public.user_projects where id=p_project_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  context:=public.morpheuswire_automatic_document(p_project_id,p_context_reference,p_context_canonical,'manifest');
  if context->>'review_policy' is distinct from 'automatic_clear' then raise exception 'automatic_policy_required'; end if;
  lock table public.morpheuswire_pipeline_jobs,public.morpheuswire_project_execution_fences in share row exclusive mode nowait;
  select * into existing from public.morpheuswire_automatic_continuations where run_id=p_run_id and from_stage='authorization';
  if found then
    if existing.owner_user_id is distinct from p_owner_user_id or existing.project_id is distinct from p_project_id
      or existing.context_reference is distinct from p_context_reference or existing.revision_stamp is distinct from context->'revision_stamp'
      or not exists(select 1 from public.morpheuswire_production_budgets where id=p_run_id and plan=p_plan)
      then raise exception 'production_run_identity_conflict'; end if;
    select to_jsonb(r) into run from public.morpheuswire_production_runs r where run_id=p_run_id;
    return run;
  end if;
  run:=public.morpheuswire_create_production_run_automatic_core(p_run_id,p_project_id,p_owner_user_id,p_plan,context,p_context_reference);
  intent_id:=extensions.uuid_generate_v5(p_run_id,'automatic-continuation:authorization');
  insert into public.morpheuswire_automatic_continuations(id,run_id,project_id,owner_user_id,from_stage,next_stage,revision_stamp,context_reference)
    values(intent_id,p_run_id,p_project_id,p_owner_user_id,'authorization','prepare',context->'revision_stamp',p_context_reference)
    on conflict(id) do nothing;
  dispatched:=public.morpheuswire_advance_automatic_continuation(intent_id,p_worker_revision);
  if dispatched->>'status'<>'queued' then raise exception 'automatic_start_active_work'; end if;
  return run;
end; $$;

create function public.morpheuswire_amend_automatic_policy(p_owner_user_id uuid,p_proposal_reference jsonb,
  p_proposal_canonical text,p_worker_revision text)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  v_proposal jsonb; context jsonb; stage text; intent_id uuid; dispatched jsonb;
  budget public.morpheuswire_production_budgets%rowtype;
  run public.morpheuswire_production_runs%rowtype;
  prior public.morpheuswire_production_policy_amendments%rowtype;
begin
  if p_proposal_canonical is null or octet_length(p_proposal_canonical)>16000000 then raise exception 'automatic_proposal_invalid'; end if;
  v_proposal:=p_proposal_canonical::jsonb;
  if p_worker_revision is null or p_worker_revision !~ '^[a-f0-9]{7,40}$' then raise exception 'automatic_cloud_revision_required'; end if;
  if v_proposal-array['format','amendment_id','run_id','project_id','owner_user_id','expected_version','old_context_reference',
      'new_context_reference','new_context_canonical','revision_stamp','plan','review_policy','reason']<>'{}'::jsonb
    or v_proposal->>'format' is distinct from 'ms.automatic_policy_amendment/v1'
    or v_proposal->>'owner_user_id' is distinct from p_owner_user_id::text
    or v_proposal->>'review_policy' is distinct from 'automatic_clear'
    or length(trim(coalesce(v_proposal->>'reason',''))) not between 1 and 8000
    then raise exception 'automatic_proposal_invalid'; end if;
  perform 1 from public.user_projects where id=v_proposal->>'project_id' and owner_user_id=p_owner_user_id;
  if not found then raise exception 'production_project_forbidden'; end if;
  v_proposal:=public.morpheuswire_automatic_document(v_proposal->>'project_id',p_proposal_reference,p_proposal_canonical,'manifest');
  lock table public.morpheuswire_pipeline_jobs,public.morpheuswire_project_execution_fences in share row exclusive mode nowait;
  select * into budget from public.morpheuswire_production_budgets where id=(v_proposal->>'run_id')::uuid for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id or budget.project_id is distinct from v_proposal->>'project_id'
    then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=budget.id for update;
  if not found or run.owner_user_id is distinct from p_owner_user_id or run.project_id is distinct from budget.project_id
    then raise exception 'production_run_forbidden'; end if;
  select * into prior from public.morpheuswire_production_policy_amendments where id=(v_proposal->>'amendment_id')::uuid;
  if found then
    if prior.run_id is distinct from budget.id or prior.owner_user_id is distinct from p_owner_user_id
      or prior.proposal is distinct from v_proposal or prior.proposal_reference is distinct from p_proposal_reference
      then raise exception 'automatic_amendment_replay_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if run.status='closed' or budget.state<>'authorized' or run.context->>'review_policy' not in ('human_every_frame','automatic_clear_after_scene_opening')
    or run.version is distinct from (v_proposal->>'expected_version')::bigint
    or run.context_reference is distinct from v_proposal->'old_context_reference'
    or budget.revision_stamp is distinct from v_proposal->'revision_stamp' or budget.plan is distinct from v_proposal->'plan'
    then raise exception 'automatic_amendment_context_changed'; end if;
  if exists(select 1 from public.morpheuswire_pipeline_jobs where project_id=budget.project_id and status in ('queued','running','cancel_requested','paused'))
    or exists(select 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id and status='held' and expires_at>clock_timestamp())
    then raise exception 'automatic_amendment_active_work'; end if;
  context:=public.morpheuswire_automatic_document(budget.project_id,v_proposal->'new_context_reference',v_proposal->>'new_context_canonical','manifest');
  if context is distinct from jsonb_set(run.context,'{review_policy}','"automatic_clear"'::jsonb)
    then raise exception 'automatic_amendment_context_changed'; end if;
  insert into public.morpheuswire_production_policy_amendments(id,run_id,project_id,owner_user_id,expected_version,resulting_version,
      proposal_reference,proposal,original_context,original_context_reference,resulting_context_reference,budget_before)
    values((v_proposal->>'amendment_id')::uuid,run.run_id,run.project_id,p_owner_user_id,run.version,run.version+1,
      p_proposal_reference,v_proposal,run.context,run.context_reference,v_proposal->'new_context_reference',to_jsonb(budget)) returning * into prior;
  update public.morpheuswire_production_runs set context=(v_proposal->>'new_context_canonical')::jsonb,
    context_reference=v_proposal->'new_context_reference',version=version+1,updated_at=now() where run_id=budget.id;
  update public.morpheuswire_production_frame_lanes set review_policy='automatic_clear' where run_id=budget.id;
  stage:=case when run.status='pending_preparation' then 'prepare'
    when not exists(select 1 from public.morpheuswire_production_frame_slots where run_id=budget.id)
      or exists(select 1 from public.morpheuswire_production_frame_slots where run_id=budget.id and accepted_take_id is null)
      then 'frames' else 'clips' end;
  intent_id:=extensions.uuid_generate_v5(budget.id,'automatic-continuation:authorization');
  insert into public.morpheuswire_automatic_continuations(id,run_id,project_id,owner_user_id,from_stage,next_stage,revision_stamp,context_reference)
    values(intent_id,budget.id,budget.project_id,p_owner_user_id,'authorization',stage,budget.revision_stamp,v_proposal->'new_context_reference');
  dispatched:=public.morpheuswire_advance_automatic_continuation(intent_id,p_worker_revision);
  if dispatched->>'status'<>'queued' then raise exception 'automatic_start_unavailable'; end if;
  return to_jsonb(prior);
end; $$;

revoke all on function public.morpheuswire_automatic_document(text,jsonb,text,text),
  public.morpheuswire_create_production_run_automatic_core(uuid,text,uuid,jsonb,jsonb,jsonb),
  public.morpheuswire_require_machine_frame_acceptance() from public,anon,authenticated,service_role;
revoke all on function public.morpheuswire_record_machine_take_verdict(uuid,uuid,uuid,text,text,jsonb,jsonb,text,text,text,text,jsonb,text,uuid,uuid,bigint),
  public.morpheuswire_request_automatic_continuation(uuid,uuid,text,uuid,uuid,bigint),
  public.morpheuswire_advance_automatic_continuation(uuid,text),
  public.morpheuswire_create_automatic_run(uuid,text,uuid,jsonb,text,jsonb,text),
  public.morpheuswire_amend_automatic_policy(uuid,jsonb,text,text) from public,anon,authenticated,service_role;
grant execute on function public.morpheuswire_record_machine_take_verdict(uuid,uuid,uuid,text,text,jsonb,jsonb,text,text,text,text,jsonb,text,uuid,uuid,bigint),
  public.morpheuswire_request_automatic_continuation(uuid,uuid,text,uuid,uuid,bigint),
  public.morpheuswire_advance_automatic_continuation(uuid,text),
  public.morpheuswire_create_automatic_run(uuid,text,uuid,jsonb,text,jsonb,text),
  public.morpheuswire_amend_automatic_policy(uuid,jsonb,text,text) to service_role;

create function public.morpheuswire_advance_pending_automatic_continuations(p_worker_revision text,p_limit integer default 20)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare intent_id uuid; result jsonb; results jsonb:='[]'::jsonb;
begin
  if p_limit is null or p_limit not between 1 and 100 then raise exception 'automatic_batch_limit_invalid'; end if;
  if p_worker_revision is null or p_worker_revision !~ '^[a-f0-9]{7,40}$' then raise exception 'automatic_cloud_revision_required'; end if;
  for intent_id in select i.id from public.morpheuswire_automatic_continuations i
    join public.morpheuswire_production_runs r on r.run_id=i.run_id and r.status<>'closed'
      and r.context->>'review_policy'='automatic_clear' and r.context_reference=i.context_reference
    join public.morpheuswire_production_budgets b on b.id=i.run_id and b.state='authorized' and b.revision_stamp=i.revision_stamp
    where not exists(select 1 from public.morpheuswire_automatic_dispatches d where d.intent_id=i.id)
      and i.next_stage in ('prepare','frames')
      and not exists(select 1 from public.morpheuswire_pipeline_jobs j where j.project_id=i.project_id
        and j.status in ('queued','running','cancel_requested','paused'))
      and not exists(select 1 from public.morpheuswire_project_execution_fences f where f.project_id=i.project_id
        and f.status='held' and f.expires_at>clock_timestamp())
      and (i.source_job_id is null or (exists(select 1 from public.morpheuswire_pipeline_jobs j where j.id=i.source_job_id
        and j.status='complete' and not j.cancel_requested) and exists(select 1 from public.morpheuswire_usage_jobs u
          where u.id=i.source_usage_job_id and u.status='succeeded' and u.completed_at is not null)))
    order by i.created_at,i.id limit p_limit
  loop
    begin
      result:=public.morpheuswire_advance_automatic_continuation(intent_id,p_worker_revision);
    exception when lock_not_available or serialization_failure then
      result:=jsonb_build_object('status','waiting','reason','database_transaction_retry');
    end;
    results:=results||jsonb_build_array(jsonb_build_object('intent_id',intent_id)||result);
  end loop;
  return jsonb_build_object('results',results);
end; $$;
revoke all on function public.morpheuswire_advance_pending_automatic_continuations(text,integer) from public,anon,authenticated,service_role;
grant execute on function public.morpheuswire_advance_pending_automatic_continuations(text,integer) to service_role;
-- Machine look decisions preserve the original human review and paid envelope.
create table public.morpheuswire_machine_look_verdicts (
  id uuid primary key, run_id uuid not null references public.morpheuswire_production_runs(run_id),
  project_id text not null references public.user_projects(id),owner_user_id uuid not null references auth.users(id),
  candidate_reference jsonb not null,candidate jsonb not null,receipt_reference jsonb not null,receipt jsonb not null,
  owner_attempt_id uuid not null references public.morpheuswire_production_attempts(id),
  verdict_reference jsonb not null,verdict jsonb not null,
  job_id uuid not null references public.morpheuswire_pipeline_jobs(id),fence_token uuid not null,fence_version bigint not null,
  created_at timestamptz not null default now(),unique(run_id,candidate_reference)
);
alter table public.morpheuswire_machine_look_verdicts enable row level security;
revoke all on public.morpheuswire_machine_look_verdicts from public,anon,authenticated,service_role;
grant select on public.morpheuswire_machine_look_verdicts to service_role;
create policy mw_machine_look_read on public.morpheuswire_machine_look_verdicts for select to service_role using(true);

create function public.morpheuswire_record_machine_look_verdict(
  p_run_id uuid,p_owner_user_id uuid,p_verdict_id uuid,p_candidate_reference jsonb,p_candidate_canonical text,
  p_receipt_reference jsonb,p_receipt_canonical text,p_owner_response_canonical text,
  p_owner_request_canonical text,p_owner_input_canonical text,p_visual_bible_canonical text,p_promoted_canonical jsonb,
  p_owner_attempt_id uuid,p_verdict_reference jsonb,p_verdict_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype; run public.morpheuswire_production_runs%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype; prior public.morpheuswire_machine_look_verdicts%rowtype;
  candidate jsonb; receipt jsonb; response jsonb; request jsonb; input jsonb; assignment jsonb; runtime jsonb;
  bible jsonb; verdict jsonb; promoted jsonb; approved jsonb; catalog jsonb; expected_catalog jsonb; look jsonb;
  texts jsonb; envelope jsonb; scene text; decision text; reason text; entry_index integer; variant_index integer; asset_index integer;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into run from public.morpheuswire_production_runs where run_id=p_run_id;
  if not found or run.owner_user_id is distinct from p_owner_user_id or run.project_id is distinct from budget.project_id
    or run.context->>'review_policy' is distinct from 'automatic_clear' then raise exception 'automatic_policy_required'; end if;
  candidate:=public.morpheuswire_automatic_document(budget.project_id,p_candidate_reference,p_candidate_canonical,'manifest');
  receipt:=public.morpheuswire_automatic_document(budget.project_id,p_receipt_reference,p_receipt_canonical,'observation');
  verdict:=public.morpheuswire_automatic_document(budget.project_id,p_verdict_reference,p_verdict_canonical,'observation');
  select * into prior from public.morpheuswire_machine_look_verdicts where id=p_verdict_id or (run_id=p_run_id and candidate_reference=p_candidate_reference);
  if found then
    if prior.id is distinct from p_verdict_id or prior.run_id is distinct from p_run_id or prior.owner_user_id is distinct from p_owner_user_id
      or prior.owner_attempt_id is distinct from p_owner_attempt_id or prior.candidate_reference is distinct from p_candidate_reference
      or prior.candidate is distinct from candidate or prior.receipt_reference is distinct from p_receipt_reference
      or prior.receipt is distinct from receipt or prior.verdict_reference is distinct from p_verdict_reference or prior.verdict is distinct from verdict
      then raise exception 'machine_look_replay_conflict'; end if;
    return to_jsonb(prior);
  end if;
  if run.status='closed' or budget.state<>'authorized' or candidate->'revision_stamp' is distinct from budget.revision_stamp
    then raise exception 'machine_look_revision_conflict'; end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    run.context_reference,run.context->>'authoring_revision');
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and job_key='production_prepare' and not cancel_requested
    and payload#>>'{ms_director,run_id}'=p_run_id::text;
  if not found then raise exception 'machine_look_claim_invalid'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_owner_attempt_id and run_id=p_run_id for share;
  if not found or attempt.category is distinct from 'agent' or attempt.target_id is distinct from (receipt->>'request_id')||':owner'
    or attempt.status is distinct from 'complete' or attempt.outcome is distinct from 'delivered'
    or attempt.revision_stamp is distinct from candidate->'revision_stamp' or attempt.actual_micro_usd is null
    or attempt.artifact_id is null or attempt.response_manifest is null or attempt.terminal_receipt is null
    or attempt.terminal_receipt->>'response_digest' is distinct from attempt.response_manifest->>'sha256'
    or not exists(select 1 from public.morpheuswire_token_usage where id=attempt.id and usage_job_id=attempt.usage_job_id
      and user_id=p_owner_user_id and project_id=budget.project_id and metadata->>'production_attempt_id'=attempt.id::text)
    then raise exception 'machine_look_settled_owner_required'; end if;
  response:=public.morpheuswire_automatic_document(budget.project_id,attempt.response_manifest,p_owner_response_canonical,'observation');
  request:=public.morpheuswire_automatic_document(budget.project_id,attempt.input_manifest,p_owner_request_canonical,'manifest');
  input:=public.morpheuswire_automatic_document(budget.project_id,request->'input_reference',p_owner_input_canonical,'manifest');
  assignment:=(input->>'task_json')::jsonb->'OWNER_REQUEST'; runtime:=assignment#>'{task,runtime_context}';
  if request->>'format' is distinct from 'morpheus.paid_story_owner/v1' or request->>'request_digest' is distinct from attempt.request_digest
    or request->>'target_id' is distinct from attempt.target_id or request->'revision_stamp' is distinct from attempt.revision_stamp
    or input->>'format' is distinct from 'morpheus.owner_input/v1' or assignment->>'phase' is distinct from 'visuals'
    or assignment->>'request_id' is distinct from receipt->>'request_id' or runtime->>'bible_id' is distinct from candidate->>'target_id'
    or runtime->>'project_id' is distinct from budget.project_id or runtime->'revision_stamp' is distinct from candidate->'revision_stamp'
    or runtime->'catalog_draft_reference' is distinct from candidate->'catalog_reference'
    or candidate->>'format' is distinct from 'ms.director_review/v1' or candidate->>'stage' is distinct from 'look'
    or candidate->>'owner_attempt_id' is distinct from p_owner_attempt_id::text or candidate->'receipt_reference' is distinct from p_receipt_reference
    or candidate->'catalog_reference' is distinct from run.context#>'{refs,catalog_draft}'
    or candidate->'catalog_sources_reference' is distinct from run.context#>'{refs,catalog_sources}'
    then raise exception 'machine_look_input_mismatch'; end if;
  select coalesce(jsonb_agg(part->'text'),'[]') into texts from jsonb_array_elements(response->'output') item,
    lateral jsonb_array_elements(case when jsonb_typeof(item->'content')='array' then item->'content' else '[]'::jsonb end) part
    where item->>'type'='message' and item->>'role'='assistant' and part->>'type'='output_text';
  if response->>'status' is distinct from 'completed' or response->>'id' is distinct from attempt.provider_request_id
    or response->>'model' is distinct from attempt.tariff_snapshot->>'model' or jsonb_array_length(texts)<>1
    or jsonb_typeof(texts->0) is distinct from 'string' or texts->>0 is distinct from receipt->>'raw_response'
    or encode(sha256(convert_to(texts->>0,'UTF8')),'hex') is distinct from receipt->>'raw_response_sha256'
    or receipt->>'format' is distinct from 'storyatom.visual_authoring_receipt/v1'
    then raise exception 'machine_look_response_mismatch'; end if;
  envelope:=(texts->>0)::jsonb;
  if receipt->'response' is distinct from envelope or envelope->>'request_id' is distinct from receipt->>'request_id'
    or envelope->>'status' is distinct from 'ready' then raise exception 'machine_look_envelope_mismatch'; end if;
  bible:=public.morpheuswire_automatic_document(budget.project_id,candidate->'visual_bible_reference',p_visual_bible_canonical,'look');
  if bible is distinct from coalesce(nullif(receipt->'result','null'::jsonb),receipt->'draft_result')
    or bible is distinct from envelope->'result'
    or bible->>'bible_id' is distinct from candidate->>'target_id' or bible->>'look_revision' is distinct from budget.revision_stamp->>'look_revision'
    or bible->>'approval' is distinct from 'draft' or bible->'reference_artifact_ids' is distinct from runtime->'reference_artifact_ids'
    or jsonb_typeof(bible->'unresolved_decisions') is distinct from 'array'
    or jsonb_typeof(verdict->'look_preflight') is distinct from 'object' or jsonb_typeof(verdict->'renderer_capacity') is distinct from 'object'
    or jsonb_typeof(verdict#>'{look_preflight,valid}') is distinct from 'boolean'
    or verdict#>>'{look_preflight,bible_sha256}' is distinct from candidate#>>'{visual_bible_reference,sha256}'
    or jsonb_typeof(verdict#>'{renderer_capacity,blocked}') is distinct from 'boolean'
    then raise exception 'machine_look_draft_mismatch'; end if;
  decision:=case when receipt->>'status'='accepted' and verdict#>'{look_preflight,valid}'='true'::jsonb
    and verdict#>'{renderer_capacity,blocked}'='false'::jsonb and bible->'unresolved_decisions'='[]'::jsonb then 'accept' else 'repair' end;
  reason:=case when decision='accept' then 'The exact paid visual draft preserves its supplied references and passes semantic and renderer checks.'
    else 'Repair the recorded semantic, renderer-capacity or unresolved visual constraints within the approved limits; preserve the complete creative brief and locks.' end;
  promoted:=verdict->'promoted_refs';
  if decision='repair' then
    if promoted is distinct from '{}'::jsonb or p_promoted_canonical is distinct from '{}'::jsonb then raise exception 'machine_look_repair_promoted'; end if;
  else
    if jsonb_typeof(promoted) is distinct from 'object' or promoted-array['visual_bible','catalog','looks']<>'{}'
      or jsonb_typeof(p_promoted_canonical) is distinct from 'object' or p_promoted_canonical-array['visual_bible','catalog','looks']<>'{}'
      or jsonb_typeof(promoted->'looks') is distinct from 'object' or jsonb_typeof(p_promoted_canonical->'looks') is distinct from 'object'
      then raise exception 'machine_look_promotion_invalid'; end if;
    approved:=public.morpheuswire_automatic_document(budget.project_id,promoted->'visual_bible',p_promoted_canonical->>'visual_bible','look');
    if approved is distinct from jsonb_set(bible,'{approval}','"approved"'::jsonb) then raise exception 'machine_look_promotion_changed'; end if;
    catalog:=public.morpheuswire_automatic_document(budget.project_id,promoted->'catalog',p_promoted_canonical->>'catalog','catalog');
    expected_catalog:=runtime->'catalog_draft';
    if jsonb_typeof(expected_catalog->'entries') is distinct from 'array' then raise exception 'machine_look_catalog_missing'; end if;
    for entry_index in 0..jsonb_array_length(expected_catalog->'entries')-1 loop
      for variant_index in 0..jsonb_array_length(expected_catalog#>array['entries',entry_index::text,'variants'])-1 loop
        for asset_index in 0..jsonb_array_length(expected_catalog#>array['entries',entry_index::text,'variants',variant_index::text,'assets'])-1 loop
          expected_catalog:=jsonb_set(expected_catalog,array['entries',entry_index::text,'variants',variant_index::text,'assets',asset_index::text,'approval'],'"approved"'::jsonb);
        end loop;
        if jsonb_array_length(expected_catalog#>array['entries',entry_index::text,'variants',variant_index::text,'assets'])>0 then
          expected_catalog:=jsonb_set(expected_catalog,array['entries',entry_index::text,'variants',variant_index::text,'availability'],'"ready"'::jsonb);
        end if;
      end loop;
    end loop;
    if catalog is distinct from expected_catalog then raise exception 'machine_look_catalog_changed'; end if;
    if (select coalesce(jsonb_agg(key order by key),'[]') from jsonb_object_keys(promoted->'looks') key)
      is distinct from (select coalesce(jsonb_agg(a->>'scene_id' order by a->>'scene_id'),'[]') from jsonb_array_elements(budget.plan->'scene_allocations') a)
      or (select coalesce(jsonb_agg(key order by key),'[]') from jsonb_object_keys(p_promoted_canonical->'looks') key)
      is distinct from (select coalesce(jsonb_agg(key order by key),'[]') from jsonb_object_keys(promoted->'looks') key)
      then raise exception 'machine_look_scene_scope_changed'; end if;
    for scene in select jsonb_object_keys(promoted->'looks') loop
      look:=public.morpheuswire_automatic_document(budget.project_id,promoted#>array['looks',scene],p_promoted_canonical#>>array['looks',scene],'look');
      if look->>'scene_id' is distinct from scene or look->>'source_bible_id' is distinct from bible->>'bible_id'
        or look->>'look_revision' is distinct from bible->>'look_revision' then raise exception 'machine_look_snapshot_changed'; end if;
      -- The pinned SDK resolves scene semantics in the fenced worker; this
      -- transaction binds its exact stored result, not a second look compiler.
    end loop;
  end if;
  if verdict is distinct from jsonb_build_object('format','ms.machine_look_verdict/v1','verdict_id',p_verdict_id,
    'run_id',p_run_id,'project_id',budget.project_id,'owner_user_id',p_owner_user_id,'stage','look','target_id',candidate->>'target_id',
    'revision_stamp',candidate->'revision_stamp','candidate_reference',p_candidate_reference,'receipt_reference',p_receipt_reference,
    'owner_attempt_id',p_owner_attempt_id,'policy','automatic_clear','decision',decision,'actor','machine','reviewer_user_id',null,
    'reason',reason,'look_preflight',verdict->'look_preflight','renderer_capacity',verdict->'renderer_capacity',
    'unresolved_decisions',bible->'unresolved_decisions','promoted_refs',promoted) then raise exception 'machine_look_verdict_mismatch'; end if;
  insert into public.morpheuswire_machine_look_verdicts(id,run_id,project_id,owner_user_id,candidate_reference,candidate,
    receipt_reference,receipt,owner_attempt_id,verdict_reference,verdict,job_id,fence_token,fence_version)
    values(p_verdict_id,p_run_id,budget.project_id,p_owner_user_id,p_candidate_reference,candidate,p_receipt_reference,receipt,
      p_owner_attempt_id,p_verdict_reference,verdict,p_job_id,p_fence_token,p_fence_version) returning * into prior;
  return to_jsonb(prior);
end; $$;
revoke all on function public.morpheuswire_record_machine_look_verdict(uuid,uuid,uuid,jsonb,text,jsonb,text,text,text,text,text,jsonb,uuid,jsonb,text,uuid,uuid,bigint)
  from public,anon,authenticated,service_role;
grant execute on function public.morpheuswire_record_machine_look_verdict(uuid,uuid,uuid,jsonb,text,jsonb,text,text,text,text,text,jsonb,uuid,jsonb,text,uuid,uuid,bigint) to service_role;

create function public.morpheuswire_require_machine_look_promotion()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if new.context->>'review_policy'='automatic_clear'
    and (new.context#>'{refs,visual_bible}' is not null or old.context#>'{refs,visual_bible}' is not null)
    and (new.context#>'{refs,visual_bible}' is distinct from old.context#>'{refs,visual_bible}'
      or new.context#>'{refs,catalog}' is distinct from old.context#>'{refs,catalog}'
      or new.context#>'{refs,looks}' is distinct from old.context#>'{refs,looks}') then
    if not exists(select 1 from public.morpheuswire_machine_look_verdicts v where v.run_id=new.run_id
      and v.owner_user_id=new.owner_user_id and v.verdict->>'decision'='accept'
      and v.verdict->'revision_stamp'=new.context->'revision_stamp'
      and v.verdict#>'{promoted_refs,visual_bible}'=new.context#>'{refs,visual_bible}'
      and v.verdict#>'{promoted_refs,catalog}'=new.context#>'{refs,catalog}'
      and v.verdict#>'{promoted_refs,looks}'=new.context#>'{refs,looks}') then raise exception 'machine_look_accept_verdict_required'; end if;
  end if;
  return new;
end; $$;
revoke all on function public.morpheuswire_require_machine_look_promotion() from public,anon,authenticated,service_role;
create trigger mw_machine_look_promotion before update of context on public.morpheuswire_production_runs
  for each row execute function public.morpheuswire_require_machine_look_promotion();
commit;
