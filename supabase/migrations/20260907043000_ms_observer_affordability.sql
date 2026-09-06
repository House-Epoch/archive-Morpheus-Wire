-- Future mandatory observation is an allocation, never a fictitious paid attempt.
begin;
create table public.morpheuswire_observer_commitments (
  id uuid primary key default gen_random_uuid(),
  run_id uuid not null references public.morpheuswire_production_budgets(id),
  owner_user_id uuid not null, project_id text not null,
  stage text not null check(stage in ('frames','clips')), target_id text not null,
  director_attempt_id uuid not null, media_attempt_id uuid not null, observer_attempt_id uuid not null,
  revision_stamp jsonb not null, tariff_snapshot jsonb not null,
  maximum_micro_usd bigint not null check(maximum_micro_usd>=0),
  director_repair boolean not null, director_purpose text not null check(director_purpose in ('normal','contract_repair','semantic_replan')),
  repair boolean not null, purpose text not null check(purpose in ('normal','contract_repair','semantic_replan')),
  state text not null check(state in ('held','redeemed','canceled')),
  creation_job_id uuid not null, creation_fence_token uuid not null, creation_fence_version bigint not null,
  created_at timestamptz not null default clock_timestamp(), redeemed_at timestamptz, canceled_at timestamptz,
  cancellation jsonb
);
create unique index observer_commitment_active_observer on public.morpheuswire_observer_commitments(observer_attempt_id) where state<>'canceled';
create unique index observer_commitment_active_director on public.morpheuswire_observer_commitments(director_attempt_id) where state<>'canceled';
create unique index observer_commitment_active_media on public.morpheuswire_observer_commitments(media_attempt_id) where state<>'canceled';
alter table public.morpheuswire_observer_commitments enable row level security;
revoke all on public.morpheuswire_observer_commitments from public,anon,authenticated,service_role;
grant select on public.morpheuswire_observer_commitments to service_role;
create policy service_read on public.morpheuswire_observer_commitments for select to service_role using(true);

create function public.morpheuswire_ensure_observer_commitment(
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
revoke all on function public.morpheuswire_ensure_observer_commitment(uuid,uuid,text,text,uuid,uuid,uuid,jsonb,jsonb,boolean,text,uuid,uuid,bigint,boolean,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_ensure_observer_commitment(uuid,uuid,text,text,uuid,uuid,uuid,jsonb,jsonb,boolean,text,uuid,uuid,bigint,boolean,text) to service_role;

-- Managed, authored slots require observer funding before new direction/media.
-- Standalone operator transport fixtures have no authored slot and are unchanged.
create function public.morpheuswire_guard_observer_commitment() returns trigger
language plpgsql security definer set search_path=public,pg_temp as $$
declare target text; stage_name text; commitment public.morpheuswire_observer_commitments%rowtype;
  budget public.morpheuswire_production_budgets%rowtype; used bigint; allowed bigint;
begin
  if TG_OP='UPDATE' and not (OLD.status='reserved' and NEW.status='submitting') then return NEW; end if;
  if NEW.category='agent' and NEW.purpose in ('contract_repair','semantic_replan') and TG_OP='INSERT' then
    select * into budget from public.morpheuswire_production_budgets where id=NEW.run_id for update;
    allowed:=(budget.plan->>case NEW.purpose when 'contract_repair' then 'contract_repair_call_cap' else 'semantic_replan_cap' end)::bigint;
    used:=(select count(*) from public.morpheuswire_production_attempts where run_id=NEW.run_id and category='agent' and purpose=NEW.purpose and status<>'canceled')
      +(select count(*) from public.morpheuswire_observer_commitments where run_id=NEW.run_id and state='held' and purpose=NEW.purpose);
    if used+1>allowed then raise exception 'production_observer_purpose_capacity_required'; end if;
  end if;
  if NEW.category in ('image','video') then
    target:=NEW.target_id; stage_name:=case when NEW.category='image' then 'frames' else 'clips' end;
  elsif NEW.category='agent' and right(NEW.target_id,9)=':director' then
    target:=left(NEW.target_id,length(NEW.target_id)-9);
    stage_name:=case when exists(select 1 from public.morpheuswire_production_frame_slots where run_id=NEW.run_id and frame_id=target)
      then 'frames' else 'clips' end;
  else return NEW; end if;
  if not ((stage_name='frames' and exists(select 1 from public.morpheuswire_production_frame_slots where run_id=NEW.run_id and frame_id=target))
    or (stage_name='clips' and exists(select 1 from public.morpheuswire_production_clip_slots where run_id=NEW.run_id and clip_id=target))) then return NEW; end if;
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
create trigger observer_commitment before insert or update on public.morpheuswire_production_attempts
  for each row execute function public.morpheuswire_guard_observer_commitment();
revoke all on function public.morpheuswire_guard_observer_commitment() from public,anon,authenticated,service_role;

alter function public.morpheuswire_reserve_director_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid)
  rename to morpheuswire_reserve_director_before_observer_commitment;
revoke all on function public.morpheuswire_reserve_director_before_observer_commitment(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid)
  from public,anon,authenticated,service_role;
create function public.morpheuswire_reserve_director_request(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_target_id text,p_category text,p_repair boolean,
  p_request_digest text,p_tariff_snapshot jsonb,p_revision_stamp jsonb,p_maximum_micro_usd bigint,
  p_generated_ms bigint,p_purpose text,p_input_manifest jsonb,p_usage_job_id uuid
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare budget public.morpheuswire_production_budgets%rowtype; commitment public.morpheuswire_observer_commitments%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into commitment from public.morpheuswire_observer_commitments where observer_attempt_id=p_attempt_id and state<>'canceled';
  if found then
    if commitment.run_id is distinct from p_run_id or commitment.owner_user_id is distinct from p_owner_user_id
      or p_target_id is distinct from commitment.target_id||':observer' or p_category is distinct from 'agent'
      or p_repair is distinct from commitment.repair or p_purpose is distinct from commitment.purpose
      or p_revision_stamp is distinct from commitment.revision_stamp or p_tariff_snapshot is distinct from commitment.tariff_snapshot
      or p_maximum_micro_usd is distinct from commitment.maximum_micro_usd or p_generated_ms is distinct from 0
      then raise exception 'production_observer_commitment_conflict'; end if;
    if commitment.state='held' then
      if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id)
        then raise exception 'production_observer_attempt_already_exists'; end if;
      update public.morpheuswire_production_budgets set held_micro_usd=held_micro_usd-commitment.maximum_micro_usd,
        normal_held_micro_usd=normal_held_micro_usd-case when commitment.repair then 0 else commitment.maximum_micro_usd end,
        counters=jsonb_set(counters,'{agent_call_cap}',to_jsonb((counters->>'agent_call_cap')::bigint-1)) where id=p_run_id;
      update public.morpheuswire_observer_commitments set state='redeemed',redeemed_at=clock_timestamp() where id=commitment.id;
    end if;
  end if;
  return public.morpheuswire_reserve_director_before_observer_commitment(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,p_category,p_repair,
    p_request_digest,p_tariff_snapshot,p_revision_stamp,p_maximum_micro_usd,p_generated_ms,p_purpose,p_input_manifest,p_usage_job_id);
end; $$;
revoke all on function public.morpheuswire_reserve_director_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_reserve_director_request(uuid,uuid,uuid,text,text,boolean,text,jsonb,jsonb,bigint,bigint,text,jsonb,uuid) to service_role;

alter function public.morpheuswire_stop_unsubmitted_production(uuid,uuid,uuid,uuid,bigint) rename to morpheuswire_stop_before_observer_commitment;
revoke all on function public.morpheuswire_stop_before_observer_commitment(uuid,uuid,uuid,uuid,bigint) from public,anon,authenticated,service_role;
create function public.morpheuswire_stop_unsubmitted_production(p_run_id uuid,p_owner_user_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare result jsonb; commitment public.morpheuswire_observer_commitments%rowtype; released jsonb:='[]';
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
  return result||jsonb_build_object('released_observer_commitment_ids',released);
end; $$;
revoke all on function public.morpheuswire_stop_unsubmitted_production(uuid,uuid,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.morpheuswire_stop_unsubmitted_production(uuid,uuid,uuid,uuid,bigint) to service_role;
commit;
