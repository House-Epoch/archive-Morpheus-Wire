begin;
create table public.comic_page_plans (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,production_id uuid not null,
 storyboard_revision_id uuid not null,style_revision_id uuid not null,input jsonb not null,input_manifest jsonb not null,prompt text not null,request_hash text not null,pricing_evidence jsonb not null,
 status text not null default 'proposed' check(status in ('proposed','approved','cancelled')),actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),approved_at timestamptz,
 foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id),unique(account_id,production_id,id)
);
create table public.comic_pages (
 id uuid primary key,revision_id uuid not null unique,account_id uuid not null,project_id uuid not null,production_id uuid not null,plan_id uuid not null,
 artifact_id uuid not null,artifact_revision_id uuid not null,validation jsonb not null,operation_id uuid not null unique references public.operations(id),created_at timestamptz not null default now(),
 foreign key(account_id,production_id,plan_id) references public.comic_page_plans(account_id,production_id,id),
 foreign key(account_id,project_id,artifact_id) references public.media_artifacts(account_id,project_id,id),unique(account_id,production_id,id),unique(account_id,production_id,id,revision_id)
);
create table public.comic_layouts (
 revision_id uuid primary key,account_id uuid not null,production_id uuid not null,page_id uuid not null,page_revision_id uuid not null,state jsonb not null,
 actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 foreign key(account_id,production_id,page_id,page_revision_id) references public.comic_pages(account_id,production_id,id,revision_id)
);
create table public.comic_editions (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,production_id uuid not null unique,state jsonb not null,updated_at timestamptz not null default now(),
 foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id)
);
create table mw2_private.comic_edition_revisions (
 revision_id uuid primary key,record_id uuid not null,account_id uuid not null,project_id uuid not null,production_id uuid not null,state jsonb not null,created_at timestamptz not null default now(),
 foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id)
);
alter table mw2_private.comic_edition_revisions enable row level security;
create trigger comic_edition_revisions_immutable before update or delete on mw2_private.comic_edition_revisions for each row execute function mw2_private.reject_mutation();
create trigger comic_pages_immutable before update or delete on public.comic_pages for each row execute function mw2_private.reject_mutation();
create trigger comic_layouts_immutable before update or delete on public.comic_layouts for each row execute function mw2_private.reject_mutation();
do $$ declare table_name text;begin foreach table_name in array array['comic_page_plans','comic_pages','comic_layouts','comic_editions'] loop
 execute format('alter table public.%I enable row level security',table_name);
 execute format('revoke all on public.%I from anon,authenticated',table_name);
 execute format('grant select on public.%I to authenticated',table_name);
 execute format('create policy account_read on public.%I for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status=''active''))',table_name);
 execute format('create index on public.%I(account_id,production_id)',table_name);
end loop;end $$;
commit;
