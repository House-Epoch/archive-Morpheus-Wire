-- Accept the pre-conversation binder's exact actor:project key segment.
-- Keep the original operation key and embedded receipt conversation_id intact;
-- only the relational chat row is scoped to conversation_legacy.
begin;

create or replace function public.studio_claim_operation_receipt(
  p_actor_id text,
  p_project_id text,
  p_operation_key text,
  p_receipt jsonb
)
returns table(claimed boolean, receipt jsonb)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_entry jsonb;
  v_claimed boolean;
  v_receipt_conversation_id text;
  v_conversation_id text;
begin
  v_receipt_conversation_id := p_receipt ->> 'conversation_id';
  v_conversation_id := case
    when v_receipt_conversation_id = p_actor_id || ':' || p_project_id then 'conversation_legacy'
    else v_receipt_conversation_id
  end;
  if p_receipt is null
    or p_receipt ->> 'actor_id' is distinct from p_actor_id
    or p_receipt ->> 'project_id' is distinct from p_project_id
    or p_receipt ->> 'project' is distinct from p_project_id
    or p_receipt ->> 'operation_key' is distinct from p_operation_key
    or p_receipt ->> 'status' is distinct from 'submitting'
    or v_receipt_conversation_id is null
    or not exists (
      select 1 from public.studio_conversations as c
       where c.user_id = p_actor_id and c.project_id = p_project_id and c.id = v_conversation_id
    )
    or p_receipt ->> 'turn_id' is null
    or p_receipt ->> 'action' is null
    or p_receipt ->> 'target_identity' is null
    or p_receipt ->> 'fingerprint' is null
    or p_operation_key is distinct from
      p_project_id || '|' || p_actor_id || '|' || v_receipt_conversation_id || '|' ||
      (p_receipt ->> 'turn_id') || '|' || (p_receipt ->> 'action') || '|' || (p_receipt ->> 'target_identity') then
    raise exception 'operation_receipt_scope_invalid' using errcode = '22023';
  end if;

  insert into public.studio_chat_entries (user_id, project_id, conversation_id, entry)
  values (p_actor_id, p_project_id, v_conversation_id, jsonb_build_object(
    'role', 'system', 'kind', 'operation_receipt',
    'operation_key', p_operation_key,
    'actor_id', p_actor_id,
    'project_id', p_project_id,
    'conversation_id', v_receipt_conversation_id,
    'turn_id', p_receipt ->> 'turn_id',
    'action', p_receipt ->> 'action',
    'target_identity', p_receipt ->> 'target_identity',
    'status', p_receipt ->> 'status',
    'receipt', p_receipt
  ))
  on conflict (user_id, project_id, (entry ->> 'operation_key'))
    where (entry ->> 'kind') = 'operation_receipt'
      and (entry ->> 'operation_key') is not null
  do nothing
  returning entry into v_entry;

  v_claimed := found;
  if not v_claimed then
    select e.entry into v_entry
      from public.studio_chat_entries as e
     where e.user_id = p_actor_id
       and e.project_id = p_project_id
       and e.conversation_id = v_conversation_id
       and e.entry ->> 'kind' = 'operation_receipt'
       and e.entry ->> 'operation_key' = p_operation_key
     for update;
  end if;
  if v_entry is null then
    raise exception 'operation_receipt_claim_unavailable' using errcode = '55000';
  end if;
  if v_entry -> 'receipt' ->> 'fingerprint' is distinct from p_receipt ->> 'fingerprint'
    or v_entry -> 'receipt' ->> 'action' is distinct from p_receipt ->> 'action'
    or v_entry -> 'receipt' ->> 'target_identity' is distinct from p_receipt ->> 'target_identity'
    or v_entry -> 'receipt' ->> 'conversation_id' is distinct from v_receipt_conversation_id then
    raise exception 'operation_receipt_scope_mismatch' using errcode = '22023';
  end if;
  return query select v_claimed, v_entry -> 'receipt';
end;
$$;

create or replace function public.studio_put_operation_receipt(
  p_actor_id text,
  p_project_id text,
  p_operation_key text,
  p_receipt jsonb
)
returns table(receipt jsonb)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_seq bigint;
  v_entry jsonb;
  v_old jsonb;
  v_old_status text;
  v_new_status text;
  v_allowed boolean := false;
  v_receipt_conversation_id text;
  v_conversation_id text;
begin
  v_receipt_conversation_id := p_receipt ->> 'conversation_id';
  v_conversation_id := case
    when v_receipt_conversation_id = p_actor_id || ':' || p_project_id then 'conversation_legacy'
    else v_receipt_conversation_id
  end;
  if p_receipt is null
    or p_receipt ->> 'actor_id' is distinct from p_actor_id
    or p_receipt ->> 'project_id' is distinct from p_project_id
    or p_receipt ->> 'project' is distinct from p_project_id
    or p_receipt ->> 'operation_key' is distinct from p_operation_key
    or v_receipt_conversation_id is null
    or p_receipt ->> 'turn_id' is null
    or p_receipt ->> 'action' is null
    or p_receipt ->> 'target_identity' is null
    or p_receipt ->> 'fingerprint' is null
    or p_operation_key is distinct from
      p_project_id || '|' || p_actor_id || '|' || v_receipt_conversation_id || '|' ||
      (p_receipt ->> 'turn_id') || '|' || (p_receipt ->> 'action') || '|' || (p_receipt ->> 'target_identity')
    or not exists (
      select 1 from public.studio_conversations as c
       where c.user_id = p_actor_id and c.project_id = p_project_id and c.id = v_conversation_id
    ) then
    raise exception 'operation_receipt_scope_invalid' using errcode = '22023';
  end if;

  select e.seq, e.entry into v_seq, v_entry
    from public.studio_chat_entries as e
   where e.user_id = p_actor_id
     and e.project_id = p_project_id
     and e.conversation_id = v_conversation_id
     and e.entry ->> 'kind' = 'operation_receipt'
     and e.entry ->> 'operation_key' = p_operation_key
   for update;
  if v_entry is null then return; end if;

  v_old := v_entry -> 'receipt';
  if v_old ->> 'actor_id' is distinct from p_receipt ->> 'actor_id'
    or v_old ->> 'project' is distinct from p_receipt ->> 'project'
    or v_old ->> 'conversation_id' is distinct from v_receipt_conversation_id
    or v_old ->> 'turn_id' is distinct from p_receipt ->> 'turn_id'
    or v_old ->> 'action' is distinct from p_receipt ->> 'action'
    or v_old ->> 'target_identity' is distinct from p_receipt ->> 'target_identity'
    or v_old ->> 'fingerprint' is distinct from p_receipt ->> 'fingerprint' then
    raise exception 'operation_receipt_scope_mismatch' using errcode = '22023';
  end if;

  v_old_status := v_entry ->> 'status';
  v_new_status := p_receipt ->> 'status';
  v_allowed :=
    (v_old_status = v_new_status and (p_receipt = v_old or v_old_status = 'unknown'))
    or (v_old_status = 'submitting' and v_new_status in ('name_conflict','unknown','readback_verified','invalid_target','already_present','version_or_kind_mismatch'))
    or (v_old_status = 'unknown' and v_new_status = 'readback_verified');
  if not v_allowed then
    raise exception 'operation_receipt_transition_invalid' using errcode = '22023';
  end if;

  update public.studio_chat_entries as e
     set entry = jsonb_set(jsonb_set(e.entry, '{receipt}', p_receipt, true), '{status}', to_jsonb(v_new_status), true)
   where e.seq = v_seq and e.user_id = p_actor_id and e.project_id = p_project_id and e.conversation_id = v_conversation_id
  returning e.entry into v_entry;
  return query select v_entry -> 'receipt';
end;
$$;

revoke all on function public.studio_claim_operation_receipt(text, text, text, jsonb) from public, anon, authenticated;
revoke all on function public.studio_put_operation_receipt(text, text, text, jsonb) from public, anon, authenticated;
grant execute on function public.studio_claim_operation_receipt(text, text, text, jsonb) to service_role;
grant execute on function public.studio_put_operation_receipt(text, text, text, jsonb) to service_role;

commit;
