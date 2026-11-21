-- agent: Roxy. Lifecycle exclusion, never semantic graph validation.
begin;
alter table public.sa_projects add column if not exists deletion_started_at timestamptz;
create table if not exists public.sa_project_deletions (
  project_id text primary key, owner_id text not null, phase text not null check(phase in ('preparing','cleaning','deleted')),
  created_at timestamptz not null default now()
);
alter table public.sa_project_deletions enable row level security;
revoke all on public.sa_project_deletions from public,anon,authenticated;
grant select,insert,update,delete on public.sa_project_deletions to service_role;
create or replace function public.sa_project_write_guard() returns trigger language plpgsql security invoker set search_path=pg_catalog as $$
declare pid text; started timestamptz;
begin
  pid:=to_jsonb(new)->>coalesce(tg_argv[0],'project_id');
  if pid is null then return new; end if;
  -- The deletion marker UPDATE waits for all accepted writes holding this SHARE lock.
  select deletion_started_at into started from public.sa_projects where id=pid for share;
  if started is not null or exists(select 1 from public.sa_project_deletions where project_id=pid) then
    raise exception 'PROJECT_DELETING' using errcode='55000';
  end if;
  return new;
end $$;
revoke all on function public.sa_project_write_guard() from public,anon,authenticated;
grant execute on function public.sa_project_write_guard() to service_role;
do $$ declare t text; begin
  for t in select table_name from information_schema.columns where table_schema='public' and column_name='project_id'
    and table_name like 'sa\_%' escape '\' and table_name<>'sa_project_deletions' loop
    execute format('create trigger sa_project_write_guard before insert or update on public.%I for each row execute function public.sa_project_write_guard()',t);
  end loop;
end $$;
create trigger sa_project_identity_guard before insert on public.sa_projects for each row execute function public.sa_project_write_guard('id');
commit;
