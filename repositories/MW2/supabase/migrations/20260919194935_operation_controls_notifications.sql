begin;
alter table public.operations add column cancel_requested_at timestamptz;
create table public.operation_events (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,operation_id uuid not null,
 previous_status text,status text not null,error_code text,created_at timestamptz not null default now(),
 foreign key(account_id,operation_id) references public.operations(account_id,id),unique(account_id,id)
);
create table public.notifications (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,operation_id uuid,
 event_id uuid not null unique,kind text not null check(kind in('operation_completed','operation_attention','operation_cancelled')),
 title text not null,detail text,read_at timestamptz,created_at timestamptz not null default now(),
 foreign key(account_id,operation_id) references public.operations(account_id,id),
 foreign key(account_id,event_id) references public.operation_events(account_id,id)
);
create table public.provider_reconciliation_requests (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,operation_id uuid not null,
 requested_by uuid not null references auth.users(id),note text not null,
 status text not null default 'pending_provider_evidence' check(status in('pending_provider_evidence','recorded_evidence_reconciled')),
 created_at timestamptz not null default now(),resolved_at timestamptz,
 foreign key(account_id,operation_id) references public.operations(account_id,id)
);
create unique index one_pending_provider_reconciliation on public.provider_reconciliation_requests(operation_id) where status='pending_provider_evidence';
create index notification_inbox on public.notifications(account_id,created_at desc);
do $$ declare t text; begin
 foreach t in array array['operation_events','notifications','provider_reconciliation_requests'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
  execute format('create index on public.%I(account_id)',t);
 end loop;
end $$;
create trigger operation_events_immutable before update or delete on public.operation_events for each row execute function mw2_private.reject_mutation();

-- Reconcile only recorded provider usage estimates against the development allowance.
-- This is not Stripe settlement and does not create customer credits or invoices.
create function mw2_private.reconcile_operation_allowance(target_operation uuid) returns jsonb language plpgsql set search_path='' as $$
declare owner_id uuid;reserved mw2_private.provider_reservations;estimated numeric;unknown_count integer;incremental numeric;
begin
 select account_id into owner_id from public.operations where id=target_operation;
 if owner_id is null then raise exception 'operation unavailable';end if;
 perform 1 from public.accounts where id=owner_id for update;
 select * into reserved from mw2_private.provider_reservations where operation_id=target_operation for update;
 if not found then return jsonb_build_object('state','not_applicable');end if;
 select coalesce(sum(estimated_cost_usd),0),count(*) filter(where status in('dispatching','submission_unknown') or(status='completed' and estimated_cost_usd is null))
 into estimated,unknown_count from mw2_private.provider_calls where operation_id=target_operation;
 if unknown_count>0 then return jsonb_build_object('state','awaiting_provider_evidence','pending_calls',unknown_count,'held_usd',reserved.held_usd);end if;
 incremental:=greatest(0,estimated-reserved.accounted_estimate_usd);
 update mw2_private.provider_budgets set held_usd=held_usd-reserved.held_usd,spent_usd=spent_usd+incremental,updated_at=now() where account_id=owner_id;
 update mw2_private.provider_reservations set held_usd=0,accounted_estimate_usd=greatest(accounted_estimate_usd,estimated),updated_at=now() where operation_id=target_operation;
 update mw2_private.jobs set status='cancelled',lease_until=null where operation_id=target_operation and cancelled_at is not null and exists(select 1 from public.operations where id=target_operation and status='cancelled');
 update public.provider_reconciliation_requests set status='recorded_evidence_reconciled',resolved_at=now() where operation_id=target_operation and status='pending_provider_evidence';
 return jsonb_build_object('state','reconciled_estimate','recorded_usage_estimate_usd',estimated,'released_hold_usd',reserved.held_usd);
end $$;

create function mw2_private.record_operation_transition() returns trigger language plpgsql set search_path='' as $$
declare transition_id uuid;notification_kind text;preferences jsonb;prior_status text;
begin
 if tg_op='UPDATE' and old.status=new.status and old.error_code is not distinct from new.error_code then return new;end if;
 if tg_op='UPDATE' then prior_status:=old.status;end if;
 insert into public.operation_events(account_id,operation_id,previous_status,status,error_code) values(new.account_id,new.id,prior_status,new.status,new.error_code) returning id into transition_id;
 if new.status in('succeeded','failed','blocked','cancelled') and exists(select 1 from mw2_private.jobs where operation_id=new.id) then
  select a.preferences->'notifications' into preferences from public.accounts a where a.id=new.account_id;
  notification_kind:=case when new.status='succeeded' then 'operation_completed' when new.status='cancelled' then 'operation_cancelled' else 'operation_attention' end;
  if (new.status='succeeded' and coalesce(preferences->>'production_completed','true')='true') or(new.status<>'succeeded' and coalesce(preferences->>'operation_failed','true')='true') then
   insert into public.notifications(account_id,operation_id,event_id,kind,title,detail) values(new.account_id,new.id,transition_id,notification_kind,new.operation_type,new.error_code);
  end if;
  perform mw2_private.reconcile_operation_allowance(new.id);
 end if;
 return new;
end $$;
create trigger operation_transition_evidence after insert or update of status,error_code on public.operations for each row execute function mw2_private.record_operation_transition();

create function mw2_private.reconcile_late_provider_evidence() returns trigger language plpgsql set search_path='' as $$
begin
 if exists(select 1 from public.operations where id=new.operation_id and status in('succeeded','failed','blocked','cancelled')) then
  perform mw2_private.reconcile_operation_allowance(new.operation_id);
 end if;
 return new;
end $$;
create trigger late_provider_reconciliation after update of status,estimated_cost_usd on mw2_private.provider_calls for each row execute function mw2_private.reconcile_late_provider_evidence();
create or replace function mw2_private.finish_job(job_id uuid,token uuid,output jsonb) returns boolean language plpgsql set search_path='' as $$
declare op uuid;owner_id uuid;
begin
 select account_id into owner_id from mw2_private.jobs where id=job_id;
 perform 1 from public.accounts where id=owner_id and status='active' for update;
 if not found then return false;end if;
 update mw2_private.jobs j set status='succeeded',lease_until=null where j.id=job_id and j.lease_token=token and j.status='running' and j.cancelled_at is null and j.lease_until>clock_timestamp()
  and exists(select 1 from public.operations o where o.id=j.operation_id and o.status not in('cancelled','failed','succeeded','superseded','paused')) returning j.operation_id into op;
 if op is null then return false;end if;
 update public.operations set status='succeeded',result=output,updated_at=now() where id=op;
 return true;
end $$;
revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
