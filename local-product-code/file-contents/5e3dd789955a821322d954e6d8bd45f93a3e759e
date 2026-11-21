-- agent: Roxy. A deleting graph no longer needs revision notifications.
create or replace function public.sa_bump_graph_revision() returns trigger language plpgsql set search_path='' as $$
declare p text;
begin
  p := case when tg_op='DELETE' then old.project_id else new.project_id end;
  if tg_op='DELETE' and exists(select 1 from public.sa_project_deletions where project_id=p) then return null; end if;
  if exists(select 1 from public.sa_projects where id=p) then
    insert into public.sa_graph_revisions(project_id,revision) values(p,1)
    on conflict(project_id) do update set revision=public.sa_graph_revisions.revision+1,updated_at=clock_timestamp();
  end if;
  return null;
end;
$$;
