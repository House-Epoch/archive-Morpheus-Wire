-- wb6-mw-payer: the account a wave bills to (Studio Pay With). NOT APPLIED to any database.
-- Additive: an existing wave row has payer null, which is today's behaviour (the owner's provider connection).
-- The same text is committed as migrations/20261024000000_mwcp_v19_wave_payer.sql so the test chain applies it.
-- wb7-mw-hf: the gateway body below is the CURRENT live body (w4c-sql section E: review and storyboard actions included)
-- plus the payer changes. Every action of the live body is present; only the payer lines are new.
alter table public.mwcp_waves add column if not exists payer text check (payer in ('higgsfield','wallet','runway'));

-- request (and editor_rebuild, which never carries a payer): the payer is stored, checked, and bound into the manifest hash only
-- when present, so a request without a payer keeps the hash it had. The APPROVE press (manifest_hash) therefore binds the payer.
CREATE OR REPLACE FUNCTION public.mwcp_waves_gateway(p_owner text, p_action text, p jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog'
AS $function$
declare u text:=p_owner; pid text; w public.mwcp_waves; est numeric; pay text;
begin
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 pid:=p->>'project_id';
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 if p_action in ('request','editor_rebuild') then
  -- The Pay With choice belongs to a request. A rebuild (REBASE press) has none.
  pay:=case when p_action='request' then p->>'payer' end;
  if pay is not null and pay not in ('higgsfield','wallet','runway') then raise exception 'invalid_request'; end if;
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
   if w.project_id<>pid or w.workspace_id<>p->>'workspace_id' or w.wave<>p->>'wave' or w.items<>p->'items' or w.payer is distinct from pay then raise exception 'idempotency_conflict'; end if;
   return public.mwcp_wave_view(w);
  end if;
  -- The estimate is summed here from the route-table prices, never taken from the caller.
  select sum((x->>'credits')::numeric) into est from jsonb_array_elements(p->'items') x;
  -- A new request for the same wave of the same workspace replaces one still waiting for approval (newest request wins).
  update public.mwcp_waves set status='cancelled',version=version+1,updated_at=now()
   where project_id=pid and owner_user_id=u and workspace_id=p->>'workspace_id' and wave=p->>'wave' and status='pending_approval';
  insert into public.mwcp_waves(project_id,owner_user_id,workspace_id,wave,items,estimate_credits,manifest_hash,idempotency_key,status,approved_at,expires_at,payer)
   values(pid,u,p->>'workspace_id',p->>'wave',p->'items',est,
    encode(sha256(convert_to((jsonb_build_object('project_id',pid,'workspace_id',p->>'workspace_id','wave',p->>'wave','items',p->'items','estimate',est)
      || (case when pay is null then '{}'::jsonb else jsonb_build_object('payer',pay) end))::text,'UTF8')),'hex'),
    p->>'idempotency_key',case when p_action='editor_rebuild' then 'approved' else 'pending_approval' end,
    case when p_action='editor_rebuild' then now() end,case when p_action='editor_rebuild' then now()+interval '24 hours' end,pay) returning * into w;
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
