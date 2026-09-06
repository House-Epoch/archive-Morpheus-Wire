-- Bind autonomous jobs to the approved story revision on insert and requeue.
-- Based on the deployed 510 function; all accounting, fencing and replay guards retained.
begin;
CREATE OR REPLACE FUNCTION public.morpheuswire_advance_automatic_continuation(p_intent_id uuid, p_worker_revision text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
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
  if intent.next_stage='clips' and coalesce((budget.plan->>'video_attempt_cap')::bigint,0)=0 then
    return jsonb_build_object('status','complete','reason','video_not_authorized');
  end if;
  if intent.next_stage='export' then
    return jsonb_build_object('status','complete','reason','media_complete');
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
  insert into public.morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,progress,target_phase,cancel_requested,payload,
    expected_authoring_revision,retry_scope_revision)
    values(queue_id,intent.project_id,intent.owner_user_id,target_key,'queued',0,phase,false,payload,
      run.context->>'authoring_revision',run.context->>'authoring_revision')
    on conflict(project_id,job_key) do update set owner_user_id=excluded.owner_user_id,status='queued',progress=0,
      expected_authoring_revision=excluded.expected_authoring_revision,retry_scope_revision=excluded.retry_scope_revision,
      target_phase=excluded.target_phase,active_phase=null,cancel_requested=false,payload=excluded.payload,result='{}'::jsonb,
      message='Automatic production is queued within the approved budget.',worker_name=null,claimed_by=null,
      started_at=null,completed_at=null,updated_at=now(),attempt_count=0,next_eligible_at=null,
      project_fence_token=null,project_fence_version=null;
  insert into public.morpheuswire_automatic_dispatches(intent_id,run_id,job_id,job_before,grant_id,dispatch_revision)
    values(p_intent_id,intent.run_id,queue_id,before_row,grant_id,p_worker_revision) returning * into prior;
  return jsonb_build_object('status','queued','dispatch',to_jsonb(prior),'replayed',false);
end; $function$
;
commit;

