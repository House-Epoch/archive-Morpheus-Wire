begin;
alter table public.credit_reservations drop constraint if exists credit_reservations_operation_id_key;
create unique index if not exists credit_reservations_one_held on public.credit_reservations(operation_id) where status='held';

create or replace function mw2_private.reserve_credit(account uuid, operation uuid, amount bigint) returns uuid language plpgsql set search_path='' as $$
declare available bigint; reservation uuid; prior public.credit_reservations; begin
  if amount<=0 then raise exception 'invalid amount'; end if;
  perform 1 from public.accounts where id=account and status='active' for update;
  if not found then raise exception 'account unavailable'; end if;
  select * into prior from public.credit_reservations where operation_id=operation and status='held';
  if found then
    if prior.account_id<>account or prior.amount_millicredits<>amount then raise exception 'reservation conflict'; end if;
    return prior.id;
  end if;
  select coalesce(sum(amount_millicredits),0) into available from public.ledger_entries where account_id=account;
  select available-coalesce(sum(amount_millicredits),0) into available from public.credit_reservations where account_id=account and status='held';
  if available<amount then raise exception 'insufficient credit'; end if;
  insert into public.credit_reservations(account_id,operation_id,amount_millicredits) values(account,operation,amount) returning id into reservation;
  return reservation;
end $$;

create or replace function mw2_private.release_credit(reservation_id uuid) returns boolean language plpgsql set search_path='' as $$
declare r public.credit_reservations; begin
  perform 1 from public.credit_reservations where id=reservation_id;
  if not found then raise exception 'reservation unavailable'; end if;
  perform 1 from public.accounts where id=(select account_id from public.credit_reservations where id=reservation_id) for update;
  select * into r from public.credit_reservations where id=reservation_id for update;
  if r.status='released' then return false; end if;
  if r.status<>'held' then raise exception 'reservation not held'; end if;
  update public.credit_reservations set status='released' where id=reservation_id;
  return true;
end $$;

create or replace function mw2_private.settle_operation_credits(target_operation uuid, actual bigint, event_id text) returns boolean language plpgsql set search_path='' as $$
declare reservation_id uuid; begin
  select id into reservation_id from public.credit_reservations where operation_id=target_operation and status='held' for update;
  if reservation_id is null then return false; end if;
  return mw2_private.settle_credit(reservation_id, actual, event_id);
end $$;

create or replace function mw2_private.release_operation_credits(target_operation uuid) returns boolean language plpgsql set search_path='' as $$
declare reservation_id uuid; released boolean := false; begin
  for reservation_id in select id from public.credit_reservations where operation_id=target_operation and status='held' for update loop
    if mw2_private.release_credit(reservation_id) then released := true; end if;
  end loop;
  return released;
end $$;

-- Circuit-breaker hold. This is the only authorized_usd-spent_usd-held_usd predicate.
-- authorized_usd null means unlimited (operator default after admin control).
create or replace function mw2_private.circuit_breaker_allows(account uuid, need numeric) returns boolean language sql stable set search_path='' as $$
  select coalesce((
    select authorized_usd is null or authorized_usd-spent_usd-held_usd>=need
    from mw2_private.provider_budgets where account_id=account
  ), true);
$$;

create or replace function mw2_private.hold_provider_circuit_breaker(account uuid, hold numeric) returns boolean language plpgsql set search_path='' as $$
declare updated uuid; begin
  if hold<0 then raise exception 'invalid amount'; end if;
  insert into mw2_private.provider_budgets(account_id,authorized_usd,authorization_note)
   values(account,null,'Operator default: unlimited circuit breaker')
   on conflict(account_id) do nothing;
  if hold=0 then return true; end if;
  update mw2_private.provider_budgets
    set held_usd=held_usd+hold,updated_at=now()
    where account_id=account and mw2_private.circuit_breaker_allows(account,hold)
    returning account_id into updated;
  return updated is not null;
end $$;

alter table mw2_private.provider_budgets alter column authorized_usd drop not null;

create or replace function mw2_private.notify_budget_threshold() returns trigger language plpgsql set search_path='' as $$
declare used numeric;
begin
 if new.authorized_usd is null or new.authorized_usd<=0 then return new; end if;
 used := (new.spent_usd+new.held_usd)/new.authorized_usd;
 if used>=0.8 and (tg_op='INSERT' or old.authorized_usd is null or old.authorized_usd<=0 or (old.spent_usd+old.held_usd)/nullif(old.authorized_usd,0) < 0.8) then
  perform mw2_private.enqueue_notification(new.account_id,'budget_threshold','Budget threshold','Provider spend has reached 80% of the authorized allowance.',null,null,null,null);
 end if;
 return new;
end $$;

create or replace function mw2_private.reconcile_operation_allowance(target_operation uuid) returns jsonb language plpgsql set search_path='' as $$
declare owner_id uuid;reserved mw2_private.provider_reservations;estimated numeric;actual numeric;unknown_count integer;incremental numeric;customer numeric;millicredits bigint;op_status text;measured numeric;
begin
 select account_id,status into owner_id,op_status from public.operations where id=target_operation;
 if owner_id is null then raise exception 'operation unavailable';end if;
 perform 1 from public.accounts where id=owner_id for update;
 select * into reserved from mw2_private.provider_reservations where operation_id=target_operation for update;
 if not found then return jsonb_build_object('state','not_applicable');end if;
 select coalesce(sum(estimated_cost_usd),0),coalesce(sum(actual_cost_usd),0),count(*) filter(where status in('dispatching','submission_unknown') or(status='completed' and estimated_cost_usd is null and actual_cost_usd is null))
 into estimated,actual,unknown_count from mw2_private.provider_calls where operation_id=target_operation;
 if unknown_count>0 then return jsonb_build_object('state','awaiting_provider_evidence','pending_calls',unknown_count,'held_usd',reserved.held_usd,'credit_status','held');end if;
 measured:=case when actual>0 then actual else estimated end;
 customer:=measured*coalesce(reserved.execution_multiplier,1);
 incremental:=greatest(0,customer-reserved.accounted_estimate_usd);
 update mw2_private.provider_budgets set held_usd=held_usd-reserved.held_usd,spent_usd=spent_usd+incremental,updated_at=now() where account_id=owner_id;
 update mw2_private.provider_reservations set held_usd=0,accounted_estimate_usd=greatest(accounted_estimate_usd,customer),updated_at=now() where operation_id=target_operation;
 millicredits:=round(customer*100*1000);
 select least(millicredits,amount_millicredits) into millicredits from public.credit_reservations where operation_id=target_operation and status='held';
 if millicredits is not null and millicredits>0 then
  perform mw2_private.settle_operation_credits(target_operation,millicredits,'usage:'||target_operation::text);
 else
  perform mw2_private.release_operation_credits(target_operation);
 end if;
 update mw2_private.jobs set status='cancelled',lease_until=null where operation_id=target_operation and cancelled_at is not null and exists(select 1 from public.operations where id=target_operation and status='cancelled');
 update public.provider_reconciliation_requests set status='recorded_evidence_reconciled',resolved_at=now() where operation_id=target_operation and status='pending_provider_evidence';
 return jsonb_build_object('state','reconciled_estimate','recorded_usage_estimate_usd',estimated,'recorded_actual_usd',actual,'customer_usd',customer,'released_hold_usd',reserved.held_usd,'credit_millicredits',millicredits);
end $$;

create or replace function mw2_private.hold_native_provider_credits(account uuid, provider text, credits integer) returns boolean language plpgsql set search_path='' as $$
declare updated uuid; begin
  if credits<=0 then raise exception 'invalid amount'; end if;
  update mw2_private.native_provider_budgets
    set held_credits=held_credits+credits,updated_at=now()
    where account_id=account and native_provider_budgets.provider=provider
      and (authorized_credits is null or authorized_credits-spent_credits-held_credits>=credits)
    returning account_id into updated;
  return updated is not null;
end $$;

revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
