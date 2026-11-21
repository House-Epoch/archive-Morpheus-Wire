-- Additive v0.2; no extensions and no changes to beta/recovery tables.
begin;
create table public.mwcp_clients(id text primary key,name text not null,redirect_uris jsonb not null);
create table public.mwcp_requests(hash text primary key,client_id text not null references public.mwcp_clients,
 redirect_uri text not null,resource text not null,state text not null,challenge text not null,scopes text[] not null,
 expires_at timestamptz not null,used_at timestamptz);
create table public.mwcp_connections(id uuid primary key default gen_random_uuid(),owner_user_id uuid not null references auth.users,
 client_id text not null references public.mwcp_clients,resource text not null check(length(resource)>0),scopes text[] not null,created_at timestamptz not null default now(),revoked_at timestamptz);
create table public.mwcp_codes(hash text primary key,connection_id uuid not null references public.mwcp_connections,
 client_id text not null,redirect_uri text not null,challenge text not null,expires_at timestamptz not null,used_at timestamptz);
create table public.mwcp_tokens(hash text primary key,connection_id uuid not null references public.mwcp_connections,
 family_id uuid not null,kind text not null check(kind in ('access','refresh')),expires_at timestamptz not null,used_at timestamptz,revoked_at timestamptz);
create index mwcp_tokens_family on public.mwcp_tokens(family_id);
create table public.mwcp_projects(id uuid primary key default gen_random_uuid(),owner_user_id uuid not null references auth.users,
 revision integer not null default 1 check(revision>0),manifest jsonb not null check(jsonb_typeof(manifest)='object'),
 created_at timestamptz not null default now(),updated_at timestamptz not null default now(),unique(id,owner_user_id));
create function public.mwcp_valid_path(p text) returns boolean language sql immutable set search_path=pg_catalog as $$
 select length(p) between 1 and 240 and p !~ '[\\:%]' and p !~ '(^|/)[.]' and p !~ '(^/|/$|//)'
 and p ~ '^[A-Za-z0-9_./ -]+$' and
 (p in ('story_context.json','graph/project_graph.json') or p like 'story/%' or p like 'source_files/%')
$$;
create table public.mwcp_documents(project_id uuid not null,owner_user_id uuid not null,path text not null check(public.mwcp_valid_path(path)),
 revision integer not null check(revision>0),content text not null check(octet_length(content)<=1048576),
 mime_type text not null check(mime_type in ('text/plain','text/markdown','application/json')),
 updated_at timestamptz not null default now(),primary key(project_id,path),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));
create table public.mwcp_document_versions(project_id uuid not null,owner_user_id uuid not null,path text not null,revision integer not null,
 content text not null,mime_type text not null,updated_at timestamptz not null default now(),primary key(project_id,path,revision),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));
create function public.mwcp_immutable() returns trigger language plpgsql set search_path=pg_catalog as $$
begin raise exception 'immutable_history'; end $$;
create trigger mwcp_versions_immutable before update or delete on public.mwcp_document_versions for each row execute function public.mwcp_immutable();
create table public.mwcp_graph_nodes(project_id uuid not null,owner_user_id uuid not null,cid text not null,source_revision integer not null,
 data jsonb not null,primary key(project_id,cid),foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));
create table public.mwcp_graph_edges(project_id uuid not null,owner_user_id uuid not null,ordinal integer not null,source_revision integer not null,
 data jsonb not null,primary key(project_id,ordinal),foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));
create table public.mwcp_media(asset_id uuid primary key default gen_random_uuid(),owner_user_id uuid not null,project_id uuid not null,
 object_path text not null unique,mime_type text not null check(mime_type in
 ('image/jpeg','image/png','image/webp','video/mp4','video/webm','audio/mpeg','audio/wav','audio/ogg')),
 size bigint not null check(size between 1 and 52428800),status text not null check(status in ('pending','ready')),
 metadata jsonb not null default '{}',unique(asset_id,project_id,owner_user_id),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id),
 check(object_path like owner_user_id::text||'/'||project_id::text||'/'||asset_id::text||'/%'));
create table public.mwcp_selections(project_id uuid not null,owner_user_id uuid not null,session_id text not null check(length(session_id) between 1 and 100),
 asset_id uuid not null,revision integer not null check(revision>0),updated_at timestamptz not null default now(),primary key(project_id,owner_user_id,session_id),
 foreign key(asset_id,project_id,owner_user_id) references public.mwcp_media(asset_id,project_id,owner_user_id));
create table public.mwcp_receipts(owner_user_id uuid not null references auth.users,key text not null check(length(key) between 8 and 128),
 action text not null,payload jsonb not null,result jsonb not null,primary key(owner_user_id,key));
do $$
declare t text;
begin
 foreach t in array array['projects','documents','document_versions','graph_nodes','graph_edges','media','selections','receipts','connections'] loop
 execute format('alter table public.mwcp_%I enable row level security',t);
 execute format('create policy mwcp_owner on public.mwcp_%I to authenticated using (auth.uid()=owner_user_id) with check (auth.uid()=owner_user_id)',t);
 execute format('revoke all on public.mwcp_%I from public,anon,authenticated',t);
 execute format('grant select on public.mwcp_%I to authenticated',t);
 execute format('grant all on public.mwcp_%I to service_role',t);
 end loop;
 foreach t in array array['clients','requests','codes','tokens'] loop
 execute format('alter table public.mwcp_%I enable row level security',t);
 execute format('revoke all on public.mwcp_%I from public,anon,authenticated',t);
 execute format('grant all on public.mwcp_%I to service_role',t);
 end loop;
end $$;
insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types) values
 ('mwcp-media','mwcp-media',false,52428800,array['image/jpeg','image/png','image/webp','video/mp4','video/webm','audio/mpeg','audio/wav','audio/ogg']);
-- Restrictive guard preserves other buckets while preventing inherited broad policies from exposing this bucket.
create policy mwcp_media_capability_only on storage.objects as restrictive for all to anon,authenticated
 using(bucket_id<>'mwcp-media') with check(bucket_id<>'mwcp-media');
-- Only service-minted signed capabilities can access this bucket.
create function public.mwcp_owner(p_hash text,p_scope text,p_resource text) returns uuid language plpgsql security invoker set search_path=pg_catalog as $$
declare u uuid; connection uuid;
begin
 select connection_id into connection from public.mwcp_tokens where hash=p_hash;
 perform 1 from public.mwcp_connections where id=connection for share;
 select c.owner_user_id into u from public.mwcp_tokens t join public.mwcp_connections c on c.id=t.connection_id
 where t.hash=p_hash and t.kind='access' and t.expires_at>now() and t.revoked_at is null and c.revoked_at is null
 and c.resource=p_resource and (p_scope is null or p_scope=any(c.scopes)) ;
 if u is null then raise exception 'unauthorized' using errcode='28000'; end if;
 return u;
end $$;

create function public.mwcp_gateway(p_hash text,p_action text,p jsonb,p_resource text) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u uuid; pid uuid; pr public.mwcp_projects; d public.mwcp_documents; r public.mwcp_receipts; a public.mwcp_media;
 answer jsonb; original jsonb:=p; g jsonb; n jsonb; e jsonb; nodes jsonb; edges jsonb; node_cid text; i int; lim int; offst int; edge_ordinal int; selection_revision int;
 mutation boolean; scope text; idem text; aid uuid; cfg jsonb;
begin
 mutation:=p_action in ('create_project','write_document','save_graph','reserve_media_upload','finalize_media_upload','select_media');
 scope:=case when p_action like '%media%' then 'media:' else 'projects:' end||case when mutation then 'write' else 'read' end;
 u:=public.mwcp_owner(p_hash,scope,p_resource);
 lim:=least(100,greatest(1,coalesce((p->>'limit')::int,30))); offst:=greatest(0,coalesce((p->>'offset')::int,0));
 if offst>1000000 then raise exception 'invalid_offset'; end if;
 if mutation then
  idem:=p->>'idempotency_key';
  if idem is null or length(idem) not between 8 and 128 then raise exception 'invalid_idempotency_key'; end if;
  -- Serializes first-use receipts, including creates before a project ID exists.
  perform pg_advisory_xact_lock(hashtextextended('mwcp:mutation:'||u::text,0));
  select * into r from public.mwcp_receipts where owner_user_id=u and key=idem;
  if found then
   if r.action<>p_action or r.payload<>p then raise exception 'idempotency_conflict'; end if; return r.result;
  end if;
 end if;
 if p_action='list_projects' then
  select jsonb_build_object('projects',coalesce(jsonb_agg(x),'[]'),'offset',offst,'limit',lim) into answer from
   (select id,revision,manifest->>'name' as name,updated_at from public.mwcp_projects where owner_user_id=u order by id limit lim offset offst) x;
 elsif p_action='create_project' then
  cfg:=p->'onboarding';
  if jsonb_typeof(p->'manifest') is distinct from 'object' or coalesce(length(p->'manifest'->>'name'),0) not between 1 and 120
   or jsonb_typeof(cfg) is distinct from 'object' or not(p->'manifest' ?& array['scope','mediaStyle','aspectRatio','creativeFreedom'])
   or p->'manifest'->>'creativeFreedom' not in ('strict','balanced','creative','unbounded')
   or cfg->>'projectScope' is distinct from p->'manifest'->>'scope'
   or cfg->>'mediaStyle' is distinct from p->'manifest'->>'mediaStyle'
   or cfg->>'aspectRatio' is distinct from p->'manifest'->>'aspectRatio'
   or cfg->>'creativeFreedom' is distinct from p->'manifest'->>'creativeFreedom' then raise exception 'invalid_onboarding'; end if;
  insert into public.mwcp_projects(owner_user_id,manifest) values(u,p->'manifest') returning * into pr;
  update public.mwcp_projects set manifest=manifest||jsonb_build_object('id',pr.id,'projectId',pr.id) where id=pr.id returning * into pr;
  cfg:=cfg||jsonb_build_object('projectId',pr.id,'projectName',pr.manifest->>'name');
  insert into public.mwcp_documents values(pr.id,u,'source_files/onboarding_config.json',1,cfg::text,'application/json',now());
  insert into public.mwcp_document_versions select * from public.mwcp_documents where project_id=pr.id;
  answer:=to_jsonb(pr);
 else
  pid:=(p->>'project_id')::uuid;
  select * into pr from public.mwcp_projects where id=pid and owner_user_id=u for update;
  if not found then raise exception 'not_found'; end if;
  if p_action='open_project' then answer:=to_jsonb(pr);
  elsif p_action='list_documents' then
   select jsonb_build_object('documents',coalesce(jsonb_agg(x),'[]'),'project_revision',pr.revision) into answer from
    (select path,revision,mime_type,octet_length(content) as bytes from public.mwcp_documents where project_id=pid and owner_user_id=u order by path limit lim offset offst) x;
  elsif p_action in ('read_document','read_graph') then
   if p->>'path'='project.json' then answer:=jsonb_build_object('path','project.json','revision',pr.revision,'content',pr.manifest::text,'mime_type','application/json');
   else
    select * into d from public.mwcp_documents where project_id=pid and owner_user_id=u and path=case when p_action='read_graph' then 'graph/project_graph.json' else p->>'path' end;
    if p_action='read_document' and p ? 'revision' then
     select project_id,owner_user_id,path,revision,content,mime_type,updated_at into d from public.mwcp_document_versions
      where project_id=pid and owner_user_id=u and path=p->>'path' and revision=(p->>'revision')::int;
    end if;
    if d.project_id is null then raise exception 'not_found'; end if;
    answer:=jsonb_build_object('path',d.path,'revision',d.revision,'project_revision',pr.revision,'content',
     substring(d.content from offst+1 for least(lim*1024,65536)),'total_characters',length(d.content),'mime_type',d.mime_type);
   end if;
  elsif p_action='query_graph' then
   if p->>'kind'='edges' then
    select jsonb_build_object('edges',coalesce(jsonb_agg(x),'[]'),'project_revision',pr.revision) into answer from
    (select ordinal,source_revision,data from public.mwcp_graph_edges where project_id=pid and owner_user_id=u
     and (p->>'from_cid' is null or data->>'from_cid'=p->>'from_cid')
     and (p->>'to_cid' is null or data->>'to_cid'=p->>'to_cid') order by ordinal limit lim offset offst) x;
   else
   select jsonb_build_object('nodes',coalesce(jsonb_agg(x),'[]'),'project_revision',pr.revision) into answer from
    (select cid,source_revision,data from public.mwcp_graph_nodes where project_id=pid and owner_user_id=u
      and (p->>'prefix' is null or left(cid,length(p->>'prefix'))=p->>'prefix') order by cid limit lim offset offst) x;
   end if;
  elsif p_action in ('write_document','save_graph') then
   if pr.revision is distinct from (p->>'expected_project_revision')::int then raise exception 'project_revision_conflict'; end if;
   if p_action='save_graph' then p:=p||jsonb_build_object('path','graph/project_graph.json','content',(p->'graph')::text,'mime_type','application/json'); end if;
   if not coalesce(public.mwcp_valid_path(p->>'path'),false) then raise exception 'invalid_path'; end if;
   if p->>'path'='source_files/onboarding_config.json' then raise exception 'onboarding_immutable_v02'; end if;
   select * into d from public.mwcp_documents where project_id=pid and path=p->>'path';
   if coalesce(d.revision,0) is distinct from (p->>'expected_document_revision')::int then raise exception 'document_revision_conflict'; end if;
   i:=coalesce(d.revision,0)+1;
   if p->>'path'='graph/project_graph.json' then
    g:=(p->>'content')::jsonb;
    if jsonb_typeof(g) is distinct from 'object' or not(g ?& array['nodes','edges']) or
     jsonb_typeof(g->'nodes') not in ('array','object') or jsonb_typeof(g->'edges') not in ('array','object') then raise exception 'invalid_graph'; end if;
    if jsonb_typeof(g->'nodes')='object' then
     if exists(select 1 from jsonb_each(g->'nodes') where value ? 'cid' and value->>'cid'<>key) then raise exception 'cid_key_mismatch'; end if;
     select coalesce(jsonb_agg(case when value ? 'cid' then value else value||jsonb_build_object('cid',key) end),'[]') into nodes from jsonb_each(g->'nodes');
    else nodes:=g->'nodes'; end if;
    if jsonb_typeof(g->'edges')='object' then select coalesce(jsonb_agg(value),'[]') into edges from jsonb_each(g->'edges'); else edges:=g->'edges'; end if;
    if jsonb_array_length(nodes)>10000 or jsonb_array_length(edges)>30000 then raise exception 'graph_too_large'; end if;
    delete from public.mwcp_graph_edges where project_id=pid; delete from public.mwcp_graph_nodes where project_id=pid;
    for n in select value from jsonb_array_elements(nodes) loop
     node_cid:=n->>'cid';
     if jsonb_typeof(n) is distinct from 'object' or node_cid is null or length(node_cid) not between 1 and 160 then raise exception 'invalid_cid'; end if;
     insert into public.mwcp_graph_nodes values(pid,u,node_cid,i,n);
    end loop;
    edge_ordinal:=0;
    for e in select value from jsonb_array_elements(edges) loop
     if jsonb_typeof(e) is distinct from 'object' or e->>'from_cid' is null or e->>'to_cid' is null or
      not exists(select 1 from public.mwcp_graph_nodes where project_id=pid and mwcp_graph_nodes.cid=e->>'from_cid') or
      not exists(select 1 from public.mwcp_graph_nodes where project_id=pid and mwcp_graph_nodes.cid=e->>'to_cid') then raise exception 'dangling_edge'; end if;
     insert into public.mwcp_graph_edges values(pid,u,edge_ordinal,i,e);
     edge_ordinal:=edge_ordinal+1;
    end loop;
   end if;
   insert into public.mwcp_documents values(pid,u,p->>'path',i,p->>'content',p->>'mime_type',now())
    on conflict(project_id,path) do update set revision=excluded.revision,content=excluded.content,mime_type=excluded.mime_type,updated_at=excluded.updated_at;
   insert into public.mwcp_document_versions select * from public.mwcp_documents where project_id=pid and path=p->>'path';
   update public.mwcp_projects set revision=revision+1,updated_at=now() where id=pid returning * into pr;
   answer:=jsonb_build_object('project_id',pid,'project_revision',pr.revision,'path',p->>'path','document_revision',i);
  elsif p_action='list_media' then
   select jsonb_build_object('project_id',pid,'project_revision',pr.revision,'session_id',coalesce(p->>'session_id','default'),'selection_revision',coalesce((select revision from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=coalesce(p->>'session_id','default')),0),'media',coalesce(jsonb_agg(x),'[]'),'selection',(select asset_id from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=coalesce(p->>'session_id','default'))) into answer from
    (select asset_id,mime_type,size,status,metadata,object_path from public.mwcp_media where project_id=pid and owner_user_id=u order by asset_id limit lim offset offst) x;
  elsif p_action='reserve_media_upload' then
   if coalesce(p->>'filename','') !~ '^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$' or p->>'filename' like '%..%' then raise exception 'invalid_filename'; end if;
   aid:=gen_random_uuid();
   insert into public.mwcp_media values(aid,u,pid,u::text||'/'||pid::text||'/'||aid::text||'/'||(p->>'filename'),
    p->>'mime_type',(p->>'size')::bigint,'pending',coalesce(p->'metadata','{}')) returning * into a;
   answer:=to_jsonb(a);
  elsif p_action in ('finalize_media_upload','select_media','media_capability') then
   select * into a from public.mwcp_media where asset_id=(p->>'asset_id')::uuid and project_id=pid and owner_user_id=u for update;
   if not found then raise exception 'not_found'; end if;
   if p_action='finalize_media_upload' then
    if not exists(select 1 from storage.objects o where o.bucket_id='mwcp-media' and o.name=a.object_path and
     (o.metadata->>'size')::bigint=a.size and o.metadata->>'mimetype'=a.mime_type) then raise exception 'storage_object_mismatch'; end if;
    update public.mwcp_media set status='ready' where asset_id=a.asset_id;
    answer:=jsonb_build_object('asset_id',a.asset_id,'status','ready');
   elsif p_action='select_media' then
    if a.status<>'ready' then raise exception 'media_not_ready'; end if;
    select coalesce((select revision from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=coalesce(p->>'session_id','default')),0) into selection_revision;
    if selection_revision is distinct from (p->>'expected_selection_revision')::int then raise exception 'selection_revision_conflict'; end if;
    selection_revision:=selection_revision+1;
    insert into public.mwcp_selections values(pid,u,coalesce(p->>'session_id','default'),a.asset_id,selection_revision,now())
     on conflict(project_id,owner_user_id,session_id) do update set asset_id=excluded.asset_id,revision=excluded.revision,updated_at=now();
    answer:=jsonb_build_object('asset_id',a.asset_id,'project_id',pid,'session_id',coalesce(p->>'session_id','default'),'selection_revision',selection_revision);
   else answer:=to_jsonb(a); end if;
  else raise exception 'unknown_action'; end if;
 end if;
 if pr.id is not null then
  answer:=answer||jsonb_build_object('_view',jsonb_build_object('project',jsonb_build_object('id',pr.id,'revision',pr.revision,'manifest',jsonb_build_object('name',pr.manifest->'name'))));
 end if;
 if mutation then insert into public.mwcp_receipts values(u,idem,p_action,original,answer); end if;
 return answer;
end $$;

create function public.mwcp_oauth(action text,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare req public.mwcp_requests; code public.mwcp_codes; tok public.mwcp_tokens; con public.mwcp_connections;
 cl public.mwcp_clients; family uuid; answer jsonb;
begin
 if action='register' then
  insert into public.mwcp_clients values(p->>'id',p->>'name',p->'redirect_uris'); return p;
 elsif action='authorize' then
  select * into cl from public.mwcp_clients where id=p->>'client_id';
  if not found or not(cl.redirect_uris ? (p->>'redirect_uri')) then raise exception 'invalid_client'; end if;
  insert into public.mwcp_requests values(p->>'hash',cl.id,p->>'redirect_uri',p->>'resource',p->>'state',p->>'challenge',
   array(select jsonb_array_elements_text(p->'scopes')),now()+interval '10 minutes',null);
  return jsonb_build_object('ok',true);
 elsif action in ('request','consent') then
  select * into req from public.mwcp_requests where hash=p->>'hash' for update;
  if not found or req.expires_at<=now() or req.used_at is not null then raise exception 'invalid_request'; end if;
  if action='request' then return jsonb_build_object('scopes',req.scopes,'client_name',(select name from public.mwcp_clients where id=req.client_id),'expires_at',req.expires_at); end if;
  update public.mwcp_requests set used_at=now() where hash=req.hash;
  if p->>'decision'='allow' then
   insert into public.mwcp_connections(owner_user_id,client_id,resource,scopes) values((p->>'owner')::uuid,req.client_id,req.resource,req.scopes) returning * into con;
   insert into public.mwcp_codes values(p->>'code_hash',con.id,req.client_id,req.redirect_uri,req.challenge,now()+interval '5 minutes',null);
  end if;
  return jsonb_build_object('redirect_uri',req.redirect_uri,'state',req.state);
 elsif action='code' then
  select * into code from public.mwcp_codes where hash=p->>'hash' for update;
  if not found or code.used_at is not null or code.expires_at<=now() or code.client_id is distinct from p->>'client_id' or
   code.redirect_uri is distinct from p->>'redirect_uri' or
   code.challenge is distinct from p->>'challenge' then raise exception 'invalid_grant'; end if;
  select * into con from public.mwcp_connections where id=code.connection_id for update;
  if con.revoked_at is not null or con.resource is distinct from p->>'resource' then raise exception 'invalid_grant'; end if;
  update public.mwcp_codes set used_at=now() where hash=code.hash; family:=gen_random_uuid();
 elsif action='refresh' then
  select * into tok from public.mwcp_tokens where hash=p->>'hash' and kind='refresh';
  if not found then return jsonb_build_object('error','invalid_grant'); end if;
  select * into con from public.mwcp_connections where id=tok.connection_id for update;
  select * into tok from public.mwcp_tokens where hash=p->>'hash' and kind='refresh' for update;
  if con.resource is distinct from p->>'resource' then return jsonb_build_object('error','invalid_target'); end if;
  if p ? 'scope' and (p->>'scope' is null or not(string_to_array(p->>'scope',' ') @> con.scopes and string_to_array(p->>'scope',' ') <@ con.scopes and cardinality(string_to_array(p->>'scope',' '))=cardinality(con.scopes))) then return jsonb_build_object('error','invalid_scope'); end if;
  if con.client_id is distinct from p->>'client_id' or con.revoked_at is not null or tok.expires_at<=now() or tok.revoked_at is not null
   then return jsonb_build_object('error','invalid_grant'); end if;
  if tok.used_at is not null then
   update public.mwcp_tokens set revoked_at=now() where family_id=tok.family_id;
   return jsonb_build_object('error','invalid_grant');
  end if;
  update public.mwcp_tokens set used_at=now() where hash=tok.hash; family:=tok.family_id;
 elsif action='revoke' then
  select c.* into con from public.mwcp_tokens t join public.mwcp_connections c on c.id=t.connection_id
   where t.hash=p->>'hash' and c.client_id=p->>'client_id' for update of c;
  if found then update public.mwcp_connections set revoked_at=now() where id=con.id; end if;
  return jsonb_build_object('ok',true);
 elsif action='connections' then
  select coalesce(jsonb_agg(x),'[]') into answer from
   (select c.id,c.scopes,c.created_at,c.revoked_at,client_row.name as client_name from public.mwcp_connections c join public.mwcp_clients client_row on client_row.id=c.client_id
    where c.owner_user_id=(p->>'owner')::uuid order by c.created_at desc limit 100) x;
  return jsonb_build_object('connections',answer);
 elsif action='disconnect' then
  update public.mwcp_connections set revoked_at=now() where id=(p->>'id')::uuid and owner_user_id=(p->>'owner')::uuid;
  return jsonb_build_object('ok',true);
 else raise exception 'unknown_action'; end if;
 insert into public.mwcp_tokens values(p->>'access_hash',con.id,family,'access',now()+interval '15 minutes',null,null);
 insert into public.mwcp_tokens values(p->>'refresh_hash',con.id,family,'refresh',now()+interval '30 days',null,null);
 return jsonb_build_object('scope',array_to_string(con.scopes,' '));
end $$;
revoke all on function public.mwcp_owner(text,text,text),public.mwcp_gateway(text,text,jsonb,text),public.mwcp_oauth(text,jsonb),
 public.mwcp_immutable(),public.mwcp_valid_path(text) from public,anon,authenticated;
grant execute on function public.mwcp_owner(text,text,text),public.mwcp_gateway(text,text,jsonb,text),public.mwcp_oauth(text,jsonb),public.mwcp_valid_path(text) to service_role;
commit;
