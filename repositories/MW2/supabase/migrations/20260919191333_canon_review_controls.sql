-- Complete the previously empty, unapplied draft. No inferred correction of story facts.
begin;
alter table public.entities add column identity_status text not null default 'unreviewed'
  check(identity_status in ('established','unresolved','unreviewed'));
alter table public.conflicts add column kind text not null default 'unreviewed'
  check(kind in ('contradiction','uncertainty','unreviewed'));
alter table public.dialogues add column speaker_revision_id uuid;
alter table public.dialogues add column event_revision_id uuid;
alter table public.dialogues add column origin text not null default 'source' check(origin in ('source','authored'));

-- Earlier versions did not record identity certainty or pinned bindings. Preserve
-- their exact previous revisions, and make those lines reviewable candidates.
insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content)
select revision_id,account_id,project_id,'Dialogue',id,to_jsonb(d) from public.dialogues d
on conflict(revision_id) do nothing;
update public.dialogues set candidate=true,revision_id=gen_random_uuid();
insert into mw2_private.canon_revisions(revision_id,account_id,project_id,record_type,record_id,content)
select revision_id,account_id,project_id,'Dialogue',id,to_jsonb(d) from public.dialogues d;

create table public.canon_reviews (
  id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
  record_type text not null check(record_type in ('Entity','Claim','Conflict','Dialogue')),
  record_id uuid not null,previous_revision_id uuid not null,revision_id uuid not null,
  actor_user_id uuid not null references auth.users(id),reason text not null check(length(reason)>0),
  changes jsonb not null,created_at timestamptz not null default now(),
  foreign key(account_id,project_id) references public.projects(account_id,id)
);
create index canon_reviews_record_history on public.canon_reviews(account_id,project_id,record_type,record_id,created_at);
alter table public.canon_reviews enable row level security;
revoke all on public.canon_reviews from anon,authenticated;
grant select on public.canon_reviews to authenticated;
create policy own_account on public.canon_reviews for select to authenticated
  using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));
create trigger canon_reviews_immutable before update or delete on public.canon_reviews
  for each row execute function mw2_private.reject_mutation();

create function mw2_private.validate_dialogue_binding() returns trigger
language plpgsql set search_path='' as $$
begin
  if new.speaker_kind='cast' and not exists(
    select 1 from public.entities e where e.account_id=new.account_id and e.project_id=new.project_id
      and e.id=new.speaker_entity_id and e.entity_kind='cast'
  ) then raise exception 'dialogue speaker must be same-project cast'; end if;
  if new.speaker_kind='cast' and not exists(
    select 1 from public.entities e where e.account_id=new.account_id and e.project_id=new.project_id
      and e.id=new.speaker_entity_id and e.entity_kind='cast' and e.identity_status='established'
  ) then raise exception 'dialogue speaker identity must be established'; end if;
  if not new.candidate then
    if not exists(select 1 from public.events e where e.account_id=new.account_id and e.project_id=new.project_id
      and e.id=new.event_id and e.revision_id=new.event_revision_id)
    then raise exception 'canonical dialogue requires a pinned event revision'; end if;
    if new.speaker_kind='cast' and not exists(
      select 1 from public.entities e where e.account_id=new.account_id and e.project_id=new.project_id
        and e.id=new.speaker_entity_id and e.revision_id=new.speaker_revision_id and e.identity_status='established'
    ) then raise exception 'canonical dialogue requires a pinned established identity'; end if;
  end if;
  if new.speaker_kind<>'cast' and new.speaker_revision_id is not null
  then raise exception 'non-cast dialogue cannot pin a cast revision'; end if;
  return new;
end $$;
revoke all on function mw2_private.validate_dialogue_binding() from public,anon,authenticated;
create trigger dialogue_binding_valid before insert or update on public.dialogues
  for each row execute function mw2_private.validate_dialogue_binding();
commit;
