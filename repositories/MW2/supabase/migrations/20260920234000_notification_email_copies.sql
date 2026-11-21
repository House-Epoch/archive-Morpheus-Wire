begin;
alter table public.notifications add column if not exists email_error text;
alter table public.notifications add column if not exists email_provider_id text;

create or replace function mw2_private.enqueue_notification(p_owner uuid, p_kind text, p_title text, p_detail text, p_operation uuid, p_event uuid, p_publication uuid, p_update uuid)
returns void language plpgsql set search_path='' as $$
declare
  prefs jsonb;
  deliver timestamptz;
  key text;
  existing uuid;
  mail_status text;
begin
  select preferences into prefs from public.accounts where id=p_owner;
  if not mw2_private.preference_allows(prefs, p_kind) then return; end if;
  deliver := mw2_private.notification_deliver_at(prefs, clock_timestamp());
  key := p_owner::text||':'||p_kind||':'||date_trunc('hour', deliver)::text;
  mail_status := case when coalesce(prefs->'notifications'->>'email_enabled','false')='true' then 'queued' else 'not_applicable' end;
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
  values(p_owner,p_operation,p_event,p_publication,p_update,p_kind,p_title,p_detail,deliver,key,mail_status);
end $$;

revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
