-- v0.17 shared press contract (job MW-3; Astra 2026-10-19 critical 1, warning 3). A paid action (APPROVE, a frame
-- regenerate, a REBASE choice) is approved only by a person's widget press. Story Atom mints a one-time press token
-- (press_<32 hex>, bound to {user_id, project_id, workspace_id, action, payload_hash}, single use, 10 minutes) and hands
-- it over with the action; Morpheus Wire proceeds only on Story Atom's {valid:true} from POST /internal/verify_press.
--   mwcp_presses: the presses Story Atom confirmed here, with the binding they were confirmed for and what they did. A retry
--   of the same press (same binding) answers from this record and spends nothing new; any other use of it is refused.
--   editor_rebuild: the rebuild wave's idempotency key is derived here, never taken from the caller:
--   rebase_<sha256(project_id, workspace_id, choices, base_version, stale_set)>. The same press retried is the same wave;
--   a new edit (a new base version or a changed stale set) is a new wave, never an idempotency_conflict with the old one.
begin;

create table public.mwcp_presses(
 press_id text primary key check (press_id ~ '^press_[0-9a-f]{32}$'),
 owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 project_id text not null check (public.mwcp_valid_id(project_id)),
 workspace_id text not null check (public.mwcp_valid_id(workspace_id)),
 action text not null check (action in ('approve','frame_regenerate','rebase')),
 payload_hash text not null check (payload_hash ~ '^[0-9a-f]{64}$'),
 result jsonb check (result is null or octet_length(result::text)<=1048576),
 verified_at timestamptz not null default now(),
 completed_at timestamptz
);
create index mwcp_presses_project on public.mwcp_presses(project_id,owner_user_id);
alter table public.mwcp_presses enable row level security;
revoke all on public.mwcp_presses from public,anon,authenticated;
grant all on public.mwcp_presses to service_role;

-- read: the recorded press (or null). record: after Story Atom's {valid:true}; a second record of the same press keeps the
-- first. result: what the press did, so a retry answers the same.
create function public.mwcp_press_gateway(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare r public.mwcp_presses;
begin
 if p_owner is null or not public.mwcp_valid_user(p_owner) then raise exception 'unauthorized' using errcode='28000'; end if;
 if coalesce(p->>'press_id','') !~ '^press_[0-9a-f]{32}$' then raise exception 'invalid_request'; end if;
 if p_action='read' then
  select * into r from public.mwcp_presses where press_id=p->>'press_id';
  if not found then return null; end if;
  return to_jsonb(r);
 elsif p_action='record' then
  insert into public.mwcp_presses(press_id,owner_user_id,project_id,workspace_id,action,payload_hash)
   values(p->>'press_id',p_owner,p->>'project_id',p->>'workspace_id',p->>'action',p->>'payload_hash') on conflict (press_id) do nothing;
  select * into r from public.mwcp_presses where press_id=p->>'press_id';
  return to_jsonb(r);
 elsif p_action='result' then
  update public.mwcp_presses set result=p->'result',completed_at=now() where press_id=p->>'press_id' and owner_user_id=p_owner returning * into r;
  if not found then raise exception 'not_found'; end if;
  return to_jsonb(r);
 end if;
 raise exception 'unknown_action';
end $$;

create or replace function public.mwcp_waves_gateway(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text; w public.mwcp_waves; est numeric;
begin
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 pid:=p->>'project_id';
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 if p_action in ('request','editor_rebuild') then
  -- The REBASE press's decision key: from what was decided, on which base, for which stale set (never the caller's key).
  if p_action='editor_rebuild' then
   if jsonb_typeof(p->'choices') is distinct from 'array' or jsonb_array_length(p->'choices') not between 1 and 100
    or coalesce(length(p->>'base_version'),0) not between 1 and 200
    or jsonb_typeof(p->'stale_set') is distinct from 'array' or jsonb_array_length(p->'stale_set') not between 1 and 500
    or octet_length((p->'stale_set')::text)>262144 then raise exception 'invalid_request'; end if;
   p:=p||jsonb_build_object('idempotency_key','rebase_'||encode(sha256(convert_to(
    jsonb_build_array(pid,p->>'workspace_id',p->'choices',p->>'base_version',p->'stale_set')::text,'UTF8')),'hex'));
  end if;
  if coalesce(length(p->>'idempotency_key'),0) not between 8 and 100 then raise exception 'invalid_idempotency_key'; end if;
  if p_action='editor_rebuild' and p->>'wave' is distinct from 'rebuild' then raise exception 'invalid_request'; end if;
  if not public.mwcp_valid_id(p->>'workspace_id') or coalesce(p->>'wave','') not in ('references','cover','storyboards','output','rebuild')
   or jsonb_typeof(p->'items') is distinct from 'array' or jsonb_array_length(p->'items') not between 1 and 500 or octet_length((p->'items')::text)>262144 then raise exception 'invalid_request'; end if;
  if exists(select 1 from jsonb_array_elements(p->'items') x where jsonb_typeof(x)<>'object'
    or coalesce(x->>'key','') !~ '^[a-z0-9_]+(:[a-z0-9_]+){0,4}$'
    or not public.mwcp_valid_id(x->>'node') or not public.mwcp_valid_id(x->>'route')
    or coalesce(x->>'model','') !~ '^[a-z0-9_]{1,80}$'
    or coalesce(x->>'credits','') !~ '^[0-9]+(\.[0-9]+)?$'
    or coalesce(x->>'max_jobs','') !~ '^[1-3]$'
    or (x->>'stage' is not null and x->>'stage' !~ '^[1-9]$')
    or (x->>'fallback_credits' is not null and x->>'fallback_credits' !~ '^[0-9]+(\.[0-9]+)?$'))
   or (select count(distinct x->>'key')<>count(*) from jsonb_array_elements(p->'items') x) then raise exception 'invalid_request'; end if;
  perform pg_advisory_xact_lock(hashtextextended('mwcp:wave:'||u||':'||(p->>'idempotency_key'),0));
  select * into w from public.mwcp_waves where owner_user_id=u and idempotency_key=p->>'idempotency_key';
  if found then
   if w.project_id<>pid or w.workspace_id<>p->>'workspace_id' or w.wave<>p->>'wave' or w.items<>p->'items' then raise exception 'idempotency_conflict'; end if;
   return public.mwcp_wave_view(w);
  end if;
  -- The estimate is summed here from the route-table prices, never taken from the caller.
  select sum((x->>'credits')::numeric) into est from jsonb_array_elements(p->'items') x;
  -- A new request for the same wave of the same workspace replaces one still waiting for approval (newest request wins).
  update public.mwcp_waves set status='cancelled',version=version+1,updated_at=now()
   where project_id=pid and owner_user_id=u and workspace_id=p->>'workspace_id' and wave=p->>'wave' and status='pending_approval';
  insert into public.mwcp_waves(project_id,owner_user_id,workspace_id,wave,items,estimate_credits,manifest_hash,idempotency_key,status,approved_at,expires_at)
   values(pid,u,p->>'workspace_id',p->>'wave',p->'items',est,
    encode(sha256(convert_to(jsonb_build_object('project_id',pid,'workspace_id',p->>'workspace_id','wave',p->>'wave','items',p->'items','estimate',est)::text,'UTF8')),'hex'),
    p->>'idempotency_key',case when p_action='editor_rebuild' then 'approved' else 'pending_approval' end,
    case when p_action='editor_rebuild' then now() end,case when p_action='editor_rebuild' then now()+interval '24 hours' end) returning * into w;
  return public.mwcp_wave_view(w);
 elsif p_action='read' then
  select * into w from public.mwcp_waves where wave_id=p->>'wave_id' and project_id=pid and owner_user_id=u;
  if not found then raise exception 'not_found'; end if;
  return public.mwcp_wave_view(w);
 elsif p_action='list' then
  return jsonb_build_object('project_id',pid,'workspace_id',p->>'workspace_id','waves',(select coalesce(jsonb_agg(public.mwcp_wave_view(x) order by x.created_at desc),'[]')
   from public.mwcp_waves x where x.project_id=pid and x.owner_user_id=u and (p->>'workspace_id' is null or x.workspace_id=p->>'workspace_id') and x.status<>'cancelled'));
 end if;
 raise exception 'unknown_action';
end $$;

create or replace function public.mwcp_reset_project(p_project text,p_owner text,p_dry_run boolean) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
declare counts jsonb; paths jsonb;
begin
 if not public.mwcp_valid_id(p_project) then raise exception 'invalid_request'; end if;
 if p_owner is not null and not public.mwcp_valid_user(p_owner) then raise exception 'invalid_request'; end if;
 select coalesce(jsonb_agg(object_path order by object_path),'[]') into paths from public.mwcp_media
  where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
 counts := jsonb_build_object(
  'media',(select count(*) from public.mwcp_media where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'links',(select count(*) from public.mwcp_node_media where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'jobs',(select count(*) from public.mwcp_execution_jobs where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'waves',(select count(*) from public.mwcp_waves where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'held_handoffs',(select count(*) from public.mwcp_outbox where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'held_flags',(select count(*) from public.mwcp_outbox where project_id=p_project and kind='raise_flag' and (p_owner is null or owner_user_id=p_owner)),
  'rebase_choices',(select count(*) from public.mwcp_rebase_choices where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'presses',(select count(*) from public.mwcp_presses where project_id=p_project and (p_owner is null or owner_user_id=p_owner)),
  'workspace_audio',(select count(*) from public.mwcp_workspace_audio where project_id=p_project and (p_owner is null or owner_user_id=p_owner)));
 if not coalesce(p_dry_run,true) then
  delete from public.mwcp_outbox where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_dialogue_checks where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_execution_inputs where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_execution_events where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_execution_jobs where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_waves where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_node_media where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_selections where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_media where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_rebase_choices where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_presses where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
  delete from public.mwcp_workspace_audio where project_id=p_project and (p_owner is null or owner_user_id=p_owner);
 end if;
 return jsonb_build_object('project_id',p_project,'owner_user_id',p_owner,'dry_run',coalesce(p_dry_run,true),'counts',counts,'storage_paths',paths);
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
