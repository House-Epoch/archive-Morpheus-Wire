-- EXP016 additive conversation scope candidate. Generated with `supabase migration new`;
-- review artifact only, not applied to a database.
begin;

create table if not exists public.studio_conversations (
  user_id text not null,
  project_id text not null,
  id text not null,
  workspace_id text null,
  title text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint studio_conversations_pk primary key (user_id, project_id, id),
  constraint studio_conversations_id_check check (id = 'conversation_legacy' or id ~ '^conversation_[0-9a-f]{32}$'),
  constraint studio_conversations_workspace_check check (workspace_id is null or workspace_id ~ '^workspace_[a-z0-9_]{1,160}$'),
  constraint studio_conversations_title_check check (length(title) between 1 and 120)
);

alter table public.studio_chat_entries
  add column if not exists conversation_id text;

with existing_scopes as (
  select p.user_id, p.project_id from public.studio_projects as p
  union
  select e.user_id, e.project_id from public.studio_chat_entries as e
)
insert into public.studio_conversations (user_id, project_id, id, workspace_id, title)
select s.user_id, s.project_id, 'conversation_legacy', null, 'Legacy conversation'
  from existing_scopes as s
on conflict (user_id, project_id, id) do nothing;

update public.studio_chat_entries
   set conversation_id = 'conversation_legacy'
 where conversation_id is null;

alter table public.studio_chat_entries
  alter column conversation_id set not null;

alter table public.studio_chat_entries
  add constraint studio_chat_entries_conversation_fk
  foreign key (user_id, project_id, conversation_id)
  references public.studio_conversations (user_id, project_id, id)
  on delete restrict;

create index if not exists studio_conversations_scope_updated_idx
  on public.studio_conversations (user_id, project_id, updated_at desc);
create index if not exists studio_chat_entries_conversation_seq_idx
  on public.studio_chat_entries (user_id, project_id, conversation_id, seq);
create unique index if not exists studio_chat_operation_receipt_key_uidx
  on public.studio_chat_entries (user_id, project_id, (entry ->> 'operation_key'))
  where (entry ->> 'kind') = 'operation_receipt'
    and (entry ->> 'operation_key') is not null;

alter table public.studio_conversations enable row level security;
revoke all on public.studio_conversations from public, anon, authenticated;
grant select, insert, update, delete on public.studio_conversations to service_role;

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
  v_conversation_id text;
begin
  v_conversation_id := p_receipt ->> 'conversation_id';
  if p_receipt is null
    or p_receipt ->> 'actor_id' is distinct from p_actor_id
    or p_receipt ->> 'project_id' is distinct from p_project_id
    or p_receipt ->> 'project' is distinct from p_project_id
    or p_receipt ->> 'operation_key' is distinct from p_operation_key
    or p_receipt ->> 'status' is distinct from 'submitting'
    or v_conversation_id is null
    or not exists (
      select 1 from public.studio_conversations as c
       where c.user_id = p_actor_id and c.project_id = p_project_id and c.id = v_conversation_id
    )
    or p_receipt ->> 'turn_id' is null
    or p_receipt ->> 'action' is null
    or p_receipt ->> 'target_identity' is null
    or p_receipt ->> 'fingerprint' is null
    or p_operation_key is distinct from
      p_project_id || '|' || p_actor_id || '|' || v_conversation_id || '|' ||
      (p_receipt ->> 'turn_id') || '|' || (p_receipt ->> 'action') || '|' || (p_receipt ->> 'target_identity') then
    raise exception 'operation_receipt_scope_invalid' using errcode = '22023';
  end if;

  insert into public.studio_chat_entries (user_id, project_id, conversation_id, entry)
  values (p_actor_id, p_project_id, v_conversation_id, jsonb_build_object(
    'role', 'system', 'kind', 'operation_receipt',
    'operation_key', p_operation_key,
    'actor_id', p_actor_id,
    'project_id', p_project_id,
    'conversation_id', v_conversation_id,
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
    or v_entry -> 'receipt' ->> 'target_identity' is distinct from p_receipt ->> 'target_identity' then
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
  v_conversation_id text;
begin
  v_conversation_id := p_receipt ->> 'conversation_id';
  if p_receipt is null
    or p_receipt ->> 'actor_id' is distinct from p_actor_id
    or p_receipt ->> 'project_id' is distinct from p_project_id
    or p_receipt ->> 'project' is distinct from p_project_id
    or p_receipt ->> 'operation_key' is distinct from p_operation_key
    or v_conversation_id is null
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
    or v_old ->> 'conversation_id' is distinct from p_receipt ->> 'conversation_id'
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

-- Workspace and output metadata is populated only from a host-verified canonical readback.
alter table public.studio_conversations add column if not exists output text;
alter table public.studio_conversations add column if not exists aspect_ratio text;
alter table public.studio_conversations add column if not exists runtime_seconds integer;
-- The style label and scope label the Studio keeps for the title and the 4-pillar check (Story Atom keeps only a media_style node id).
alter table public.studio_conversations add column if not exists media_style text check (media_style is null or length(trim(media_style)) between 1 and 160);
alter table public.studio_conversations add column if not exists scope_label text check (scope_label is null or length(trim(scope_label)) between 1 and 120);
alter table public.studio_conversations
  add constraint studio_conversations_output_check
  check (output is null or length(trim(output)) between 1 and 80);
alter table public.studio_conversations
  add constraint studio_conversations_aspect_check
  check (aspect_ratio is null or aspect_ratio ~ '^[1-9][0-9]{0,3}:[1-9][0-9]{0,3}$');
alter table public.studio_conversations
  add constraint studio_conversations_runtime_check
  check (runtime_seconds is null or runtime_seconds between 1 and 86400);

-- Preserve existing held answers and plans as the legacy conversation before allowing one row per conversation.
alter table public.studio_held_notes add column if not exists conversation_id text;
alter table public.studio_graph_plans add column if not exists conversation_id text;
update public.studio_held_notes set conversation_id = 'conversation_legacy' where conversation_id is null;
update public.studio_graph_plans set conversation_id = 'conversation_legacy' where conversation_id is null;
alter table public.studio_held_notes alter column conversation_id set not null;
alter table public.studio_graph_plans alter column conversation_id set not null;
alter table public.studio_held_notes alter column conversation_id drop default;
alter table public.studio_graph_plans alter column conversation_id drop default;

-- Drop only the previous exact two-column unique/primary keys; the rows remain in place.
do $$
declare
  v_table regclass;
  v_constraint record;
  v_index record;
begin
  foreach v_table in array array['public.studio_held_notes'::regclass, 'public.studio_graph_plans'::regclass] loop
    for v_constraint in
      select c.conname
        from pg_catalog.pg_constraint as c
       where c.conrelid = v_table
         and c.contype in ('p','u')
         and cardinality(c.conkey) = 2
         and (select array_agg(a.attname order by a.attname)
                from unnest(c.conkey) as k(attnum)
                join pg_catalog.pg_attribute as a on a.attrelid = c.conrelid and a.attnum = k.attnum)
             = array['project_id','user_id']::name[]
    loop
      execute format('alter table %s drop constraint %I', v_table, v_constraint.conname);
    end loop;
    for v_index in
      select i.indexrelid::regclass as index_name
        from pg_catalog.pg_index as i
       where i.indrelid = v_table
         and i.indisunique
         and not i.indisprimary
         and i.indnkeyatts = 2
         and (select array_agg(a.attname order by a.attname)
                from unnest(i.indkey) with ordinality as k(attnum, ordinality)
                join pg_catalog.pg_attribute as a on a.attrelid = i.indrelid and a.attnum = k.attnum
               where k.ordinality <= i.indnkeyatts)
             = array['project_id','user_id']::name[]
    loop
      execute format('drop index %s', v_index.index_name);
    end loop;
  end loop;
end;
$$;

create unique index studio_held_notes_conversation_uidx
  on public.studio_held_notes (user_id, project_id, conversation_id);
create unique index studio_graph_plans_conversation_uidx
  on public.studio_graph_plans (user_id, project_id, conversation_id);
alter table public.studio_held_notes
  add constraint studio_held_notes_conversation_fk
  foreign key (user_id, project_id, conversation_id)
  references public.studio_conversations (user_id, project_id, id)
  on delete restrict;
alter table public.studio_graph_plans
  add constraint studio_graph_plans_conversation_fk
  foreign key (user_id, project_id, conversation_id)
  references public.studio_conversations (user_id, project_id, id)
  on delete restrict;

commit;
