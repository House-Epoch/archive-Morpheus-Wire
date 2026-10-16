-- Durable, project/owner scoped agent task control plane. No media spending and no autonomous provider dispatch.
begin;
create table if not exists public.mwcp_agent_tasks (
 id uuid primary key default gen_random_uuid(),
 project_id uuid not null,
 owner_user_id uuid not null,
 skill text not null check(skill ~ '^morpheus_[a-z0-9_]{3,80}$'),
 state text not null default 'queued' check(state in ('queued','running','waiting_approval','completed','failed','cancelled')),
 input jsonb not null default '{}'::jsonb check(jsonb_typeof(input)='object'),
 output jsonb not null default '{}'::jsonb check(jsonb_typeof(output)='object'),
 dependency_ids uuid[] not null default '{}',
 progress smallint not null default 0 check(progress between 0 and 100),
 worker_id text,
 lease_until timestamptz,
 attempts int not null default 0 check(attempts between 0 and 20),
 error_code text,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id),
 unique(id,project_id,owner_user_id)
);
create index if not exists mwcp_agent_tasks_project_idx on public.mwcp_agent_tasks(owner_user_id,project_id,created_at desc);
create index if not exists mwcp_agent_tasks_queue_idx on public.mwcp_agent_tasks(state,lease_until,created_at) where state in ('queued','running');
alter table public.mwcp_agent_tasks enable row level security;
revoke all on public.mwcp_agent_tasks from anon,authenticated;
-- All mutations below are authenticated by the same OAuth token hash and resource-scoped owner function as the MCP gateway.
create or replace function public.mwcp_agent_task_gateway(p_hash text,p_resource text,p_action text,p jsonb)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare
 u uuid;
 pid uuid;
 task public.mwcp_agent_tasks;
 tid uuid;
 deps uuid[];
 skill_name text;
 begin
 if p_action not in ('start','read','list','cancel') then raise exception 'unknown_action'; end if;
 u := public.mwcp_owner(p_hash,case when p_action in ('read','list') then 'projects:read' else 'projects:write' end,p_resource);
 pid := (p->>'project_id')::uuid;
 if not exists(select 1 from public.mwcp_projects where id=pid and owner_user_id=u) then raise exception 'not_found'; end if;
 if p_action='start' then
   skill_name:=p->>'skill';
   if skill_name is null or skill_name !~ '^morpheus_[a-z0-9_]{3,80}$' then raise exception 'invalid_request'; end if;
   if jsonb_typeof(p->'input') is distinct from 'object' or pg_catalog.length((p->'input')::text)>131072 then raise exception 'invalid_request'; end if;
   select coalesce(array_agg(value::text::uuid),'{}'::uuid[]) into deps from jsonb_array_elements_text(coalesce(p->'dependency_ids','[]'::jsonb));
   if cardinality(deps)>40 or exists(select 1 from unnest(deps) dep where not exists(
     select 1 from public.mwcp_agent_tasks d where d.id=dep and d.project_id=pid and d.owner_user_id=u)) then raise exception 'invalid_request'; end if;
   insert into public.mwcp_agent_tasks(project_id,owner_user_id,skill,input,dependency_ids)
   values(pid,u,skill_name,p->'input',deps) returning * into task;
 elsif p_action='list' then
   return jsonb_build_object('tasks',coalesce((select jsonb_agg(to_jsonb(x) - 'owner_user_id' order by x.created_at desc)
       from (select * from public.mwcp_agent_tasks where project_id=pid and owner_user_id=u order by created_at desc limit 50) x),'[]'::jsonb));
 else
   tid:=(p->>'task_id')::uuid;
   select * into task from public.mwcp_agent_tasks where id=tid and project_id=pid and owner_user_id=u for update;
   if not found then raise exception 'not_found'; end if;
   if p_action='cancel' and task.state not in ('completed','failed','cancelled') then
     update public.mwcp_agent_tasks set state='cancelled',updated_at=now(),lease_until=null where id=tid returning * into task;
   end if;
 end if;
 return to_jsonb(task)-'owner_user_id';
end $$;
revoke all on function public.mwcp_agent_task_gateway(text,text,text,jsonb) from public,anon,authenticated;
grant execute on function public.mwcp_agent_task_gateway(text,text,text,jsonb) to service_role;
commit;
