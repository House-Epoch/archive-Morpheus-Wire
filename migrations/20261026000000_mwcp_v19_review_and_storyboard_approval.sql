-- v0.19 review decisions and storyboard approvals (MEDIA_LOCKED §2 WALK ALL RESULTS and ONE APPROVAL; §7 storyboard
-- review and approval). The wave gateway gains the four actions review.js calls; until now they did not exist, so every
-- review call answered with the store's error and the storyboard gate refused every clip (fail closed).
--   review_record      {project_id, workspace_id, wave_id, redo_wave_id?, decisions:[{item, decision keep|redo, note?}]}
--   review_read        {project_id, workspace_id} -> {decisions:[{item, decision, note, wave_id, redo_wave_id, decided_at}]}
--                      the latest decision per item of the workspace.
--   storyboard_approve {project_id, workspace_id, board, approved} -> {board, approved}
--   storyboard_read    {project_id, workspace_id, board} -> {board, approved} (false when never approved)
-- Nothing is ever deleted: both tables only grow; the latest row of an item (or a board) is its current state.
-- An approval is stored under (workspace_id, board) and read under the same pair (review.js assertStoryboardApproved).
begin;

create table public.mwcp_review_decisions(
 decision_id bigint generated always as identity primary key,
 project_id text not null check (public.mwcp_valid_id(project_id)),
 owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 workspace_id text not null check (public.mwcp_valid_id(workspace_id)),
 wave_id text not null references public.mwcp_waves(wave_id),
 redo_wave_id text references public.mwcp_waves(wave_id),
 -- A frame row's item is board:time_point; any other row's item is its job id (review.js reviewRows).
 item text not null check (length(item) between 1 and 330 and item ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*(:[a-z][a-z0-9]*(_[a-z0-9]+)*)?$'),
 decision text not null check (decision in ('keep','redo')),
 note text check (note is null or length(note)<=2000),
 created_at timestamptz not null default now()
);
create index mwcp_review_decisions_item on public.mwcp_review_decisions(project_id,owner_user_id,workspace_id,item,decision_id desc);

create table public.mwcp_storyboard_approvals(
 approval_id bigint generated always as identity primary key,
 project_id text not null check (public.mwcp_valid_id(project_id)),
 owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 workspace_id text not null check (public.mwcp_valid_id(workspace_id)),
 board text not null check (public.mwcp_valid_id(board)),
 approved boolean not null,
 created_at timestamptz not null default now()
);
create index mwcp_storyboard_approvals_board on public.mwcp_storyboard_approvals(project_id,owner_user_id,workspace_id,board,approval_id desc);

alter table public.mwcp_review_decisions enable row level security;
alter table public.mwcp_storyboard_approvals enable row level security;
revoke all on public.mwcp_review_decisions, public.mwcp_storyboard_approvals from public,anon,authenticated;
grant all on public.mwcp_review_decisions, public.mwcp_storyboard_approvals to service_role;

-- The v17 gateway keeps every wave action it had; the new gateway answers the review actions and hands the rest to it.
alter function public.mwcp_waves_gateway(text,text,jsonb) rename to mwcp_waves_gateway_v17;

create function public.mwcp_waves_gateway(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text:=p->>'project_id'; ws text:=p->>'workspace_id'; n integer; approved boolean;
begin
 if p_action not in ('review_record','review_read','storyboard_approve','storyboard_read') then
  return public.mwcp_waves_gateway_v17(p_owner,p_action,p);
 end if;
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 if not public.mwcp_valid_id(pid) or not public.mwcp_valid_id(ws) then raise exception 'invalid_request'; end if;
 if p_action='review_record' then
  if jsonb_typeof(p->'decisions') is distinct from 'array' or jsonb_array_length(p->'decisions') not between 1 and 500
   or octet_length((p->'decisions')::text)>262144 then raise exception 'invalid_request'; end if;
  -- The reviewed wave (and its redo wave, when there is one) belong to this person, project and workspace.
  if not exists(select 1 from public.mwcp_waves where wave_id=p->>'wave_id' and project_id=pid and owner_user_id=u and workspace_id=ws)
   then raise exception 'not_found'; end if;
  if p->>'redo_wave_id' is not null and not exists(select 1 from public.mwcp_waves where wave_id=p->>'redo_wave_id' and project_id=pid and owner_user_id=u and workspace_id=ws)
   then raise exception 'not_found'; end if;
  insert into public.mwcp_review_decisions(project_id,owner_user_id,workspace_id,wave_id,redo_wave_id,item,decision,note)
   select pid,u,ws,p->>'wave_id',p->>'redo_wave_id',x->>'item',x->>'decision',nullif(x->>'note','')
   from jsonb_array_elements(p->'decisions') with ordinality as d(x,i) order by i;
  get diagnostics n=row_count;
  return jsonb_build_object('project_id',pid,'workspace_id',ws,'wave_id',p->>'wave_id','recorded',n);
 elsif p_action='review_read' then
  return jsonb_build_object('project_id',pid,'workspace_id',ws,'decisions',(select coalesce(jsonb_agg(jsonb_build_object(
    'item',r.item,'decision',r.decision,'note',r.note,'wave_id',r.wave_id,'redo_wave_id',r.redo_wave_id,'decided_at',r.created_at) order by r.item),'[]')
   from (select distinct on (item) * from public.mwcp_review_decisions
    where project_id=pid and owner_user_id=u and workspace_id=ws order by item,decision_id desc) r));
 end if;
 if not public.mwcp_valid_id(p->>'board') then raise exception 'invalid_request'; end if;
 if p_action='storyboard_approve' then
  if jsonb_typeof(p->'approved') is distinct from 'boolean' then raise exception 'invalid_request'; end if;
  insert into public.mwcp_storyboard_approvals(project_id,owner_user_id,workspace_id,board,approved)
   values(pid,u,ws,p->>'board',(p->>'approved')::boolean);
  return jsonb_build_object('project_id',pid,'workspace_id',ws,'board',p->>'board','approved',(p->>'approved')::boolean);
 end if;
 select a.approved into approved from public.mwcp_storyboard_approvals a
  where a.project_id=pid and a.owner_user_id=u and a.workspace_id=ws and a.board=p->>'board' order by a.approval_id desc limit 1;
 return jsonb_build_object('project_id',pid,'workspace_id',ws,'board',p->>'board','approved',coalesce(approved,false));
end $$;

-- The acceptance reset clears the new tables with the rest of the test project (before the waves they reference).
alter function public.mwcp_reset_project(text,text,boolean) rename to mwcp_reset_project_v17;
create function public.mwcp_reset_project(p_project text,p_owner text,p_dry_run boolean) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
declare result jsonb;
begin
 result:=public.mwcp_reset_project_v17(p_project,p_owner,true);
 result:=jsonb_set(result,'{counts,review_decisions}',to_jsonb((select count(*) from public.mwcp_review_decisions where project_id=p_project and (p_owner is null or owner_user_id=p_owner))));
 result:=jsonb_set(result,'{counts,storyboard_approvals}',to_jsonb((select count(*) from public.mwcp_storyboard_approvals where project_id=p_project and (p_owner is null or owner_user_id=p_owner))));
 if not coalesce(p_dry_run,true) then
  delete from public.mwcp_review_decisions where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_storyboard_approvals where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  perform public.mwcp_reset_project_v17(p_project,p_owner,false);
  result:=jsonb_set(result,'{dry_run}','false');
 end if;
 return result;
end $$;

do $$
declare f regprocedure;
begin
 for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname like 'mwcp\_%' loop
  execute format('revoke all on function %s from public,anon,authenticated',f);
  execute format('grant execute on function %s to service_role',f);
 end loop;
end $$;
commit;
