create table public.motion_plans (
 revision_id uuid primary key,id uuid not null,account_id uuid not null,project_id uuid not null,production_id uuid not null,
 storyboard_revision_id uuid not null,state jsonb not null,actor_user_id uuid not null references auth.users(id),created_at timestamptz not null default now(),
 foreign key(account_id,project_id,production_id) references public.productions(account_id,project_id,id),
 unique(account_id,production_id,revision_id)
);
create index motion_plans_production on public.motion_plans(account_id,production_id,created_at desc);
create trigger motion_plans_immutable before update or delete on public.motion_plans for each row execute function mw2_private.reject_mutation();
alter table public.motion_plans enable row level security;
revoke all on public.motion_plans from anon,authenticated;
grant select on public.motion_plans to authenticated;
create policy account_read on public.motion_plans for select to authenticated using(account_id in(select id from public.accounts where user_id=(select auth.uid()) and status='active'));
