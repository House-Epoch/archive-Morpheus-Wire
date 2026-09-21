-- Additive account surfaces. No sample data, legal policy, roles or credits are seeded.
begin;
alter table public.accounts add column revision_id uuid not null default gen_random_uuid();
alter table public.accounts add column preferences jsonb not null default '{"locale":"en","timezone":"UTC","notifications":{"production_completed":true,"operation_failed":true,"product_updates":false}}';
alter table public.accounts add column updated_at timestamptz not null default now();
create table public.account_roles (
 account_id uuid not null references public.accounts(id),
 role text not null check(role in('member','beta','promoter','it','admin','super_admin')),
 granted_at timestamptz not null default now(),granted_by uuid references auth.users(id),
 primary key(account_id,role)
);
create table public.legal_documents (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),
 kind text not null check(kind in('terms','privacy','training','diagnostics','marketing','beta')),
 title text not null check(length(title) between 1 and 200),version text not null,
 body text not null check(length(body)>0),content_hash text not null check(content_hash~'^[a-f0-9]{64}$'),
 required boolean not null default false,status text not null default 'draft' check(status in('draft','published','retired')),
 effective_at timestamptz not null,created_at timestamptz not null default now(),
 check(not required or kind in('terms','privacy')),unique(kind,version)
);
create table public.legal_acceptances (
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),
 document_id uuid not null references public.legal_documents(id),content_hash text not null,
 actor_user_id uuid not null references auth.users(id),request_id uuid not null,accepted_at timestamptz not null default now(),
 unique(account_id,document_id)
);
create table public.consent_events (
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),
 purpose text not null check(purpose in('training','diagnostics','marketing')),
 decision text not null check(decision in('granted','withdrawn')),document_id uuid references public.legal_documents(id),
 actor_user_id uuid not null references auth.users(id),request_id uuid not null,created_at timestamptz not null default now(),
 check(decision='withdrawn' or document_id is not null)
);
create table public.library_resources (
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),
 revision_id uuid not null default gen_random_uuid(),entity_kind text not null check(entity_kind in('cast','location','prop','vehicle','animal','other')),
 display_name text not null,descriptive_fields jsonb not null check(jsonb_typeof(descriptive_fields)='object'),
 rights_note text not null check(length(rights_note)>0),source_project_id uuid not null,source_entity_id uuid not null,source_revision_id uuid not null,
 created_at timestamptz not null default now(),unique(account_id,id),unique(account_id,id,revision_id),
 foreign key(account_id,source_project_id,source_entity_id) references public.entities(account_id,project_id,id)
);
alter table public.entities alter column knowledge_run_id drop not null;
alter table public.entities add column library_resource_id uuid;
alter table public.entities add column library_revision_id uuid;
alter table public.entities add constraint entity_origin_required check(
 (knowledge_run_id is not null and library_resource_id is null and library_revision_id is null) or
 (knowledge_run_id is null and library_resource_id is not null and library_revision_id is not null));
alter table public.entities add constraint entity_library_origin foreign key(account_id,library_resource_id,library_revision_id)
 references public.library_resources(account_id,id,revision_id);
create table public.library_imports (
 id uuid primary key default gen_random_uuid(),account_id uuid not null,resource_id uuid not null,resource_revision_id uuid not null,
 project_id uuid not null,entity_id uuid not null,selected_fields text[] not null,
 created_at timestamptz not null default now(),
 foreign key(account_id,resource_id,resource_revision_id) references public.library_resources(account_id,id,revision_id),
 foreign key(account_id,project_id,entity_id) references public.entities(account_id,project_id,id)
);
create table public.deletion_requests (
 id uuid primary key default gen_random_uuid(),account_id uuid not null references public.accounts(id),project_id uuid not null,
 actor_user_id uuid not null references auth.users(id),request_id uuid not null,
 manifest jsonb not null,status text not null default 'pending_retention_review' check(status in('pending_retention_review','approved','completed','cancelled')),
 requested_at timestamptz not null default now(),foreign key(account_id,project_id) references public.projects(account_id,id)
);
create unique index one_active_deletion_request on public.deletion_requests(project_id) where status in('pending_retention_review','approved');
create table public.product_updates (
 id uuid primary key default gen_random_uuid(),title text not null,body text not null,
 status text not null default 'draft' check(status in('draft','published','retired')),
 published_at timestamptz,created_at timestamptz not null default now(),check(status<>'published' or published_at is not null)
);
do $$ declare t text; begin
 foreach t in array array['account_roles','legal_acceptances','consent_events','library_resources','library_imports','deletion_requests'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
  execute format('create policy own_account on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',t);
  execute format('create index on public.%I(account_id)',t);
 end loop;
 foreach t in array array['legal_documents','product_updates'] loop
  execute format('alter table public.%I enable row level security',t);
  execute format('revoke all on public.%I from anon,authenticated',t);
  execute format('grant select on public.%I to authenticated',t);
 end loop;
 foreach t in array array['legal_acceptances','consent_events','library_resources','library_imports'] loop
  execute format('create trigger immutable_evidence before update or delete on public.%I for each row execute function mw2_private.reject_mutation()',t);
 end loop;
end $$;
create policy published_documents on public.legal_documents for select to authenticated using(status='published' and effective_at<=now() and exists(select 1 from public.accounts where user_id=(select auth.uid()) and status='active'));
create policy published_updates on public.product_updates for select to authenticated using(status='published' and published_at<=now() and exists(select 1 from public.accounts where user_id=(select auth.uid()) and status='active'));
create function mw2_private.protect_published_legal() returns trigger language plpgsql set search_path='' as $$
begin
 if old.status in('published','retired') and (tg_op='DELETE' or new.body<>old.body or new.title<>old.title or new.revision_id<>old.revision_id or new.content_hash<>old.content_hash or new.version<>old.version or new.kind<>old.kind or new.required<>old.required or new.effective_at<>old.effective_at or new.status='draft') then
  raise exception 'published legal evidence is immutable; publish a new version';
 end if;
 if tg_op='DELETE' then return old; end if;
 return new;
end $$;
create trigger published_legal_immutable before update or delete on public.legal_documents for each row execute function mw2_private.protect_published_legal();
revoke all on all functions in schema mw2_private from public,anon,authenticated;
commit;
