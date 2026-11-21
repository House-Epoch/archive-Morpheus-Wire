begin;
create table public.compositions (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,project_id uuid not null,production_id uuid not null unique,
 revision_id uuid not null default gen_random_uuid(),state jsonb not null check(jsonb_typeof(state)='object'),
 created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id),unique(account_id,production_id,id)
);
create table public.composition_revisions (
 revision_id uuid primary key,account_id uuid not null,production_id uuid not null,composition_id uuid not null,
 state jsonb not null,created_at timestamptz not null default now(),
 foreign key(account_id,production_id,composition_id) references public.compositions(account_id,production_id,id)
);
create trigger immutable_composition_revisions before update or delete on public.composition_revisions for each row execute function mw2_private.reject_mutation();
do $$ declare t text; begin
 foreach t in array array['compositions','composition_revisions'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
 end loop;
end $$;
create index composition_history on public.composition_revisions(account_id,production_id,created_at desc);
commit;
