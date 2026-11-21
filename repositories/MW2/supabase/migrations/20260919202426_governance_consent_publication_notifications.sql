begin;
-- A new consent receipt starts a new eligibility epoch. Preserve the prior
-- snapshot and propagate exclusions instead of silently reviving old examples.
create or replace function mw2_private.training_consent_changed() returns trigger language plpgsql set search_path='' as $$
begin
 if new.purpose='training' then
  perform mw2_private.invalidate_training_examples(new.account_id,null,case when new.decision='withdrawn' then 'training_consent_withdrawn' else 'training_consent_revision_changed' end);
 end if;
 return new;
end $$;

create table public.product_update_reads (
 account_id uuid not null references public.accounts(id),update_id uuid not null references public.product_updates(id),
 read_at timestamptz not null default now(),primary key(account_id,update_id)
);
alter table public.product_update_reads enable row level security;
revoke all on public.product_update_reads from anon,authenticated;
grant select on public.product_update_reads to authenticated;
create policy own_update_reads on public.product_update_reads for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));
alter table public.notifications alter column event_id drop not null;
alter table public.notifications add column publication_id uuid references mw2_private.governance_publication_evidence(id);
alter table public.notifications add column update_id uuid references public.product_updates(id);
alter table public.notifications drop constraint notifications_kind_check;
alter table public.notifications add constraint notifications_kind_check check(kind in('operation_completed','operation_attention','operation_cancelled','product_update'));
alter table public.notifications add constraint notification_event_identity check(
 (kind='product_update' and operation_id is null and event_id is null and publication_id is not null and update_id is not null)
 or(kind<>'product_update' and operation_id is not null and event_id is not null and publication_id is null and update_id is null)
);
create unique index publication_notification_once on public.notifications(account_id,publication_id) where publication_id is not null;
create function mw2_private.notify_published_update() returns trigger language plpgsql set search_path='' as $$
begin
 if new.update_id is not null then
  insert into public.notifications(account_id,publication_id,update_id,kind,title,detail)
  select a.id,new.id,u.id,'product_update',u.title,'A new product update is available.'
  from public.accounts a cross join public.product_updates u
  where u.id=new.update_id and u.status='published' and u.published_at<=now() and a.status='active'
    and coalesce(a.preferences->'notifications'->>'product_updates','false')='true';
 end if;
 return new;
end $$;
create trigger published_update_notification after insert on mw2_private.governance_publication_evidence for each row execute function mw2_private.notify_published_update();
revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
