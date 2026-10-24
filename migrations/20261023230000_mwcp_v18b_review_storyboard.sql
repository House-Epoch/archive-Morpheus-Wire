-- wb9-mw-mig: the review and storyboard store, and the node-link sub-point time points, that are LIVE on
-- Supabase project kvxxkubbdhexasypmvil (w4c-sql, applied 2026-10-24) but were in no file under migrations\.
-- Sections A, B, D and E are the live text copied from _media\runs\w4c-apply.sql, line for line (only the inner
-- begin/commit is dropped; this file's own begin/commit wrap it). Block C (mwcp_execution prepare_retry) is NOT here: it was never applied.
-- Idempotent: create or replace / create ... if not exists / add column if not exists / revoke and grant repeat safely.
-- Sorts before 20261024000000_mwcp_v19_wave_payer, which replaces the gateway again (live body plus payer).
begin;
-- ============================================================
-- SECTION A · D3 · mwcp_node_link sub-point time points (A1 skipped: already live, pre-check 1a)
-- ============================================================
CREATE OR REPLACE FUNCTION public.mwcp_node_link(p_project text, p_owner text, p jsonb, p_request_seq bigint, p_job text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog'
AS $function$
declare a public.mwcp_media; targets jsonb; tg jsonb; m public.mwcp_node_media; okey text; head bigint; seq bigint; tp text; node text; out jsonb:='[]';
begin
 if coalesce(p->>'role','') not in ('reference','icon','state','sheet','frame','board','clip','comic_page','cover','style_ref','audio_track','voiceover','assembly') then raise exception 'invalid_request'; end if;
 if p ? 'slot' and p->>'slot' is not null and not public.mwcp_valid_id(p->>'slot') then raise exception 'invalid_request'; end if;
 if p ? 'workspace_id' and p->>'workspace_id' is not null and not public.mwcp_valid_id(p->>'workspace_id') then raise exception 'invalid_request'; end if;
 targets := case when jsonb_typeof(p->'targets')='array' then p->'targets' else jsonb_build_array(jsonb_build_object('node',p->>'node','time_point',p->>'time_point')) end;
 if jsonb_array_length(targets) not between 1 and 30 then raise exception 'invalid_request'; end if;
 select * into a from public.mwcp_media where media_id=p->>'media_id' and project_id=p_project and owner_user_id=p_owner;
 if a.media_id is null then raise exception 'not_found'; end if;
 if a.status<>'ready' then raise exception 'media_not_ready'; end if;
 seq := coalesce(p_request_seq,nextval('public.mwcp_request_seq'));
 for tg in select value from jsonb_array_elements(targets) loop
  node := tg->>'node'; tp := coalesce(tg->>'time_point',p->>'time_point');
  if not public.mwcp_valid_id(node) or (tp is not null and tp !~ '^time_point_[0-9]{4,}(_[0-9]{2,})?$') then raise exception 'invalid_request'; end if;
  okey := public.mwcp_output_key(p->>'workspace_id',node,p->>'role',p->>'slot',tp,a.variant);
  perform pg_advisory_xact_lock(hashtextextended('mwcp:output:'||p_owner||':'||p_project||':'||okey,0));
  select max(request_seq) into head from public.mwcp_node_media where project_id=p_project and owner_user_id=p_owner and output_key=okey and is_current;
  -- A result that arrives after a newer one already landed is kept, not current (newest request wins).
  if head is null or seq>=head then
   update public.mwcp_node_media set is_current=false where project_id=p_project and owner_user_id=p_owner and output_key=okey and is_current and media_id<>a.media_id;
  end if;
  insert into public.mwcp_node_media as nm(project_id,owner_user_id,node,media_id,role,slot,workspace_id,time_point,variant,output_key,rebase,is_current,request_seq,association_meta,created_by_job_id)
  values(p_project,p_owner,node,a.media_id,p->>'role',p->>'slot',p->>'workspace_id',tp,a.variant,okey,coalesce((p->>'rebase')::boolean,false),head is null or seq>=head,seq,
   coalesce(case when jsonb_typeof(tg->'association_meta')='object' then tg->'association_meta' end,case when jsonb_typeof(p->'association_meta')='object' then p->'association_meta' end,'{}'::jsonb),p_job)
  on conflict(output_key,media_id,project_id,owner_user_id) do update set is_current=excluded.is_current or nm.is_current,
   rebase=excluded.rebase,association_meta=excluded.association_meta,
   request_seq=case when excluded.is_current then greatest(nm.request_seq,excluded.request_seq) else nm.request_seq end
  returning * into m;
  out := out||jsonb_build_array(public.mwcp_link_json(m));
 end loop;
 return jsonb_build_object('project_id',p_project,'media_id',a.media_id,'role',p->>'role','links',out);
end $function$;
-- ============================================================
-- SECTION B · D5 · retry_of column and one-retry-per-job index (plain additive DDL)
-- ============================================================
alter table public.mwcp_execution_jobs add column if not exists retry_of text references public.mwcp_execution_jobs(job_id);
create unique index if not exists mwcp_execution_jobs_one_retry on public.mwcp_execution_jobs(retry_of) where retry_of is not null;
-- ============================================================
-- SECTION D · D10 · review store tables, RLS and grants (plain additive DDL)
-- ============================================================
create table if not exists public.mwcp_review_decisions(
  project_id text not null check (public.mwcp_valid_id(project_id)),
  owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
  workspace_id text not null check (public.mwcp_valid_id(workspace_id)),
  item text not null check (length(item) between 1 and 200),
  wave_id text references public.mwcp_waves(wave_id) on delete set null,
  decision text not null check (decision in ('keep','redo')),
  note text check (note is null or length(note) <= 500),
  redo_wave_id text references public.mwcp_waves(wave_id) on delete set null,
  updated_at timestamptz not null default now(),
  primary key(owner_user_id,project_id,workspace_id,item)
);

create table if not exists public.mwcp_storyboard_approvals(
  project_id text not null check (public.mwcp_valid_id(project_id)),
  owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
  workspace_id text not null check (public.mwcp_valid_id(workspace_id)),
  board text not null check (public.mwcp_valid_id(board)),
  approved boolean not null,
  updated_at timestamptz not null default now(),
  primary key(owner_user_id,project_id,workspace_id,board)
);

alter table public.mwcp_review_decisions enable row level security;
alter table public.mwcp_storyboard_approvals enable row level security;

revoke all on public.mwcp_review_decisions from anon, authenticated;
revoke all on public.mwcp_storyboard_approvals from anon, authenticated;
grant all on public.mwcp_review_decisions to service_role;
grant all on public.mwcp_storyboard_approvals to service_role;
-- ============================================================
-- SECTION E · D10 · review and storyboard actions in mwcp_waves_gateway (FUNCTION REPLACEMENT)
-- Run only after Section D.
-- ============================================================
CREATE OR REPLACE FUNCTION public.mwcp_waves_gateway(p_owner text, p_action text, p jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog'
AS $function$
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
   elsif p_action='review_record' then
     insert into public.mwcp_review_decisions(project_id,owner_user_id,workspace_id,item,wave_id,decision,note,redo_wave_id,updated_at)
      select pid,u,p->>'workspace_id',x->>'item',p->>'wave_id',x->>'decision',x->>'note',p->>'redo_wave_id',now()
      from jsonb_array_elements(p->'decisions') x
     on conflict(owner_user_id,project_id,workspace_id,item) do update set wave_id=excluded.wave_id,decision=excluded.decision,
      note=excluded.note,redo_wave_id=excluded.redo_wave_id,updated_at=now();
     return jsonb_build_object('recorded',jsonb_array_length(p->'decisions'));
   elsif p_action='review_read' then
     return jsonb_build_object('decisions',coalesce((select jsonb_agg(jsonb_build_object('item',d.item,'decision',d.decision,'note',d.note,
      'wave_id',d.wave_id,'redo_wave_id',d.redo_wave_id) order by d.item) from public.mwcp_review_decisions d
      where d.project_id=pid and d.owner_user_id=u and d.workspace_id=p->>'workspace_id'),'[]'));
   elsif p_action='storyboard_approve' then
     insert into public.mwcp_storyboard_approvals(project_id,owner_user_id,workspace_id,board,approved,updated_at)
      values(pid,u,p->>'workspace_id',p->>'board',(p->>'approved')::boolean,now())
     on conflict(owner_user_id,project_id,workspace_id,board) do update set approved=excluded.approved,updated_at=now();
     return jsonb_build_object('board',p->>'board','approved',(p->>'approved')::boolean);
   elsif p_action='storyboard_read' then
     return jsonb_build_object('board',p->>'board','approved',coalesce((select s.approved from public.mwcp_storyboard_approvals s
      where s.project_id=pid and s.owner_user_id=u and s.workspace_id=p->>'workspace_id' and s.board=p->>'board'),false));

 end if;
 raise exception 'unknown_action';
end $function$;

commit;
