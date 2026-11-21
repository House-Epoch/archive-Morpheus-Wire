begin;
alter table public.product_updates add column if not exists scheduled_at timestamptz;
alter table mw2_private.provider_reservations add column if not exists execution_multiplier numeric not null default 1 check(execution_multiplier>0 and execution_multiplier<=4);

alter table public.notifications add column if not exists deliver_at timestamptz not null default now();
alter table public.notifications add column if not exists batch_key text;
alter table public.notifications add column if not exists email_status text not null default 'not_applicable'
  check(email_status in('not_applicable','unavailable','queued','sent','failed'));
alter table public.notifications add column if not exists publication_id uuid;
alter table public.notifications add column if not exists update_id uuid;

alter table public.notifications drop constraint if exists notifications_kind_check;
alter table public.notifications add constraint notifications_kind_check check(kind in(
  'operation_completed','operation_attention','operation_cancelled','product_update',
  'approval_requested','change_propagation','budget_threshold'
));
alter table public.notifications drop constraint if exists notification_event_identity;
alter table public.notifications add constraint notification_event_identity check(
  (kind in('operation_completed','operation_attention','operation_cancelled') and operation_id is not null and event_id is not null and publication_id is null and update_id is null)
  or(kind='product_update' and operation_id is null and event_id is null and publication_id is not null and update_id is not null)
  or(kind in('approval_requested','change_propagation','budget_threshold') and operation_id is null and event_id is null and publication_id is null and update_id is null)
);

create or replace function mw2_private.notification_deliver_at(prefs jsonb, at timestamptz)
returns timestamptz language plpgsql set search_path='' as $$
declare
  n jsonb := coalesce(prefs->'notifications','{}'::jsonb);
  tz text := coalesce(nullif(prefs->>'timezone',''),'UTC');
  local_ts timestamp;
  start_m int := 22*60;
  end_m int := 8*60;
  cur_m int;
  quiet boolean := coalesce(n->'quiet_hours'->>'enabled','false')='true';
  batch text := coalesce(n->>'batching','immediate');
  deliver timestamptz := at;
  parts text[];
begin
  begin
    local_ts := timezone(tz, at);
  exception when others then
    tz := 'UTC'; local_ts := timezone('UTC', at);
  end;
  if quiet then
    parts := regexp_split_to_array(coalesce(n->'quiet_hours'->>'start','22:00'), ':');
    start_m := (parts[1]::int)*60 + coalesce(parts[2],'0')::int;
    parts := regexp_split_to_array(coalesce(n->'quiet_hours'->>'end','08:00'), ':');
    end_m := (parts[1]::int)*60 + coalesce(parts[2],'0')::int;
    cur_m := extract(hour from local_ts)::int*60 + extract(minute from local_ts)::int;
    if (start_m <= end_m and cur_m >= start_m and cur_m < end_m) or (start_m > end_m and (cur_m >= start_m or cur_m < end_m)) then
      deliver := timezone(tz, date_trunc('day', local_ts) + make_interval(mins => end_m));
      if deliver <= at then deliver := deliver + interval '1 day'; end if;
    end if;
  end if;
  if batch='hourly' then
    deliver := date_trunc('hour', deliver) + interval '1 hour';
  elsif batch='daily' then
    deliver := timezone(tz, date_trunc('day', timezone(tz, deliver)) + interval '8 hours');
    if deliver <= at then deliver := deliver + interval '1 day'; end if;
  end if;
  return deliver;
end $$;

create or replace function mw2_private.preference_allows(prefs jsonb, kind text)
returns boolean language plpgsql set search_path='' as $$
declare n jsonb := coalesce(prefs->'notifications','{}'::jsonb);
begin
  if kind='operation_completed' then return coalesce(n->>'production_completed','true')='true'; end if;
  if kind in('operation_attention','operation_cancelled') then return coalesce(n->>'operation_failed','true')='true'; end if;
  if kind='product_update' then return coalesce(n->>'product_updates','false')='true'; end if;
  if kind='approval_requested' then return coalesce(n->>'approvals_requested','true')='true'; end if;
  if kind='change_propagation' then return coalesce(n->>'change_propagation_done','true')='true'; end if;
  if kind='budget_threshold' then return coalesce(n->>'budget_thresholds','true')='true'; end if;
  return false;
end $$;

create or replace function mw2_private.enqueue_notification(p_owner uuid, p_kind text, p_title text, p_detail text, p_operation uuid, p_event uuid, p_publication uuid, p_update uuid)
returns void language plpgsql set search_path='' as $$
declare
  prefs jsonb;
  deliver timestamptz;
  key text;
  existing uuid;
begin
  select preferences into prefs from public.accounts where id=p_owner;
  if not mw2_private.preference_allows(prefs, p_kind) then return; end if;
  deliver := mw2_private.notification_deliver_at(prefs, clock_timestamp());
  key := p_owner::text||':'||p_kind||':'||date_trunc('hour', deliver)::text;
  if coalesce(prefs->'notifications'->>'batching','immediate')<>'immediate' then
    select n.id into existing from public.notifications n
      where n.account_id=p_owner and n.kind=p_kind and n.batch_key=key and n.read_at is null
      limit 1;
    if existing is not null then
      update public.notifications set detail=left(coalesce(notifications.detail,'')||chr(10)||coalesce(p_detail,''),2000), deliver_at=least(deliver_at,deliver)
        where id=existing;
      return;
    end if;
  else
    key := null;
  end if;
  insert into public.notifications(account_id,operation_id,event_id,publication_id,update_id,kind,title,detail,deliver_at,batch_key,email_status)
  values(p_owner,p_operation,p_event,p_publication,p_update,p_kind,p_title,p_detail,deliver,key,'unavailable');
end $$;

create or replace function mw2_private.record_operation_transition() returns trigger language plpgsql set search_path='' as $$
declare transition_id uuid; notification_kind text; prior_status text;
begin
 if tg_op='UPDATE' and old.status=new.status and old.error_code is not distinct from new.error_code then return new;end if;
 if tg_op='UPDATE' then prior_status:=old.status;end if;
 insert into public.operation_events(account_id,operation_id,previous_status,status,error_code) values(new.account_id,new.id,prior_status,new.status,new.error_code) returning id into transition_id;
 if new.status in('succeeded','failed','blocked','cancelled') and exists(select 1 from mw2_private.jobs where operation_id=new.id) then
  notification_kind:=case when new.status='succeeded' then 'operation_completed' when new.status='cancelled' then 'operation_cancelled' else 'operation_attention' end;
  perform mw2_private.enqueue_notification(new.account_id,notification_kind,new.operation_type,new.error_code,new.id,transition_id,null,null);
  perform mw2_private.reconcile_operation_allowance(new.id);
 end if;
 return new;
end $$;

create or replace function mw2_private.notify_published_update() returns trigger language plpgsql set search_path='' as $$
declare u public.product_updates; a public.accounts;
begin
 if new.update_id is null then return new; end if;
 select * into u from public.product_updates where id=new.update_id and status='published' and published_at<=now();
 if not found then return new; end if;
 for a in select * from public.accounts where status='active' loop
  if mw2_private.preference_allows(a.preferences,'product_update') then
   perform mw2_private.enqueue_notification(a.id,'product_update',u.title,'A new product update is available.',null,null,new.id,u.id);
  end if;
 end loop;
 return new;
end $$;

create or replace function mw2_private.notify_approval_requested() returns trigger language plpgsql set search_path='' as $$
begin
 if new.status='proposed' and (tg_op='INSERT' or old.status is distinct from 'proposed') then
  perform mw2_private.enqueue_notification(new.account_id,'approval_requested','Approval requested','An Astra edit is waiting for your decision.',null,null,null,null);
 end if;
 return new;
end $$;
create or replace function mw2_private.notify_change_propagation() returns trigger language plpgsql set search_path='' as $$
begin
 if new.status='applied' and (tg_op='INSERT' or old.status is distinct from new.status) then
  perform mw2_private.enqueue_notification(new.account_id,'change_propagation','Change applied','An approved edit finished propagating through this story.',null,null,null,null);
 end if;
 return new;
end $$;
do $$ begin
 if to_regclass('public.bible_edit_proposals') is not null then
  execute 'drop trigger if exists bible_edit_approval_requested on public.bible_edit_proposals';
  execute 'create trigger bible_edit_approval_requested after insert or update of status on public.bible_edit_proposals for each row execute function mw2_private.notify_approval_requested()';
  execute 'drop trigger if exists bible_edit_change_propagation on public.bible_edit_proposals';
  execute 'create trigger bible_edit_change_propagation after insert or update of status on public.bible_edit_proposals for each row execute function mw2_private.notify_change_propagation()';
 end if;
end $$;

create or replace function mw2_private.notify_budget_threshold() returns trigger language plpgsql set search_path='' as $$
declare used numeric;
begin
 if new.authorized_usd<=0 then return new; end if;
 used := (new.spent_usd+new.held_usd)/new.authorized_usd;
 if used>=0.8 and (tg_op='INSERT' or (old.spent_usd+old.held_usd)/nullif(old.authorized_usd,0) < 0.8) then
  perform mw2_private.enqueue_notification(new.account_id,'budget_threshold','Budget threshold','Provider spend has reached 80% of the authorized allowance.',null,null,null,null);
 end if;
 return new;
end $$;
drop trigger if exists provider_budget_threshold on mw2_private.provider_budgets;
create trigger provider_budget_threshold after insert or update of spent_usd,held_usd,authorized_usd on mw2_private.provider_budgets for each row execute function mw2_private.notify_budget_threshold();

create or replace function mw2_private.reconcile_operation_allowance(target_operation uuid) returns jsonb language plpgsql set search_path='' as $$
declare owner_id uuid;reserved mw2_private.provider_reservations;estimated numeric;unknown_count integer;incremental numeric;customer numeric;
begin
 select account_id into owner_id from public.operations where id=target_operation;
 if owner_id is null then raise exception 'operation unavailable';end if;
 perform 1 from public.accounts where id=owner_id for update;
 select * into reserved from mw2_private.provider_reservations where operation_id=target_operation for update;
 if not found then return jsonb_build_object('state','not_applicable');end if;
 select coalesce(sum(estimated_cost_usd),0),count(*) filter(where status in('dispatching','submission_unknown') or(status='completed' and estimated_cost_usd is null))
 into estimated,unknown_count from mw2_private.provider_calls where operation_id=target_operation;
 if unknown_count>0 then return jsonb_build_object('state','awaiting_provider_evidence','pending_calls',unknown_count,'held_usd',reserved.held_usd);end if;
 customer:=estimated*coalesce(reserved.execution_multiplier,1);
 incremental:=greatest(0,customer-reserved.accounted_estimate_usd);
 update mw2_private.provider_budgets set held_usd=held_usd-reserved.held_usd,spent_usd=spent_usd+incremental,updated_at=now() where account_id=owner_id;
 update mw2_private.provider_reservations set held_usd=0,accounted_estimate_usd=greatest(accounted_estimate_usd,customer),updated_at=now() where operation_id=target_operation;
 update mw2_private.jobs set status='cancelled',lease_until=null where operation_id=target_operation and cancelled_at is not null and exists(select 1 from public.operations where id=target_operation and status='cancelled');
 update public.provider_reconciliation_requests set status='recorded_evidence_reconciled',resolved_at=now() where operation_id=target_operation and status='pending_provider_evidence';
 return jsonb_build_object('state','reconciled_estimate','recorded_usage_estimate_usd',estimated,'customer_usd',customer,'released_hold_usd',reserved.held_usd);
end $$;

create or replace function mw2_private.publish_due_product_updates() returns integer language plpgsql set search_path='' as $$
declare n int := 0; rec record; actor uuid;
begin
 select id into actor from auth.users order by id limit 1;
 for rec in select id from public.product_updates where status='draft' and scheduled_at is not null and scheduled_at<=clock_timestamp() loop
  update public.product_updates set status='published', published_at=clock_timestamp() where id=rec.id;
  if actor is not null then
   insert into mw2_private.governance_publication_evidence(update_id,actor_user_id,review_basis,request_id)
    values(rec.id, actor, 'scheduled_publish', gen_random_uuid());
  end if;
  n := n+1;
 end loop;
 return n;
end $$;

revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
