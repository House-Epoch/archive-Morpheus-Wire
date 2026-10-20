-- Durable invalidation shared by all SDK replicas; no source text or secrets.
create table if not exists public.sa_graph_revisions (
  project_id text primary key references public.sa_projects(id) on delete cascade,
  revision bigint not null default 0,
  updated_at timestamptz not null default now()
);
alter table public.sa_graph_revisions enable row level security;
revoke all on public.sa_graph_revisions from public, anon, authenticated;
grant select, insert, update, delete on public.sa_graph_revisions to service_role;
create or replace function public.sa_bump_graph_revision() returns trigger
language plpgsql security invoker set search_path = '' as $$
declare p text;
begin
  p := case when tg_op = 'DELETE' then old.project_id else new.project_id end;
  if exists (select 1 from public.sa_projects where id = p) then
    insert into public.sa_graph_revisions(project_id,revision) values(p,1)
    on conflict(project_id) do update set revision=public.sa_graph_revisions.revision+1,updated_at=clock_timestamp();
  end if;
  return null;
end;
$$;
revoke all on function public.sa_bump_graph_revision() from public, anon, authenticated;
grant execute on function public.sa_bump_graph_revision() to service_role;
create trigger sa_nodes_graph_revision after insert or update or delete on public.sa_nodes for each row execute function public.sa_bump_graph_revision();
create trigger sa_time_points_graph_revision after insert or update or delete on public.sa_time_points for each row execute function public.sa_bump_graph_revision();
create trigger sa_edges_graph_revision after insert or update or delete on public.sa_edges for each row execute function public.sa_bump_graph_revision();
insert into public.sa_graph_revisions(project_id) select id from public.sa_projects on conflict do nothing;
