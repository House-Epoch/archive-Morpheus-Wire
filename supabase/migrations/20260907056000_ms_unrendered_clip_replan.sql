-- Add a separate fenced amendment; never rewrite historical request manifests.
create table public.morpheuswire_production_clip_replans (
  attempt_id uuid primary key references public.morpheuswire_production_attempts(id),
  run_id uuid not null references public.morpheuswire_production_runs(run_id),
  actor text not null check(actor='machine'),
  previous_context jsonb not null, previous_context_reference jsonb not null,
  next_context jsonb not null, next_context_reference jsonb not null,
  previous_slots jsonb not null, next_slots jsonb not null,
  receipt_reference jsonb not null, created_at timestamptz not null default now()
);
alter table public.morpheuswire_production_clip_replans enable row level security;
revoke all on public.morpheuswire_production_clip_replans from public,anon,authenticated,service_role;
grant select,insert on public.morpheuswire_production_clip_replans to service_role;

create function public.morpheuswire_replan_unrendered_clip_lane(
  p_run_id uuid,p_owner_user_id uuid,p_expected_version bigint,p_previous_reference jsonb,
  p_context jsonb,p_context_reference jsonb,p_attempt_id uuid,p_receipt_reference jsonb,
  p_receipt_canonical text,p_slots jsonb,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,
  p_context_canonical text,p_lane_canonical text,p_response_canonical text
) returns jsonb language plpgsql security invoker set search_path=public,pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  current_run public.morpheuswire_production_runs%rowtype;
  paid public.morpheuswire_production_attempts%rowtype;
  prior public.morpheuswire_production_clip_replans%rowtype;
  old_slots jsonb; receipt jsonb; provider_response jsonb; response_texts jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into current_run from public.morpheuswire_production_runs where run_id=p_run_id for update;
  select * into prior from public.morpheuswire_production_clip_replans where attempt_id=p_attempt_id;
  if found then
    if prior.run_id<>p_run_id or prior.next_context<>p_context or prior.next_context_reference<>p_context_reference
       or prior.receipt_reference<>p_receipt_reference or prior.next_slots<>p_slots
       or prior.previous_context#>'{refs,clip_lane}'<>p_previous_reference then
      raise exception 'production_clip_replan_identity_conflict';
    end if;
    return to_jsonb(current_run);
  end if;
  if budget.state<>'authorized' or current_run.status='closed' or current_run.version<>p_expected_version
     or current_run.context->>'review_policy' is distinct from 'automatic_clear'
     or current_run.context#>'{refs,clip_lane}' is distinct from p_previous_reference then
    raise exception 'production_clip_replan_state_conflict';
  end if;
  perform public.morpheuswire_validate_production_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,
    current_run.context_reference,current_run.context->>'authoring_revision');
  if (p_context-array['refs','prerequisites']) is distinct from (current_run.context-array['refs','prerequisites'])
     or ((p_context->'refs')-'clip_lane') is distinct from ((current_run.context->'refs')-'clip_lane')
     or p_context->'prerequisites' is distinct from '[]'::jsonb
     or p_context#>'{refs,clip_lane}' is not distinct from p_previous_reference then
    raise exception 'production_clip_replan_context_conflict';
  end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,p_context_reference,'manifest');
  perform public.morpheuswire_assert_production_artifact(budget.project_id,p_context#>'{refs,clip_lane}','intent');
  if p_context_canonical is null or p_lane_canonical is null
     or octet_length(p_context_canonical)>16000000 or octet_length(p_lane_canonical)>16000000
     or p_context_canonical::jsonb is distinct from p_context
     or encode(sha256(convert_to(p_context_canonical,'UTF8')),'hex') is distinct from p_context_reference->>'sha256'
     or encode(sha256(convert_to(p_lane_canonical,'UTF8')),'hex') is distinct from p_context#>>'{refs,clip_lane,sha256}' then
    raise exception 'production_clip_replan_artifact_hash';
  end if;
  if p_receipt_canonical is null or octet_length(p_receipt_canonical)>16000000
     or encode(sha256(convert_to(p_receipt_canonical,'UTF8')),'hex') is distinct from p_receipt_reference->>'sha256' then
    raise exception 'production_clip_replan_receipt_hash';
  end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,p_receipt_reference,'observation');
  receipt:=p_receipt_canonical::jsonb;
  select * into paid from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id;
  if p_response_canonical is null or octet_length(p_response_canonical)>16000000
     or encode(sha256(convert_to(p_response_canonical,'UTF8')),'hex') is distinct from paid.response_manifest->>'sha256' then
    raise exception 'production_clip_replan_response_hash';
  end if;
  perform public.morpheuswire_assert_production_artifact(budget.project_id,paid.response_manifest,'observation');
  provider_response:=p_response_canonical::jsonb;
  select jsonb_agg(part->'text') into response_texts from jsonb_array_elements(provider_response->'output') message,
    jsonb_array_elements(case when message->>'type'='message' then message->'content' else '[]'::jsonb end) part
    where message->>'role'='assistant' and part->>'type'='output_text';
  if paid.id is null or paid.category<>'agent' or paid.purpose<>'semantic_replan' or not paid.repair
     or paid.status<>'complete' or paid.outcome<>'delivered' or paid.actual_micro_usd is null
     or paid.provider_request_id is null or paid.terminal_receipt is null
     or paid.revision_stamp is distinct from budget.revision_stamp
     or receipt->>'format' is distinct from 'storyatom.clip_authoring_receipt/v1'
     or receipt->>'status' is distinct from 'accepted'
     or receipt->'result' is distinct from p_lane_canonical::jsonb
     or paid.target_id is distinct from (receipt->>'request_id')||':owner'
     or receipt->>'result_sha256' is distinct from p_context#>>'{refs,clip_lane,sha256}'
     or provider_response->>'id' is distinct from paid.provider_request_id
     or provider_response->>'status' is distinct from 'completed'
     or provider_response->>'model' is distinct from paid.tariff_snapshot->>'model'
     or paid.terminal_receipt->>'response_digest' is distinct from paid.response_manifest->>'sha256'
     or response_texts is distinct from jsonb_build_array(receipt->>'raw_response')
     or encode(sha256(convert_to(receipt->>'raw_response','UTF8')),'hex') is distinct from receipt->>'raw_response_sha256'
     or ((receipt->>'raw_response')::jsonb)->'result' is distinct from receipt->'result'
     or ((receipt->>'raw_response')::jsonb)->>'request_id' is distinct from receipt->>'request_id'
     or ((receipt->>'raw_response')::jsonb)->>'status' is distinct from 'ready'
     or not exists(select 1 from public.morpheuswire_token_usage where id=paid.id and usage_job_id=paid.usage_job_id
       and user_id=p_owner_user_id and project_id=budget.project_id) then
    raise exception 'production_clip_replan_paid_evidence_mismatch';
  end if;
  if not exists(select 1 from public.morpheuswire_production_clip_lanes where run_id=p_run_id
       and intent_reference=p_previous_reference and review_policy='automatic_clear')
     or exists(select 1 from public.morpheuswire_production_clip_slots where run_id=p_run_id and accepted_take_id is not null)
     or exists(select 1 from public.morpheuswire_production_attempts a
       join public.morpheuswire_production_clip_slots s on s.run_id=a.run_id
         and split_part(a.target_id,':',1)=s.clip_id where a.run_id=p_run_id) then
    raise exception 'production_clip_replan_already_purchased';
  end if;
  select jsonb_agg(jsonb_build_object('clip_id',clip_id,'scene_id',scene_id,'required_frame_ids',required_frame_ids,
    'intent_sha256',intent_sha256) order by position) into old_slots
    from public.morpheuswire_production_clip_slots where run_id=p_run_id;
  if jsonb_typeof(p_slots) is distinct from 'array' or jsonb_array_length(p_slots)<>jsonb_array_length(old_slots)
     or jsonb_array_length(receipt#>'{result,clip_intents}') is distinct from jsonb_array_length(p_slots)
     or exists(select 1 from jsonb_array_elements(p_slots) with ordinality n(value,pos)
       where (n.value-array['intent_sha256','intent_canonical']) is distinct from ((old_slots->(n.pos::integer-1))-'intent_sha256')
         or coalesce(n.value->>'intent_sha256','') !~ '^[a-f0-9]{64}$'
         or (n.value->>'intent_canonical')::jsonb is distinct from receipt#>array['result','clip_intents',(n.pos-1)::text]
         or ((n.value->>'intent_canonical')::jsonb)->>'clip_id' is distinct from n.value->>'clip_id'
         or ((n.value->>'intent_canonical')::jsonb)->>'scene_id' is distinct from n.value->>'scene_id'
         or ((n.value->>'intent_canonical')::jsonb)->'required_frame_ids' is distinct from n.value->'required_frame_ids'
         or encode(sha256(convert_to(n.value->>'intent_canonical','UTF8')),'hex') is distinct from n.value->>'intent_sha256') then
    raise exception 'production_clip_replan_partition_conflict';
  end if;
  insert into public.morpheuswire_production_clip_replans values(p_attempt_id,p_run_id,'machine',
    current_run.context,current_run.context_reference,p_context,p_context_reference,old_slots,p_slots,p_receipt_reference,now());
  update public.morpheuswire_production_clip_slots s set intent_sha256=n.value->>'intent_sha256'
    from jsonb_array_elements(p_slots) n(value) where s.run_id=p_run_id and s.clip_id=n.value->>'clip_id';
  update public.morpheuswire_production_clip_lanes set intent_reference=p_context#>'{refs,clip_lane}' where run_id=p_run_id;
  update public.morpheuswire_production_runs set context=p_context,context_reference=p_context_reference,
    version=version+1,updated_at=now() where run_id=p_run_id returning * into current_run;
  return to_jsonb(current_run);
end; $$;
revoke all on function public.morpheuswire_replan_unrendered_clip_lane(uuid,uuid,bigint,jsonb,jsonb,jsonb,uuid,jsonb,text,jsonb,uuid,uuid,bigint,text,text,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_replan_unrendered_clip_lane(uuid,uuid,bigint,jsonb,jsonb,jsonb,uuid,jsonb,text,jsonb,uuid,uuid,bigint,text,text,text) to service_role;
