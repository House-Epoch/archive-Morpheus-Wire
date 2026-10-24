-- wb10-mw-press: the person-only APPROVE press of ONE prepared provider job (the Studio's Approve on one image card).
-- NOT APPLIED to any database. The test chain applies it (tests/helpers.js MIGRATIONS).
-- Binding: the press carries the frozen manifest_hash the card showed and the version it was shown at. A different hash,
-- another owner, another project, or any state but 'prepared' is refused (REVISION_CONFLICT / not_found); nothing changes.
-- Idempotent: the press id is derived from (owner, project, job, manifest_hash, expected_version), so a retry of the same
-- press answers its recorded result and spends nothing new. Recorded like the wave press: one mwcp_presses row, action
-- 'approve', payload_hash over the binding, result kept. Submits nothing; execute_provider_job still runs the job.
begin;

-- A job may have no workspace (a free-form image); the press row follows it. The check stays: a present workspace is still valid.
alter table public.mwcp_presses alter column workspace_id drop not null;
alter table public.mwcp_presses drop constraint if exists mwcp_presses_workspace_id_check;
alter table public.mwcp_presses add constraint mwcp_presses_workspace_id_check check (workspace_id is null or public.mwcp_valid_id(workspace_id));

create function public.mwcp_execution_press(p_owner text,p jsonb) returns jsonb language plpgsql set search_path=pg_catalog as $$
declare j public.mwcp_execution_jobs; r public.mwcp_presses; pid text:=p->>'project_id'; jid text:=p->>'job_id'; mh text:=p->>'manifest_hash';
 ev integer:=(p->>'expected_version')::integer; pr text; body jsonb;
begin
 if p_owner is null or not public.mwcp_valid_user(p_owner) then raise exception 'unauthorized' using errcode='28000'; end if;
 if not public.mwcp_valid_id(pid) or jid is null or mh is null or mh !~ '^[a-f0-9]{64}$' or ev is null or ev<1 then raise exception 'invalid_request'; end if;
 pr:='press_'||substr(encode(sha256(convert_to(p_owner||'|'||pid||'|'||jid||'|'||mh||'|'||ev::text,'UTF8')),'hex'),1,32);
 -- Owner and project are checked in the lookup: another person's job is not found, never refused by name.
 select * into j from public.mwcp_execution_jobs where job_id=jid and owner_user_id=p_owner and project_id=pid for update;
 if not found then raise exception 'not_found'; end if;
 select * into r from public.mwcp_presses where press_id=pr;
 -- A retry of the same press: its recorded result, nothing new.
 if found and r.result is not null then return r.result; end if;
 if j.manifest_hash is distinct from mh then raise exception 'REVISION_CONFLICT'; end if;
 if j.state='prepared' and j.version=ev then
  update public.mwcp_execution_jobs set state='approved',approved_at=now(),approval_expires_at=now()+interval '15 minutes',
   version=version+1,updated_at=now() where job_id=j.job_id returning * into j;
 elsif not (found and j.state='approved' and j.approval_expires_at>now()) then
  -- Not prepared at this version: a stale card, an already approved job of another press, or a job past its state.
  raise exception 'REVISION_CONFLICT';
 end if;
 -- A press confirmed before but not recorded (a crash between): the approval above stands, only the record is written now.
 body:=public.mwcp_execution_view(j);
 insert into public.mwcp_presses(press_id,owner_user_id,project_id,workspace_id,action,payload_hash,result,completed_at)
  values(pr,p_owner,pid,j.workspace_id,'approve',encode(sha256(convert_to(mh||'|'||j.version::text,'UTF8')),'hex'),body,now())
  on conflict (press_id) do update set result=excluded.result,completed_at=excluded.completed_at;
 return body;
end $$;
revoke all on function public.mwcp_execution_press(text,jsonb) from public,anon,authenticated;
grant execute on function public.mwcp_execution_press(text,jsonb) to service_role;

commit;
