-- Upgrade an existing UUID-era deployment without erasing OAuth or provider sign-ins.
-- The v14 media behavior is preserved; receipts use a separate canonical-owner table. Old empty media tables and old functions
-- are retained in a private archive schema for rollback. Refuse nonempty media stores:
-- those need a separate explicit data conversion, not an automatic reset.
begin;
do $upgrade$
declare t text; f regprocedure; n bigint;
begin
 if exists(select 1 from information_schema.columns where table_schema='public' and table_name='mwcp_media' and column_name='media_id') then
  return;
 end if;
 perform pg_advisory_xact_lock(hashtextextended('storyatom_media_contract_upgrade',0));
 create schema if not exists legacy_mwcp;
 revoke all on schema legacy_mwcp from public,anon,authenticated;
 foreach t in array array['mwcp_media','mwcp_selections','mwcp_node_media','mwcp_waves','mwcp_execution_jobs','mwcp_execution_events','mwcp_execution_inputs'] loop
  if to_regclass('public.'||t) is not null then
   execute format('lock table public.%I in access exclusive mode',t);
   execute format('select count(*) from public.%I',t) into n;
   if n<>0 then raise exception 'legacy media data requires conversion: %',t; end if;
  end if;
 end loop;
 -- OAuth, provider credentials, receipts and canonical project bridges retain their identities.
 for f in select p.oid::regprocedure from pg_proc p join pg_namespace s on s.oid=p.pronamespace
   where s.nspname='public' and p.proname like 'mwcp\_%'
   and p.proname not in ('mwcp_oauth','mwcp_provider','mwcp_owner','mwcp_token_context','mwcp_list_projects','mwcp_create_project')
 loop
  execute format('alter function %s set schema legacy_mwcp',f);
 end loop;
 foreach t in array array['mwcp_media','mwcp_selections','mwcp_node_media','mwcp_waves','mwcp_execution_jobs','mwcp_execution_events','mwcp_execution_inputs'] loop
  if to_regclass('public.'||t) is not null then execute format('alter table public.%I set schema legacy_mwcp',t); end if;
 end loop;
 execute $canonical$
create table public.mwcp_media_receipts (
 owner_user_id text not null,
 key text not null,
 action text not null,
 payload jsonb not null,
 result jsonb not null,
 created_at timestamptz not null default now(),
 primary key(owner_user_id,key)
);
alter table public.mwcp_media_receipts enable row level security;
revoke all on public.mwcp_media_receipts from public,anon,authenticated;
grant all on public.mwcp_media_receipts to service_role;
-- ---------------------------------------------------------------- 2 ids
create function public.mwcp_new_id(p_word text) returns text language sql volatile set search_path=pg_catalog as $$
 select p_word||'_'||replace(gen_random_uuid()::text,'-','') $$;
-- A Story Atom id: full-word lowercase snake_case (character_evan_mercer, time_point_0001, workspace_trailer, project_julie).
create function public.mwcp_valid_id(p text) returns boolean language sql immutable set search_path=pg_catalog as $$
 select p is not null and length(p) between 1 and 160 and p ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$' $$;
create function public.mwcp_valid_minted(p text,p_word text) returns boolean language sql immutable set search_path=pg_catalog as $$
 select p is not null and p ~ ('^'||p_word||'_[0-9a-f]{32}$') $$;
-- A Story Atom user id (Story Atom owns users, 12 DEPLOYMENT v0.2): user_<name>, full-word lowercase snake_case, never a uuid.
create function public.mwcp_valid_user(p text) returns boolean language sql immutable set search_path=pg_catalog as $$
 select p is not null and length(p) between 6 and 160 and p ~ '^user_[a-z0-9]+(_[a-z0-9]+)*$' $$;
create sequence public.mwcp_request_seq;

-- ---------------------------------------------------------------- 3 media (clean and tagged copies)
-- variant clean: what the person sees and downloads. variant tagged: the same image with the node name burned in, the only
-- copy fed to generation (12 rule 18). A tagged copy points at its clean copy.
create table public.mwcp_media(
 media_id text primary key default public.mwcp_new_id('media') check (public.mwcp_valid_minted(media_id,'media')),
 owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 project_id text not null check (public.mwcp_valid_id(project_id)),
 object_path text not null unique,
 mime_type text not null check (mime_type in ('image/jpeg','image/png','image/webp','video/mp4','video/webm','audio/mpeg','audio/wav','audio/ogg')),
 size bigint not null check (size between 1 and 52428800),
 status text not null check (status in ('pending','ready')),
 metadata jsonb not null default '{}' check (jsonb_typeof(metadata)='object'),
 source text not null default 'upload' check (source in ('upload','generation','derived')),
 variant text not null default 'clean' check (variant in ('clean','tagged')),
 clean_media_id text references public.mwcp_media(media_id),
 provider text, provider_job_id text check (provider_job_id is null or provider_job_id ~ '^[A-Za-z0-9_.:-]{1,128}$'),
 job_id text, sha256 text, width integer, height integer, duration_ms integer,
 created_at timestamptz not null default now(),
 unique(media_id,project_id,owner_user_id),
 check ((variant='tagged')=(clean_media_id is not null)),
 check (object_path like project_id||'/'||media_id||'/%')
);
create unique index mwcp_media_job_output on public.mwcp_media(job_id,provider_job_id) where job_id is not null;
create unique index mwcp_media_tagged_once on public.mwcp_media(clean_media_id) where variant='tagged';
create index mwcp_media_project on public.mwcp_media(project_id,owner_user_id);

create table public.mwcp_selections(project_id text not null,owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),session_id text not null check(length(session_id) between 1 and 100),
 media_id text not null,revision integer not null check(revision>0),updated_at timestamptz not null default now(),primary key(project_id,owner_user_id,session_id),
 foreign key(media_id,project_id,owner_user_id) references public.mwcp_media(media_id,project_id,owner_user_id));

-- ---------------------------------------------------------------- 4 links: media on Story Atom nodes, with version history
-- One output = workspace (or core) + node + role + slot + time point + variant. Exactly one link per output is current; older
-- ones stay as version history in request order (01 rule 14), never deleted. time_point is the snap-back (01 rule 2).
create table public.mwcp_node_media(
 link_id text primary key default public.mwcp_new_id('link') check (public.mwcp_valid_minted(link_id,'link')),
 project_id text not null, owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 node text not null check (public.mwcp_valid_id(node)),
 media_id text not null,
 role text not null check (role in ('reference','icon','state','sheet','frame','board','clip','comic_page','cover','style_ref','audio_track','voiceover','assembly')),
 slot text check (slot is null or public.mwcp_valid_id(slot)),
 workspace_id text check (workspace_id is null or public.mwcp_valid_id(workspace_id)),
 time_point text check (time_point is null or time_point ~ '^time_point_[0-9]{4,}$'),
 variant text not null default 'clean' check (variant in ('clean','tagged')),
 output_key text not null,
 rebase boolean not null default false,
 is_current boolean not null default true,
 request_seq bigint not null,
 is_stale boolean not null default false,
 stale_reason text check (stale_reason is null or length(stale_reason)<=500),
 association_meta jsonb not null default '{}' check (jsonb_typeof(association_meta)='object' and octet_length(association_meta::text)<=4096),
 created_by_job_id text,
 synced_at timestamptz,
 created_at timestamptz not null default now(),
 unique(output_key,media_id,project_id,owner_user_id),
 foreign key(media_id,project_id,owner_user_id) references public.mwcp_media(media_id,project_id,owner_user_id)
);
create unique index mwcp_node_media_current on public.mwcp_node_media(project_id,owner_user_id,output_key) where is_current;
create index mwcp_node_media_node on public.mwcp_node_media(project_id,owner_user_id,node);

-- ---------------------------------------------------------------- 5 generation waves: required media of one workspace, priced
-- No ceiling, no reservation, no credit ledger (01 rules 5, 12): only the route-table estimate shown at APPROVE.
create table public.mwcp_waves(
 wave_id text primary key default public.mwcp_new_id('wave') check (public.mwcp_valid_minted(wave_id,'wave')),
 project_id text not null check (public.mwcp_valid_id(project_id)),
 owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 workspace_id text not null check (public.mwcp_valid_id(workspace_id)),
 wave text not null check (wave in ('references','cover','storyboards','output','rebuild')),
 items jsonb not null check (jsonb_typeof(items)='array' and jsonb_array_length(items) between 1 and 500),
 estimate_credits numeric(12,2) not null check (estimate_credits>=0),
 status text not null default 'pending_approval' check (status in ('pending_approval','approved','cancelled')),
 price_source text not null default 'route_table' check (price_source='route_table'),
 manifest_hash text not null check (manifest_hash ~ '^[a-f0-9]{64}$'),
 idempotency_key text not null check (length(idempotency_key) between 8 and 100),
 version integer not null default 1,
 approved_at timestamptz, expires_at timestamptz,
 created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
 unique(owner_user_id,idempotency_key)
);
create index mwcp_waves_workspace on public.mwcp_waves(project_id,workspace_id,wave,created_at desc);

-- ---------------------------------------------------------------- 6 provider jobs: the media job queue
-- output_key names the output a job makes. Newest request wins (01 rule 14): a newer request for the same output cancels an
-- older one still queued (prepared or approved); one already running finishes and its result drops into version history.
create table public.mwcp_execution_jobs(
 job_id text primary key default public.mwcp_new_id('job') check (public.mwcp_valid_minted(job_id,'job')),
 project_id text not null check (public.mwcp_valid_id(project_id)),
 owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 workspace_id text check (workspace_id is null or public.mwcp_valid_id(workspace_id)),
 output_key text check (output_key is null or length(output_key)<=400),
 request_seq bigint not null default nextval('public.mwcp_request_seq'),
 idempotency_key text not null check (length(idempotency_key) between 8 and 100),
 spec jsonb not null check (jsonb_typeof(spec)='object'),
 manifest_hash text not null,
 state text not null default 'prepared' check (state in ('prepared','approved','dispatching','response_received','needs_reconciliation','cancelled','ingested','provider_failed')),
 version integer not null default 1,
 approved_at timestamptz, approval_expires_at timestamptz,
 lease_id uuid, lease_expires_at timestamptz,
 response jsonb, error_code text,
 wave_id text references public.mwcp_waves(wave_id) on delete set null,
 item_key text check (item_key is null or length(item_key)<=200),
 superseded_by text,
 extension_of text references public.mwcp_execution_jobs(job_id),
 created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
 unique(owner_user_id,idempotency_key),
 unique(job_id,project_id,owner_user_id)
);
-- ONE automatic dialogue extension per clip (03 dialogue overrun recovery).
create unique index mwcp_execution_one_extension on public.mwcp_execution_jobs(extension_of) where extension_of is not null;
create index mwcp_execution_jobs_output on public.mwcp_execution_jobs(project_id,owner_user_id,output_key) where output_key is not null;
create index mwcp_execution_jobs_queue on public.mwcp_execution_jobs(state,created_at) where state='approved';
create table public.mwcp_execution_events(
 seq bigint generated always as identity primary key,
 job_id text not null, project_id text not null, owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 version integer not null, state text not null, at timestamptz not null default now(),
 unique(job_id,version),
 foreign key(job_id,project_id,owner_user_id) references public.mwcp_execution_jobs(job_id,project_id,owner_user_id) on delete cascade
);
create index mwcp_execution_events_project_seq on public.mwcp_execution_events(project_id,seq);
create table public.mwcp_execution_inputs(
 job_id text not null, project_id text not null, owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 ordinal integer not null check (ordinal between 0 and 15),
 role text not null check (role ~ '^[a-z_]{1,40}$'),
 media_id text not null,
 provider text not null check (provider in ('higgsfield','runway')),
 value text not null check (value ~ '^[A-Za-z0-9_.:-]{1,128}$'),
 source text not null check (source in ('provider_job','imported')),
 created_at timestamptz not null default now(),
 primary key(job_id,ordinal),
 foreign key(job_id,project_id,owner_user_id) references public.mwcp_execution_jobs(job_id,project_id,owner_user_id) on delete cascade,
 foreign key(media_id,project_id,owner_user_id) references public.mwcp_media(media_id,project_id,owner_user_id)
);
-- Whisper dialogue checks of a clip (03): which time points were struck, which are still missing.
create table public.mwcp_dialogue_checks(
 check_id bigint generated always as identity primary key,
 job_id text not null, project_id text not null, owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 outcome text not null check (outcome in ('complete','extended','flagged','unavailable')),
 struck jsonb not null default '[]', missing jsonb not null default '[]',
 created_at timestamptz not null default now(),
 foreign key(job_id,project_id,owner_user_id) references public.mwcp_execution_jobs(job_id,project_id,owner_user_id) on delete cascade
);

-- ---------------------------------------------------------------- 7 workspace audio, rebase choices, held handoffs
create table public.mwcp_workspace_audio(
 project_id text not null check (public.mwcp_valid_id(project_id)), owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 workspace_id text not null check (public.mwcp_valid_id(workspace_id)),
 a1 jsonb, muted jsonb not null default '[]' check (jsonb_typeof(muted)='array'),
 updated_at timestamptz not null default now(),
 primary key(project_id,owner_user_id,workspace_id)
);
create table public.mwcp_rebase_choices(
 project_id text not null, owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)), workspace_id text not null, node text not null check (public.mwcp_valid_id(node)),
 choice text not null check (choice in ('rebase','edit_only','keep_old')),
 decided_at timestamptz not null default now(),
 primary key(project_id,owner_user_id,workspace_id,node)
);
-- Handoffs to Story Atom held while it is unreachable (07 Story Atom down), delivered in order when it returns.
create table public.mwcp_outbox(
 outbox_id bigint generated always as identity primary key,
 owner_user_id text not null check (public.mwcp_valid_user(owner_user_id)),
 project_id text check (project_id is null or public.mwcp_valid_id(project_id)),
 kind text not null check (kind in ('link_media','raise_flag','frame_flag')),
 payload jsonb not null check (jsonb_typeof(payload)='object' and octet_length(payload::text)<=16384),
 attempts integer not null default 0,
 last_error text,
 created_at timestamptz not null default now(),
 delivered_at timestamptz
);
create index mwcp_outbox_pending on public.mwcp_outbox(outbox_id) where delivered_at is null;

do $$
declare t text;
begin
 foreach t in array array['media','selections','node_media','waves','execution_jobs','execution_events','execution_inputs','dialogue_checks','workspace_audio','rebase_choices','outbox'] loop
  execute format('alter table public.mwcp_%I enable row level security',t);
  -- Users are Story Atom's (user_<name>), not Supabase auth users: no PostgREST access; the service reads for the owner it resolved.
  execute format('revoke all on public.mwcp_%I from public,anon,authenticated',t);
  execute format('grant all on public.mwcp_%I to service_role',t);
 end loop;
end $$;
grant usage,select on sequence public.mwcp_request_seq to service_role;
grant usage,select on sequence public.mwcp_execution_events_seq_seq,public.mwcp_dialogue_checks_check_id_seq,public.mwcp_outbox_outbox_id_seq to service_role;

-- ---------------------------------------------------------------- 8 views
create function public.mwcp_media_json(a public.mwcp_media) returns jsonb language sql stable set search_path=pg_catalog as $$
 select jsonb_strip_nulls(jsonb_build_object('kind','morpheus.media/v2','media_id',a.media_id,'project_id',a.project_id,'status',a.status,'source',a.source,
  'variant',a.variant,'clean_media_id',a.clean_media_id,'provider',a.provider,'provider_job_id',a.provider_job_id,'job_id',a.job_id,'mime_type',a.mime_type,
  'size',a.size,'sha256',a.sha256,'width',a.width,'height',a.height,'duration_ms',a.duration_ms,'metadata',a.metadata,'created_at',a.created_at,
  'object_path',a.object_path)) $$;
create function public.mwcp_link_json(m public.mwcp_node_media) returns jsonb language sql stable set search_path=pg_catalog as $$
 select jsonb_strip_nulls(jsonb_build_object('link_id',m.link_id,'node',m.node,'media_id',m.media_id,'role',m.role,'slot',m.slot,'workspace_id',m.workspace_id,
  'time_point',m.time_point,'variant',m.variant,'rebase',m.rebase,'is_current',m.is_current,'request_seq',m.request_seq,'is_stale',m.is_stale,
  'stale_reason',m.stale_reason,'association_meta',m.association_meta,'created_by_job_id',m.created_by_job_id,'synced',m.synced_at is not null,'created_at',m.created_at)) $$;
create function public.mwcp_output_key(p_workspace text,p_node text,p_role text,p_slot text,p_time_point text,p_variant text) returns text
 language sql immutable set search_path=pg_catalog as $$
 select coalesce(p_workspace,'core')||':'||p_node||':'||p_role||':'||coalesce(p_slot,'')||':'||coalesce(p_time_point,'')||':'||coalesce(p_variant,'clean') $$;

-- ---------------------------------------------------------------- 9 link: newest request is current, older ones are history
-- p: { node | targets[{node,time_point,association_meta}], media_id, role, slot, workspace_id, time_point, rebase, association_meta }
create function public.mwcp_node_link(p_project text,p_owner text,p jsonb,p_request_seq bigint,p_job text) returns jsonb
language plpgsql security invoker set search_path=pg_catalog as $$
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
  if not public.mwcp_valid_id(node) or (tp is not null and tp !~ '^time_point_[0-9]{4,}$') then raise exception 'invalid_request'; end if;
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
end $$;

-- ---------------------------------------------------------------- 10 media gateway (owner resolved by the service: local OAuth or the shared Story Atom token)
create function public.mwcp_media_gateway(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text; r public.mwcp_media_receipts; a public.mwcp_media; m public.mwcp_node_media; answer jsonb; original jsonb:=p;
 lim int; offst int; selection_revision int; mutation boolean; idem text; mid text; cnt int; n int; el jsonb;
begin
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 mutation:=p_action in ('reserve_media_upload','finalize_media_upload','select_media','node_link','node_unlink','mark_stale','restore_previous','audio_set','clip_mute_set','rebase_choices');
 lim:=least(100,greatest(1,coalesce((p->>'limit')::int,30))); offst:=greatest(0,coalesce((p->>'offset')::int,0));
 if offst>1000000 then raise exception 'invalid_offset'; end if;
 pid:=p->>'project_id';
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 if mutation then
  idem:=p->>'idempotency_key';
  if idem is null or length(idem) not between 8 and 128 then raise exception 'invalid_idempotency_key'; end if;
  perform pg_advisory_xact_lock(hashtextextended('mwcp:mutation:'||u,0));
  select * into r from public.mwcp_media_receipts where owner_user_id=u and key=idem;
  if found then
   if r.action<>p_action or r.payload<>p then raise exception 'idempotency_conflict'; end if; return r.result;
  end if;
 end if;
 if p_action='list_media' then
  -- The person only ever sees clean copies (12 rule 18); tagged copies feed generation.
  select jsonb_build_object('project_id',pid,'session_id',coalesce(p->>'session_id','default'),
   'selection_revision',coalesce((select revision from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=coalesce(p->>'session_id','default')),0),
   'selection',(select media_id from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=coalesce(p->>'session_id','default')),
   'media',coalesce(jsonb_agg(x),'[]')) into answer from
   (select media_id,mime_type,size,status,metadata,object_path,source,provider,width,height,duration_ms,created_at from public.mwcp_media
    where project_id=pid and owner_user_id=u and variant='clean' and not coalesce((metadata->>'internal')::boolean,false) order by created_at,media_id limit lim offset offst) x;
 elsif p_action='reserve_media_upload' then
  if coalesce(p->>'filename','') !~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$' or p->>'filename' like '%..%' then raise exception 'invalid_filename'; end if;
  mid:=public.mwcp_new_id('media');
  insert into public.mwcp_media(media_id,owner_user_id,project_id,object_path,mime_type,size,status,metadata)
   values(mid,u,pid,pid||'/'||mid||'/'||(p->>'filename'),p->>'mime_type',(p->>'size')::bigint,'pending',coalesce(p->'metadata','{}')) returning * into a;
  answer:=public.mwcp_media_json(a);
 elsif p_action='derive_reserve' then
  -- A service-made derivative of a ready clean image (the tagged copy). One tagged copy per clean copy.
  select * into a from public.mwcp_media where media_id=p->>'clean_media_id' and project_id=pid and owner_user_id=u;
  if a.media_id is null then raise exception 'not_found'; end if;
  if a.status<>'ready' or a.variant<>'clean' then raise exception 'media_not_ready'; end if;
  select * into a from public.mwcp_media where clean_media_id=a.media_id and variant='tagged';
  if not found then
   mid:=public.mwcp_new_id('media');
   insert into public.mwcp_media(media_id,owner_user_id,project_id,object_path,mime_type,size,status,metadata,source,variant,clean_media_id)
    values(mid,u,pid,pid||'/'||mid||'/tagged.png','image/png',(p->>'size')::bigint,'pending',coalesce(p->'metadata','{}'),'derived','tagged',p->>'clean_media_id') returning * into a;
  elsif a.status='pending' then
   update public.mwcp_media set size=(p->>'size')::bigint,metadata=coalesce(p->'metadata','{}') where media_id=a.media_id returning * into a;
  end if;
  answer:=public.mwcp_media_json(a);
 elsif p_action='derived_reserve' then
  -- A file the service made from stored media (04 DISSECT, compositors, assembly): a dissected crop or an assembled cut is
  -- shown to the person; a working file (a stitched sheet, a layout sheet, a director board) is internal: never listed,
  -- still a generation input.
  if coalesce(p->>'filename','') !~ '^[a-z0-9_]{1,60}\.(png|webp|mp4)$' then raise exception 'invalid_filename'; end if;
  if p->>'of_media_id' is not null and not exists(select 1 from public.mwcp_media src where src.media_id=p->>'of_media_id' and src.project_id=pid and src.owner_user_id=u) then raise exception 'not_found'; end if;
  if jsonb_typeof(coalesce(p->'details','{}')) is distinct from 'object' or octet_length(coalesce(p->'details','{}')::text)>8192 then raise exception 'invalid_request'; end if;
  mid:=public.mwcp_new_id('media');
  insert into public.mwcp_media(media_id,owner_user_id,project_id,object_path,mime_type,size,status,metadata,source)
   values(mid,u,pid,pid||'/'||mid||'/'||(p->>'filename'),p->>'mime_type',(p->>'size')::bigint,'pending',
    jsonb_build_object('kind',coalesce(p->>'kind','morpheus.derived/v1'),'of_media_id',p->>'of_media_id','internal',coalesce((p->>'internal')::boolean,false),
     'details',coalesce(p->'details','{}')),'derived') returning * into a;
  answer:=public.mwcp_media_json(a);
 elsif p_action='derive_clean_reserve' then
  -- A service-made working file (the last seconds of a clip for its dialogue extension): stored, never listed to the person.
  select * into a from public.mwcp_media where media_id=p->>'of_media_id' and project_id=pid and owner_user_id=u;
  if a.media_id is null then raise exception 'not_found'; end if;
  if coalesce(p->>'filename','') !~ '^[a-z0-9_]{1,60}\.(mp4|webm|png)$' then raise exception 'invalid_filename'; end if;
  mid:=public.mwcp_new_id('media');
  insert into public.mwcp_media(media_id,owner_user_id,project_id,object_path,mime_type,size,status,metadata,source)
   values(mid,u,pid,pid||'/'||mid||'/'||(p->>'filename'),p->>'mime_type',(p->>'size')::bigint,'pending',
    jsonb_build_object('kind',coalesce(p->>'kind','morpheus.derived/v1'),'of_media_id',a.media_id,'internal',true),'derived') returning * into a;
  answer:=public.mwcp_media_json(a);
 elsif p_action in ('finalize_media_upload','derive_finalize','select_media','media_capability') then
  select * into a from public.mwcp_media where media_id=p->>'media_id' and project_id=pid and owner_user_id=u for update;
  if not found then raise exception 'not_found'; end if;
  if p_action in ('finalize_media_upload','derive_finalize') then
   if a.status='pending' then
    if not exists(select 1 from storage.objects o where o.bucket_id='mwcp-media' and o.name=a.object_path and
     (o.metadata->>'size')::bigint=a.size and o.metadata->>'mimetype'=a.mime_type) then raise exception 'storage_object_mismatch'; end if;
    update public.mwcp_media set status='ready',sha256=coalesce(p->>'sha256',sha256),
     width=case when (p->>'width') ~ '^[1-9][0-9]{0,5}$' then (p->>'width')::integer else width end,
     height=case when (p->>'height') ~ '^[1-9][0-9]{0,5}$' then (p->>'height')::integer else height end where media_id=a.media_id returning * into a;
   end if;
   answer:=jsonb_build_object('media_id',a.media_id,'status',a.status,'variant',a.variant);
  elsif p_action='select_media' then
   if a.status<>'ready' then raise exception 'media_not_ready'; end if;
   select coalesce((select revision from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=coalesce(p->>'session_id','default')),0) into selection_revision;
   if selection_revision is distinct from (p->>'expected_selection_revision')::int then raise exception 'selection_revision_conflict'; end if;
   selection_revision:=selection_revision+1;
   insert into public.mwcp_selections values(pid,u,coalesce(p->>'session_id','default'),a.media_id,selection_revision,now())
    on conflict(project_id,owner_user_id,session_id) do update set media_id=excluded.media_id,revision=excluded.revision,updated_at=now();
   answer:=jsonb_build_object('media_id',a.media_id,'project_id',pid,'session_id',coalesce(p->>'session_id','default'),'selection_revision',selection_revision);
  else
   -- media_capability: the stored object; for generation the tagged copy stands in for a clean one when it exists.
   answer:=public.mwcp_media_json(a)||jsonb_build_object('tagged',(select public.mwcp_media_json(t) from public.mwcp_media t where t.clean_media_id=a.media_id and t.status='ready'),
    'needs_tag',exists(select 1 from public.mwcp_node_media l where l.media_id=a.media_id and l.variant='clean' and l.role in ('reference','icon','state','sheet','style_ref')));
  end if;
 elsif p_action='node_link' then
  answer:=public.mwcp_node_link(pid,u,p,case when (p->>'request_seq') ~ '^[0-9]{1,18}$' then (p->>'request_seq')::bigint end,null);
 elsif p_action='node_unlink' then
  -- Version history is never deleted: the link stops being current; the previous version of that output becomes current.
  select * into m from public.mwcp_node_media where link_id=p->>'link_id' and project_id=pid and owner_user_id=u for update;
  if not found then raise exception 'not_found'; end if;
  update public.mwcp_node_media set is_current=false where link_id=m.link_id;
  if m.is_current then
   update public.mwcp_node_media set is_current=true where link_id=(select link_id from public.mwcp_node_media where project_id=pid and owner_user_id=u
    and output_key=m.output_key and link_id<>m.link_id order by request_seq desc,created_at desc limit 1);
  end if;
  answer:=jsonb_build_object('project_id',pid,'link_id',m.link_id,'current',false);
 elsif p_action='node_links' then
  if not public.mwcp_valid_id(p->>'node') then raise exception 'invalid_request'; end if;
  answer:=jsonb_build_object('project_id',pid,'node',p->>'node',
   'links',coalesce((select jsonb_agg(public.mwcp_link_json(l) order by l.role,l.output_key,l.request_seq desc) from public.mwcp_node_media l
    where l.project_id=pid and l.owner_user_id=u and l.node=p->>'node' and (p->>'role' is null or l.role=p->>'role')
     and (coalesce((p->>'history')::boolean,false) or l.is_current) and (coalesce((p->>'tagged')::boolean,false) or l.variant='clean')),'[]'),
   'media',coalesce((select jsonb_agg(public.mwcp_media_json(a2)) from public.mwcp_media a2 where a2.project_id=pid and a2.owner_user_id=u and a2.media_id in
    (select media_id from public.mwcp_node_media l where l.project_id=pid and l.owner_user_id=u and l.node=p->>'node' and (p->>'role' is null or l.role=p->>'role')
     and (coalesce((p->>'history')::boolean,false) or l.is_current) and (coalesce((p->>'tagged')::boolean,false) or l.variant='clean'))),'[]'));
 elsif p_action='link_of' then
  -- The current link of one media item (its slot, node and workspace), for rebuilding a stale item.
  select * into m from public.mwcp_node_media where project_id=pid and owner_user_id=u and media_id=p->>'media_id' and node=p->>'node' order by is_current desc,request_seq desc limit 1;
  answer:=case when m.link_id is null then null else public.mwcp_link_json(m) end;
 elsif p_action='mark_stale' then
  -- stale_set from Story Atom: [{node, media_id, reason}] (01 §3). Stale follows born_from; Story Atom computes it.
  cnt:=0;
  for el in select value from jsonb_array_elements(coalesce(p->'items','[]')) loop
   update public.mwcp_node_media set is_stale=true,stale_reason=left(el->>'reason',500) where project_id=pid and owner_user_id=u and node=el->>'node' and media_id=el->>'media_id';
   get diagnostics n = row_count; cnt:=cnt+n;
  end loop;
  answer:=jsonb_build_object('project_id',pid,'marked',cnt);
 elsif p_action='restore_previous' then
  -- KEEP OLD on a rebase: the rebase link stops being current and the version before it is current again.
  cnt:=0;
  for m in select * from public.mwcp_node_media where project_id=pid and owner_user_id=u and node=p->>'node' and rebase and is_current
    and (p->>'workspace_id' is null or workspace_id is not distinct from p->>'workspace_id' or workspace_id is null) loop
   update public.mwcp_node_media set is_current=false where link_id=m.link_id;
   update public.mwcp_node_media set is_current=true where link_id=(select link_id from public.mwcp_node_media where project_id=pid and owner_user_id=u
    and output_key=m.output_key and link_id<>m.link_id order by request_seq desc,created_at desc limit 1);
   cnt:=cnt+1;
  end loop;
  answer:=jsonb_build_object('project_id',pid,'node',p->>'node','restored',cnt);
 elsif p_action='rebase_choices' then
  if not public.mwcp_valid_id(p->>'workspace_id') or jsonb_typeof(p->'rebase') is distinct from 'array' then raise exception 'invalid_request'; end if;
  for el in select value from jsonb_array_elements(p->'rebase') loop
   if not public.mwcp_valid_id(el->>'node') or coalesce(el->>'choice','') not in ('rebase','edit_only','keep_old') then raise exception 'invalid_request'; end if;
   insert into public.mwcp_rebase_choices values(pid,u,p->>'workspace_id',el->>'node',el->>'choice',now())
    on conflict(project_id,owner_user_id,workspace_id,node) do update set choice=excluded.choice,decided_at=now();
  end loop;
  answer:=jsonb_build_object('project_id',pid,'workspace_id',p->>'workspace_id','recorded',jsonb_array_length(p->'rebase'));
 elsif p_action='synced' then
  update public.mwcp_node_media set synced_at=now() where project_id=pid and owner_user_id=u and link_id in (select value from jsonb_array_elements_text(coalesce(p->'link_ids','[]')));
  answer:=jsonb_build_object('project_id',pid,'synced',true);
 elsif p_action='audio_get' then
  if not public.mwcp_valid_id(p->>'workspace_id') then raise exception 'invalid_request'; end if;
  answer:=coalesce((select jsonb_build_object('project_id',pid,'workspace_id',w.workspace_id,'a1',w.a1,'muted',w.muted) from public.mwcp_workspace_audio w
   where w.project_id=pid and w.owner_user_id=u and w.workspace_id=p->>'workspace_id'),jsonb_build_object('project_id',pid,'workspace_id',p->>'workspace_id','a1',null,'muted','[]'::jsonb));
 elsif p_action='audio_set' then
  if not public.mwcp_valid_id(p->>'workspace_id') or jsonb_typeof(p->'a1') is distinct from 'object' then raise exception 'invalid_request'; end if;
  if not exists(select 1 from public.mwcp_media song where song.media_id=p->'a1'->>'media_id' and song.project_id=pid and song.owner_user_id=u and song.status='ready' and song.mime_type like 'audio/%') then raise exception 'media_not_ready'; end if;
  insert into public.mwcp_workspace_audio(project_id,owner_user_id,workspace_id,a1) values(pid,u,p->>'workspace_id',p->'a1')
   on conflict(project_id,owner_user_id,workspace_id) do update set a1=excluded.a1,updated_at=now();
  answer:=jsonb_build_object('project_id',pid,'workspace_id',p->>'workspace_id','a1',p->'a1');
 elsif p_action='clip_mute_set' then
  if not public.mwcp_valid_id(p->>'workspace_id') or jsonb_typeof(p->'muted') is distinct from 'array' then raise exception 'invalid_request'; end if;
  insert into public.mwcp_workspace_audio(project_id,owner_user_id,workspace_id,muted) values(pid,u,p->>'workspace_id',p->'muted')
   on conflict(project_id,owner_user_id,workspace_id) do update set muted=excluded.muted,updated_at=now();
  answer:=jsonb_build_object('project_id',pid,'workspace_id',p->>'workspace_id','muted',p->'muted');
 else raise exception 'unknown_action'; end if;
 if mutation then insert into public.mwcp_media_receipts values(u,idem,p_action,original,answer); end if;
 return answer;
end $$;

-- ---------------------------------------------------------------- 11 waves
create function public.mwcp_wave_state(w public.mwcp_waves) returns text language sql stable set search_path=pg_catalog as $$
 select case when w.status='approved' and w.expires_at<=now() then 'expired' else w.status end $$;
create function public.mwcp_wave_view(w public.mwcp_waves) returns jsonb language sql stable set search_path=pg_catalog as $$
 select (to_jsonb(w)-'owner_user_id')||jsonb_build_object('state',public.mwcp_wave_state(w),
  'jobs',(select coalesce(jsonb_agg(jsonb_build_object('job_id',j.job_id,'item_key',j.item_key,'state',j.state,'output_key',j.output_key) order by j.created_at),'[]')
   from public.mwcp_execution_jobs j where j.wave_id=w.wave_id)) $$;

-- request (freeze a service-computed estimate), read, list. Approval is a separate entry (the APPROVE widget only), except
-- editor_rebuild: editor PATH B (12 EDITOR, OPEN PLANNING GAPS 2) has no approval form; the REBASE FORM press is the
-- authorization, so the ordered rebuild of every stale item is approved as it is made and paid as it runs.
create function public.mwcp_waves_gateway(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text; w public.mwcp_waves; est numeric;
begin
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 pid:=p->>'project_id';
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 if p_action in ('request','editor_rebuild') then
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
create function public.mwcp_wave_review(p_owner text,p_wave text) returns jsonb language plpgsql set search_path=pg_catalog as $$
declare w public.mwcp_waves;
begin
 select * into w from public.mwcp_waves where wave_id=p_wave and owner_user_id=p_owner;
 if not found then raise exception 'not_found'; end if;
 return public.mwcp_wave_view(w);
end $$;
create function public.mwcp_wave_approve(p_owner text,p_wave text,p_manifest_hash text,p_expected_version integer) returns jsonb language plpgsql set search_path=pg_catalog as $$
declare w public.mwcp_waves;
begin
 select * into w from public.mwcp_waves where wave_id=p_wave and owner_user_id=p_owner for update;
 if not found then raise exception 'not_found'; end if;
 if w.manifest_hash is distinct from p_manifest_hash then raise exception 'REVISION_CONFLICT'; end if;
 if w.status='approved' and w.expires_at>now() then return public.mwcp_wave_view(w); end if;
 if w.status<>'pending_approval' or w.version is distinct from p_expected_version then raise exception 'REVISION_CONFLICT'; end if;
 update public.mwcp_waves set status='approved',approved_at=now(),expires_at=now()+interval '24 hours',version=version+1,updated_at=now()
  where wave_id=w.wave_id returning * into w;
 return public.mwcp_wave_view(w);
end $$;

-- ---------------------------------------------------------------- 12 execution
create function public.mwcp_execution_event() returns trigger language plpgsql set search_path=pg_catalog as $$
begin
 insert into public.mwcp_execution_events(job_id,project_id,owner_user_id,version,state) values(new.job_id,new.project_id,new.owner_user_id,new.version,new.state);
 return new;
end $$;
create trigger mwcp_execution_event after insert or update on public.mwcp_execution_jobs for each row execute function public.mwcp_execution_event();

create function public.mwcp_execution_media(p_job text) returns jsonb language sql stable set search_path=pg_catalog as $$
 select coalesce(jsonb_agg(public.mwcp_media_json(a)-'object_path' order by a.created_at,a.media_id),'[]') from public.mwcp_media a where a.job_id=p_job $$;
create function public.mwcp_execution_bindings(p_job text) returns jsonb language sql stable set search_path=pg_catalog as $$
 select coalesce(jsonb_agg(jsonb_build_object('ordinal',i.ordinal,'role',i.role,'media_id',i.media_id,'value',i.value,'source',i.source) order by i.ordinal),'[]')
 from public.mwcp_execution_inputs i where i.job_id=p_job $$;
create function public.mwcp_execution_view(j public.mwcp_execution_jobs) returns jsonb language sql stable set search_path=pg_catalog as $$
 select (to_jsonb(j)-'owner_user_id'-'lease_id')||jsonb_build_object('inputs_bound',public.mwcp_execution_bindings(j.job_id),'outputs',public.mwcp_execution_media(j.job_id),
  'reconciliation_due',j.state='dispatching' and j.lease_expires_at<=now()) $$;
-- Frozen inputs (Morpheus media ids) and where the result lands (association: node or targets, role, slot, workspace, time point).
create function public.mwcp_execution_spec_io(s jsonb) returns boolean language sql immutable set search_path=pg_catalog as $$
 select coalesce((not s ? 'inputs' or (jsonb_typeof(s->'inputs')='array' and jsonb_array_length(s->'inputs')<=16 and not exists(
   select 1 from jsonb_array_elements(s->'inputs') x where jsonb_typeof(x)<>'object' or coalesce(x->>'role','') !~ '^[a-z_]{1,40}$'
    or not public.mwcp_valid_minted(x->>'media_id','media'))))
  and (not s ? 'association' or (jsonb_typeof(s->'association')='object'
   and coalesce(s->'association'->>'role','') in ('reference','icon','state','sheet','frame','board','clip','comic_page','cover','style_ref','audio_track','voiceover','assembly')
   and (public.mwcp_valid_id(s->'association'->>'node') or coalesce(jsonb_typeof(s->'association'->'targets')='array' and jsonb_array_length(s->'association'->'targets') between 1 and 30,false))
   and octet_length((s->'association')::text)<=16384)),false) $$;
-- Newest request wins: queued jobs for the same output are cancelled and point at the job that replaced them.
-- A rebuild runs in build order (references → cover → storyboards → video / comic → audio): a job of a rebuild wave waits
-- while an earlier-stage item has had no job at all yet, or has one still queued or running. An earlier item that ran
-- (ingested), failed (flagged) or whose jobs were all cancelled no longer holds the rest. The queue scan skips waiting jobs.
create function public.mwcp_rebuild_waiting(j public.mwcp_execution_jobs) returns boolean language sql stable set search_path=pg_catalog as $$
 select coalesce((select exists(select 1 from jsonb_array_elements(w.items) x
   where coalesce((x->>'stage')::int,0)<coalesce((select (y->>'stage')::int from jsonb_array_elements(w.items) y where y->>'key'=j.item_key),0)
    and (not exists(select 1 from public.mwcp_execution_jobs e where e.wave_id=w.wave_id and e.item_key=x->>'key')
     or exists(select 1 from public.mwcp_execution_jobs e where e.wave_id=w.wave_id and e.item_key=x->>'key'
      and e.state in ('prepared','approved','dispatching','response_received','needs_reconciliation'))))
  from public.mwcp_waves w where w.wave_id=j.wave_id and w.wave='rebuild'),false) $$;

create function public.mwcp_usurp(j public.mwcp_execution_jobs) returns void language plpgsql set search_path=pg_catalog as $$
begin
 if j.output_key is null then return; end if;
 update public.mwcp_execution_jobs set state='cancelled',error_code='superseded',superseded_by=j.job_id,version=version+1,updated_at=now()
  where project_id=j.project_id and owner_user_id=j.owner_user_id and output_key=j.output_key and job_id<>j.job_id
   and state in ('prepared','approved') and request_seq<j.request_seq;
end $$;

create function public.mwcp_execution(p_owner text,p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u text:=p_owner; pid text; j public.mwcp_execution_jobs; o public.mwcp_execution_jobs; s jsonb; a public.mwcp_media; b jsonb;
 w public.mwcp_waves; item jsonb; model text; out_events jsonb; head bigint; cursor bigint; lim integer; i integer; link jsonb; link_error text; ids text[]; used integer;
begin
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 pid:=p->>'project_id';
 if not public.mwcp_valid_id(pid) then raise exception 'invalid_request'; end if;
 if p_action='events' then
  cursor := coalesce((p->>'after_seq')::bigint,0); lim:=coalesce((p->>'limit')::integer,50);
  if cursor<0 or lim not between 1 and 100 then raise exception 'invalid_request'; end if;
  select coalesce(max(seq),0) into head from public.mwcp_execution_events where project_id=pid and owner_user_id=u;
  select coalesce(jsonb_agg(to_jsonb(e) - 'owner_user_id' order by seq),'[]') into out_events from
   (select * from public.mwcp_execution_events where project_id=pid and owner_user_id=u and seq>cursor order by seq limit lim) e;
  return jsonb_build_object('kind','morpheus.execution_updates/v2','project_id',pid,'events',out_events,'head_seq',head,
   'next_seq',coalesce((out_events->-1->>'seq')::bigint,cursor),'has_more',head>coalesce((out_events->-1->>'seq')::bigint,cursor));
 elsif p_action='prepare' then
  if coalesce(length(p->>'idempotency_key'),0) not between 8 and 100 then raise exception 'invalid_idempotency_key'; end if;
  s:=p->'spec';
  if jsonb_typeof(s) is distinct from 'object' or octet_length(s::text)>131072
   or coalesce(s->>'provider','') not in ('higgsfield','runway')
   or not public.mwcp_valid_id(s->>'route')
   or coalesce(s->>'tool','') !~ '^[A-Za-z0-9_.:/-]{1,128}$'
   or jsonb_typeof(s->'arguments') is distinct from 'object'
   or coalesce(s->>'schema_hash','') !~ '^[a-f0-9]{64}$'
   or (p->>'workspace_id' is not null and not public.mwcp_valid_id(p->>'workspace_id'))
   or not public.mwcp_execution_spec_io(s) then raise exception 'invalid_request'; end if;
  perform pg_advisory_xact_lock(hashtextextended('mwcp:execution:'||u||':'||(p->>'idempotency_key'),0));
  select * into j from public.mwcp_execution_jobs where owner_user_id=u and idempotency_key=p->>'idempotency_key';
  if found then
   if j.project_id<>pid or j.spec<>s then raise exception 'idempotency_conflict'; end if;
   return public.mwcp_execution_view(j);
  end if;
  -- Two requests for one output never both survive: serialize on the output as well.
  perform pg_advisory_xact_lock(hashtextextended('mwcp:output-job:'||u||':'||pid||':'||coalesce(p->>'output_key',(select x->>'output_key' from public.mwcp_waves w2,jsonb_array_elements(w2.items) x
   where w2.wave_id=p->>'wave_id' and x->>'key'=p->>'item_key'),p->>'idempotency_key'),0));
  -- Every frozen input is a ready media item of this project and owner.
  if exists(select 1 from jsonb_array_elements(coalesce(s->'inputs','[]')) x where not exists(select 1 from public.mwcp_media m
    where m.media_id=x->>'media_id' and m.project_id=pid and m.owner_user_id=u and m.status='ready')) then raise exception 'media_not_ready'; end if;
  if p ? 'wave_id' then
   -- Inside an approved wave the job is admitted at once: the person approved this item and its estimate with the wave.
   select * into w from public.mwcp_waves where wave_id=p->>'wave_id' and project_id=pid and owner_user_id=u for update;
   if not found then raise exception 'not_found'; end if;
   if w.status<>'approved' or w.expires_at<=now() then raise exception 'WAVE_NOT_APPROVED' using detail=jsonb_build_object('wave_id',w.wave_id,'state',public.mwcp_wave_state(w))::text; end if;
   select x into item from jsonb_array_elements(w.items) x where x->>'key'=p->>'item_key';
   if item is null then raise exception 'WAVE_ITEM_UNKNOWN' using detail=jsonb_build_object('wave_id',w.wave_id,'item_key',p->>'item_key')::text; end if;
   model := coalesce(s->'arguments'->'params'->>'model',s->'arguments'->>'model');
   if model is null or (model is distinct from item->>'model' and (item->>'fallback' is null or model is distinct from item->>'fallback'))
    or s->>'route' is distinct from item->>'route' or s->>'tool' is distinct from item->>'tool'
    or exists(select 1 from jsonb_each(case when model=item->>'model' then item->'params' else item->'fallback_params' end) kv
     where kv.key<>'model' and (s->'arguments'->'params'->kv.key) is distinct from kv.value) then
    raise exception 'WAVE_ITEM_MISMATCH' using detail=jsonb_build_object('item_key',item->>'key','route',item->>'route','models',jsonb_build_array(item->>'model',item->>'fallback'),'job_model',model)::text;
   end if;
   -- No ceiling, but no open tab either: an item admits at most max_jobs jobs that were not cancelled before dispatch.
   select count(*) into used from public.mwcp_execution_jobs where wave_id=w.wave_id and item_key=item->>'key' and state<>'cancelled';
   if used>=(item->>'max_jobs')::int then raise exception 'WAVE_ITEM_USED' using detail=jsonb_build_object('item_key',item->>'key','max_jobs',(item->>'max_jobs')::int)::text; end if;
   insert into public.mwcp_execution_jobs(project_id,owner_user_id,workspace_id,output_key,idempotency_key,spec,manifest_hash,state,approved_at,approval_expires_at,wave_id,item_key)
    values(pid,u,w.workspace_id,item->>'output_key',p->>'idempotency_key',s,encode(sha256(convert_to(s::text,'UTF8')),'hex'),'approved',now(),w.expires_at,w.wave_id,item->>'key') returning * into j;
  else
   insert into public.mwcp_execution_jobs(project_id,owner_user_id,workspace_id,output_key,idempotency_key,spec,manifest_hash)
    values(pid,u,p->>'workspace_id',p->>'output_key',p->>'idempotency_key',s,encode(sha256(convert_to(s::text,'UTF8')),'hex')) returning * into j;
  end if;
  perform public.mwcp_usurp(j);
  return public.mwcp_execution_view(j);
 elsif p_action='prepare_extension' then
  -- The ONE automatic dialogue extension of a clip, covered by the clip's own approval (03).
  if coalesce(length(p->>'idempotency_key'),0) not between 8 and 100 then raise exception 'invalid_idempotency_key'; end if;
  select * into o from public.mwcp_execution_jobs where job_id=p->>'extension_of' and project_id=pid and owner_user_id=u for update;
  if not found then raise exception 'not_found'; end if;
  if o.state<>'ingested' or o.spec->>'route' is distinct from 'clip' or o.extension_of is not null then raise exception 'invalid_state'; end if;
  s:=p->'spec';
  if jsonb_typeof(s) is distinct from 'object' or s->>'route' is distinct from 'clip_extend' or s->>'provider' is distinct from o.spec->>'provider'
   or s->>'tool' is distinct from o.spec->>'tool' or coalesce(s->'arguments'->'params'->>'model','') is distinct from coalesce(o.spec->'arguments'->'params'->>'model','-')
   or coalesce(s->>'schema_hash','') !~ '^[a-f0-9]{64}$' or jsonb_typeof(s->'arguments') is distinct from 'object' or not public.mwcp_execution_spec_io(s) then raise exception 'invalid_request'; end if;
  select * into j from public.mwcp_execution_jobs where extension_of=o.job_id;
  if found then
   if j.spec<>s then raise exception 'EXTENSION_USED' using detail=jsonb_build_object('job_id',o.job_id)::text; end if;
   return public.mwcp_execution_view(j);
  end if;
  insert into public.mwcp_execution_jobs(project_id,owner_user_id,workspace_id,output_key,idempotency_key,spec,manifest_hash,state,approved_at,approval_expires_at,wave_id,item_key,extension_of)
   values(pid,u,o.workspace_id,case when o.output_key is null then null else o.output_key||':extension' end,p->>'idempotency_key',s,encode(sha256(convert_to(s::text,'UTF8')),'hex'),
    'approved',now(),now()+interval '15 minutes',o.wave_id,o.item_key,o.job_id) returning * into j;
  return public.mwcp_execution_view(j);
 end if;
 select * into j from public.mwcp_execution_jobs where job_id=p->>'job_id' and project_id=pid and owner_user_id=u for update;
 if not found then raise exception 'not_found'; end if;
 if p_action='read' then
  return public.mwcp_execution_view(j);
 elsif p_action='bind_inputs' then
  if j.state<>'approved' or j.approval_expires_at<=now() then raise exception 'APPROVAL_REQUIRED'; end if;
  if jsonb_typeof(p->'bindings') is distinct from 'array' or jsonb_array_length(p->'bindings')<>jsonb_array_length(coalesce(j.spec->'inputs','[]')) then raise exception 'invalid_request'; end if;
  for i in 0..jsonb_array_length(p->'bindings')-1 loop
   b := p->'bindings'->i;
   if (b->>'media_id') is distinct from (j.spec->'inputs'->i->>'media_id') or (b->>'role') is distinct from (j.spec->'inputs'->i->>'role')
    or coalesce(b->>'source','') not in ('provider_job','imported') then raise exception 'invalid_request'; end if;
   select * into a from public.mwcp_media where media_id=b->>'media_id' and project_id=pid and owner_user_id=u;
   if a.media_id is null or a.status<>'ready' then raise exception 'media_not_ready'; end if;
   if b->>'source'='provider_job' and (a.provider is distinct from j.spec->>'provider' or a.provider_job_id is distinct from b->>'value') then raise exception 'invalid_request'; end if;
   insert into public.mwcp_execution_inputs(job_id,project_id,owner_user_id,ordinal,role,media_id,provider,value,source)
    values(j.job_id,pid,u,i,b->>'role',a.media_id,j.spec->>'provider',b->>'value',b->>'source') on conflict(job_id,ordinal) do nothing;
  end loop;
  return public.mwcp_execution_view(j);
 elsif p_action='claim' then
  if j.state<>'approved' then raise exception 'APPROVAL_REQUIRED'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  if j.approval_expires_at<=now() then raise exception 'APPROVAL_REQUIRED'; end if;
  if (select count(*) from public.mwcp_execution_inputs where job_id=j.job_id)<>jsonb_array_length(coalesce(j.spec->'inputs','[]')) then raise exception 'provider_inputs_unbound'; end if;
  if public.mwcp_rebuild_waiting(j) then
   raise exception 'REBUILD_WAITING' using detail=jsonb_build_object('wave_id',j.wave_id,'item_key',j.item_key)::text;
  end if;
  update public.mwcp_execution_jobs set state='dispatching',version=version+1,lease_id=gen_random_uuid(),
   lease_expires_at=now()+interval '60 seconds',updated_at=now() where job_id=j.job_id returning * into j;
  return to_jsonb(j)-'owner_user_id';
 elsif p_action in ('response','uncertain') then
  if j.state<>'dispatching' or j.lease_id is distinct from (p->>'lease_id')::uuid then raise exception 'invalid_state'; end if;
  if p_action='response' and (jsonb_typeof(p->'response') is distinct from 'object' or octet_length((p->'response')::text)>524288) then raise exception 'invalid_request'; end if;
  update public.mwcp_execution_jobs set state=case when p_action='response' then 'response_received' else 'needs_reconciliation' end,
   response=case when p_action='response' then p->'response' end,
   error_code=case when p_action='uncertain' then 'dispatch_outcome_unknown' end,version=version+1,updated_at=now()
   where job_id=j.job_id returning * into j;
 elsif p_action='ingest_reserve' then
  if j.state='ingested' then return jsonb_build_object('media_id',null,'status','ingested'); end if;
  if j.state<>'response_received' then raise exception 'invalid_state'; end if;
  if coalesce(p->>'provider_job_id','') !~ '^[A-Za-z0-9_.:-]{1,128}$' or coalesce(p->>'filename','') !~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$' then raise exception 'invalid_request'; end if;
  select * into a from public.mwcp_media where job_id=j.job_id and provider_job_id=p->>'provider_job_id';
  if not found then
   insert into public.mwcp_media(media_id,owner_user_id,project_id,object_path,mime_type,size,status,metadata,source,provider,provider_job_id,job_id)
    select g,u,pid,pid||'/'||g||'/'||(p->>'filename'),p->>'mime_type',(p->>'size')::bigint,'pending','{}','generation',
     j.spec->>'provider',p->>'provider_job_id',j.job_id from public.mwcp_new_id('media') g returning * into a;
  elsif a.status='pending' and (a.mime_type<>p->>'mime_type' or a.size<>(p->>'size')::bigint) then
   update public.mwcp_media set mime_type=p->>'mime_type',size=(p->>'size')::bigint where media_id=a.media_id returning * into a;
  end if;
  return jsonb_build_object('media_id',a.media_id,'status',a.status,'object_path',a.object_path,'mime_type',a.mime_type,'size',a.size);
 elsif p_action='ingest_finalize' then
  select * into a from public.mwcp_media where media_id=p->>'media_id' and job_id=j.job_id and project_id=pid and owner_user_id=u for update;
  if not found then raise exception 'not_found'; end if;
  if a.status='pending' then
   if j.state<>'response_received' then raise exception 'invalid_state'; end if;
   if coalesce(p->>'sha256','') !~ '^[0-9a-f]{64}$' then raise exception 'invalid_request'; end if;
   if not exists(select 1 from storage.objects o2 where o2.bucket_id='mwcp-media' and o2.name=a.object_path and
    (o2.metadata->>'size')::bigint=a.size and o2.metadata->>'mimetype'=a.mime_type) then raise exception 'storage_object_mismatch'; end if;
   update public.mwcp_media set status='ready',sha256=p->>'sha256',
    width=case when (p->>'width') ~ '^[1-9][0-9]{0,5}$' then (p->>'width')::integer end,
    height=case when (p->>'height') ~ '^[1-9][0-9]{0,5}$' then (p->>'height')::integer end,
    duration_ms=case when (p->>'duration_ms') ~ '^[1-9][0-9]{0,8}$' then (p->>'duration_ms')::integer end,
    metadata=jsonb_build_object('kind','morpheus.provider_output/v2','job_id',j.job_id,'manifest_hash',j.manifest_hash,'provider',j.spec->>'provider',
     'tool',j.spec->>'tool','route',j.spec->>'route','model',coalesce(j.spec->'arguments'->'params'->>'model',j.spec->'arguments'->>'model'),'source_host',p->>'source_host',
     'inputs',public.mwcp_execution_bindings(j.job_id),'ingested_at',now())
    where media_id=a.media_id returning * into a;
  end if;
  -- The frozen association, linked with the job's request order so a slower older job never overtakes a newer one.
  if coalesce((p->>'link')::boolean,false) and j.spec ? 'association' then
   begin
    link := public.mwcp_node_link(pid,u,(j.spec->'association')||jsonb_build_object('media_id',a.media_id,'workspace_id',coalesce(j.spec->'association'->>'workspace_id',j.workspace_id)),j.request_seq,j.job_id);
   exception when others then link_error := sqlerrm;
   end;
  end if;
  return jsonb_build_object('media',public.mwcp_media_json(a)-'object_path','association',link,'association_error',link_error);
 elsif p_action='ingest_complete' then
  if j.state='ingested' then return public.mwcp_execution_view(j); end if;
  if j.state<>'response_received' then raise exception 'invalid_state'; end if;
  select array_agg(value) into ids from jsonb_array_elements_text(p->'media_ids');
  if coalesce(array_length(ids,1),0)=0 or exists(select 1 from unnest(ids) id where not exists(
    select 1 from public.mwcp_media m where m.media_id=id and m.job_id=j.job_id and m.status='ready')) then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='ingested',error_code=null,version=version+1,updated_at=now() where job_id=j.job_id returning * into j;
 elsif p_action='ingest_fail' then
  if j.state='provider_failed' then return public.mwcp_execution_view(j); end if;
  if j.state<>'response_received' or coalesce(p->>'error_code','') !~ '^[a-z_]{1,64}$' then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='provider_failed',error_code=p->>'error_code',version=version+1,updated_at=now() where job_id=j.job_id returning * into j;
 elsif p_action='cancel' then
  if j.state='cancelled' then return public.mwcp_execution_view(j); end if;
  if j.state not in ('prepared','approved') then raise exception 'invalid_state'; end if;
  if (p->>'expected_version')::integer is distinct from j.version then raise exception 'REVISION_CONFLICT'; end if;
  update public.mwcp_execution_jobs set state='cancelled',version=version+1,updated_at=now() where job_id=j.job_id returning * into j;
 elsif p_action='recover' then
  if j.state='needs_reconciliation' then return public.mwcp_execution_view(j); end if;
  if j.state<>'dispatching' or j.lease_expires_at>now() then raise exception 'invalid_state'; end if;
  update public.mwcp_execution_jobs set state='needs_reconciliation',error_code='dispatch_outcome_unknown',version=version+1,updated_at=now()
   where job_id=j.job_id returning * into j;
 elsif p_action='dialogue_check' then
  if coalesce(p->>'outcome','') not in ('complete','extended','flagged','unavailable') then raise exception 'invalid_request'; end if;
  insert into public.mwcp_dialogue_checks(job_id,project_id,owner_user_id,outcome,struck,missing)
   values(j.job_id,pid,u,p->>'outcome',coalesce(p->'struck','[]'),coalesce(p->'missing','[]'));
  return public.mwcp_execution_view(j)||jsonb_build_object('dialogue_checks',(select jsonb_agg(jsonb_build_object('outcome',c.outcome,'struck',c.struck,'missing',c.missing) order by c.check_id)
   from public.mwcp_dialogue_checks c where c.job_id=j.job_id));
 else raise exception 'unknown_action'; end if;
 return public.mwcp_execution_view(j);
end $$;

-- The queue runner's scan: approved jobs not yet submitted (oldest first) and jobs waiting for their provider result, any owner.
-- The runner then acts as each job's owner through mwcp_execution.
create function public.mwcp_queue_scan(p_limit integer) returns jsonb language sql stable set search_path=pg_catalog as $$
 select jsonb_build_object(
  'queued',(select coalesce(jsonb_agg(jsonb_build_object('job_id',q.job_id,'project_id',q.project_id,'owner_user_id',q.owner_user_id,'version',q.version) order by q.created_at),'[]')
   from (select * from public.mwcp_execution_jobs j where state='approved' and approval_expires_at>now() and not public.mwcp_rebuild_waiting(j)
    order by created_at limit least(50,greatest(1,p_limit))) q),
  'running',(select coalesce(jsonb_agg(jsonb_build_object('job_id',q.job_id,'project_id',q.project_id,'owner_user_id',q.owner_user_id) order by q.created_at),'[]')
   from (select * from public.mwcp_execution_jobs where state='response_received' order by created_at limit least(50,greatest(1,p_limit))) q)) $$;

-- Confirmed approval: the APPROVE widget (through Story Atom) or the homepage session. Never a model-callable tool.
create function public.mwcp_execution_review(p_owner text,p_job text) returns jsonb language plpgsql set search_path=pg_catalog as $$
declare j public.mwcp_execution_jobs;
begin
 select * into j from public.mwcp_execution_jobs where job_id=p_job and owner_user_id=p_owner;
 if not found then raise exception 'not_found'; end if;
 return to_jsonb(j)-'owner_user_id'-'lease_id'-'response';
end $$;
create function public.mwcp_execution_approve(p_owner text,p_job text,p_manifest_hash text,p_expected_version integer) returns jsonb language plpgsql set search_path=pg_catalog as $$
declare j public.mwcp_execution_jobs;
begin
 select * into j from public.mwcp_execution_jobs where job_id=p_job and owner_user_id=p_owner for update;
 if not found then raise exception 'not_found'; end if;
 if j.manifest_hash is distinct from p_manifest_hash then raise exception 'REVISION_CONFLICT'; end if;
 if j.state='approved' and j.approval_expires_at>now() then return to_jsonb(j)-'owner_user_id'-'lease_id'; end if;
 if j.state<>'prepared' or j.version is distinct from p_expected_version then raise exception 'REVISION_CONFLICT'; end if;
 update public.mwcp_execution_jobs set state='approved',approved_at=now(),approval_expires_at=now()+interval '15 minutes',
  version=version+1,updated_at=now() where job_id=j.job_id returning * into j;
 return to_jsonb(j)-'owner_user_id'-'lease_id';
end $$;

-- ---------------------------------------------------------------- 13 held handoffs to Story Atom
create function public.mwcp_outbox_gateway(p_action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare ob public.mwcp_outbox;
begin
 if p_action='hold' then
  insert into public.mwcp_outbox(owner_user_id,project_id,kind,payload) values(p->>'owner_user_id',p->>'project_id',p->>'kind',p->'payload') returning * into ob;
  return to_jsonb(ob);
 elsif p_action='pending' then
  return jsonb_build_object('items',(select coalesce(jsonb_agg(to_jsonb(x) order by x.outbox_id),'[]') from
   (select * from public.mwcp_outbox where delivered_at is null and attempts<5 order by outbox_id limit least(200,greatest(1,coalesce((p->>'limit')::int,50)))) x));
 elsif p_action='delivered' then
  update public.mwcp_outbox set delivered_at=now(),attempts=attempts+1 where outbox_id=(p->>'outbox_id')::bigint and delivered_at is null;
  return jsonb_build_object('outbox_id',(p->>'outbox_id')::bigint,'delivered',true);
 elsif p_action='failed' then
  update public.mwcp_outbox set attempts=attempts+1,last_error=left(p->>'error',200) where outbox_id=(p->>'outbox_id')::bigint;
  return jsonb_build_object('outbox_id',(p->>'outbox_id')::bigint,'delivered',false);
 end if;
 raise exception 'unknown_action';
end $$;

-- ---------------------------------------------------------------- 14 homepage read-only view (media of one Story Atom project)
create function public.mwcp_portal_snapshot(p_owner text,p_project text) returns jsonb language plpgsql set search_path=pg_catalog as $$
begin
 if not public.mwcp_valid_id(p_project) then raise exception 'invalid_request'; end if;
 return jsonb_build_object('project_id',p_project,
  'media',coalesce((select jsonb_agg(jsonb_build_object('media_id',media_id,'mime_type',mime_type,'size',size,'status',status,'metadata',metadata,'object_path',object_path) order by created_at,media_id)
   from public.mwcp_media where project_id=p_project and owner_user_id=p_owner and variant='clean' and not coalesce((metadata->>'internal')::boolean,false)),'[]'),
  'links',coalesce((select jsonb_agg(public.mwcp_link_json(l) order by l.node,l.role) from public.mwcp_node_media l
   where l.project_id=p_project and l.owner_user_id=p_owner and l.is_current and l.variant='clean'),'[]'));
end $$;

do $$
declare f regprocedure;
begin
 for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname like 'mwcp\_%' loop
  execute format('revoke all on function %s from public,anon,authenticated',f);
  execute format('grant execute on function %s to service_role',f);
 end loop;
end $$;
$canonical$;
end $upgrade$;

-- The deployed provider credentials still belong to auth UUIDs. Resolve a canonical
-- Story Atom owner without moving or decrypting those credentials. Legacy OAuth
-- callbacks continue to pass the original UUID.
create or replace function public.sa_provider_auth_owner(p_owner text) returns uuid
language plpgsql stable security invoker set search_path=pg_catalog as $$
declare u uuid;
begin
 if p_owner ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' then return p_owner::uuid; end if;
 select auth_user_id into u from public.sa_users where id=p_owner;
 if u is null then raise exception 'provider account not linked' using errcode='28000'; end if;
 return u;
end $$;
revoke all on function public.sa_provider_auth_owner(text) from public,anon,authenticated;
grant execute on function public.sa_provider_auth_owner(text) to service_role;
do $provider$
declare definition text;
begin
 definition:=pg_get_functiondef('public.mwcp_provider(text,jsonb)'::regprocedure);
 if position('(p->>''owner'')::uuid' in definition)>0 then
  execute replace(definition,'(p->>''owner'')::uuid','public.sa_provider_auth_owner(p->>''owner'')');
 elsif position('sa_provider_auth_owner' in definition)=0 then
  raise exception 'unexpected provider contract; inspect before upgrading';
 end if;
end $provider$;
commit;
