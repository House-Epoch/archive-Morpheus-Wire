-- Worker-only execution operations, service-role only.
begin;
create or replace function public.mwcp_agent_task_claim(p_worker text, p_lease_seconds integer default 120)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare task public.mwcp_agent_tasks;
begin
 if length(p_worker) not between 8 and 120 or p_lease_seconds not between 30 and 3600 then raise exception 'invalid_request'; end if;
 select * into task from public.mwcp_agent_tasks t
 where (t.state='queued' or (t.state='running' and t.lease_until<now()))
   and t.attempts<20 and not exists (
    select 1 from unnest(t.dependency_ids) d
    left join public.mwcp_agent_tasks predecessor on predecessor.id=d and predecessor.project_id=t.project_id and predecessor.owner_user_id=t.owner_user_id
    where predecessor.state is distinct from 'completed')
 order by t.created_at for update skip locked limit 1;
 if not found then return '{}'::jsonb; end if;
 update public.mwcp_agent_tasks set state='running',worker_id=p_worker,lease_until=now()+make_interval(secs=>p_lease_seconds),
   attempts=attempts+1,updated_at=now()
 where id=task.id returning * into task;
 return to_jsonb(task);
end $$;
create or replace function public.mwcp_agent_task_report(p_worker text,p_task uuid,p_state text,p_progress integer,p_output jsonb default '{}'::jsonb,p_error text default null)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare task public.mwcp_agent_tasks;
begin
 if p_state not in ('running','waiting_approval','completed','failed') or p_progress not between 0 and 100
 or jsonb_typeof(p_output) is distinct from 'object' or length(p_output::text)>131072 then raise exception 'invalid_request'; end if;
 select * into task from public.mwcp_agent_tasks where id=p_task and worker_id=p_worker and state='running' and lease_until>=now() for update;
 if not found then raise exception 'task_lease_lost'; end if;
 update public.mwcp_agent_tasks set state=p_state,progress=p_progress,output=p_output,error_code=left(p_error,100),
 lease_until=case when p_state='running' then now()+interval '120 seconds' else null end,updated_at=now()
 where id=p_task returning * into task;
 return to_jsonb(task);
end $$;
revoke all on function public.mwcp_agent_task_claim(text,integer) from public,anon,authenticated;
revoke all on function public.mwcp_agent_task_report(text,uuid,text,integer,jsonb,text) from public,anon,authenticated;
grant execute on function public.mwcp_agent_task_claim(text,integer) to service_role;
grant execute on function public.mwcp_agent_task_report(text,uuid,text,integer,jsonb,text) to service_role;
commit;
