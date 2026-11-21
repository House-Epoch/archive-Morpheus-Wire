begin;
create table public.project_intents (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null unique,
 revision_id uuid not null default gen_random_uuid(),schema_version text not null default '1.0',
 intent jsonb not null check(jsonb_typeof(intent)='object'),resolved_style_prefix text not null,
 created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 foreign key(account_id,project_id) references public.projects(account_id,id),unique(account_id,project_id,id)
);
create table public.project_intent_revisions (
 revision_id uuid primary key,account_id uuid not null,project_id uuid not null,intent_id uuid not null,
 intent jsonb not null,resolved_style_prefix text not null,impact_manifest jsonb not null,
 actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 foreign key(account_id,project_id,intent_id) references public.project_intents(account_id,project_id,id)
);
create trigger immutable_intent_revisions before update or delete on public.project_intent_revisions for each row execute function mw2_private.reject_mutation();
do $$ declare table_name text; begin
 foreach table_name in array array['project_intents','project_intent_revisions'] loop
  execute format('alter table public.%I enable row level security',table_name);
  execute format('revoke all on public.%I from anon,authenticated',table_name);
  execute format('grant select on public.%I to authenticated',table_name);
  execute format('create policy account_read on public.%I for select to authenticated using (account_id in (select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',table_name);
 end loop;
end $$;
create index project_intent_revision_history on public.project_intent_revisions(account_id,project_id,created_at desc);
commit;
