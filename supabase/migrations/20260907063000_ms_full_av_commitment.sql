-- Earmark the mandatory complete audiovisual audit before new automatic video.
begin;
create table public.morpheuswire_av_commitments(
 media_attempt_id uuid primary key, run_id uuid not null references public.morpheuswire_production_budgets(id),
 observer_commitment_id uuid not null references public.morpheuswire_observer_commitments(id),
 revision_stamp jsonb not null, repair boolean not null, maximum_micro_usd bigint not null check(maximum_micro_usd=5800000),
 state text not null check(state in ('held','redeemed','canceled')), attempt_id uuid references public.morpheuswire_production_attempts(id),
 created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
alter table public.morpheuswire_av_commitments enable row level security;
revoke all on public.morpheuswire_av_commitments from public,anon,authenticated,service_role;
grant select on public.morpheuswire_av_commitments to service_role;
create policy service_read_av_commitments on public.morpheuswire_av_commitments for select to service_role using(true);

create function public.morpheuswire_ensure_full_av_commitment(p_commitment_id uuid)
returns void language plpgsql security definer set search_path=public,pg_temp as $$
declare c public.morpheuswire_observer_commitments%rowtype; b public.morpheuswire_production_budgets%rowtype;
 prior public.morpheuswire_av_commitments%rowtype; extra bigint; price bigint;
begin
 select * into c from public.morpheuswire_observer_commitments where id=p_commitment_id;
 if not found then raise exception 'production_observer_commitment_invalid'; end if;
 if c.stage<>'clips' or not exists(select 1 from public.morpheuswire_production_runs where run_id=c.run_id
   and context->>'review_policy'='automatic_clear') then return; end if;
 select * into b from public.morpheuswire_production_budgets where id=c.run_id for update;
 select * into prior from public.morpheuswire_av_commitments where media_attempt_id=c.media_attempt_id;
 if found then
   if prior.run_id is distinct from c.run_id or prior.revision_stamp is distinct from c.revision_stamp
     or prior.repair is distinct from c.repair or prior.state='canceled' then raise exception 'production_observer_commitment_conflict'; end if;
   return;
 end if;
 -- Paid historical media stays recoverable under its original reservation.
 if exists(select 1 from public.morpheuswire_production_attempts where id=c.media_attempt_id
   and status in ('submitting','submitted','reconcile_required','complete')) then return; end if;
 if c.state<>'held' then raise exception 'production_observer_commitment_invalid'; end if;
 extra:=case when exists(select 1 from public.morpheuswire_production_attempts where id=c.director_attempt_id) then 0 else 1 end;
 price:=c.maximum_micro_usd*extra;
 if b.committed_micro_usd::numeric+b.held_micro_usd+5800000+price>(b.plan->>'authorized_micro_usd')::bigint
   or b.normal_committed_micro_usd::numeric+b.normal_held_micro_usd
      +(case when c.repair then 0 else 5800000 end)+(case when c.director_repair then 0 else price end)
      >(b.plan->>'authorized_micro_usd')::bigint-(b.plan->>'repair_hold_micro_usd')::bigint
   then raise exception 'production_observer_funding_required'; end if;
 if (b.counters->>'agent_call_cap')::bigint+1+extra>(b.plan->>'agent_call_cap')::bigint
   then raise exception 'production_observer_call_capacity_required'; end if;
 insert into public.morpheuswire_av_commitments(media_attempt_id,run_id,observer_commitment_id,revision_stamp,repair,maximum_micro_usd,state)
 values(c.media_attempt_id,c.run_id,c.id,c.revision_stamp,c.repair,5800000,'held');
 update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd+5800000,
   normal_held_micro_usd=normal_held_micro_usd+case when c.repair then 0 else 5800000 end,
   counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint+1)),updated_at=now() where id=c.run_id;
end; $$;
revoke all on function public.morpheuswire_ensure_full_av_commitment(uuid) from public,anon,authenticated,service_role;

create function public.morpheuswire_guard_full_av_commitment()
returns trigger language plpgsql security definer set search_path=public,pg_temp as $$
begin
 if new.category<>'video' or not exists(select 1 from public.morpheuswire_production_runs
   where run_id=new.run_id and context->>'review_policy'='automatic_clear') then return new; end if;
 if (TG_OP='INSERT' and new.status='reserved') or (TG_OP='UPDATE' and old.status='reserved' and new.status='submitting') then
   if not exists(select 1 from public.morpheuswire_av_commitments where media_attempt_id=new.id and run_id=new.run_id
     and revision_stamp=new.revision_stamp and repair=new.repair and state='held') then
     raise exception 'production_observer_funding_required'; end if;
 end if;
 return new;
end; $$;
revoke all on function public.morpheuswire_guard_full_av_commitment() from public,anon,authenticated,service_role;
create trigger full_av_commitment_before_media before insert or update of status on public.morpheuswire_production_attempts
 for each row execute function public.morpheuswire_guard_full_av_commitment();
CREATE OR REPLACE FUNCTION public.morpheuswire_ensure_observer_commitment(p_run_id uuid, p_owner_user_id uuid, p_stage text, p_target_id text, p_director_attempt_id uuid, p_media_attempt_id uuid, p_observer_attempt_id uuid, p_revision_stamp jsonb, p_tariff_snapshot jsonb, p_repair boolean, p_purpose text, p_job_id uuid, p_fence_token uuid, p_fence_version bigint, p_director_repair boolean, p_director_purpose text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare budget public.morpheuswire_production_budgets%rowtype;
  commitment public.morpheuswire_observer_commitments%rowtype;
  director public.morpheuswire_production_attempts%rowtype;
  maximum bigint; extra bigint; purpose_count bigint; purpose_cap bigint; needed bigint; checked_purpose text;
  meter jsonb; names text[]:='{}'; computed numeric; surcharge numeric;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if p_stage is null or p_stage not in ('frames','clips') or coalesce(p_target_id,'')='' or length(p_target_id)>230
    or p_director_attempt_id is null or p_media_attempt_id is null or p_observer_attempt_id is null
    or p_director_attempt_id=p_media_attempt_id or p_director_attempt_id=p_observer_attempt_id or p_media_attempt_id=p_observer_attempt_id
    or p_repair is null or p_purpose is null or p_purpose not in ('normal','contract_repair','semantic_replan')
    or (p_purpose<>'normal' and not p_repair) or p_director_repair is null
    or p_director_purpose is null or p_director_purpose not in ('normal','contract_repair','semantic_replan')
    or (p_director_purpose<>'normal' and not p_director_repair) then raise exception 'production_observer_commitment_invalid'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and status='running'
    and job_key=case when p_stage='frames' then 'frame_generation' else 'video_generation' end
    and payload#>>'{ms_director,run_id}'=p_run_id::text and payload#>>'{ms_director,mode}'='ms.director'
    and not cancel_requested for share nowait;
  if not found then raise exception 'production_observer_claim_required'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id and status='held'
    and lease_token=p_fence_token and fence_version=p_fence_version and owner_job_id=p_job_id
    and expires_at>clock_timestamp() for share nowait;
  if not found then raise exception 'production_stale_fence'; end if;
  if not ((p_stage='frames' and exists(select 1 from public.morpheuswire_production_frame_slots
      where run_id=p_run_id and frame_id=p_target_id and accepted_take_id is null))
    or (p_stage='clips' and exists(select 1 from public.morpheuswire_production_clip_slots
      where run_id=p_run_id and clip_id=p_target_id and accepted_take_id is null)))
    then raise exception 'production_observer_authored_slot_required'; end if;
  select * into commitment from public.morpheuswire_observer_commitments where observer_attempt_id=p_observer_attempt_id and state<>'canceled';
  if found and commitment.director_attempt_id is distinct from p_director_attempt_id
    and commitment.state='held' and commitment.run_id=p_run_id and commitment.owner_user_id=p_owner_user_id
    and commitment.project_id=budget.project_id and commitment.stage=p_stage and commitment.target_id=p_target_id
    and commitment.media_attempt_id=p_media_attempt_id and commitment.observer_attempt_id=p_observer_attempt_id
    and commitment.revision_stamp=p_revision_stamp and commitment.tariff_snapshot=p_tariff_snapshot
    and commitment.repair=p_repair and commitment.purpose=p_purpose
    and p_director_repair and p_director_purpose='contract_repair'
    and exists(select 1 from public.morpheuswire_reasoning_replacements r
      where r.original_attempt_id=commitment.director_attempt_id and r.replacement_attempt_id=p_director_attempt_id
        and r.run_id=p_run_id and r.owner_user_id=p_owner_user_id and r.revision_stamp=p_revision_stamp)
    and not exists(select 1 from public.morpheuswire_production_attempts
      where id in (commitment.media_attempt_id,commitment.observer_attempt_id)) then
    -- Only an unspent future allocation moves. Keep the original paid request
    -- and its unknown liability untouched; preserve the old allocation as audit.
    update public.morpheuswire_observer_commitments set state='canceled',canceled_at=clock_timestamp(),
      cancellation=jsonb_build_object('reason','authorized_director_replacement',
        'replacement_director_attempt_id',p_director_attempt_id,
        'job_id',p_job_id,'fence_token',p_fence_token,'fence_version',p_fence_version)
      where id=commitment.id;
    update public.morpheuswire_production_budgets set
      held_micro_usd=held_micro_usd-commitment.maximum_micro_usd,
      normal_held_micro_usd=normal_held_micro_usd-case when commitment.repair then 0 else commitment.maximum_micro_usd end,
      counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-1))
      where id=p_run_id returning * into budget;
  elsif commitment.id is not null then
    if commitment.run_id is distinct from p_run_id or commitment.owner_user_id is distinct from p_owner_user_id
      or commitment.stage is distinct from p_stage or commitment.target_id is distinct from p_target_id
      or commitment.director_attempt_id is distinct from p_director_attempt_id or commitment.media_attempt_id is distinct from p_media_attempt_id
      or commitment.revision_stamp is distinct from p_revision_stamp or commitment.tariff_snapshot is distinct from p_tariff_snapshot
      or commitment.repair is distinct from p_repair or commitment.purpose is distinct from p_purpose
      or commitment.director_repair is distinct from p_director_repair or commitment.director_purpose is distinct from p_director_purpose
      then raise exception 'production_observer_commitment_conflict'; end if;
    perform public.morpheuswire_ensure_full_av_commitment(commitment.id);
    return to_jsonb(commitment);
  end if;
  if budget.state<>'authorized' or budget.revision_stamp is distinct from p_revision_stamp then raise exception 'production_revision_stale'; end if;
  if jsonb_typeof(p_tariff_snapshot) is distinct from 'object'
    or p_tariff_snapshot->>'provider' is distinct from 'xai' or p_tariff_snapshot->>'operation' is distinct from 'responses'
    or coalesce(p_tariff_snapshot->>'model','')='' or p_tariff_snapshot->>'revision' is distinct from budget.plan->>'tariff_revision'
    or jsonb_typeof(p_tariff_snapshot->'meters') is distinct from 'array' or jsonb_array_length(p_tariff_snapshot->'meters')<>2
    or coalesce(p_tariff_snapshot->>'maximum_micro_usd','') !~ '^[0-9]+$'
    then raise exception 'production_observer_tariff_required'; end if;
  maximum:=(p_tariff_snapshot->>'maximum_micro_usd')::bigint;
  if coalesce(p_tariff_snapshot->>'fixed_micro_usd','') !~ '^[0-9]+$'
    or coalesce(p_tariff_snapshot->>'surcharge_basis_points','') !~ '^[0-9]+$'
    or jsonb_typeof(p_tariff_snapshot->'fees_and_taxes_included') is distinct from 'boolean'
    or (p_tariff_snapshot->>'fees_and_taxes_included'='false' and p_tariff_snapshot->>'additional_max_micro_usd' is null)
    or coalesce(p_tariff_snapshot->>'additional_max_micro_usd','0') !~ '^[0-9]+$'
    then raise exception 'production_observer_tariff_required'; end if;
  computed:=(p_tariff_snapshot->>'fixed_micro_usd')::numeric;
  for meter in select value from jsonb_array_elements(p_tariff_snapshot->'meters') loop
    if meter->>'name' is null or meter->>'name' not in ('input_tokens','output_tokens')
      or meter->>'name'=any(names)
      or coalesce(meter->>'maximum_quantity','') !~ '^[1-9][0-9]*$'
      or coalesce(meter->>'micro_usd_per_unit','') !~ '^[0-9]+$'
      or coalesce(meter->>'units_per_price','') !~ '^[1-9][0-9]*$'
      then raise exception 'production_observer_tariff_required'; end if;
    names:=array_append(names,meter->>'name');
    computed:=computed+ceil((meter->>'maximum_quantity')::numeric*(meter->>'micro_usd_per_unit')::numeric/(meter->>'units_per_price')::numeric);
  end loop;
  surcharge:=ceil(computed*(p_tariff_snapshot->>'surcharge_basis_points')::numeric/10000);
  computed:=computed+surcharge+coalesce((p_tariff_snapshot->>'additional_max_micro_usd')::numeric,0);
  if computed<>maximum then raise exception 'production_observer_tariff_required'; end if;
  if exists(select 1 from public.morpheuswire_production_attempts where id=p_observer_attempt_id)
    then raise exception 'production_observer_attempt_already_exists'; end if;
  if exists(select 1 from public.morpheuswire_production_attempts where run_id=p_run_id
    and target_id=p_target_id||':observer' and category='agent'
    and status in ('reserved','submitting','submitted','reconcile_required'))
    then raise exception 'production_target_attempt_unresolved'; end if;
  -- New direction also needs one call at this same frozen route maximum.
  -- A reserved direction is already counted; paid directions keep their history.
  select * into director from public.morpheuswire_production_attempts where id=p_director_attempt_id;
  extra:=case when found then 0 else 1 end;
  if extra=0 and (director.run_id is distinct from p_run_id or director.target_id is distinct from p_target_id||':director'
    or director.category is distinct from 'agent' or director.revision_stamp is distinct from p_revision_stamp
    or director.tariff_snapshot is distinct from p_tariff_snapshot or director.status='canceled'
    or director.repair is distinct from p_director_repair or director.purpose is distinct from p_director_purpose)
    then raise exception 'production_observer_commitment_conflict'; end if;
  if budget.committed_micro_usd::numeric+budget.held_micro_usd+maximum*(1+extra)>(budget.plan->>'authorized_micro_usd')::bigint
    or budget.normal_committed_micro_usd::numeric+budget.normal_held_micro_usd
      +maximum*((case when p_repair then 0 else 1 end)+extra*(case when p_director_repair then 0 else 1 end))
      >(budget.plan->>'authorized_micro_usd')::bigint-(budget.plan->>'repair_hold_micro_usd')::bigint
    then raise exception 'production_observer_funding_required'; end if;
  if (budget.counters->>'agent_call_cap')::bigint+1+extra>(budget.plan->>'agent_call_cap')::bigint
    then raise exception 'production_observer_call_capacity_required'; end if;
  foreach checked_purpose in array array['contract_repair','semantic_replan'] loop
    needed:=(case when p_purpose=checked_purpose then 1 else 0 end)
      +extra*(case when p_director_purpose=checked_purpose then 1 else 0 end);
    if needed=0 then continue; end if;
    purpose_cap:=(budget.plan->>case checked_purpose when 'contract_repair' then 'contract_repair_call_cap' else 'semantic_replan_cap' end)::bigint;
    select count(*) into purpose_count from public.morpheuswire_production_attempts
      where run_id=p_run_id and category='agent' and purpose=checked_purpose and status<>'canceled';
    purpose_count:=purpose_count+(select count(*) from public.morpheuswire_observer_commitments where run_id=p_run_id and state='held' and purpose=checked_purpose);
    if purpose_count+needed>purpose_cap then raise exception 'production_observer_purpose_capacity_required'; end if;
  end loop;
  insert into public.morpheuswire_observer_commitments(run_id,owner_user_id,project_id,stage,target_id,
    director_attempt_id,media_attempt_id,observer_attempt_id,revision_stamp,tariff_snapshot,maximum_micro_usd,repair,purpose,director_repair,director_purpose,state,
    creation_job_id,creation_fence_token,creation_fence_version)
    values(p_run_id,p_owner_user_id,budget.project_id,p_stage,p_target_id,p_director_attempt_id,p_media_attempt_id,p_observer_attempt_id,
      p_revision_stamp,p_tariff_snapshot,maximum,p_repair,p_purpose,p_director_repair,p_director_purpose,'held',p_job_id,p_fence_token,p_fence_version)
    returning * into commitment;
  update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd+maximum,
    normal_held_micro_usd=normal_held_micro_usd+case when p_repair then 0 else maximum end,
    counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint+1)),updated_at=now() where id=p_run_id;
  perform public.morpheuswire_ensure_full_av_commitment(commitment.id);
    return to_jsonb(commitment);
end; $function$;
CREATE OR REPLACE FUNCTION public.morpheuswire_reserve_production_av_observation(p_run_id uuid, p_owner_user_id uuid, p_attempt_id uuid, p_target_id text, p_request_digest text, p_tariff_snapshot jsonb, p_revision_stamp jsonb, p_input_manifest jsonb, p_usage_job_id uuid, p_approval_reference jsonb, p_approval_canonical text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  previous public.morpheuswire_av_observation_authorizations%rowtype;
  approval_body jsonb;
  profile text;
  expected_tariff jsonb;
  maximum bigint;
  source_repair boolean;
  source_media uuid; av_commitment public.morpheuswire_av_commitments%rowtype;
  retry_parent uuid; request_purpose text:='normal';
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform public.morpheuswire_av_require_reference(p_approval_reference,budget.project_id,'manifest','application/json');
  if p_approval_canonical is null or octet_length(p_approval_canonical)>1000000
    or encode(sha256(convert_to(p_approval_canonical,'UTF8')),'hex') is distinct from p_approval_reference->>'sha256' then
    raise exception 'av_exact_approval_bytes_required';
  end if;
  approval_body:=p_approval_canonical::jsonb;
  if jsonb_typeof(approval_body) is distinct from 'object'
    or approval_body-array['format','project_id','owner_user_id','run_id','source_reference','request_profile_ids',
      'actor','policy','reviewer_user_id','evidence_sha256','automatic_acceptance','recorded_at','director_input_reference','request_reference',
      'revision_stamp','evidence_reference'] <> '{}'::jsonb
    or approval_body->>'format' is distinct from 'ms.production_av_authorization/v1'
    or approval_body->>'project_id' is distinct from budget.project_id
    or approval_body->>'owner_user_id' is distinct from p_owner_user_id::text
    or approval_body->>'run_id' is distinct from p_run_id::text
    or approval_body->'revision_stamp' is distinct from p_revision_stamp
    or approval_body->'request_profile_ids' is distinct from '["gemini31_av_24fps_v1"]'::jsonb
    or approval_body->>'evidence_sha256' is distinct from 'dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8'
    or approval_body->'automatic_acceptance' is distinct from 'false'::jsonb
    or approval_body->>'actor' is distinct from 'machine'
    or approval_body->>'policy' is distinct from 'automatic_clear'
    or approval_body->'reviewer_user_id' is distinct from 'null'::jsonb then
    raise exception 'av_operator_approval_required';
  end if;
  perform public.morpheuswire_av_require_reference(approval_body->'source_reference',budget.project_id,'clip','video/mp4');
  perform public.morpheuswire_av_require_reference(approval_body->'evidence_reference',budget.project_id,'manifest','application/json');
  if approval_body#>>'{evidence_reference,sha256}' is distinct from approval_body->>'evidence_sha256' then
    raise exception 'av_exact_evidence_required';
  end if;
  if p_target_id=(approval_body#>>'{source_reference,artifact_id}')||':av_audit' then
    profile:='gemini31_av_24fps_v1'; maximum:=5800000;
    expected_tariff:=jsonb_build_object('provider','replicate','model','google/gemini-3.1-pro','operation','av_observation',
      'meters','[{"name":"input_tokens","micro_usd_per_unit":4,"units_per_price":1,"maximum_quantity":1048576},
        {"name":"output_tokens","micro_usd_per_unit":18,"units_per_price":1,"maximum_quantity":65536}]'::jsonb,
      'additional_max_micro_usd',426048);
  elsif p_target_id=(approval_body#>>'{source_reference,artifact_id}')||':audio_audit' then
    profile:='whisper_diarization_120s_v1'; maximum:=200000;
    expected_tariff:=jsonb_build_object('provider','replicate','model','thomasmol/whisper-diarization','operation','audio_observation',
      'meters','[{"name":"compute_ms","micro_usd_per_unit":975,"units_per_price":1000,"maximum_quantity":120000}]'::jsonb,
      'additional_max_micro_usd',83000);
  else raise exception 'av_exact_source_target_required'; end if;
  expected_tariff:=expected_tariff||jsonb_build_object('revision',budget.plan->>'tariff_revision',
    'recorded_at',p_tariff_snapshot->>'recorded_at','fixed_micro_usd',0,'surcharge_basis_points',0,
    'fees_and_taxes_included',false,'maximum_micro_usd',maximum);
  if p_tariff_snapshot is distinct from expected_tariff or coalesce(p_tariff_snapshot->>'recorded_at','')=''
    then raise exception 'av_finite_tariff_required'; end if;
  perform 1 from public.morpheuswire_production_runs where run_id=p_run_id and owner_user_id=p_owner_user_id
    and project_id=budget.project_id and status<>'closed' and context->>'review_policy'='automatic_clear';
  if not found then raise exception 'automatic_policy_required'; end if;
  select a.repair,a.id into source_repair,source_media from public.morpheuswire_production_attempts a where a.run_id=p_run_id
    and a.category='video' and a.status='complete' and a.outcome='delivered'
    and a.artifact_id=(approval_body#>>'{source_reference,artifact_id}')::uuid
    and a.input_manifest=approval_body->'request_reference' and a.revision_stamp=p_revision_stamp
    and a.actual_micro_usd is not null and a.provider_request_id is not null;
  if not found then raise exception 'production_av_paid_source_required'; end if;
  perform 1 from public.morpheuswire_usage_jobs where id=p_usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'av_usage_job_forbidden'; end if;
  select a.id into retry_parent from public.morpheuswire_av_observation_authorizations g
    join public.morpheuswire_production_attempts a on a.id=g.attempt_id
    join public.morpheuswire_token_usage u on u.id=a.id
    where g.run_id=p_run_id and g.request_profile_id=profile
      and g.approval->'source_reference'=approval_body->'source_reference'
      and g.approval->'request_reference'=approval_body->'request_reference'
      and a.status='complete' and a.outcome='provider_failed' and a.actual_micro_usd=0
      and a.revision_stamp=p_revision_stamp
      and u.metadata->>'cost_basis'='official_model_mime_failure_no_charge'
      and extensions.uuid_generate_v5(a.id,'av-input-repair/v1')=p_attempt_id;
  if found then source_repair:=true; request_purpose:='contract_repair'; end if;
  select * into previous from public.morpheuswire_av_observation_authorizations
    where run_id=p_run_id and request_profile_id=profile
      and approval->'source_reference'=approval_body->'source_reference'
      and approval->'request_reference'=approval_body->'request_reference'
    order by created_at desc,attempt_id desc limit 1;
  if found then
    if (previous.attempt_id is distinct from p_attempt_id and previous.attempt_id is distinct from retry_parent)
      or previous.approval_reference is distinct from p_approval_reference
      or previous.approval is distinct from approval_body then raise exception 'av_profile_already_authorized'; end if;
    if previous.attempt_id=retry_parent then previous.attempt_id:=null; end if;
  else
    if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id) then
      raise exception 'av_unbound_attempt_exists'; end if;
  end if;
  if profile='gemini31_av_24fps_v1' and retry_parent is null then
    select * into av_commitment from public.morpheuswire_av_commitments where media_attempt_id=source_media for update;
    if found and av_commitment.state='held' then
      if av_commitment.run_id<>p_run_id or av_commitment.revision_stamp is distinct from p_revision_stamp
        or av_commitment.repair is distinct from source_repair or av_commitment.maximum_micro_usd<>maximum
        then raise exception 'production_observer_commitment_conflict'; end if;
      update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd-maximum,
        normal_held_micro_usd=normal_held_micro_usd-case when source_repair then 0 else maximum end,
        counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-1)) where id=p_run_id;
    elsif found and (av_commitment.state<>'redeemed' or av_commitment.attempt_id is distinct from p_attempt_id) then
      raise exception 'production_observer_commitment_conflict';
    end if;
  end if;
  perform public.morpheuswire_reserve_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,
    'agent',source_repair,p_request_digest,p_tariff_snapshot,p_revision_stamp,maximum,0,request_purpose,p_input_manifest);
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if attempt.usage_job_id is not null then
    if attempt.usage_job_id is distinct from p_usage_job_id then raise exception 'av_usage_job_conflict'; end if;
  else
    if attempt.status <> 'reserved' then raise exception 'av_usage_job_too_late'; end if;
    update public.morpheuswire_production_attempts set usage_job_id=p_usage_job_id,updated_at=now()
      where id=p_attempt_id returning * into attempt;
  end if;
  if previous.attempt_id is null then
    insert into public.morpheuswire_av_observation_authorizations(attempt_id,run_id,request_profile_id,approval_reference,approval,predecessor_attempt_id)
      values(p_attempt_id,p_run_id,profile,p_approval_reference,approval_body,retry_parent);
  end if;
  if av_commitment.media_attempt_id is not null and av_commitment.state='held' then
    update public.morpheuswire_av_commitments set state='redeemed',attempt_id=p_attempt_id,updated_at=now()
      where media_attempt_id=source_media;
  end if;
  return to_jsonb(attempt);
end;
$function$;
CREATE OR REPLACE FUNCTION public.morpheuswire_stop_unsubmitted_production(p_run_id uuid, p_owner_user_id uuid, p_job_id uuid, p_fence_token uuid, p_fence_version bigint)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
declare av public.morpheuswire_av_commitments%rowtype; result jsonb; commitment public.morpheuswire_observer_commitments%rowtype; released jsonb:='[]';
begin
  -- Installed Stop validates current owner/fence and cancels only provably unpaid attempts first.
  -- A bought render retains its future inspection allocation. A stopped
  -- unsubmitted render must reacquire funding under its new immutable ID.
  result:=public.morpheuswire_stop_before_observer_commitment(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  for commitment in select * from public.morpheuswire_observer_commitments c where run_id=p_run_id and state='held'
    and not exists(select 1 from public.morpheuswire_production_attempts a
      where a.id=c.media_attempt_id and a.status not in ('reserved','canceled')) order by id for update loop
    update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd-commitment.maximum_micro_usd,
      normal_held_micro_usd=normal_held_micro_usd-case when commitment.repair then 0 else commitment.maximum_micro_usd end,
      counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-1)) where id=p_run_id;
    update public.morpheuswire_observer_commitments set state='canceled',canceled_at=clock_timestamp(),
      cancellation=jsonb_build_object('reason','owner_stop','job_id',p_job_id,'fence_token',p_fence_token,'fence_version',p_fence_version)
      where id=commitment.id;
    released:=released||jsonb_build_array(commitment.id);
  end loop;
  update public.morpheuswire_observer_commitments c set state='canceled',canceled_at=clock_timestamp(),
    cancellation=jsonb_build_object('reason','observer_attempt_canceled','job_id',p_job_id,'fence_token',p_fence_token,'fence_version',p_fence_version)
    where c.run_id=p_run_id and c.state='redeemed' and exists(select 1 from public.morpheuswire_production_attempts a where a.id=c.observer_attempt_id and a.status='canceled');
  for av in select * from public.morpheuswire_av_commitments c where run_id=p_run_id and state='held'
    and not exists(select 1 from public.morpheuswire_production_attempts a
      where a.id=c.media_attempt_id and a.status not in ('reserved','canceled')) order by media_attempt_id for update loop
    update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd-av.maximum_micro_usd,
      normal_held_micro_usd=normal_held_micro_usd-case when av.repair then 0 else av.maximum_micro_usd end,
      counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-1)) where id=p_run_id;
    update public.morpheuswire_av_commitments set state='canceled',updated_at=now() where media_attempt_id=av.media_attempt_id;
  end loop;
  return result||jsonb_build_object('released_observer_commitment_ids',released);
end; $function$;
revoke all on function public.morpheuswire_reserve_production_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,jsonb,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_production_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,jsonb,text) to service_role;
commit;
