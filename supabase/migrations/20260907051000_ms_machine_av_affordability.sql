-- Same-run automatic video inspection. Allocation is not a paid request.
-- Original Grok/operator AV rows and requests retain their existing contracts.
begin;
create table public.morpheuswire_machine_av_groups (
  id uuid primary key, run_id uuid not null references public.morpheuswire_production_budgets(id),
  owner_user_id uuid not null, project_id text not null, target_id text not null,
  director_attempt_id uuid not null, media_attempt_id uuid not null,
  previous_group_id uuid references public.morpheuswire_machine_av_groups(id),
  revision_stamp jsonb not null, director_tariff jsonb not null,
  director_repair boolean not null, director_purpose text not null,
  evidence_reference jsonb not null, creation_job_id uuid not null,
  created_at timestamptz not null default clock_timestamp()
);
create table public.morpheuswire_machine_av_slots (
  id uuid primary key default gen_random_uuid(), attempt_id uuid not null, group_id uuid not null references public.morpheuswire_machine_av_groups(id),
  request_profile_id text not null check(request_profile_id in
    ('gemini31_machine_av_24fps_three_sources_v1','whisper_machine_current_pcm_120s_v1')),
  tariff_snapshot jsonb not null, maximum_micro_usd bigint not null,
  repair boolean not null, purpose text not null check(purpose in ('normal','contract_repair','semantic_replan')),
  state text not null check(state in ('held','redeemed','canceled')),
  previous_attempt_id uuid, previous_slot_id uuid references public.morpheuswire_machine_av_slots(id),
  creation_job_id uuid not null, creation_fence_token uuid not null, creation_fence_version bigint not null,
  created_at timestamptz not null default clock_timestamp(), redeemed_at timestamptz, canceled_at timestamptz,
  cancellation jsonb, archive_reference jsonb, archive jsonb
);
create unique index machine_av_active_attempt on public.morpheuswire_machine_av_slots(attempt_id) where state<>'canceled';
create unique index machine_av_active_slot on public.morpheuswire_machine_av_slots(group_id,request_profile_id) where state<>'canceled';
create index machine_av_group_run on public.morpheuswire_machine_av_groups(run_id);
create index machine_av_group_media on public.morpheuswire_machine_av_groups(media_attempt_id,created_at);
alter table public.morpheuswire_machine_av_groups enable row level security;
alter table public.morpheuswire_machine_av_slots enable row level security;
revoke all on public.morpheuswire_machine_av_groups,public.morpheuswire_machine_av_slots from public,anon,authenticated,service_role;
grant select on public.morpheuswire_machine_av_groups,public.morpheuswire_machine_av_slots to service_role;
create policy service_read on public.morpheuswire_machine_av_groups for select to service_role using(true);
create policy service_read on public.morpheuswire_machine_av_slots for select to service_role using(true);

create function public.morpheuswire_machine_av_tariff(p_profile text,p_revision text,p_recorded_at text)
returns jsonb language plpgsql immutable security invoker set search_path=public,pg_temp as $$
declare result jsonb;
begin
  if coalesce(p_recorded_at,'')='' then raise exception 'machine_av_finite_tariff_required'; end if;
  if p_profile='gemini31_machine_av_24fps_three_sources_v1' then
    result:=jsonb_build_object('provider','replicate','model','google/gemini-3.1-pro','operation','av_observation',
      'meters','[{"name":"input_tokens","micro_usd_per_unit":4,"units_per_price":1,"maximum_quantity":1048576},
      {"name":"output_tokens","micro_usd_per_unit":18,"units_per_price":1,"maximum_quantity":65536}]'::jsonb,
      'additional_max_micro_usd',426048,'maximum_micro_usd',5800000);
  elsif p_profile='whisper_machine_current_pcm_120s_v1' then
    result:=jsonb_build_object('provider','replicate','model','thomasmol/whisper-diarization','operation','audio_observation',
      'meters','[{"name":"compute_ms","micro_usd_per_unit":975,"units_per_price":1000,"maximum_quantity":120000}]'::jsonb,
      'additional_max_micro_usd',83000,'maximum_micro_usd',200000);
  else raise exception 'machine_av_profile_required'; end if;
  return result||jsonb_build_object('revision',p_revision,'recorded_at',p_recorded_at,
    'fixed_micro_usd',0,'surcharge_basis_points',0,'fees_and_taxes_included',false);
end; $$;
revoke all on function public.morpheuswire_machine_av_tariff(text,text,text) from public,anon,authenticated,service_role;

create function public.morpheuswire_machine_av_group_result(p_group_id uuid)
returns jsonb language sql stable security invoker set search_path=public,pg_temp as $$
  select to_jsonb(g)||jsonb_build_object('slots',coalesce((select jsonb_agg(to_jsonb(s) order by s.request_profile_id)
    from public.morpheuswire_machine_av_slots s where s.group_id=g.id and s.state<>'canceled'),'[]'::jsonb))
  from public.morpheuswire_machine_av_groups g where g.id=p_group_id;
$$;
revoke all on function public.morpheuswire_machine_av_group_result(uuid) from public,anon,authenticated,service_role;

create function public.morpheuswire_ensure_machine_av_commitment(
  p_run_id uuid,p_owner_user_id uuid,p_group_id uuid,p_target_id text,p_director_attempt_id uuid,p_media_attempt_id uuid,
  p_revision_stamp jsonb,p_director_tariff jsonb,p_director_repair boolean,p_director_purpose text,
  p_observers jsonb,p_evidence_reference jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype;
  grouping public.morpheuswire_machine_av_groups%rowtype; slot public.morpheuswire_machine_av_slots%rowtype;
  prior public.morpheuswire_machine_av_slots%rowtype; director public.morpheuswire_production_attempts%rowtype;
  prior_group public.morpheuswire_machine_av_groups%rowtype;
  original public.morpheuswire_production_attempts%rowtype; spec jsonb; ids uuid[]; expected jsonb; root_attempt uuid;
  added bigint:=0; normal_added bigint:=0; calls bigint:=0; extra bigint:=0; maximum bigint; director_max bigint;
  purpose_count bigint; needed bigint; allowed bigint; checked text; meter jsonb; names text[]:='{}'; computed numeric;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  if coalesce(p_target_id,'')='' or length(p_target_id)>220 or p_group_id is null or p_director_attempt_id is null or p_media_attempt_id is null
    or p_group_id is distinct from extensions.uuid_generate_v5(p_media_attempt_id,'ms.machine_av_commitment/v1:'||p_director_attempt_id::text)
    or p_director_repair is null or p_director_purpose is null or p_director_purpose not in ('normal','contract_repair','semantic_replan')
    or (p_director_purpose<>'normal' and not p_director_repair)
    or jsonb_typeof(p_observers) is distinct from 'array' or jsonb_array_length(p_observers)<>2
    or p_observers#>>'{0,request_profile_id}' is distinct from 'gemini31_machine_av_24fps_three_sources_v1'
    or p_observers#>>'{1,request_profile_id}' is distinct from 'whisper_machine_current_pcm_120s_v1'
    then raise exception 'machine_av_group_invalid'; end if;
  ids:=array[p_director_attempt_id,p_media_attempt_id,(p_observers#>>'{0,attempt_id}')::uuid,(p_observers#>>'{1,attempt_id}')::uuid];
  if array_position(ids,null) is not null or (select count(distinct value) from unnest(ids) value)<>4
    then raise exception 'machine_av_group_invalid'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and status='running' and job_key='video_generation'
    and payload#>>'{ms_director,run_id}'=p_run_id::text and payload#>>'{ms_director,mode}'='ms.director'
    and not cancel_requested for share nowait;
  if not found then raise exception 'machine_av_current_claim_required'; end if;
  perform 1 from public.morpheuswire_project_execution_fences where project_id=budget.project_id and status='held'
    and lease_token=p_fence_token and fence_version=p_fence_version and owner_job_id=p_job_id and expires_at>clock_timestamp() for share nowait;
  if not found then raise exception 'production_stale_fence'; end if;
  select * into grouping from public.morpheuswire_machine_av_groups where id=p_group_id;
  if found and (grouping.run_id is distinct from p_run_id or grouping.owner_user_id is distinct from p_owner_user_id
    or grouping.target_id is distinct from p_target_id or grouping.director_attempt_id is distinct from p_director_attempt_id
    or grouping.media_attempt_id is distinct from p_media_attempt_id or grouping.revision_stamp is distinct from p_revision_stamp
    or grouping.director_tariff is distinct from p_director_tariff or grouping.evidence_reference is distinct from p_evidence_reference
    or grouping.director_repair is distinct from p_director_repair or grouping.director_purpose is distinct from p_director_purpose)
    then raise exception 'machine_av_group_conflict'; end if;
  for spec in select value from jsonb_array_elements(p_observers) loop
    if jsonb_typeof(spec) is distinct from 'object' or spec-array['attempt_id','request_profile_id','tariff_snapshot','repair','purpose']<>'{}'::jsonb
      or jsonb_typeof(spec->'repair') is distinct from 'boolean' or spec->>'purpose' is null
      or spec->>'purpose' not in ('normal','contract_repair','semantic_replan')
      or (spec->>'purpose'<>'normal' and spec->>'repair'<>'true') then raise exception 'machine_av_slot_invalid'; end if;
    expected:=public.morpheuswire_machine_av_tariff(spec->>'request_profile_id',budget.plan->>'tariff_revision',spec#>>'{tariff_snapshot,recorded_at}');
    if spec->'tariff_snapshot' is distinct from expected then raise exception 'machine_av_finite_tariff_required'; end if;
    select * into slot from public.morpheuswire_machine_av_slots where group_id=p_group_id and request_profile_id=spec->>'request_profile_id' and state<>'canceled';
    if found then
      if slot.attempt_id is distinct from (spec->>'attempt_id')::uuid or slot.tariff_snapshot is distinct from spec->'tariff_snapshot'
        or slot.repair is distinct from (spec->>'repair')::boolean or slot.purpose is distinct from spec->>'purpose'
        then raise exception 'machine_av_slot_conflict'; end if;
      continue;
    end if;
    if exists(select 1 from public.morpheuswire_production_attempts where id=(spec->>'attempt_id')::uuid)
      or exists(select 1 from public.morpheuswire_machine_av_slots where attempt_id=(spec->>'attempt_id')::uuid and state<>'canceled')
      then raise exception 'machine_av_unbound_attempt_exists'; end if;
    select * into prior from public.morpheuswire_machine_av_slots where group_id=p_group_id and request_profile_id=spec->>'request_profile_id'
      order by created_at desc,attempt_id desc limit 1;
    if found then
      select * into original from public.morpheuswire_production_attempts where id=prior.attempt_id;
      if original.id is null then
        if prior.state is distinct from 'canceled' or prior.cancellation->>'reason' is distinct from 'owner_stop'
          or prior.archive_reference is not null or (spec->>'attempt_id')::uuid is distinct from prior.attempt_id
          then raise exception 'machine_av_exact_unsubmitted_successor_required'; end if;
      else
        with recursive lineage as (select id,attempt_id,previous_slot_id from public.morpheuswire_machine_av_slots where id=prior.id
          union all select s.id,s.attempt_id,s.previous_slot_id from public.morpheuswire_machine_av_slots s join lineage l on s.id=l.previous_slot_id)
          select attempt_id into root_attempt from lineage where previous_slot_id is null;
        if prior.state is distinct from 'canceled' or original.status is distinct from 'canceled'
          or original.provider_request_id is not null or original.receipt is not null or original.response_manifest is not null
          or original.terminal_receipt is not null or original.job_id is not null or original.fence_token is not null or not original.cancel_requested
          or original.stopped_before_submission->>'format' is distinct from 'ms.owner_stop_before_submission/v1'
          or original.stopped_before_submission->>'reason' is distinct from 'owner_stop'
          or (spec->>'attempt_id')::uuid is distinct from extensions.uuid_generate_v5(root_attempt,'resume-after-owner-stop:'||original.id::text)
          then raise exception 'machine_av_exact_unsubmitted_successor_required'; end if;
      end if;
    end if;
    maximum:=(expected->>'maximum_micro_usd')::bigint;
    added:=added+maximum; normal_added:=normal_added+case when spec->>'repair'='true' then 0 else maximum end; calls:=calls+1;
  end loop;
  if calls=0 then return public.morpheuswire_machine_av_group_result(p_group_id); end if;
  if budget.state<>'authorized' or budget.revision_stamp is distinct from p_revision_stamp then raise exception 'production_revision_stale'; end if;
  perform 1 from public.morpheuswire_production_runs where run_id=p_run_id and project_id=budget.project_id and owner_user_id=p_owner_user_id
    and status<>'closed' and context->>'review_policy'='automatic_clear' and context->>'mode'='ms.director';
  if not found then raise exception 'machine_av_automatic_policy_required'; end if;
  perform 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id and clip_id=p_target_id and accepted_take_id is null;
  if not found then raise exception 'machine_av_authored_slot_required'; end if;
  if exists(select 1 from public.morpheuswire_observer_commitments where run_id=p_run_id and state<>'canceled'
    and (director_attempt_id=p_director_attempt_id or media_attempt_id=p_media_attempt_id)) then raise exception 'machine_av_legacy_commitment_conflict'; end if;
  if grouping.id is null then
    select * into prior_group from public.morpheuswire_machine_av_groups where media_attempt_id=p_media_attempt_id order by created_at desc,id desc limit 1;
    if found then
      -- A stopped director can change identity before a media request ever
      -- exists. Preserve the earlier immutable group; permit only its exact
      -- never-submitted successor and wholly canceled, unredeemed earmarks.
      select * into original from public.morpheuswire_production_attempts where id=prior_group.director_attempt_id;
      with recursive lineage as (select id,director_attempt_id,previous_group_id from public.morpheuswire_machine_av_groups where id=prior_group.id
        union all select g.id,g.director_attempt_id,g.previous_group_id from public.morpheuswire_machine_av_groups g join lineage l on g.id=l.previous_group_id)
        select director_attempt_id into root_attempt from lineage where previous_group_id is null;
      if prior_group.run_id is distinct from p_run_id or prior_group.owner_user_id is distinct from p_owner_user_id
        or prior_group.target_id is distinct from p_target_id or prior_group.revision_stamp is distinct from p_revision_stamp
        or prior_group.director_tariff is distinct from p_director_tariff or prior_group.director_repair is distinct from p_director_repair
        or prior_group.director_purpose is distinct from p_director_purpose or prior_group.evidence_reference is distinct from p_evidence_reference
        or exists(select 1 from public.morpheuswire_production_attempts where id=p_media_attempt_id)
        or exists(select 1 from public.morpheuswire_machine_av_slots s join public.morpheuswire_machine_av_groups g on g.id=s.group_id
          where g.media_attempt_id=p_media_attempt_id and (s.state<>'canceled' or s.archive_reference is not null))
        or original.id is null or original.status is distinct from 'canceled'
        or original.provider_request_id is not null or original.receipt is not null or original.response_manifest is not null
        or original.terminal_receipt is not null or original.job_id is not null or original.fence_token is not null or not original.cancel_requested
        or original.stopped_before_submission->>'format' is distinct from 'ms.owner_stop_before_submission/v1'
        or original.stopped_before_submission->>'reason' is distinct from 'owner_stop'
        or p_director_attempt_id is distinct from extensions.uuid_generate_v5(root_attempt,'resume-after-owner-stop:'||original.id::text)
        then raise exception 'machine_av_exact_group_successor_required'; end if;
    end if;
  end if;
  perform public.morpheuswire_av_require_reference(p_evidence_reference,budget.project_id,'manifest','application/json');
  if p_evidence_reference->>'sha256' is distinct from 'dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8'
    then raise exception 'machine_av_exact_evidence_required'; end if;
  -- Validate the current frozen reasoning maximum independently of the AV rates.
  if p_director_tariff->>'provider' is distinct from 'xai' or p_director_tariff->>'operation' is distinct from 'responses'
    or p_director_tariff->>'revision' is distinct from budget.plan->>'tariff_revision'
    or coalesce(p_director_tariff->>'model','')='' or coalesce(p_director_tariff->>'maximum_micro_usd','') !~ '^[0-9]+$'
    or jsonb_typeof(p_director_tariff->'meters') is distinct from 'array' or jsonb_array_length(p_director_tariff->'meters')<>2
    or coalesce(p_director_tariff->>'fixed_micro_usd','') !~ '^[0-9]+$'
    or coalesce(p_director_tariff->>'surcharge_basis_points','') !~ '^[0-9]+$'
    or jsonb_typeof(p_director_tariff->'fees_and_taxes_included') is distinct from 'boolean'
    or (p_director_tariff->>'fees_and_taxes_included'='false' and p_director_tariff->>'additional_max_micro_usd' is null)
    or coalesce(p_director_tariff->>'additional_max_micro_usd','0') !~ '^[0-9]+$' then raise exception 'machine_av_director_tariff_required'; end if;
  computed:=(p_director_tariff->>'fixed_micro_usd')::numeric;
  for meter in select value from jsonb_array_elements(p_director_tariff->'meters') loop
    if meter->>'name' is null or meter->>'name' not in ('input_tokens','output_tokens') or meter->>'name'=any(names)
      or coalesce(meter->>'maximum_quantity','') !~ '^[1-9][0-9]*$' or coalesce(meter->>'micro_usd_per_unit','') !~ '^[0-9]+$'
      or coalesce(meter->>'units_per_price','') !~ '^[1-9][0-9]*$' then raise exception 'machine_av_director_tariff_required'; end if;
    names:=array_append(names,meter->>'name');
    computed:=computed+ceil((meter->>'maximum_quantity')::numeric*(meter->>'micro_usd_per_unit')::numeric/(meter->>'units_per_price')::numeric);
  end loop;
  computed:=computed+ceil(computed*(p_director_tariff->>'surcharge_basis_points')::numeric/10000)+coalesce((p_director_tariff->>'additional_max_micro_usd')::numeric,0);
  director_max:=(p_director_tariff->>'maximum_micro_usd')::bigint;
  if computed<>director_max then raise exception 'machine_av_director_tariff_required'; end if;
  select * into director from public.morpheuswire_production_attempts where id=p_director_attempt_id;
  extra:=case when found then 0 else 1 end;
  if extra=0 and (director.run_id is distinct from p_run_id or director.target_id is distinct from p_target_id||':director'
    or director.category is distinct from 'agent' or director.revision_stamp is distinct from p_revision_stamp
    or director.tariff_snapshot is distinct from p_director_tariff or director.status='canceled'
    or director.repair is distinct from p_director_repair or director.purpose is distinct from p_director_purpose)
    then raise exception 'machine_av_group_conflict'; end if;
  if budget.committed_micro_usd::numeric+budget.held_micro_usd+added+extra*director_max>(budget.plan->>'authorized_micro_usd')::bigint
    or budget.normal_committed_micro_usd::numeric+budget.normal_held_micro_usd+normal_added+extra*director_max*(case when p_director_repair then 0 else 1 end)
      >(budget.plan->>'authorized_micro_usd')::bigint-(budget.plan->>'repair_hold_micro_usd')::bigint then raise exception 'production_observer_funding_required'; end if;
  if (budget.counters->>'agent_call_cap')::bigint+calls+extra>(budget.plan->>'agent_call_cap')::bigint then raise exception 'production_observer_call_capacity_required'; end if;
  foreach checked in array array['contract_repair','semantic_replan'] loop
    needed:=(select count(*) from jsonb_array_elements(p_observers) requested where requested->>'purpose'=checked and not exists(
      select 1 from public.morpheuswire_machine_av_slots s where s.attempt_id=(requested->>'attempt_id')::uuid and s.state<>'canceled'))
      +extra*(case when p_director_purpose=checked then 1 else 0 end);
    if needed=0 then continue; end if;
    allowed:=(budget.plan->>case checked when 'contract_repair' then 'contract_repair_call_cap' else 'semantic_replan_cap' end)::bigint;
    purpose_count:=(select count(*) from public.morpheuswire_production_attempts where run_id=p_run_id and category='agent' and purpose=checked and status<>'canceled')
      +(select count(*) from public.morpheuswire_observer_commitments where run_id=p_run_id and purpose=checked and state='held')
      +(select count(*) from public.morpheuswire_machine_av_slots s join public.morpheuswire_machine_av_groups g on g.id=s.group_id where g.run_id=p_run_id and s.purpose=checked and s.state='held');
    if purpose_count+needed>allowed then raise exception 'production_observer_purpose_capacity_required'; end if;
  end loop;
  if grouping.id is null then
    insert into public.morpheuswire_machine_av_groups(id,run_id,owner_user_id,project_id,target_id,director_attempt_id,media_attempt_id,previous_group_id,
      revision_stamp,director_tariff,director_repair,director_purpose,evidence_reference,creation_job_id)
    values(p_group_id,p_run_id,p_owner_user_id,budget.project_id,p_target_id,p_director_attempt_id,p_media_attempt_id,prior_group.id,p_revision_stamp,
      p_director_tariff,p_director_repair,p_director_purpose,p_evidence_reference,p_job_id);
  end if;
  for spec in select value from jsonb_array_elements(p_observers) loop
    if exists(select 1 from public.morpheuswire_machine_av_slots where attempt_id=(spec->>'attempt_id')::uuid and state<>'canceled') then continue; end if;
    select * into prior from public.morpheuswire_machine_av_slots where group_id=p_group_id and request_profile_id=spec->>'request_profile_id' order by created_at desc,attempt_id desc limit 1;
    insert into public.morpheuswire_machine_av_slots(attempt_id,group_id,request_profile_id,tariff_snapshot,maximum_micro_usd,repair,purpose,state,
      previous_attempt_id,previous_slot_id,creation_job_id,creation_fence_token,creation_fence_version)
    values((spec->>'attempt_id')::uuid,p_group_id,spec->>'request_profile_id',spec->'tariff_snapshot',(spec#>>'{tariff_snapshot,maximum_micro_usd}')::bigint,
      (spec->>'repair')::boolean,spec->>'purpose','held',prior.attempt_id,prior.id,p_job_id,p_fence_token,p_fence_version);
  end loop;
  update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd+added,normal_held_micro_usd=normal_held_micro_usd+normal_added,
    counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint+calls)),updated_at=now() where id=p_run_id;
  return public.morpheuswire_machine_av_group_result(p_group_id);
end; $$;
revoke all on function public.morpheuswire_ensure_machine_av_commitment(uuid,uuid,uuid,text,uuid,uuid,jsonb,jsonb,boolean,text,jsonb,jsonb,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_ensure_machine_av_commitment(uuid,uuid,uuid,text,uuid,uuid,jsonb,jsonb,boolean,text,jsonb,jsonb,uuid,uuid,bigint) to service_role;

-- Existing single-observer semantics remain unchanged except counting all held agent purposes.
create or replace function public.morpheuswire_ensure_observer_commitment(
  p_run_id uuid,p_owner_user_id uuid,p_stage text,p_target_id text,
  p_director_attempt_id uuid,p_media_attempt_id uuid,p_observer_attempt_id uuid,
  p_revision_stamp jsonb,p_tariff_snapshot jsonb,p_repair boolean,p_purpose text,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_director_repair boolean,p_director_purpose text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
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
  if found then
    if commitment.run_id is distinct from p_run_id or commitment.owner_user_id is distinct from p_owner_user_id
      or commitment.stage is distinct from p_stage or commitment.target_id is distinct from p_target_id
      or commitment.director_attempt_id is distinct from p_director_attempt_id or commitment.media_attempt_id is distinct from p_media_attempt_id
      or commitment.revision_stamp is distinct from p_revision_stamp or commitment.tariff_snapshot is distinct from p_tariff_snapshot
      or commitment.repair is distinct from p_repair or commitment.purpose is distinct from p_purpose
      or commitment.director_repair is distinct from p_director_repair or commitment.director_purpose is distinct from p_director_purpose
      then raise exception 'production_observer_commitment_conflict'; end if;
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
    purpose_count:=purpose_count+(select count(*) from public.morpheuswire_machine_av_slots s join public.morpheuswire_machine_av_groups g on g.id=s.group_id where g.run_id=p_run_id and s.state='held' and s.purpose=checked_purpose);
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
  return to_jsonb(commitment);
end; $$;

-- Authored automatic clips require the complete funded pair; original policies use 043.
create or replace function public.morpheuswire_guard_observer_commitment() returns trigger
language plpgsql security definer set search_path=public,pg_temp as $$
declare target text; stage_name text; commitment public.morpheuswire_observer_commitments%rowtype;
  budget public.morpheuswire_production_budgets%rowtype; used bigint; allowed bigint;
  grouping public.morpheuswire_machine_av_groups%rowtype; funded bigint;
begin
  if TG_OP='UPDATE' and not (OLD.status='reserved' and NEW.status='submitting') then return NEW; end if;
  if NEW.category='agent' and NEW.purpose in ('contract_repair','semantic_replan') and TG_OP='INSERT' then
    select * into budget from public.morpheuswire_production_budgets where id=NEW.run_id for update;
    allowed:=(budget.plan->>case NEW.purpose when 'contract_repair' then 'contract_repair_call_cap' else 'semantic_replan_cap' end)::bigint;
    used:=(select count(*) from public.morpheuswire_production_attempts where run_id=NEW.run_id and category='agent' and purpose=NEW.purpose and status<>'canceled')
      +(select count(*) from public.morpheuswire_observer_commitments where run_id=NEW.run_id and state='held' and purpose=NEW.purpose)
      +(select count(*) from public.morpheuswire_machine_av_slots s join public.morpheuswire_machine_av_groups g on g.id=s.group_id
        where g.run_id=NEW.run_id and s.state='held' and s.purpose=NEW.purpose);
    if used+1>allowed then raise exception 'production_observer_purpose_capacity_required'; end if;
  end if;
  if NEW.category in ('image','video') then
    target:=NEW.target_id; stage_name:=case when NEW.category='image' then 'frames' else 'clips' end;
  elsif NEW.category='agent' and right(NEW.target_id,9)=':director' then
    target:=left(NEW.target_id,length(NEW.target_id)-9);
    stage_name:=case when exists(select 1 from public.morpheuswire_production_frame_slots where run_id=NEW.run_id and frame_id=target)
      then 'frames' else 'clips' end;
  else
    if NEW.category='agent' and (right(NEW.target_id,17)=':full_av_observer' or right(NEW.target_id,20)=':full_audio_observer') then
      if not exists(select 1 from public.morpheuswire_machine_av_slots s join public.morpheuswire_machine_av_groups g on g.id=s.group_id
        where s.attempt_id=NEW.id and s.state='redeemed' and g.run_id=NEW.run_id and g.revision_stamp=NEW.revision_stamp
        and NEW.target_id=g.target_id||case when s.request_profile_id='gemini31_machine_av_24fps_three_sources_v1' then ':full_av_observer' else ':full_audio_observer' end
        and NEW.tariff_snapshot=s.tariff_snapshot and NEW.repair=s.repair and NEW.purpose=s.purpose) then raise exception 'machine_av_bound_slot_required'; end if;
      if right(NEW.target_id,17)=':full_av_observer' and not exists(
        select 1 from public.morpheuswire_machine_av_slots av join public.morpheuswire_machine_av_slots audio on audio.group_id=av.group_id
        join public.morpheuswire_production_attempts a on a.id=audio.attempt_id join public.morpheuswire_token_usage u on u.id=a.id
        join public.morpheuswire_machine_av_groups g on g.id=av.group_id
        where av.attempt_id=NEW.id and av.state='redeemed' and audio.request_profile_id='whisper_machine_current_pcm_120s_v1'
          and audio.state='redeemed' and a.status='complete' and a.outcome='delivered' and a.artifact_id is not null
          and a.response_manifest is not null and u.usage_job_id=a.usage_job_id and u.project_id=g.project_id and u.user_id=g.owner_user_id)
        then raise exception 'machine_av_settled_blind_transcript_required'; end if;
    end if;
    return NEW;
  end if;
  if not ((stage_name='frames' and exists(select 1 from public.morpheuswire_production_frame_slots where run_id=NEW.run_id and frame_id=target))
    or (stage_name='clips' and exists(select 1 from public.morpheuswire_production_clip_slots where run_id=NEW.run_id and clip_id=target))) then return NEW; end if;
  if stage_name='clips' and exists(select 1 from public.morpheuswire_production_runs where run_id=NEW.run_id
      and context->>'review_policy'='automatic_clear') then
    select * into grouping from public.morpheuswire_machine_av_groups where run_id=NEW.run_id and target_id=target
      and revision_stamp=NEW.revision_stamp and (case when NEW.category='agent' then director_attempt_id=NEW.id else media_attempt_id=NEW.id end)
      order by created_at desc limit 1;
    if not found then raise exception 'machine_av_group_required'; end if;
    select count(*) into funded from public.morpheuswire_machine_av_slots s where s.group_id=grouping.id and
      (s.state='held' or (s.state='redeemed' and exists(select 1 from public.morpheuswire_production_attempts a where a.id=s.attempt_id and a.status<>'canceled')));
    if funded<>2 then raise exception 'machine_av_complete_pair_required'; end if;
    if NEW.category='agent' and (NEW.tariff_snapshot is distinct from grouping.director_tariff
      or NEW.repair is distinct from grouping.director_repair or NEW.purpose is distinct from grouping.director_purpose)
      then raise exception 'machine_av_group_conflict'; end if;
    return NEW;
  end if;
  select * into commitment from public.morpheuswire_observer_commitments where run_id=NEW.run_id and stage=stage_name and target_id=target
    and state='held' and revision_stamp=NEW.revision_stamp
    and (case when NEW.category='agent' then director_attempt_id=NEW.id else media_attempt_id=NEW.id end);
  if not found then raise exception 'production_observer_commitment_required'; end if;
  if NEW.category='agent' and (NEW.tariff_snapshot is distinct from commitment.tariff_snapshot
    or NEW.maximum_micro_usd is distinct from commitment.maximum_micro_usd
    or NEW.repair is distinct from commitment.director_repair or NEW.purpose is distinct from commitment.director_purpose)
    then raise exception 'production_observer_commitment_conflict'; end if;
  return NEW;
end; $$;

alter function public.morpheuswire_stop_unsubmitted_production(uuid,uuid,uuid,uuid,bigint) rename to morpheuswire_stop_before_machine_av;
revoke all on function public.morpheuswire_stop_before_machine_av(uuid,uuid,uuid,uuid,bigint) from public,anon,authenticated,service_role;
create function public.morpheuswire_stop_unsubmitted_production(p_run_id uuid,p_owner_user_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare result jsonb; slot public.morpheuswire_machine_av_slots%rowtype; released jsonb:='[]';
begin
  -- Existing Stop owns the budget lock and cancels only provably unsubmitted attempts.
  result:=public.morpheuswire_stop_before_machine_av(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  for slot in select s.* from public.morpheuswire_machine_av_slots s join public.morpheuswire_machine_av_groups g on g.id=s.group_id
    where g.run_id=p_run_id and s.state='held' and not exists(select 1 from public.morpheuswire_production_attempts a
      where a.id=g.media_attempt_id and (a.status='canceled' and a.provider_request_id is null and a.receipt is null
        and a.response_manifest is null and a.terminal_receipt is null
        and a.stopped_before_submission->>'format'='ms.owner_stop_before_submission/v1'
        and a.stopped_before_submission->>'reason'='owner_stop') is not true)
      and not exists(select 1 from public.morpheuswire_production_attempts a where a.id=g.director_attempt_id
        and a.status not in ('canceled','complete'))
      and not exists(select 1 from public.morpheuswire_machine_av_slots other join public.morpheuswire_production_attempts a on a.id=other.attempt_id
        where other.group_id=g.id and (a.status<>'canceled' or a.provider_request_id is not null or a.receipt is not null
          or a.response_manifest is not null or a.terminal_receipt is not null))
      order by s.attempt_id for update of s loop
    update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd-slot.maximum_micro_usd,
      normal_held_micro_usd=normal_held_micro_usd-case when slot.repair then 0 else slot.maximum_micro_usd end,
      counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-1)) where id=p_run_id;
    update public.morpheuswire_machine_av_slots set state='canceled',canceled_at=clock_timestamp(),
      cancellation=jsonb_build_object('reason','owner_stop','job_id',p_job_id,'fence_token',p_fence_token,'fence_version',p_fence_version)
      where id=slot.id;
    released:=released||jsonb_build_array(slot.attempt_id);
  end loop;
  update public.morpheuswire_machine_av_slots s set state='canceled',canceled_at=clock_timestamp(),
    cancellation=jsonb_build_object('reason','observer_attempt_canceled','job_id',p_job_id,'fence_token',p_fence_token,'fence_version',p_fence_version)
    from public.morpheuswire_machine_av_groups g where g.id=s.group_id and g.run_id=p_run_id and s.state='redeemed'
      and exists(select 1 from public.morpheuswire_production_attempts a where a.id=s.attempt_id and a.status='canceled');
  return result||jsonb_build_object('released_machine_av_slot_ids',released);
end; $$;
revoke all on function public.morpheuswire_stop_unsubmitted_production(uuid,uuid,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_stop_unsubmitted_production(uuid,uuid,uuid,uuid,bigint) to service_role;

create function public.morpheuswire_require_machine_av_archive(
  p_run_id uuid,p_owner_user_id uuid,p_group_id uuid,p_archive_reference jsonb,p_archive_canonical text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare grouping public.morpheuswire_machine_av_groups%rowtype; body jsonb; projection jsonb; selected jsonb; source_refs jsonb; rejected jsonb;
  item jsonb; original jsonb; video jsonb; copied jsonb; roles jsonb; part jsonb; binding jsonb; ref jsonb; n integer; still_index integer:=0; duration bigint; total bigint:=0;
  registered boolean; actual jsonb; candidate jsonb;
begin
  select * into grouping from public.morpheuswire_machine_av_groups where id=p_group_id and run_id=p_run_id and owner_user_id=p_owner_user_id;
  if not found then raise exception 'machine_av_owned_group_required'; end if;
  perform public.morpheuswire_av_require_reference(p_archive_reference,grouping.project_id,'manifest','application/json');
  if p_archive_canonical is null or octet_length(p_archive_canonical)>4000000
    or encode(sha256(convert_to(p_archive_canonical,'UTF8')),'hex') is distinct from p_archive_reference->>'sha256'
    then raise exception 'machine_av_exact_archive_bytes_required'; end if;
  body:=p_archive_canonical::jsonb; projection:=body->'projection';
  selected:=projection->'selection';
  rejected:=projection#>'{source_rows,rejected_authority,row}';
  source_refs:=(select coalesce(jsonb_agg(jsonb_build_object('artifact_id',a->'artifact_id','sha256',a->'sha256',
    'media_type',a->'media_type','durable_uri',a->'durable_uri') order by ord),'[]'::jsonb)
    from jsonb_array_elements(projection#>'{semantic_context,director_input,attachments}') with ordinality t(a,ord));
  select exists(select 1 from public.morpheuswire_machine_av_slots s where s.group_id=p_group_id and s.archive_reference=p_archive_reference and s.archive=body)
    into registered;
  if body->>'format' is distinct from 'ms.machine_av_archive/v1'
    or body->>'project_id' is distinct from grouping.project_id or body->>'owner_user_id' is distinct from p_owner_user_id::text
    or body->>'run_id' is distinct from p_run_id::text or body->>'group_id' is distinct from p_group_id::text
    or body->'revision_stamp' is distinct from grouping.revision_stamp
    or body->>'clip_id' is distinct from grouping.target_id
    or body->>'director_attempt_id' is distinct from grouping.director_attempt_id::text
    or body->>'media_attempt_id' is distinct from grouping.media_attempt_id::text
    or projection->>'format' is distinct from 'ms.machine_multivideo_projection/v1'
    or projection->'requested_video_fps' is distinct from '24'::jsonb
    or projection#>>'{selection,project_id}' is distinct from grouping.project_id
    or projection#>>'{selection,user_id}' is distinct from p_owner_user_id::text
    or projection#>>'{selection,run_id}' is distinct from p_run_id::text
    or projection#>>'{selection,clip_id}' is distinct from grouping.target_id
    or projection#>'{selection,source_reference}' is distinct from body->'source_reference'
    or projection#>'{selection,candidate_reference}' is distinct from body->'candidate_reference'
    or projection#>'{selection,director_input_reference}' is distinct from body->'director_input_reference'
    or projection#>'{selection,direction_reference}' is distinct from body->'direction_reference'
    or projection#>'{selection,compiled_request_reference}' is distinct from body->'request_reference'
    or jsonb_typeof(body->'video_references') is distinct from 'array'
    or jsonb_typeof(body->'image_references') is distinct from 'array'
    or jsonb_typeof(body->'copies') is distinct from 'array'
    or jsonb_typeof(projection->'videos') is distinct from 'array'
    or jsonb_typeof(projection->'images') is distinct from 'array'
    or jsonb_typeof(projection->'archive_index') is distinct from 'array'
    or jsonb_typeof(projection->'attachment_partition') is distinct from 'array'
    or jsonb_typeof(projection#>'{semantic_context,director_input,attachments}') is distinct from 'array'
    then raise exception 'machine_av_archive_scope_invalid'; end if;
  if jsonb_array_length(body->'video_references') not between 1 and 3
    or jsonb_array_length(body->'image_references')>10
    or jsonb_array_length(projection->'videos')<>jsonb_array_length(body->'video_references')
    or jsonb_array_length(projection->'images')<>jsonb_array_length(body->'image_references')
    or jsonb_array_length(body->'copies') not between 1 and 512
    or jsonb_array_length(body->'copies')<>jsonb_array_length(projection->'archive_index')
    or jsonb_array_length(source_refs)>32
    or jsonb_array_length(projection->'attachment_partition')<>jsonb_array_length(source_refs)
    or jsonb_array_length(projection#>'{semantic_context,director_input,attachments}')<>jsonb_array_length(source_refs)
    then raise exception 'machine_av_archive_bound'; end if;
  select jsonb_agg(v->'role' order by ordinal) into roles from jsonb_array_elements(projection->'videos') with ordinality t(v,ordinal);
  if roles not in ('["current"]'::jsonb,'["current","accepted_predecessor"]'::jsonb,
      '["current","rejected_target"]'::jsonb,'["current","accepted_predecessor","rejected_target"]'::jsonb)
    then raise exception 'machine_av_exact_source_roles_required'; end if;
  if (roles @> '["rejected_target"]'::jsonb) is distinct from (rejected is not null and rejected<>'null'::jsonb)
    or (rejected is not null and rejected<>'null'::jsonb and projection#>>'{source_rows,rejected_authority,kind}' not in ('owner_review','machine_verdict'))
    then raise exception 'machine_av_rejected_lineage_conflict'; end if;
  if jsonb_typeof(projection#>'{source_rows,current_candidate_original_json}') is distinct from 'string'
    or octet_length(projection#>>'{source_rows,current_candidate_original_json}') not between 1 and 4000000
    or encode(sha256(convert_to(projection#>>'{source_rows,current_candidate_original_json}','UTF8')),'hex')
      is distinct from body#>>'{candidate_reference,sha256}'
    then raise exception 'machine_av_current_candidate_hash_required'; end if;
  candidate:=(projection#>>'{source_rows,current_candidate_original_json}')::jsonb;
  if jsonb_typeof(candidate) is distinct from 'object' or candidate->>'format' is distinct from 'ms.director_review/v1'
    or candidate->>'stage' is distinct from 'clips' or candidate->>'target_id' is distinct from grouping.target_id
    or candidate->'revision_stamp' is distinct from grouping.revision_stamp
    or candidate#>>'{acceptance,video_attempt_id}' is distinct from grouping.media_attempt_id::text
    or candidate->'artifact_reference' is distinct from body->'source_reference'
    or candidate#>'{acceptance,artifact_reference}' is distinct from body->'source_reference'
    or candidate#>'{acceptance,input_reference}' is distinct from body->'director_input_reference'
    or candidate#>'{acceptance,direction_reference}' is distinct from body->'direction_reference'
    or candidate#>'{acceptance,request_reference}' is distinct from body->'request_reference'
    or (roles @> '["accepted_predecessor"]'::jsonb) is distinct from (candidate#>>'{acceptance,predecessor_take_id}' is not null)
    or projection#>>'{source_rows,predecessor,id}' is distinct from candidate#>>'{acceptance,predecessor_take_id}'
    or not exists(select 1 from jsonb_array_elements(body->'copies') c
      where c->'source_reference'=body->'candidate_reference' and c->>'role'='manifest')
    then raise exception 'machine_av_current_candidate_lineage_required'; end if;
  if (select count(distinct v#>>'{source_reference,artifact_id}') from jsonb_array_elements(body->'copies') v)<>jsonb_array_length(body->'copies')
    then raise exception 'machine_av_duplicate_original'; end if;
  for n in 0..jsonb_array_length(body->'copies')-1 loop
    item:=body->'copies'->n; original:=projection->'archive_index'->n;
    if item->'source_reference' is distinct from original->'reference' or item->'role' is distinct from original->'role'
      or item->'byte_size' is distinct from original->'byte_size'
      or item#>>'{source_reference,sha256}' is distinct from item#>>'{copied_reference,sha256}'
      or item#>>'{source_reference,media_type}' is distinct from item#>>'{copied_reference,media_type}'
      then raise exception 'machine_av_complete_copy_identity_required'; end if;
    if not registered then
      perform public.morpheuswire_av_require_reference(item->'source_reference',grouping.project_id,item->>'role',item#>>'{source_reference,media_type}');
    end if;
    perform public.morpheuswire_av_require_reference(item->'copied_reference',grouping.project_id,item->>'role',item#>>'{copied_reference,media_type}');
    perform 1 from public.morpheuswire_project_assets where id=(item#>>'{copied_reference,artifact_id}')::uuid
      and to_jsonb(byte_size)=item->'byte_size';
    if not found then raise exception 'machine_av_copy_length_conflict'; end if;
  end loop;
  for n in 0..jsonb_array_length(source_refs)-1 loop
    ref:=source_refs->n; part:=projection->'attachment_partition'->n;
    original:=part->'original_attachment';
    if not exists(select 1 from jsonb_array_elements(body->'copies') c where c->'source_reference'=ref)
      or part->'original_image_index' is distinct from to_jsonb(n+1)
      or original is distinct from projection#>'{semantic_context,director_input,attachments}'->n
      or jsonb_build_object('artifact_id',original->'artifact_id','sha256',original->'sha256',
        'media_type',original->'media_type','durable_uri',original->'durable_uri') is distinct from ref
      then raise exception 'machine_av_complete_original_partition_required'; end if;
    if part->>'representation'='original_still' then
      still_index:=still_index+1;
      if part->'provider_image_index' is distinct from to_jsonb(still_index)
        or projection->'images'->(still_index-1) is distinct from ref then raise exception 'machine_av_still_partition_conflict'; end if;
    elsif part->>'representation'='verified_full_video_source' then
      if jsonb_typeof(part->'bindings') is distinct from 'array' or jsonb_array_length(part->'bindings') not between 1 and 3
        or original->'allowed_reference_roles' is distinct from '[]'::jsonb or original->'annotated' is distinct from 'false'::jsonb
        then raise exception 'machine_av_sample_only_partition_required'; end if;
      for binding in select value from jsonb_array_elements(part->'bindings') loop
        if jsonb_typeof(binding->'video_index') is distinct from 'number' or coalesce(binding->>'video_index','') !~ '^[23]$'
          then raise exception 'machine_av_sample_video_index'; end if;
        video:=projection->'videos'->((binding->>'video_index')::integer-1);
        if video is null or binding->'video_reference' is distinct from video->'reference'
          or binding->'video_role' is distinct from video->'role'
          or original->'source_ids' is distinct from jsonb_build_array(video->>'clip_id')
          or binding#>'{sample,sample_reference}' is distinct from ref
          or binding#>'{sample,decoded_pixels_equal}' is distinct from 'true'::jsonb
          or (video#>'{sample_proof,samples}' @> jsonb_build_array(binding->'sample')) is not true
          or video#>>'{sample_proof,source_sha256}' is distinct from video#>>'{reference,sha256}'
          or video#>'{sample_proof,full_media_evidence}' is distinct from video->'full_media_evidence'
          then raise exception 'machine_av_exact_sample_provenance_required'; end if;
      end loop;
    else raise exception 'machine_av_partition_representation_unsupported'; end if;
  end loop;
  if still_index<>jsonb_array_length(projection->'images') then raise exception 'machine_av_extra_still'; end if;
  for n in 0..jsonb_array_length(projection->'videos')-1 loop
    video:=projection->'videos'->n;
    -- A valid owned row beside a video is not a link to that video. Bind the
    -- exact source identity before trusting its full-media/sample proof. These
    -- archived checks also run on cold replay; the first-attach block below
    -- authenticates the original rows before the immutable control is saved.
    if video->>'role'='accepted_predecessor' then
      if projection#>>'{source_rows,predecessor,run_id}' is distinct from p_run_id::text
        or video->>'clip_id' is distinct from projection#>>'{source_rows,predecessor,clip_id}'
        or projection#>>'{source_rows,predecessor,record,format}' is distinct from 'morpheus.clip_acceptance/v1'
        or video->'reference' is distinct from projection#>'{source_rows,predecessor,record,artifact}'
        then raise exception 'machine_av_predecessor_video_identity_required'; end if;
    elsif video->>'role'='rejected_target' then
      if jsonb_typeof(projection#>'{source_rows,rejected_candidate_original_json}') is distinct from 'string'
        or octet_length(projection#>>'{source_rows,rejected_candidate_original_json}') not between 1 and 4000000
        or encode(sha256(convert_to(projection#>>'{source_rows,rejected_candidate_original_json}','UTF8')),'hex')
          is distinct from rejected#>>'{candidate_reference,sha256}'
        then raise exception 'machine_av_rejected_video_candidate_hash_required'; end if;
      actual:=(projection#>>'{source_rows,rejected_candidate_original_json}')::jsonb;
      if jsonb_typeof(actual) is distinct from 'object' or actual->>'format' is distinct from 'ms.director_review/v1'
        or actual->>'stage' is distinct from 'clips' or actual->>'target_id' is distinct from grouping.target_id
        or actual->'revision_stamp' is distinct from rejected->'revision_stamp'
        or video->>'clip_id' is distinct from grouping.target_id
        or video->'reference' is distinct from actual->'artifact_reference'
        or video->'reference' is distinct from actual#>'{acceptance,artifact_reference}'
        or not exists(select 1 from jsonb_array_elements(body->'copies') c
          where c->'source_reference'=rejected->'candidate_reference' and c->>'role'='manifest')
        then raise exception 'machine_av_rejected_video_identity_required'; end if;
    end if;
    if video->'video_index' is distinct from to_jsonb(n+1)
      or video#>>'{full_media_evidence,source_sha256}' is distinct from video#>>'{reference,sha256}'
      or video#>'{full_media_evidence,all_packets_decoded}' is distinct from 'true'::jsonb
      or video#>'{full_media_evidence,requested_video_fps}' is distinct from '24'::jsonb
      or jsonb_typeof(video#>'{full_media_evidence,measured_media,duration_ms}') is distinct from 'number'
      or coalesce(video#>>'{full_media_evidence,measured_media,duration_ms}','') !~ '^[0-9]+$'
      then raise exception 'machine_av_full_source_proof_required'; end if;
    duration:=(video#>>'{full_media_evidence,measured_media,duration_ms}')::bigint;
    if duration not between 1 and 15064 then raise exception 'machine_av_source_duration_bound'; end if;
    total:=total+duration;
    select c->'copied_reference' into copied from jsonb_array_elements(body->'copies') c where c->'source_reference'=video->'reference';
    if copied is null or copied is distinct from body->'video_references'->n then raise exception 'machine_av_video_order_conflict'; end if;
    perform public.morpheuswire_av_require_reference(copied,grouping.project_id,'clip','video/mp4');
  end loop;
  if total>45000 or body->'source_reference' is distinct from body->'video_references'->0
    or projection#>'{videos,0,reference}' is distinct from body->'source_reference'
    or projection#>'{independent_audio_scope,video_index}' is distinct from '1'::jsonb
    or projection#>'{independent_audio_scope,source_reference}' is distinct from body->'source_reference'
    then raise exception 'machine_av_combined_or_audio_scope'; end if;
  for n in 0..jsonb_array_length(projection->'images')-1 loop
    original:=projection->'images'->n;
    select c->'copied_reference' into copied from jsonb_array_elements(body->'copies') c where c->'source_reference'=original;
    if copied is null or copied is distinct from body->'image_references'->n
      or copied->>'media_type' not in ('image/png','image/jpeg') then raise exception 'machine_av_image_order_conflict'; end if;
    perform 1 from public.morpheuswire_project_assets where id=(copied->>'artifact_id')::uuid and byte_size<=7000000;
    if not found then raise exception 'machine_av_image_size_bound'; end if;
  end loop;
  perform public.morpheuswire_av_require_reference(body->'audio_reference',grouping.project_id,'observation','audio/wav');
  if body#>>'{source_authentication,attempt,id}' is distinct from grouping.media_attempt_id::text
    or body#>>'{source_authentication,attempt,run_id}' is distinct from p_run_id::text
    or body#>>'{source_authentication,attempt,target_id}' is distinct from grouping.target_id
    or body#>>'{source_authentication,attempt,category}' is distinct from 'video'
    or body#>>'{source_authentication,attempt,status}' is distinct from 'complete'
    or body#>>'{source_authentication,attempt,outcome}' is distinct from 'delivered'
    or body#>'{source_authentication,attempt,revision_stamp}' is distinct from grouping.revision_stamp
    or body#>>'{source_authentication,attempt,artifact_id}' is distinct from body#>>'{source_reference,artifact_id}'
    or body#>'{source_authentication,attempt,input_manifest}' is distinct from body->'request_reference'
    or body#>'{source_authentication,media_contract,output_reference}' is distinct from body->'source_reference'
    or body#>'{source_authentication,media_contract,contract_warnings}' is distinct from '[]'::jsonb
    or body#>>'{source_authentication,run,run_id}' is distinct from p_run_id::text
    or body#>>'{source_authentication,run,project_id}' is distinct from grouping.project_id
    or body#>>'{source_authentication,run,owner_user_id}' is distinct from p_owner_user_id::text
    then raise exception 'machine_av_exact_paid_authority_required'; end if;
  for ref in select value from jsonb_array_elements(jsonb_build_array(body#>'{source_authentication,media_contract,diagnostic_reference}',body#>'{source_authentication,attempt,response_manifest}')) loop
    if not exists(select 1 from jsonb_array_elements(body->'copies') c where c->'source_reference'=ref and c->>'role'='observation')
      then raise exception 'machine_av_complete_authority_archive_required'; end if;
  end loop;
  if jsonb_typeof(projection#>'{source_rows,director_input_original_json}') is distinct from 'string'
    or encode(sha256(convert_to(projection#>>'{source_rows,director_input_original_json}','UTF8')),'hex') is distinct from body#>>'{director_input_reference,sha256}'
    or (projection#>>'{source_rows,director_input_original_json}')::jsonb is distinct from projection#>'{semantic_context,director_input}'
    or jsonb_typeof(projection#>'{source_rows,direction_original_json}') is distinct from 'string'
    or encode(sha256(convert_to(projection#>>'{source_rows,direction_original_json}','UTF8')),'hex') is distinct from body#>>'{direction_reference,sha256}'
    or (projection#>>'{source_rows,direction_original_json}')::jsonb is distinct from projection#>'{semantic_context,direction}'
    then raise exception 'machine_av_exact_director_context_required'; end if;
  for ref in select value from jsonb_array_elements(jsonb_build_array(body->'director_input_reference',body->'direction_reference',body->'request_reference')) loop
    if not exists(select 1 from jsonb_array_elements(body->'copies') c where c->'source_reference'=ref)
      then raise exception 'machine_av_complete_director_archive_required'; end if;
  end loop;
  if body->'audio_pcm' is distinct from projection#>'{videos,0,full_media_evidence,audio_pcm}'
    or body->'pcm_timeline_origin_seconds' is distinct from projection#>'{videos,0,full_media_evidence,pcm_timeline_origin_seconds}'
    then raise exception 'machine_av_exact_current_pcm_required'; end if;
  if not registered then
    select to_jsonb(a) into actual from public.morpheuswire_production_attempts a
      where a.id=(grouping.media_attempt_id::text)::uuid and a.run_id=(p_run_id::text)::uuid;
    if actual is null or actual is distinct from body#>'{source_authentication,attempt}'
      then raise exception 'machine_av_actual_source_attempt_required'; end if;
    select to_jsonb(w) into actual from public.morpheuswire_media_item_charges w
      where w.id=(body#>>'{source_authentication,wallet,id}')::uuid and w.project_id=grouping.project_id
        and w.user_id=p_owner_user_id and w.status='settled'
        and w.metadata->>'production_attempt_id'=grouping.media_attempt_id::text
        and w.metadata->'cloud_artifact'=body->'source_reference'
        and w.input_hash=body#>>'{source_authentication,attempt,request_digest}'
        and w.provider_request_id=body#>>'{source_authentication,attempt,provider_request_id}'
        and w.artifact_content_hash=body#>>'{source_reference,sha256}'
        and w.usage_job_id=(body#>>'{source_authentication,attempt,usage_job_id}')::uuid;
    if actual is null or actual is distinct from body#>'{source_authentication,wallet}'
      then raise exception 'machine_av_actual_source_wallet_required'; end if;
    select to_jsonb(c) into actual from public.morpheuswire_media_contract_checks c
      where c.attempt_id=(grouping.media_attempt_id::text)::uuid
        and c.run_id=(p_run_id::text)::uuid;
    if actual is null or actual is distinct from body#>'{source_authentication,media_contract}'
      then raise exception 'machine_av_actual_source_contract_required'; end if;
    if roles @> '["accepted_predecessor"]'::jsonb then
      select to_jsonb(c) into actual from public.morpheuswire_production_clip_acceptances c
        where c.id=(projection#>>'{source_rows,predecessor,id}')::uuid and c.run_id=(p_run_id::text)::uuid;
      if actual is null or actual is distinct from projection#>'{source_rows,predecessor}'
        then raise exception 'machine_av_actual_predecessor_required'; end if;
    end if;
    select to_jsonb(d) into actual from public.morpheuswire_production_attempts d where d.id=grouping.director_attempt_id and d.run_id=p_run_id
      and d.status='complete' and d.outcome='delivered' and d.target_id=grouping.target_id||':director'
      and d.category='agent' and d.revision_stamp=grouping.revision_stamp
      and d.artifact_id=(body#>>'{direction_reference,artifact_id}')::uuid;
    if actual is null then raise exception 'machine_av_exact_settled_director_required'; end if;
    if jsonb_typeof(projection#>'{source_rows,paid_director_request_original_json}') is distinct from 'string'
      or encode(sha256(convert_to(projection#>>'{source_rows,paid_director_request_original_json}','UTF8')),'hex')
        is distinct from actual#>>'{input_manifest,sha256}'
      or (projection#>>'{source_rows,paid_director_request_original_json}')::jsonb->'input_reference' is distinct from body->'director_input_reference'
      or not exists(select 1 from jsonb_array_elements(body->'copies') c where c->'source_reference'=actual->'input_manifest' and c->>'role'='manifest')
      then raise exception 'machine_av_exact_paid_director_input_required'; end if;
    if not exists(select 1 from public.morpheuswire_production_clip_slots current_slot
      left join public.morpheuswire_production_clip_slots predecessor_slot on predecessor_slot.run_id=current_slot.run_id
        and predecessor_slot.position=current_slot.position-1
      where current_slot.run_id=p_run_id and current_slot.clip_id=grouping.target_id
        and current_slot.accepted_take_id is null
        and predecessor_slot.accepted_take_id::text is not distinct from candidate#>>'{acceptance,predecessor_take_id}')
      then raise exception 'machine_av_current_predecessor_required'; end if;
    if roles @> '["rejected_target"]'::jsonb then
      if projection#>>'{source_rows,rejected_authority,kind}'='owner_review' then
        select to_jsonb(r) into actual from public.morpheuswire_production_reviews r
          where r.id=(rejected->>'id')::uuid and r.run_id=p_run_id and r.stage='clips' and r.target_id=grouping.target_id
            and r.decision='rejected' and r.reviewer_user_id=p_owner_user_id;
      elsif projection#>>'{source_rows,rejected_authority,kind}'='machine_verdict' then
        select to_jsonb(r) into actual from public.morpheuswire_machine_take_verdicts r
          where r.id=(rejected->>'id')::uuid and r.run_id=p_run_id and r.stage='clips' and r.target_id=grouping.target_id
            and r.verdict->>'format'='ms.machine_take_verdict/v1' and r.verdict->>'actor'='machine' and r.verdict->>'decision'='repair';
      else raise exception 'machine_av_rejected_authority_required'; end if;
      if actual is null or actual is distinct from rejected then raise exception 'machine_av_actual_rejected_authority_required'; end if;
    end if;
  end if;
  return body;
end; $$;
revoke all on function public.morpheuswire_require_machine_av_archive(uuid,uuid,uuid,jsonb,text) from public,anon,authenticated,service_role;

create function public.morpheuswire_reserve_machine_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_target_id text,p_request_digest text,
  p_tariff_snapshot jsonb,p_revision_stamp jsonb,p_input_manifest jsonb,p_usage_job_id uuid,
  p_group_id uuid,p_archive_reference jsonb,p_archive_canonical text,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; grouping public.morpheuswire_machine_av_groups%rowtype;
  slot public.morpheuswire_machine_av_slots%rowtype; attempt public.morpheuswire_production_attempts%rowtype; body jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into grouping from public.morpheuswire_machine_av_groups where id=p_group_id and run_id=p_run_id and owner_user_id=p_owner_user_id;
  select * into slot from public.morpheuswire_machine_av_slots where attempt_id=p_attempt_id and group_id=p_group_id and state<>'canceled';
  if not found or grouping.id is null or slot.state='canceled' then raise exception 'machine_av_bound_slot_required'; end if;
  if p_target_id is distinct from (grouping.target_id||case when slot.request_profile_id='gemini31_machine_av_24fps_three_sources_v1' then ':full_av_observer' else ':full_audio_observer' end)
    or p_tariff_snapshot is distinct from slot.tariff_snapshot or p_revision_stamp is distinct from grouping.revision_stamp
    or (slot.archive_reference is not null and slot.archive_reference is distinct from p_archive_reference)
    or exists(select 1 from public.morpheuswire_machine_av_slots where group_id=p_group_id and archive_reference is not null and archive_reference<>p_archive_reference)
    then raise exception 'machine_av_request_binding_conflict'; end if;
  body:=public.morpheuswire_require_machine_av_archive(p_run_id,p_owner_user_id,p_group_id,p_archive_reference,p_archive_canonical);
  perform public.morpheuswire_av_require_reference(p_input_manifest,budget.project_id,'manifest','application/json');
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id;
  if found then
    if slot.state<>'redeemed' or attempt.run_id is distinct from p_run_id or attempt.input_manifest is distinct from p_input_manifest
      or attempt.request_digest is distinct from p_request_digest or attempt.tariff_snapshot is distinct from p_tariff_snapshot
      or attempt.target_id is distinct from p_target_id or attempt.revision_stamp is distinct from p_revision_stamp
      or attempt.usage_job_id is distinct from p_usage_job_id or attempt.repair is distinct from slot.repair
      or attempt.purpose is distinct from slot.purpose or attempt.category<>'agent' then raise exception 'machine_av_request_binding_conflict'; end if;
    return to_jsonb(attempt);
  end if;
  if slot.state<>'held' then raise exception 'machine_av_slot_state_conflict'; end if;
  perform public.morpheuswire_validate_paid_recovery_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  perform 1 from public.morpheuswire_pipeline_jobs where id=p_job_id and status='running' and job_key='video_generation'
    and not cancel_requested and payload#>>'{ms_director,run_id}'=p_run_id::text and payload#>>'{ms_director,mode}'='ms.director' for share nowait;
  if not found then raise exception 'machine_av_current_claim_required'; end if;
  perform 1 from public.morpheuswire_usage_jobs where id=p_usage_job_id and project_id=budget.project_id and user_id=p_owner_user_id
    and pipeline_job_id=p_job_id and status='running';
  if not found then raise exception 'machine_av_active_usage_required'; end if;
  if slot.request_profile_id='gemini31_machine_av_24fps_three_sources_v1' and not exists(
    select 1 from public.morpheuswire_machine_av_slots s join public.morpheuswire_production_attempts a on a.id=s.attempt_id
    join public.morpheuswire_token_usage u on u.id=a.id
    where s.group_id=p_group_id and s.request_profile_id='whisper_machine_current_pcm_120s_v1' and s.state='redeemed'
      and a.status='complete' and a.outcome='delivered' and a.artifact_id is not null and a.response_manifest is not null
      and u.usage_job_id=a.usage_job_id and u.project_id=budget.project_id and u.user_id=p_owner_user_id)
    then raise exception 'machine_av_settled_blind_transcript_required'; end if;
  -- One earmark becomes one real attempt in this transaction: no second charge or count.
  update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd-slot.maximum_micro_usd,
    normal_held_micro_usd=normal_held_micro_usd-case when slot.repair then 0 else slot.maximum_micro_usd end,
    counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-1)) where id=p_run_id;
  update public.morpheuswire_machine_av_slots set state='redeemed',redeemed_at=clock_timestamp(),archive_reference=p_archive_reference,archive=body where id=slot.id;
  perform public.morpheuswire_reserve_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,'agent',slot.repair,
    p_request_digest,p_tariff_snapshot,p_revision_stamp,slot.maximum_micro_usd,0,slot.purpose,p_input_manifest);
  update public.morpheuswire_production_attempts set usage_job_id=p_usage_job_id,updated_at=now() where id=p_attempt_id and status='reserved' and usage_job_id is null returning * into attempt;
  if not found then raise exception 'machine_av_original_usage_required'; end if;
  return to_jsonb(attempt);
end; $$;
revoke all on function public.morpheuswire_reserve_machine_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,uuid,jsonb,text,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_machine_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,uuid,jsonb,text,uuid,uuid,bigint) to service_role;

create function public.morpheuswire_begin_machine_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_request_digest text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; attempt public.morpheuswire_production_attempts%rowtype;
  slot public.morpheuswire_machine_av_slots%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  select s.* into slot from public.morpheuswire_machine_av_slots s join public.morpheuswire_machine_av_groups g on g.id=s.group_id
    where s.attempt_id=p_attempt_id and g.run_id=p_run_id and g.owner_user_id=p_owner_user_id and s.state='redeemed';
  if not found or attempt.id is null or slot.archive_reference is null then raise exception 'machine_av_bound_slot_required'; end if;
  if attempt.status='reserved' then
    perform public.morpheuswire_av_require_reference(slot.archive_reference,budget.project_id,'manifest','application/json');
    perform public.morpheuswire_av_require_reference(slot.archive->'source_reference',budget.project_id,'clip','video/mp4');
    perform public.morpheuswire_av_require_reference(slot.archive->'audio_reference',budget.project_id,'observation','audio/wav');
  end if;
  return public.morpheuswire_begin_director_request(p_run_id,p_owner_user_id,p_attempt_id,p_job_id,p_fence_token,p_fence_version,p_request_digest);
end; $$;
revoke all on function public.morpheuswire_begin_machine_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_begin_machine_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text) to service_role;

create function public.morpheuswire_settle_machine_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_actual_micro_usd bigint,
  p_actual_generated_ms bigint,p_outcome text,p_artifact_id uuid,p_terminal_receipt jsonb,p_provider_usage jsonb
) returns jsonb language plpgsql security definer set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  slot public.morpheuswire_machine_av_slots%rowtype; grouping public.morpheuswire_machine_av_groups%rowtype;
  usage_job public.morpheuswire_usage_jobs%rowtype;
  existing public.morpheuswire_token_usage%rowtype;
  inputs integer:=0; outputs integer:=0; input_rate integer; output_rate integer;
  seconds numeric; actual bigint; expected_usage jsonb; usage_metadata jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  select s.* into slot from public.morpheuswire_machine_av_slots s join public.morpheuswire_machine_av_groups g on g.id=s.group_id where s.attempt_id=p_attempt_id and g.run_id=p_run_id and g.owner_user_id=p_owner_user_id and s.state='redeemed';
  if not found or attempt.id is null or slot.archive_reference is null then raise exception 'machine_av_bound_slot_required'; end if;
  select * into grouping from public.morpheuswire_machine_av_groups where id=slot.group_id;
  select * into usage_job from public.morpheuswire_usage_jobs where id=attempt.usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'av_usage_job_forbidden'; end if;
  if attempt.category is distinct from 'agent' or attempt.repair is distinct from slot.repair or attempt.purpose is distinct from slot.purpose
    or attempt.tariff_snapshot->>'provider' is distinct from 'replicate'
    or attempt.response_manifest is null or p_artifact_id is null
    or p_actual_generated_ms is distinct from 0 or p_outcome is distinct from 'delivered'
    or p_terminal_receipt->>'status' is distinct from 'succeeded'
    or p_terminal_receipt->>'response_digest' is distinct from attempt.response_manifest->>'sha256' then
    raise exception 'av_delivered_response_and_cost_required';
  end if;
  perform 1 from public.morpheuswire_project_assets where id=p_artifact_id and project_id=budget.project_id
    and asset_kind='ms_artifact' and content_type='application/json' and byte_size>0
    and metadata->>'role'='observation' and metadata->>'namespace'='production'
    and storage_object_path=budget.project_id||'/ms/production/observation/'||id::text||'/'||checksum_sha256;
  if not found then raise exception 'av_owned_observation_output_required'; end if;
  if jsonb_typeof(p_provider_usage) is distinct from 'object' or jsonb_typeof(p_provider_usage->'metrics') is distinct from 'object'
    or p_provider_usage->>'basis' is distinct from 'provider_metrics_at_authorized_tariff'
    or p_provider_usage->>'request_profile_id' is distinct from slot.request_profile_id
    or p_provider_usage->>'evidence_sha256' is distinct from grouping.evidence_reference->>'sha256' then
    raise exception 'av_observed_billing_metrics_required';
  end if;
  -- A second, unsupported invoice or billing quantity is reconciliation
  -- evidence. Do not silently ignore it while pricing the named metrics.
  if exists(select 1 from jsonb_each(p_provider_usage->'metrics') as metric
    where metric.key ~* 'cost|bill|invoice|price|usage' and metric.value <> 'null'::jsonb) then
    raise exception 'av_independent_billing_evidence_requires_reconciliation';
  end if;
  expected_usage:=jsonb_build_object('basis','provider_metrics_at_authorized_tariff','metrics',p_provider_usage->'metrics',
    'request_profile_id',slot.request_profile_id,'evidence_sha256',grouping.evidence_reference->>'sha256');
  if slot.request_profile_id='gemini31_machine_av_24fps_three_sources_v1' then
    if attempt.tariff_snapshot->>'model' is distinct from 'google/gemini-3.1-pro'
      or attempt.tariff_snapshot->>'operation' is distinct from 'av_observation'
      or coalesce(p_provider_usage#>>'{metrics,token_input_count}','') !~ '^[0-9]+$'
      or coalesce(p_provider_usage#>>'{metrics,token_output_count}','') !~ '^[0-9]+$'
      or jsonb_typeof(p_provider_usage#>'{metrics,token_input_count}') is distinct from 'number'
      or jsonb_typeof(p_provider_usage#>'{metrics,token_output_count}') is distinct from 'number' then
      raise exception 'av_inclusive_tokens_required'; end if;
    if (p_provider_usage#>>'{metrics,token_input_count}')::numeric>1048576
      or (p_provider_usage#>>'{metrics,token_output_count}')::numeric>65536 then raise exception 'av_token_bound_exceeded'; end if;
    inputs:=(p_provider_usage#>>'{metrics,token_input_count}')::integer;
    outputs:=(p_provider_usage#>>'{metrics,token_output_count}')::integer;
    input_rate:=case when inputs<=200000 then 2 else 4 end;
    output_rate:=case when inputs<=200000 then 12 else 18 end;
    actual:=inputs::bigint*input_rate+outputs::bigint*output_rate;
    expected_usage:=expected_usage||jsonb_build_object('input_tokens',inputs,'output_tokens',outputs,
      'input_micro_usd_per_token',input_rate,'output_micro_usd_per_token',output_rate);
  else
    if attempt.tariff_snapshot->>'model' is distinct from 'thomasmol/whisper-diarization'
      or attempt.tariff_snapshot->>'operation' is distinct from 'audio_observation'
      or jsonb_typeof(p_provider_usage#>'{metrics,predict_time}') is distinct from 'number'
      or coalesce(p_provider_usage#>>'{metrics,predict_time}','') !~ '^[0-9]+([.][0-9]+)?$'
      or jsonb_typeof(p_provider_usage->'compute_seconds') is distinct from 'string' then
      raise exception 'av_observed_compute_required'; end if;
    seconds:=(p_provider_usage#>>'{metrics,predict_time}')::numeric;
    if seconds<=0 or seconds>120 or coalesce(p_provider_usage->>'compute_seconds','') !~ '^[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$'
      or (p_provider_usage->>'compute_seconds')::numeric is distinct from seconds then
      raise exception 'av_compute_bound_exceeded'; end if;
    actual:=ceil(seconds*975)::bigint;
    expected_usage:=expected_usage||jsonb_build_object('compute_seconds',p_provider_usage->>'compute_seconds',
      'hardware','gpu-l40s','micro_usd_per_second',975);
  end if;
  expected_usage:=expected_usage||jsonb_build_object('actual_micro_usd',actual);
  if p_provider_usage is distinct from expected_usage or p_actual_micro_usd is distinct from actual then
    raise exception 'av_observed_cost_conflict'; end if;
  usage_metadata:=jsonb_build_object('production_run_id',p_run_id,'production_attempt_id',p_attempt_id,
    'target_id',attempt.target_id,'request_digest',attempt.request_digest,'response_manifest',attempt.response_manifest,
    'output_artifact_id',p_artifact_id,'cost_basis','provider_metrics_at_authorized_tariff',
    'provider_usage',p_provider_usage,'tariff_revision',attempt.tariff_snapshot->>'revision',
    'group_id',grouping.id,'archive_reference',slot.archive_reference,'source_reference',slot.archive->'source_reference',
    'evidence_reference',grouping.evidence_reference,'acceptance_authority','separate_machine_verdict');
  select * into existing from public.morpheuswire_token_usage where id=p_attempt_id;
  if found then
    if existing.usage_job_id is distinct from attempt.usage_job_id or existing.project_id is distinct from budget.project_id
      or existing.user_id is distinct from p_owner_user_id or existing.team_id is distinct from usage_job.team_id
      or existing.provider is distinct from 'replicate' or existing.model is distinct from attempt.tariff_snapshot->>'model'
      or existing.request_kind is distinct from attempt.tariff_snapshot->>'operation'
      or existing.request_id is distinct from attempt.provider_request_id or existing.input_tokens is distinct from inputs
      or existing.output_tokens is distinct from outputs or existing.cached_input_tokens is distinct from 0
      or existing.reasoning_tokens is distinct from 0 or existing.provider_cost_ticks is not null
      or existing.provider_reported_cost_usd is not null or existing.billing_item_id is not null
      or existing.estimated_cost_usd is distinct from actual::numeric/1000000
      or existing.rate_card_estimate_usd is distinct from actual::numeric/1000000 or existing.metadata is distinct from usage_metadata then
      raise exception 'av_usage_identity_conflict'; end if;
  else
    insert into public.morpheuswire_token_usage(id,usage_job_id,project_id,team_id,user_id,provider,model,request_kind,
      request_id,input_tokens,output_tokens,cached_input_tokens,reasoning_tokens,
      estimated_cost_usd,rate_card_estimate_usd,provider_cost_ticks,provider_reported_cost_usd,metadata)
    values(p_attempt_id,attempt.usage_job_id,budget.project_id,usage_job.team_id,p_owner_user_id,'replicate',
      attempt.tariff_snapshot->>'model',attempt.tariff_snapshot->>'operation',attempt.provider_request_id,
      inputs,outputs,0,0,actual::numeric/1000000,actual::numeric/1000000,null,null,usage_metadata);
  end if;
  -- Usage and run settlement share a transaction; no invoice or wallet credit
  -- is fabricated. Existing postpaid wallet settlement consumes this rate card.
  return public.morpheuswire_settle_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,actual,
    0,'delivered',p_artifact_id,p_terminal_receipt);
end;
$$;

revoke all on function public.morpheuswire_settle_machine_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.morpheuswire_settle_machine_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb) to service_role;

commit;
