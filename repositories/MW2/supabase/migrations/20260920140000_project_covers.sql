-- Story covers for the shelf: generated from the approved Bible or uploaded by the owner. The latest row is current.
-- Additive.
begin;
create table public.project_covers (
 id uuid primary key default gen_random_uuid(),revision_id uuid not null default gen_random_uuid(),account_id uuid not null,project_id uuid not null,
 artifact_id uuid not null,artifact_revision_id uuid not null,
 source text not null check(source in ('generated','uploaded')),
 bible_approval_id uuid references public.bible_approvals(id),style_revision_id uuid,prompt text,
 operation_id uuid references public.operations(id),actor_user_id uuid not null references auth.users(id),
 created_at timestamptz not null default now(),
 unique(account_id,id),
 foreign key(account_id,project_id) references public.projects(account_id,id),
 foreign key(account_id,artifact_id) references public.media_artifacts(account_id,id)
);
create index project_covers_current on public.project_covers(account_id,project_id,created_at desc);
alter table public.project_covers enable row level security;
revoke all on public.project_covers from anon,authenticated;
grant select on public.project_covers to authenticated;
create policy own_account on public.project_covers for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));
create trigger immutable_project_covers before update or delete on public.project_covers for each row execute function mw2_private.reject_mutation();
commit;
