-- v0.6: Story Atom v1.5 storage (docs/contracts/). Scoped node identity (project_id, cid, scope) with versions,
-- revision rejection, locked fields and edge-type staleness; scoped edges with derived edges; media associations with
-- input-hash staleness; per-project stage state and the cut.
-- Backward compatible: every v0.2–v0.5 function keeps its signature. save_graph and the graph document keep working and
-- are diffed into the new tables; node-level writes regenerate the document as a derived export (with a read-only
-- media_id from the primary thumbnail). mwcp_graph_nodes/_edges are read once by the backfill and no longer written;
-- a later migration drops them.
begin;

alter table public.mwcp_projects add column story_revision integer not null default 0 check (story_revision>=0);
alter table public.mwcp_receipts add column created_at timestamptz not null default now();
alter table public.mwcp_media
 add column source text not null default 'upload' check (source in ('upload','generation')),
 add column provider text check (provider is null or provider in ('higgsfield','runway')),
 add column provider_job_id text,
 add column job_id uuid,
 add column sha256 text check (sha256 is null or sha256 ~ '^[0-9a-f]{64}$'),
 add column width integer check (width is null or width>0),
 add column height integer check (height is null or height>0),
 add column duration_ms integer check (duration_ms is null or duration_ms>=0),
 add column generated_from_node_id uuid,
 add column generated_from_version integer,
 add column input_revision text,
 add column created_at timestamptz not null default now();

create table public.mwcp_story_nodes(node_id uuid primary key default gen_random_uuid(),project_id uuid not null,owner_user_id uuid not null,
 cid text not null check(length(cid) between 1 and 160),
 scope text check(scope is null or scope in ('full-feature','feature-length','short-film','comic','trailer')),
 type text not null check(length(type) between 1 and 160),wave numeric,title text,
 fields jsonb not null default '{}' check(jsonb_typeof(fields)='object'),body text,
 extra jsonb not null default '{}' check(jsonb_typeof(extra)='object'),
 locked jsonb not null default '[]' check(jsonb_typeof(locked)='array'),
 authored_by text not null default 'chat',version integer not null default 1 check(version>0),
 revision_id uuid not null default gen_random_uuid(),is_stale boolean not null default false,stale_reason text,
 ordinal integer not null default 0,source_revision integer not null default 0,
 created_at timestamptz not null default now(),updated_at timestamptz not null default now(),
 unique nulls not distinct(project_id,cid,scope),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));
create index mwcp_story_nodes_type on public.mwcp_story_nodes(project_id,type,scope);

-- Every committed version, immutable.
create table public.mwcp_story_node_versions(node_id uuid not null,version integer not null,project_id uuid not null,owner_user_id uuid not null,
 cid text not null,scope text,revision_id uuid not null,type text not null,title text,fields jsonb not null,body text,extra jsonb not null,
 locked jsonb not null,authored_by text not null,written_at timestamptz not null default now(),primary key(node_id,version),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));
create trigger mwcp_story_versions_immutable before update or delete on public.mwcp_story_node_versions for each row execute function public.mwcp_immutable();

-- derived_from: the node whose fields produced a derived edge (null for authored edges).
create table public.mwcp_story_edges(edge_id uuid primary key default gen_random_uuid(),project_id uuid not null,owner_user_id uuid not null,
 from_node_id uuid not null references public.mwcp_story_nodes(node_id) on delete cascade,
 to_node_id uuid not null references public.mwcp_story_nodes(node_id) on delete cascade,
 type text not null check(length(type) between 1 and 160),extra jsonb not null default '{}' check(jsonb_typeof(extra)='object'),
 derived boolean not null default false,derived_from uuid references public.mwcp_story_nodes(node_id) on delete cascade,
 version integer not null default 1,revision_id uuid not null default gen_random_uuid(),is_stale boolean not null default false,
 ordinal integer not null default 0,source_revision integer not null default 0,created_at timestamptz not null default now(),
 unique(from_node_id,to_node_id,type),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));
create index mwcp_story_edges_to on public.mwcp_story_edges(to_node_id);
create index mwcp_story_edges_project on public.mwcp_story_edges(project_id);
create index mwcp_story_edges_derived on public.mwcp_story_edges(derived_from);

create table public.mwcp_node_media(association_id uuid primary key default gen_random_uuid(),project_id uuid not null,owner_user_id uuid not null,
 node_id uuid not null references public.mwcp_story_nodes(node_id) on delete cascade,asset_id uuid not null,
 role text not null check(role in ('reference','thumbnail','shot_render','style_guide','audio_track','director_board','board_cell')),
 is_primary_thumbnail boolean not null default false,sort_order integer not null default 0,
 association_meta jsonb not null default '{}' check(jsonb_typeof(association_meta)='object' and octet_length(association_meta::text)<=4096),
 node_version_at_link integer not null,input_hash text,created_by_job_id uuid,created_at timestamptz not null default now(),
 unique(node_id,asset_id,role),
 foreign key(asset_id,project_id,owner_user_id) references public.mwcp_media(asset_id,project_id,owner_user_id),
 foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));
create unique index mwcp_node_media_primary on public.mwcp_node_media(node_id) where is_primary_thumbnail;
create index mwcp_node_media_project on public.mwcp_node_media(project_id,role);

-- Only work recorded (in_progress) and completions are stored; locked, available and stale are computed.
create table public.mwcp_stage_state(project_id uuid not null,owner_user_id uuid not null,
 stage_id text not null check(stage_id in ('brief','story','moodboard','references','cut','frames','video','assembly')),
 status text not null check(status in ('in_progress','completed')),version integer not null default 1,
 completed_story_revision integer,evidence jsonb not null default '{}',completed_at timestamptz,updated_at timestamptz not null default now(),
 primary key(project_id,stage_id),foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id));

do $$
declare t text;
begin
 foreach t in array array['story_nodes','story_node_versions','story_edges','node_media','stage_state'] loop
  execute format('alter table public.mwcp_%I enable row level security',t);
  execute format('create policy mwcp_owner on public.mwcp_%I to authenticated using (auth.uid()=owner_user_id) with check (auth.uid()=owner_user_id)',t);
  execute format('revoke all on public.mwcp_%I from public,anon,authenticated',t);
  execute format('grant select on public.mwcp_%I to authenticated',t);
  execute format('grant all on public.mwcp_%I to service_role',t);
 end loop;
end $$;

-- ---------------------------------------------------------------- vocabulary
-- App project scopes map onto the engine's medium keys (core/storyatom_paths.py); agnostic takes the engine default.
create function public.mwcp_scope_key(s text) returns text language plpgsql immutable set search_path=pg_catalog as $$
begin
 if s is null then return null; end if;
 case lower(s)
  when 'full-feature' then return 'full-feature'; when 'feature-length' then return 'feature-length';
  when 'short-film' then return 'short-film'; when 'comic' then return 'comic'; when 'trailer' then return 'trailer';
  when 'film' then return 'feature-length'; when 'short_story' then return 'short-film'; when 'music_video' then return 'short-film';
  when 'agnostic' then return 'full-feature';
  else raise exception 'invalid_scope';
 end case;
end $$;
create function public.mwcp_scope_key_or_null(s text) returns text language plpgsql immutable set search_path=pg_catalog as $$
begin return public.mwcp_scope_key(s); exception when others then return null; end $$;
-- Waves 4 and later branch by medium; everything else is scope-independent.
create function public.mwcp_scoped_type(t text) returns boolean language sql immutable set search_path=pg_catalog as $$
 select coalesce(t in ('scene','page','cut','beat','evt','panel','frame','media','image','sound','video','comic_page'),false) $$;
create function public.mwcp_wave(t text) returns numeric language sql immutable set search_path=pg_catalog as $$
 select case when t in ('syn','aes','vis','cul','spc') then 1 when t in ('cast','age','loc','subloc','prop','mode') then 2 when t='dlg' then 2.5
  when t in ('chr','lane','rel','fac','nar','ke','cfl','thm','lore') then 3 when t='dlgx' then 3.2
  when t in ('arc','vw','mov','state','state_trigger','xtr','crd') then 3.5 when t in ('scene','page','cut','beat','evt','panel','frame') then 4
  when t in ('media','image','sound','video','comic_page') then 8 end $$;
create function public.mwcp_project_scope(p_project uuid) returns text language sql stable set search_path=pg_catalog as $$
 select coalesce(public.mwcp_scope_key_or_null(manifest->>'scope'),'full-feature') from public.mwcp_projects where id=p_project $$;
-- cids named by a field: a string, an array of strings, or objects carrying cid/id.
create function public.mwcp_cids(j jsonb) returns setof text language sql immutable set search_path=pg_catalog as $$
 select x from (
  select case jsonb_typeof(j) when 'string' then j#>>'{}' when 'object' then coalesce(j->>'cid',j->>'id') end x
  union all
  select case jsonb_typeof(e) when 'string' then e#>>'{}' when 'object' then coalesce(e->>'cid',e->>'id') end
  from jsonb_array_elements(case when jsonb_typeof(j)='array' then j else '[]'::jsonb end) e) s
 where x is not null and length(x) between 1 and 160 $$;

-- ---------------------------------------------------------------- identity
-- Lenient lookup for derived edges: the preferred scope, then the shared node, then any.
create function public.mwcp_find(p_project uuid,p_cid text,p_prefer text) returns uuid language sql stable set search_path=pg_catalog as $$
 select node_id from public.mwcp_story_nodes where project_id=p_project and cid=p_cid
 order by (scope is not distinct from p_prefer) desc,(scope is null) desc,scope limit 1 $$;
-- Strict lookup for authored edges: an explicit scope is exact; otherwise prefer the source's scope, then shared, then the only one.
create function public.mwcp_resolve(p_project uuid,p_cid text,p_has_scope boolean,p_scope text,p_prefer text) returns uuid language plpgsql stable set search_path=pg_catalog as $$
declare r uuid; n int;
begin
 if p_has_scope then
  select node_id into r from public.mwcp_story_nodes where project_id=p_project and cid=p_cid and scope is not distinct from public.mwcp_scope_key(p_scope);
  if r is null then raise exception 'dangling_edge'; end if;
  return r;
 end if;
 select node_id into r from public.mwcp_story_nodes where project_id=p_project and cid=p_cid and scope is not distinct from p_prefer;
 if r is not null then return r; end if;
 select node_id into r from public.mwcp_story_nodes where project_id=p_project and cid=p_cid and scope is null;
 if r is not null then return r; end if;
 select count(*),min(node_id::text)::uuid into n,r from public.mwcp_story_nodes where project_id=p_project and cid=p_cid;
 if n=0 then raise exception 'dangling_edge'; end if;
 if n>1 then raise exception 'AMBIGUOUS_SCOPE' using detail=jsonb_build_object('cid',p_cid)::text; end if;
 return r;
end $$;
-- The scope a write lands in. Lenient (save_graph, backfill) never fails on an unknown scope value.
create function public.mwcp_identity(p_project uuid,p_cid text,p_has_scope boolean,p_scope text,p_type text,p_lenient boolean) returns text language plpgsql stable set search_path=pg_catalog as $$
declare n int; s text; ps text := public.mwcp_project_scope(p_project);
begin
 if p_has_scope then
  if p_lenient then s := public.mwcp_scope_key_or_null(p_scope); else s := public.mwcp_scope_key(p_scope); end if;
  if p_lenient and p_type is not null then
   if not public.mwcp_scoped_type(p_type) then s := null; elsif s is null then s := ps; end if;
  end if;
  return s;
 end if;
 select count(*),min(scope) into n,s from public.mwcp_story_nodes where project_id=p_project and cid=p_cid;
 if n=1 then return s; end if;
 if n>1 then
  if exists(select 1 from public.mwcp_story_nodes where project_id=p_project and cid=p_cid and scope is not distinct from case when public.mwcp_scoped_type(p_type) then ps end) then
   return case when public.mwcp_scoped_type(p_type) then ps end;
  end if;
  raise exception 'AMBIGUOUS_SCOPE' using detail=jsonb_build_object('cid',p_cid,'scopes',(select jsonb_agg(scope) from public.mwcp_story_nodes where project_id=p_project and cid=p_cid))::text;
 end if;
 return case when public.mwcp_scoped_type(p_type) then ps end;
end $$;
-- Read or link a node: an explicit scope is exact (a read falls back to the shared node); otherwise the only node with the cid.
create function public.mwcp_node_lookup(p_project uuid,tg jsonb,p_fallback boolean) returns public.mwcp_story_nodes language plpgsql stable set search_path=pg_catalog as $$
declare n public.mwcp_story_nodes; c int;
begin
 if tg ? 'scope' and coalesce(tg->>'scope','')<>'*' then
  select * into n from public.mwcp_story_nodes where project_id=p_project and cid=tg->>'cid' and scope is not distinct from public.mwcp_scope_key(tg->>'scope');
  if n.node_id is null and p_fallback then select * into n from public.mwcp_story_nodes where project_id=p_project and cid=tg->>'cid' and scope is null; end if;
 else
  select count(*) into c from public.mwcp_story_nodes where project_id=p_project and cid=tg->>'cid';
  if c>1 then raise exception 'AMBIGUOUS_SCOPE' using detail=jsonb_build_object('cid',tg->>'cid','scopes',(select jsonb_agg(scope) from public.mwcp_story_nodes where project_id=p_project and cid=tg->>'cid'))::text; end if;
  select * into n from public.mwcp_story_nodes where project_id=p_project and cid=tg->>'cid';
 end if;
 if n.node_id is null then raise exception 'NODE_NOT_FOUND' using detail=jsonb_build_object('cid',tg->>'cid','scope',tg->'scope')::text; end if;
 return n;
end $$;

-- ---------------------------------------------------------------- media currency (morpheus.unit_input/v1)
-- The node's revision; for boards and clips also the primary reference of every participant one hop away and the
-- project's style_guide assets. Thumbnails and audio are never stale.
create function public.mwcp_input_hash(p_node uuid,p_role text) returns text language sql stable set search_path=pg_catalog as $$
 select case when p_role in ('thumbnail','audio_track') then null else
  encode(sha256(convert_to(concat_ws('|','morpheus.unit_input/v1',n.revision_id::text,
   case when p_role in ('director_board','board_cell','shot_render') then
    'refs:'||coalesce((select string_agg(x,',' order by x) from (select distinct o.cid||'@'||coalesce(o.scope,'')||'='||coalesce((
      select m.asset_id::text from public.mwcp_node_media m where m.node_id=o.node_id and m.role='reference' order by m.sort_order,m.created_at limit 1),'') x
     from public.mwcp_story_edges e join public.mwcp_story_nodes o on o.node_id=case when e.from_node_id=n.node_id then e.to_node_id else e.from_node_id end
     where (e.from_node_id=n.node_id or e.to_node_id=n.node_id) and e.type in ('participates_in','spoken_by','belongs_to')
      and o.type in ('cast','loc','subloc','prop','age','state','mode')) r),'')
    ||'|style:'||coalesce((select string_agg(m.asset_id::text,',' order by m.asset_id::text) from public.mwcp_node_media m where m.project_id=n.project_id and m.role='style_guide'),'')
   end),'UTF8')),'hex') end
 from public.mwcp_story_nodes n where n.node_id=p_node $$;

-- ---------------------------------------------------------------- JSON shapes
create function public.mwcp_node_json(n public.mwcp_story_nodes) returns jsonb language sql stable set search_path=pg_catalog as $$
 select n.extra||jsonb_strip_nulls(jsonb_build_object('cid',n.cid,'scope',n.scope,'type',n.type,'wave',n.wave,'authored_by',n.authored_by,'body',n.body,'stale_reason',n.stale_reason))
  ||jsonb_build_object('node_id',n.node_id,'version',n.version,'revision_id',n.revision_id,
   'fields',n.fields||coalesce((select jsonb_build_object('media_id',m.asset_id) from public.mwcp_node_media m where m.node_id=n.node_id and m.is_primary_thumbnail limit 1),'{}'::jsonb))
  ||case when n.is_stale then '{"is_stale":true}'::jsonb else '{}'::jsonb end
  ||case when n.locked<>'[]'::jsonb then jsonb_build_object('locked',n.locked) else '{}'::jsonb end $$;
create function public.mwcp_edge_json(e public.mwcp_story_edges) returns jsonb language sql stable set search_path=pg_catalog as $$
 select e.extra||jsonb_build_object('from_cid',f.cid,'to_cid',t.cid,'type',e.type)
  ||case when f.scope is not null then jsonb_build_object('from_scope',f.scope) else '{}'::jsonb end
  ||case when t.scope is not null then jsonb_build_object('to_scope',t.scope) else '{}'::jsonb end
  ||case when e.derived then '{"derived":true}'::jsonb else '{}'::jsonb end
 from public.mwcp_story_nodes f,public.mwcp_story_nodes t where f.node_id=e.from_node_id and t.node_id=e.to_node_id $$;
create function public.mwcp_assoc_json(m public.mwcp_node_media) returns jsonb language sql stable set search_path=pg_catalog as $$
 select jsonb_build_object('kind','morpheus.node_media/v1','association_id',m.association_id,'project_id',m.project_id,
  'node',jsonb_build_object('cid',n.cid,'scope',n.scope),'cid',n.cid,'scope',n.scope,'asset_id',m.asset_id,'role',m.role,
  'is_primary_thumbnail',m.is_primary_thumbnail,'sort_order',m.sort_order,'association_meta',m.association_meta,
  'node_version_at_link',m.node_version_at_link,'input_hash',m.input_hash,
  'is_stale',m.input_hash is distinct from public.mwcp_input_hash(m.node_id,m.role),
  'created_by_job_id',m.created_by_job_id,'created_at',m.created_at)
 from public.mwcp_story_nodes n where n.node_id=m.node_id $$;
-- object_path is for the service to sign previews; tools strip it before anything leaves.
create function public.mwcp_media_json(a public.mwcp_media) returns jsonb language sql stable set search_path=pg_catalog as $$
 select jsonb_strip_nulls(jsonb_build_object('kind','morpheus.media_asset/v1','asset_id',a.asset_id,'project_id',a.project_id,'status',a.status,'source',a.source,
  'provider',a.provider,'provider_job_id',a.provider_job_id,'job_id',a.job_id,'mime_type',a.mime_type,'size',a.size,'sha256',a.sha256,
  'width',a.width,'height',a.height,'duration_ms',a.duration_ms,'input_revision',a.input_revision,'metadata',a.metadata,'created_at',a.created_at,
  'object_path',a.object_path)) $$;
-- The graph document as a view of the tables. Top-level keys the document already had are kept.
create function public.mwcp_graph_export(p_project uuid) returns jsonb language sql stable set search_path=pg_catalog as $$
 select coalesce((select case when jsonb_typeof(content::jsonb)='object' then content::jsonb-'nodes'-'edges' end
   from public.mwcp_documents where project_id=p_project and path='graph/project_graph.json'),'{}'::jsonb)
  ||jsonb_build_object('schema',coalesce((select content::jsonb->>'schema' from public.mwcp_documents where project_id=p_project and path='graph/project_graph.json'),'storyatom.graph/v1.5'),
   'nodes',coalesce((select jsonb_agg(public.mwcp_node_json(n) order by n.ordinal,n.cid,n.scope nulls first) from public.mwcp_story_nodes n where n.project_id=p_project),'[]'::jsonb),
   'edges',coalesce((select jsonb_agg(public.mwcp_edge_json(e) order by e.derived,e.ordinal,e.created_at) from public.mwcp_story_edges e where e.project_id=p_project),'[]'::jsonb)) $$;

-- ---------------------------------------------------------------- documents and commits
create function public.mwcp_doc_put(p_project uuid,p_owner uuid,p_path text,p_content text,p_mime text) returns integer language plpgsql security invoker set search_path=pg_catalog as $$
declare r integer;
begin
 if octet_length(p_content)>1048576 then raise exception 'graph_too_large'; end if;
 select coalesce(max(revision),0)+1 into r from public.mwcp_documents where project_id=p_project and path=p_path;
 insert into public.mwcp_documents values(p_project,p_owner,p_path,r,p_content,p_mime,now())
  on conflict(project_id,path) do update set revision=excluded.revision,content=excluded.content,mime_type=excluded.mime_type,updated_at=excluded.updated_at;
 insert into public.mwcp_document_versions select * from public.mwcp_documents where project_id=p_project and path=p_path;
 return r;
end $$;
-- After node-level writes: regenerate the graph document and move the project revision once.
create function public.mwcp_graph_commit(p_project uuid,p_owner uuid) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare r integer; pr integer;
begin
 r := public.mwcp_doc_put(p_project,p_owner,'graph/project_graph.json',public.mwcp_graph_export(p_project)::text,'application/json');
 update public.mwcp_projects set revision=revision+1,updated_at=now() where id=p_project returning revision into pr;
 return jsonb_build_object('project_revision',pr,'document_revision',r);
end $$;

-- ---------------------------------------------------------------- derived edges (graph/derive.py + momentScope speakers)
create function public.mwcp_add_derived(p_project uuid,p_owner uuid,p_from uuid,p_to uuid,p_type text,p_src uuid) returns void language sql security invoker set search_path=pg_catalog as $$
 insert into public.mwcp_story_edges(project_id,owner_user_id,from_node_id,to_node_id,type,derived,derived_from)
 select p_project,p_owner,p_from,p_to,p_type,true,p_src where p_from is not null and p_to is not null and p_from<>p_to
 on conflict(from_node_id,to_node_id,type) do nothing $$;
create function public.mwcp_derive(p_project uuid,p_nodes uuid[]) returns void language plpgsql security invoker set search_path=pg_catalog as $$
declare n public.mwcp_story_nodes; c text; k text;
begin
 delete from public.mwcp_story_edges where project_id=p_project and derived and (p_nodes is null or derived_from=any(p_nodes));
 for n in select * from public.mwcp_story_nodes where project_id=p_project and (p_nodes is null or node_id=any(p_nodes)) loop
  if n.type='chr' then
   for c in select public.mwcp_cids(n.fields->'participants') loop perform public.mwcp_add_derived(p_project,n.owner_user_id,public.mwcp_find(p_project,c,n.scope),n.node_id,'participates_in',n.node_id); end loop;
   for c in select public.mwcp_cids(n.fields->'lane') loop perform public.mwcp_add_derived(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'belongs_to',n.node_id); end loop;
   for c in select public.mwcp_cids(n.fields->'dialogue') loop perform public.mwcp_add_derived(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'delivers',n.node_id); end loop;
  end if;
  if n.type in ('scene','page','cut') then
   for c in select public.mwcp_cids(n.fields->'events') loop perform public.mwcp_add_derived(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'cites',n.node_id); end loop;
  end if;
  if n.type='beat' then
   for c in select public.mwcp_cids(n.fields->'source_events') loop perform public.mwcp_add_derived(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'cites',n.node_id); end loop;
  end if;
  if n.type='state_trigger' then
   for c in select public.mwcp_cids(n.fields->'on') loop perform public.mwcp_add_derived(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'cites',n.node_id); end loop;
  end if;
  if n.type in ('dlg','dlgx') then
   for c in select public.mwcp_cids(n.fields->'speaker') loop perform public.mwcp_add_derived(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'spoken_by',n.node_id); end loop;
  end if;
  if n.type in ('dlgx','vw','mov','dlg') then
   for c in select public.mwcp_cids(n.fields->'chr_id') union select substring(n.cid from '_(chr_[0-9]+)(_|$)') loop
    if c is not null then perform public.mwcp_add_derived(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'belongs_to',n.node_id); end if;
   end loop;
  end if;
  foreach k in array array['cast_id','prop_id','location_id','loc_id','parent_id','parent','owner','place'] loop
   for c in select public.mwcp_cids(n.fields->k) loop perform public.mwcp_add_derived(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'belongs_to',n.node_id); end loop;
  end loop;
 end loop;
end $$;

-- ---------------------------------------------------------------- staleness (storyatom/store/query.py verdicts)
-- Walks edges pointing at each changed node, up to 4 hops. Participation (participates_in, appears_in and the speaker
-- edge spoken_by) stops the walk: who is in a moment does not make it stale.
create function public.mwcp_mark_stale(p_project uuid,p_changed uuid[],p_exclude uuid[]) returns void language plpgsql security invoker set search_path=pg_catalog as $$
declare ids uuid[]; reasons text[]; walked uuid[];
begin
 with recursive walk(node_id,root,depth,path,verdict) as (
  select n.node_id,n.cid||' changed to v'||n.version,0,array[n.node_id],null::text from public.mwcp_story_nodes n where n.node_id=any(p_changed)
  union all
  select e.from_node_id,w.root,w.depth+1,w.path||e.from_node_id,case when e.type in ('cites','depicts','delivers') then 'stale' else 'possibly_wrong' end
  from walk w join public.mwcp_story_edges e on e.to_node_id=w.node_id
  where w.depth<4 and e.type not in ('participates_in','appears_in','spoken_by') and not e.from_node_id=any(w.path))
 select coalesce(array_agg(h.node_id),'{}'),coalesce(array_agg(h.reason),'{}'),(select coalesce(array_agg(distinct node_id),'{}') from walk)
  into ids,reasons,walked
  from (select distinct on (node_id) node_id,verdict||': '||root reason from walk where depth>0 and not node_id=any(p_exclude) order by node_id,depth,verdict desc) h;
 update public.mwcp_story_nodes s set is_stale=true,stale_reason=x.reason from unnest(ids,reasons) as x(node_id,reason) where s.node_id=x.node_id;
 update public.mwcp_story_edges set is_stale=true where project_id=p_project and from_node_id=any(ids) and to_node_id=any(walked)
  and type not in ('participates_in','appears_in','spoken_by');
end $$;

-- ---------------------------------------------------------------- one node write
-- o: mode merge (tools: fields merge, null removes) or replace (save_graph, backfill: the node as given),
-- override_locks, approved_by_user, author, ordinal, source_revision, strict_media, require_existing.
create function public.mwcp_node_put(p_project uuid,p_owner uuid,n jsonb,o jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare v_cid text := n->>'cid'; v_type text; sc text; cur public.mwcp_story_nodes; fin public.mwcp_story_nodes; f jsonb; b text; ex jsonb; lk jsonb;
 k text; v jsonb; ev integer; changed boolean := false; created boolean := false; media uuid; media_set boolean := false; hits text[];
 v_replace boolean := o->>'mode'='replace'; approved boolean := coalesce(o->>'approved_by_user','false')='true';
begin
 if v_cid is null or length(v_cid) not between 1 and 160 or (not v_replace and v_cid !~ '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$') then raise exception 'invalid_cid'; end if;
 v_type := coalesce(n->>'type',n->>'node_type');
 if v_replace and v_type is null then v_type := (select type from public.mwcp_story_nodes where project_id=p_project and cid=v_cid limit 1); end if;
 if v_replace and v_type is null then v_type := split_part(v_cid,'_',1); end if;
 sc := public.mwcp_identity(p_project,v_cid,n ? 'scope',n->>'scope',v_type,v_replace);
 select * into cur from public.mwcp_story_nodes where project_id=p_project and cid=v_cid and scope is not distinct from sc for update;
 if n ? 'expected_version' and jsonb_typeof(n->'expected_version')='number' then
  ev := (n->>'expected_version')::integer;
  if coalesce(cur.version,0)<>ev then
   if cur.node_id is null then raise exception 'NODE_NOT_FOUND' using detail=jsonb_build_object('cid',v_cid,'scope',sc,'expected_version',ev)::text; end if;
   raise exception 'REVISION_CONFLICT' using detail=jsonb_build_object('cid',v_cid,'scope',sc,'expected_version',ev,'current_version',cur.version,'current_revision_id',cur.revision_id)::text;
  end if;
 end if;
 if cur.node_id is null and coalesce(o->>'require_existing','false')='true' then
  raise exception 'NODE_NOT_FOUND' using detail=jsonb_build_object('cid',v_cid,'scope',sc)::text;
 end if;
 if cur.node_id is null then
  if v_type is null then raise exception 'node_type_required'; end if;
 else
  if v_type is not null and v_type<>cur.type then
   raise exception 'TYPE_IMMUTABLE' using detail=jsonb_build_object('cid',v_cid,'scope',sc,'stored_type',cur.type,'requested_type',v_type)::text;
  end if;
  v_type := cur.type;
 end if;
 if length(v_type) not between 1 and 160 then raise exception 'invalid_request'; end if;
 if sc is not null and not public.mwcp_scoped_type(v_type) then raise exception 'invalid_scope'; end if;
 if v_replace then
  f := case when jsonb_typeof(n->'fields')='object' then n->'fields' else '{}'::jsonb end;
  b := n->>'body';
  ex := n-array['cid','scope','type','node_type','wave','authored_by','fields','body','version','revision_id','node_id','is_stale','stale_reason','locked','title','expected_version'];
  lk := case when jsonb_typeof(n->'locked')='array' then n->'locked' else coalesce(cur.locked,'[]'::jsonb) end;
 else
  f := coalesce(cur.fields,'{}'::jsonb);
  for k,v in select key,value from jsonb_each(case when jsonb_typeof(n->'fields')='object' then n->'fields' else '{}'::jsonb end) loop
   if v='null'::jsonb then f := f-k; else f := f||jsonb_build_object(k,v); end if;
  end loop;
  b := case when n ? 'body' then n->>'body' else cur.body end;
  ex := coalesce(cur.extra,'{}'::jsonb);
  lk := coalesce(cur.locked,'[]'::jsonb);
  if coalesce(jsonb_array_length(case when jsonb_typeof(n->'lock')='array' then n->'lock' end),0)+coalesce(jsonb_array_length(case when jsonb_typeof(n->'unlock')='array' then n->'unlock' end),0)>0 then
   if not approved then raise exception 'APPROVAL_REQUIRED' using detail=jsonb_build_object('cid',v_cid,'reason','Adding or removing a lock needs approved_by_user')::text; end if;
   select coalesce(jsonb_agg(x order by x),'[]'::jsonb) into lk from (
    select x from jsonb_array_elements_text(lk) x union select x from jsonb_array_elements_text(case when jsonb_typeof(n->'lock')='array' then n->'lock' else '[]'::jsonb end) x) s
    where x not in (select jsonb_array_elements_text(case when jsonb_typeof(n->'unlock')='array' then n->'unlock' else '[]'::jsonb end));
  end if;
 end if;
 -- media_id is never stored on a node: it becomes (or clears) the primary thumbnail association.
 if f ? 'media_id' then
  if jsonb_typeof(f->'media_id')='string' and f->>'media_id' ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' then media := (f->>'media_id')::uuid; media_set := true;
  elsif jsonb_typeof(f->'media_id')='null' then media_set := true; end if;
  f := f-'media_id';
 elsif v_replace and cur.node_id is not null then media_set := exists(select 1 from public.mwcp_node_media where node_id=cur.node_id and is_primary_thumbnail);
 end if;
 if cur.node_id is not null then
  select array_agg(x) into hits from jsonb_array_elements_text(cur.locked) x where (x='body' and b is distinct from cur.body) or (x<>'body' and cur.fields->x is distinct from f->x);
  if hits is not null and not (coalesce(o->>'override_locks','false')='true' and approved) then
   raise exception 'FIELD_LOCKED' using detail=jsonb_build_object('cid',v_cid,'scope',sc,'fields',to_jsonb(hits))::text;
  end if;
 end if;
 if cur.node_id is null then
  insert into public.mwcp_story_nodes(project_id,owner_user_id,cid,scope,type,wave,title,fields,body,extra,locked,authored_by,ordinal,source_revision)
  values(p_project,p_owner,v_cid,sc,v_type,coalesce(public.mwcp_wave(v_type),case when jsonb_typeof(n->'wave')='number' then (n->>'wave')::numeric end),
   coalesce(f->>'name',f->>'title'),f,b,ex,lk,coalesce(case when v_replace then n->>'authored_by' end,o->>'author','chat'),
   coalesce((o->>'ordinal')::integer,(select coalesce(max(ordinal),-1)+1 from public.mwcp_story_nodes where project_id=p_project)),coalesce((o->>'source_revision')::integer,0))
  returning * into fin;
  created := true; changed := true;
 else
  changed := f is distinct from cur.fields or b is distinct from cur.body or ex is distinct from cur.extra or lk is distinct from cur.locked;
  if changed then
   update public.mwcp_story_nodes set fields=f,body=b,extra=ex,locked=lk,title=coalesce(f->>'name',f->>'title'),version=version+1,revision_id=gen_random_uuid(),
    is_stale=false,stale_reason=null,authored_by=coalesce(case when v_replace then n->>'authored_by' end,o->>'author',authored_by),
    ordinal=coalesce((o->>'ordinal')::integer,ordinal),source_revision=coalesce((o->>'source_revision')::integer,source_revision),updated_at=now()
   where node_id=cur.node_id returning * into fin;
   update public.mwcp_story_edges set is_stale=false where from_node_id=cur.node_id;
  else
   if o ? 'ordinal' and (o->>'ordinal')::integer<>cur.ordinal then update public.mwcp_story_nodes set ordinal=(o->>'ordinal')::integer where node_id=cur.node_id; end if;
   fin := cur;
  end if;
 end if;
 if changed then
  insert into public.mwcp_story_node_versions(node_id,version,project_id,owner_user_id,cid,scope,revision_id,type,title,fields,body,extra,locked,authored_by)
  values(fin.node_id,fin.version,p_project,p_owner,fin.cid,fin.scope,fin.revision_id,fin.type,fin.title,fin.fields,fin.body,fin.extra,fin.locked,fin.authored_by);
 end if;
 if media_set and media is not null and exists(select 1 from public.mwcp_node_media where node_id=fin.node_id and is_primary_thumbnail and asset_id=media) then media_set := false; end if;
 if media_set then
  if media is null or not exists(select 1 from public.mwcp_media where asset_id=media and project_id=p_project) then
   if media is not null and coalesce(o->>'strict_media','false')='true' then raise exception 'not_found'; end if;
   update public.mwcp_node_media set is_primary_thumbnail=false where node_id=fin.node_id and is_primary_thumbnail;
  else
   if coalesce(o->>'strict_media','false')='true' and (select status from public.mwcp_media where asset_id=media)<>'ready' then raise exception 'media_not_ready'; end if;
   update public.mwcp_node_media set is_primary_thumbnail=false where node_id=fin.node_id and is_primary_thumbnail and not (asset_id=media and role='thumbnail');
   insert into public.mwcp_node_media(project_id,owner_user_id,node_id,asset_id,role,is_primary_thumbnail,node_version_at_link)
   values(p_project,p_owner,fin.node_id,media,'thumbnail',true,fin.version)
   on conflict(node_id,asset_id,role) do update set is_primary_thumbnail=true;
  end if;
 end if;
 return jsonb_build_object('node_id',fin.node_id,'cid',fin.cid,'scope',fin.scope,'type',fin.type,'version',fin.version,'revision_id',fin.revision_id,'created',created,'changed',changed);
end $$;

-- ---------------------------------------------------------------- save_graph and backfill: a whole document into the tables
-- Nodes absent from the document are removed, except scoped twins of a cid the document still holds.
create function public.mwcp_graph_sync(p_project uuid,p_owner uuid,g jsonb,p_rev integer,o jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare nodes jsonb; edges jsonb; n jsonb; e jsonb; i integer := 0; r jsonb; kept uuid[] := '{}'; upd uuid[] := '{}'; shared boolean := false;
 removed integer; rm_shared boolean; f uuid; t uuid;
begin
 if jsonb_typeof(g) is distinct from 'object' or not(g ?& array['nodes','edges']) or
  jsonb_typeof(g->'nodes') not in ('array','object') or jsonb_typeof(g->'edges') not in ('array','object') then raise exception 'invalid_graph'; end if;
 if jsonb_typeof(g->'nodes')='object' then
  if exists(select 1 from jsonb_each(g->'nodes') where value ? 'cid' and value->>'cid'<>key) then raise exception 'cid_key_mismatch'; end if;
  select coalesce(jsonb_agg(case when jsonb_typeof(value)='object' and not value ? 'cid' then value||jsonb_build_object('cid',key) else value end),'[]') into nodes from jsonb_each(g->'nodes');
 else nodes := g->'nodes'; end if;
 if jsonb_typeof(g->'edges')='object' then select coalesce(jsonb_agg(value),'[]') into edges from jsonb_each(g->'edges'); else edges := g->'edges'; end if;
 if jsonb_array_length(nodes)>10000 or jsonb_array_length(edges)>30000 then raise exception 'graph_too_large'; end if;
 for n in select value from jsonb_array_elements(nodes) loop
  if jsonb_typeof(n) is distinct from 'object' or n->>'cid' is null or length(n->>'cid') not between 1 and 160 then raise exception 'invalid_cid'; end if;
  r := public.mwcp_node_put(p_project,p_owner,n,o||jsonb_build_object('mode','replace','ordinal',i,'source_revision',p_rev));
  if (r->>'node_id')::uuid=any(kept) then raise exception 'duplicate_cid'; end if;
  kept := kept||(r->>'node_id')::uuid;
  if (r->>'changed')::boolean then
   if not (r->>'created')::boolean then upd := upd||(r->>'node_id')::uuid; end if;
   if r->>'scope' is null then shared := true; end if;
  end if;
  i := i+1;
 end loop;
 with gone as (delete from public.mwcp_story_nodes s where s.project_id=p_project and not s.node_id=any(kept)
   and not exists(select 1 from jsonb_array_elements(nodes) x where x->>'cid'=s.cid) returning s.scope)
 select count(*),coalesce(bool_or(scope is null),false) into removed,rm_shared from gone;
 delete from public.mwcp_story_edges where project_id=p_project and not derived;
 i := 0;
 for e in select value from jsonb_array_elements(edges) loop
  if jsonb_typeof(e) is distinct from 'object' or e->>'from_cid' is null or e->>'to_cid' is null then raise exception 'dangling_edge'; end if;
  if coalesce(e->>'derived','false')<>'true' then
   f := public.mwcp_resolve(p_project,e->>'from_cid',e ? 'from_scope',e->>'from_scope',null);
   t := public.mwcp_resolve(p_project,e->>'to_cid',e ? 'to_scope',e->>'to_scope',(select scope from public.mwcp_story_nodes where node_id=f));
   insert into public.mwcp_story_edges(project_id,owner_user_id,from_node_id,to_node_id,type,extra,ordinal,source_revision)
   values(p_project,p_owner,f,t,coalesce(e->>'type','related_to'),e-array['from_cid','to_cid','type','from_scope','to_scope','derived','edge_id','version','revision_id','is_stale'],i,p_rev)
   on conflict(from_node_id,to_node_id,type) do update set derived=false,derived_from=null,extra=excluded.extra,ordinal=excluded.ordinal,source_revision=excluded.source_revision;
   i := i+1;
  end if;
 end loop;
 perform public.mwcp_derive(p_project,null);
 if array_length(upd,1)>0 then perform public.mwcp_mark_stale(p_project,upd,kept); end if;
 if shared or rm_shared then update public.mwcp_projects set story_revision=story_revision+1 where id=p_project; end if;
 return jsonb_build_object('nodes',array_length(kept,1),'updated',coalesce(array_length(upd,1),0),'removed',removed);
end $$;

-- ---------------------------------------------------------------- stages
create function public.mwcp_stage_list() returns table(id text,ord integer,requires text[],name text,requirement text) language sql immutable set search_path=pg_catalog as $$
 values ('brief',1,'{}'::text[],'Conversation, source and live graph','The person approves the premise (questionnaire with approved_by_user)'),
  ('story',2,'{brief}'::text[],'Story authoring','At least one syn, cast and chr node, and no stale shared node'),
  ('moodboard',3,'{story}'::text[],'Style moodboard','A current style_guide association'),
  ('references',4,'{story}'::text[],'Reference plates','A current reference for every cast, loc and prop that participates in a CHR event'),
  ('cut',5,'{story}'::text[],'Select the cut','A cut: ordered CHR moments, an agreed duration and board blocks (set_cut)'),
  ('frames',6,'{cut,references}'::text[],'Director Boards','A current director_board for every board block of the cut'),
  ('video',7,'{frames}'::text[],'Video direction and clip inspection','A current clip (shot_render, video) for every board block'),
  ('assembly',8,'{video}'::text[],'Optional voiceover and final assembly','An assembled cut is recorded') $$;
create function public.mwcp_stage_envelope(p_project uuid) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare s record; st public.mwcp_stage_state; eff jsonb := '{}'; status text; deps_ok boolean; srev integer; out jsonb := '[]'; allowed text[] := '{}'; cur text;
begin
 select story_revision into srev from public.mwcp_projects where id=p_project;
 for s in select * from public.mwcp_stage_list() order by ord loop
  select * into st from public.mwcp_stage_state where project_id=p_project and stage_id=s.id;
  deps_ok := not exists(select 1 from unnest(s.requires) r where coalesce(eff->>r,'')<>'completed');
  status := case
   when st.status='completed' and (not deps_ok or (s.id in ('cut','frames','video','assembly') and coalesce(st.completed_story_revision,0)<srev)) then 'stale'
   when st.status='completed' then 'completed'
   when not deps_ok then 'locked'
   when st.status='in_progress' then 'in_progress'
   else 'available' end;
  eff := eff||jsonb_build_object(s.id,status);
  if status in ('available','in_progress','stale') then allowed := allowed||s.id; end if;
  if cur is null and status<>'completed' then cur := s.id; end if;
  out := out||jsonb_build_array(jsonb_strip_nulls(jsonb_build_object('id',s.id,'name',s.name,'status',status,'version',coalesce(st.version,0),'requires',to_jsonb(s.requires),
   'completed_at',st.completed_at,'completed_story_revision',st.completed_story_revision)));
 end loop;
 return jsonb_build_object('kind','morpheus.stage/v1','project_id',p_project,'story_revision',srev,'current_stage',cur,'recommended_next_stage',allowed[1],
  'stages',out,'next_allowed_stages',to_jsonb(allowed),'missing_dependencies','[]'::jsonb);
end $$;
create function public.mwcp_stage_require(p_project uuid,p_stage text,p_tool text) returns void language plpgsql stable set search_path=pg_catalog as $$
declare env jsonb := public.mwcp_stage_envelope(p_project); missing jsonb;
begin
 select coalesce(jsonb_agg(jsonb_build_object('stage',r,'status',x->>'status','requirement',l.requirement,'satisfy_with',jsonb_build_array('complete_stage')) order by l.ord),'[]')
  into missing
  from unnest((select requires from public.mwcp_stage_list() where id=p_stage)) r
  join public.mwcp_stage_list() l on l.id=r
  join jsonb_array_elements(env->'stages') x on x->>'id'=r
  where x->>'status'<>'completed';
 if jsonb_array_length(missing)>0 then
  raise exception 'STAGE_DEPENDENCY_MISSING' using detail=jsonb_build_object('tool',p_tool,'requested_stage',p_stage,'missing_dependencies',missing,
   'next_allowed_stages',env->'next_allowed_stages','current_stage',env->'current_stage')::text;
 end if;
end $$;
create function public.mwcp_stage_touch(p_project uuid,p_owner uuid,p_stage text) returns void language sql security invoker set search_path=pg_catalog as $$
 insert into public.mwcp_stage_state(project_id,owner_user_id,stage_id,status) values(p_project,p_owner,p_stage,'in_progress')
 on conflict(project_id,stage_id) do nothing $$;
-- An association is current when its input hash still matches.
create function public.mwcp_current(m public.mwcp_node_media) returns boolean language sql stable set search_path=pg_catalog as $$
 select m.input_hash is not distinct from public.mwcp_input_hash(m.node_id,m.role) $$;
-- What a stage's completion gate is still missing (an empty array when it is met).
create function public.mwcp_stage_unmet(p_project uuid,p_stage text,p jsonb) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare out jsonb := '[]'; brief jsonb; cut jsonb; v_role text;
begin
 if p_stage='brief' then
  select case when jsonb_typeof(content::jsonb)='object' then content::jsonb end into brief from public.mwcp_documents where project_id=p_project and path='story/questionnaire.json';
  if coalesce(length(trim(brief->>'premise')),0)=0 or coalesce(brief->>'approved_by_user','false')<>'true' then
   out := '["A premise the person approved (questionnaire with approved_by_user: true)"]'; end if;
 elsif p_stage='story' then
  select coalesce(jsonb_agg(x),'[]') into out from (
   select 'a syn node' x where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and type='syn' and scope is null)
   union all select 'a cast node' where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and type='cast' and scope is null)
   union all select 'a chr event' where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and type='chr' and scope is null)
   union all (select 'stale: '||cid from public.mwcp_story_nodes where project_id=p_project and scope is null and is_stale order by cid limit 20)) s;
 elsif p_stage='moodboard' then
  if not exists(select 1 from public.mwcp_node_media m join public.mwcp_media a on a.asset_id=m.asset_id
   where m.project_id=p_project and m.role='style_guide' and a.status='ready' and public.mwcp_current(m)) then out := '["a current style_guide"]'; end if;
 elsif p_stage='references' then
  select coalesce(jsonb_agg(distinct n.cid),'[]') into out from public.mwcp_story_nodes n
   join public.mwcp_story_edges e on e.from_node_id=n.node_id and e.type='participates_in'
   join public.mwcp_story_nodes c on c.node_id=e.to_node_id and c.type='chr'
   where n.project_id=p_project and n.type in ('cast','loc','subloc','prop')
    and not exists(select 1 from public.mwcp_node_media m join public.mwcp_media a on a.asset_id=m.asset_id
     where m.node_id=n.node_id and m.role='reference' and a.status='ready' and public.mwcp_current(m));
 elsif p_stage in ('cut','frames','video') then
  select case when jsonb_typeof(content::jsonb)='object' then content::jsonb end into cut from public.mwcp_documents where project_id=p_project and path='story/cut.json';
  if coalesce(jsonb_array_length(case when jsonb_typeof(cut->'moments')='array' then cut->'moments' end),0)=0 then return '["a cut (set_cut)"]'; end if;
  if p_stage='cut' then return '[]'; end if;
  v_role := case when p_stage='frames' then 'director_board' else 'shot_render' end;
  select coalesce(jsonb_agg(b->>'board_id'),'[]') into out from jsonb_array_elements(coalesce(cut->'blocks','[]')) b
   where not exists(select 1 from public.mwcp_media a where a.project_id=p_project and a.status='ready' and (v_role<>'shot_render' or a.mime_type like 'video/%')
    and not exists(select 1 from jsonb_array_elements_text(b->'cids') c where not exists(
     select 1 from public.mwcp_node_media m join public.mwcp_story_nodes n on n.node_id=m.node_id
     where n.project_id=p_project and n.cid=c and n.scope is null and m.asset_id=a.asset_id and m.role=v_role and public.mwcp_current(m))));
 elsif p_stage='assembly' then
  if not exists(select 1 from public.mwcp_media where project_id=p_project and status='ready' and mime_type like 'video/%'
   and asset_id::text=coalesce(p->'evidence'->>'asset_id','')) then out := '["evidence.asset_id: the assembled cut, a ready video in this project"]'; end if;
 end if;
 return out;
end $$;

-- ---------------------------------------------------------------- story actions
create function public.mwcp_story_write(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare n jsonb; e jsonb; r jsonb; results jsonb := '[]'; touched uuid[] := '{}'; created text[] := '{}'; upd uuid[] := '{}'; shared boolean := false;
 nid uuid; t uuid; x jsonb; rcid text; rid uuid; rsc text; cnt integer; removed jsonb := '[]'; next_rev integer; any_change boolean := false; c jsonb; o jsonb;
begin
 if jsonb_typeof(coalesce(p->'nodes','[]'))<>'array' or jsonb_array_length(coalesce(p->'nodes','[]'))>100
  or jsonb_typeof(coalesce(p->'remove','[]'))<>'array' or jsonb_array_length(coalesce(p->'remove','[]'))>100 then raise exception 'invalid_request'; end if;
 select coalesce(max(revision),0)+1 into next_rev from public.mwcp_documents where project_id=p_project and path='graph/project_graph.json';
 o := jsonb_build_object('mode','merge','override_locks',coalesce(p->'override_locks','false'),'approved_by_user',coalesce(p->'approved_by_user','false'),
  'author',coalesce(p->>'author','chat'),'source_revision',next_rev,'strict_media',true,'require_existing',coalesce(p->'require_existing','false'));
 for n in select value from jsonb_array_elements(coalesce(p->'nodes','[]')) loop
  if jsonb_typeof(n)<>'object' then raise exception 'invalid_request'; end if;
  r := public.mwcp_node_put(p_project,p_owner,n,o);
  nid := (r->>'node_id')::uuid;
  if nid=any(touched) then raise exception 'duplicate_cid'; end if;
  touched := touched||nid;
  if (r->>'created')::boolean then created := created||(r->>'cid'); elsif (r->>'changed')::boolean then upd := upd||nid; end if;
  if (r->>'changed')::boolean then any_change := true; if r->>'scope' is null then shared := true; end if; end if;
  for e in select value from jsonb_array_elements(case when jsonb_typeof(n->'edges')='array' then n->'edges' else '[]'::jsonb end) loop
   t := public.mwcp_resolve(p_project,e->>'to_cid',e ? 'to_scope',e->>'to_scope',r->>'scope');
   insert into public.mwcp_story_edges(project_id,owner_user_id,from_node_id,to_node_id,type,ordinal,source_revision)
   values(p_project,p_owner,nid,t,coalesce(e->>'type','related_to'),(select coalesce(max(ordinal),-1)+1 from public.mwcp_story_edges where project_id=p_project and not derived),next_rev)
   on conflict(from_node_id,to_node_id,type) do nothing;
   if found then any_change := true;
   else update public.mwcp_story_edges set derived=false,derived_from=null where from_node_id=nid and to_node_id=t and type=coalesce(e->>'type','related_to') and derived; end if;
  end loop;
  results := results||jsonb_build_array(r);
 end loop;
 for x in select value from jsonb_array_elements(coalesce(p->'remove','[]')) loop
  rcid := case when jsonb_typeof(x)='string' then x#>>'{}' else x->>'cid' end;
  if jsonb_typeof(x)='object' and x ? 'scope' then
   select node_id,scope into rid,rsc from public.mwcp_story_nodes where project_id=p_project and cid=rcid and scope is not distinct from public.mwcp_scope_key(x->>'scope');
  else
   select count(*) into cnt from public.mwcp_story_nodes where project_id=p_project and cid=rcid;
   if cnt>1 then raise exception 'AMBIGUOUS_SCOPE' using detail=jsonb_build_object('cid',rcid)::text; end if;
   select node_id,scope into rid,rsc from public.mwcp_story_nodes where project_id=p_project and cid=rcid;
  end if;
  if rid is not null then
   delete from public.mwcp_story_nodes where node_id=rid;
   removed := removed||jsonb_build_array(jsonb_build_object('cid',rcid,'scope',rsc));
   any_change := true; if rsc is null then shared := true; end if;
  end if;
  rid := null; rsc := null;
 end loop;
 if any_change then
  perform public.mwcp_derive(p_project,(select coalesce(array_agg(s.node_id),'{}') from public.mwcp_story_nodes s where s.project_id=p_project and (s.node_id=any(touched)
   or exists(select 1 from unnest(created) cc where position('"'||cc||'"' in s.fields::text)>0 or position('_'||cc||'_' in s.cid||'_')>0))));
  if array_length(upd,1)>0 then perform public.mwcp_mark_stale(p_project,upd,touched); end if;
  if shared then update public.mwcp_projects set story_revision=story_revision+1 where id=p_project; end if;
  perform public.mwcp_stage_touch(p_project,p_owner,'story');
  c := public.mwcp_graph_commit(p_project,p_owner);
 else
  c := jsonb_build_object('project_revision',(select revision from public.mwcp_projects where id=p_project),'document_revision',next_rev-1);
 end if;
 return jsonb_build_object('project_id',p_project,'nodes',results,'removed',removed,'project_revision',c->'project_revision','document_revision',c->'document_revision',
  'story_revision',(select story_revision from public.mwcp_projects where id=p_project),
  'totals',jsonb_build_object('nodes',(select count(*) from public.mwcp_story_nodes where project_id=p_project),'edges',(select count(*) from public.mwcp_story_edges where project_id=p_project)),
  'stage',public.mwcp_stage_envelope(p_project));
end $$;

create function public.mwcp_story_get(p_project uuid,p jsonb) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare n public.mwcp_story_nodes; h public.mwcp_story_node_versions; out jsonb;
begin
 n := public.mwcp_node_lookup(p_project,p,true);
 out := jsonb_build_object('kind','morpheus.story_node/v1','node_id',n.node_id,'project_id',n.project_id,'cid',n.cid,'scope',n.scope,'type',n.type,'wave',n.wave,
  'title',n.title,'fields',n.fields,'body',n.body,'locked',n.locked,'authored_by',n.authored_by,'version',n.version,'revision_id',n.revision_id,
  'is_stale',n.is_stale,'stale_reason',n.stale_reason,'created_at',n.created_at,'updated_at',n.updated_at,
  'versions',(select count(*) from public.mwcp_story_node_versions where node_id=n.node_id));
 if p ? 'version' and jsonb_typeof(p->'version')='number' and (p->>'version')::integer<>n.version then
  select * into h from public.mwcp_story_node_versions where node_id=n.node_id and version=(p->>'version')::integer;
  if h.node_id is null then raise exception 'NODE_NOT_FOUND' using detail=jsonb_build_object('cid',n.cid,'scope',n.scope,'version',p->'version')::text; end if;
  out := out||jsonb_build_object('version',h.version,'revision_id',h.revision_id,'title',h.title,'fields',h.fields,'body',h.body,'locked',h.locked,
   'authored_by',h.authored_by,'written_at',h.written_at,'current_version',n.version);
 end if;
 return out||jsonb_build_object(
  'edges_out',coalesce((select jsonb_agg(jsonb_build_object('edge_id',e.edge_id,'to',jsonb_build_object('cid',t.cid,'scope',t.scope,'type',t.type,'label',coalesce(t.fields->>'name',t.fields->>'title',t.cid)),'type',e.type,'derived',e.derived,'is_stale',e.is_stale) order by e.type,t.cid)
   from public.mwcp_story_edges e join public.mwcp_story_nodes t on t.node_id=e.to_node_id where e.from_node_id=n.node_id),'[]'),
  'edges_in',coalesce((select jsonb_agg(jsonb_build_object('edge_id',e.edge_id,'from',jsonb_build_object('cid',f.cid,'scope',f.scope,'type',f.type,'label',coalesce(f.fields->>'name',f.fields->>'title',f.cid)),'type',e.type,'derived',e.derived,'is_stale',e.is_stale) order by e.type,f.cid)
   from public.mwcp_story_edges e join public.mwcp_story_nodes f on f.node_id=e.from_node_id where e.to_node_id=n.node_id),'[]'),
  'associations',coalesce((select jsonb_agg(public.mwcp_assoc_json(m) order by m.role,m.sort_order,m.created_at) from public.mwcp_node_media m where m.node_id=n.node_id),'[]'),
  'media',coalesce((select jsonb_agg(public.mwcp_media_json(a)) from public.mwcp_media a where a.asset_id in (select asset_id from public.mwcp_node_media where node_id=n.node_id)),'[]'));
end $$;

-- The 10-CHR window (docs/contracts/chr-window.md).
create function public.mwcp_chr_window(p_project uuid,p jsonb,p_revision integer) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare sc text; lim integer; st integer; total integer; aidx integer; out jsonb;
begin
 if jsonb_typeof(p->'known_revision')='number' and (p->>'known_revision')::integer=p_revision then
  return jsonb_build_object('kind','morpheus.chr_window/v1','project_id',p_project,'not_modified',true,'project_revision',p_revision);
 end if;
 sc := case when p ? 'scope' and p->>'scope' is not null then public.mwcp_scope_key(p->>'scope') else public.mwcp_project_scope(p_project) end;
 lim := coalesce((p->>'limit')::integer,10);
 st := coalesce((p->>'start_chr_index')::integer,0);
 if lim not between 1 and 10 or st<0 then raise exception 'invalid_request'; end if;
 select count(*) into total from public.mwcp_story_nodes where project_id=p_project and type='chr' and scope is null;
 if p->>'anchor_cid' is not null then
  select idx into aidx from (select cid,(row_number() over (order by (cid ~ '^chr_[0-9]{1,18}$') desc,nullif(substring(cid from '^chr_([0-9]{1,18})$'),'')::numeric,cid)-1)::integer idx
   from public.mwcp_story_nodes where project_id=p_project and type='chr' and scope is null) o where cid=p->>'anchor_cid';
  if aidx is null then raise exception 'NODE_NOT_FOUND' using detail=jsonb_build_object('cid',p->>'anchor_cid','scope',null)::text; end if;
  st := greatest(0,least(aidx-4,total-lim));
 end if;
 with chrs as (
  select n.*,(row_number() over (order by (n.cid ~ '^chr_[0-9]{1,18}$') desc,nullif(substring(n.cid from '^chr_([0-9]{1,18})$'),'')::numeric,n.cid)-1)::integer idx
  from public.mwcp_story_nodes n where n.project_id=p_project and n.type='chr' and n.scope is null),
 win as (select * from chrs where idx>=st and idx<st+lim),
 adj as (select case when e.from_node_id=w.node_id then e.to_node_id else e.from_node_id end nid,w.cid wcid
  from win w join public.mwcp_story_edges e on e.from_node_id=w.node_id or e.to_node_id=w.node_id),
 firsts as (select n.node_id,array_agg(distinct a.wcid order by a.wcid) wcids,count(distinct a.wcid) links
  from adj a join public.mwcp_story_nodes n on n.node_id=a.nid
  where n.type<>'chr' and (n.scope is null or n.scope=sc) group by n.node_id order by count(distinct a.wcid) desc,n.node_id limit 400),
 speakers as (select distinct e.to_node_id nid from public.mwcp_story_edges e join public.mwcp_story_nodes d on d.node_id=e.from_node_id
  where e.type='spoken_by' and d.type in ('dlg','dlgx') and (e.from_node_id in (select node_id from firsts) or e.from_node_id in (select node_id from win))
   and e.to_node_id not in (select node_id from firsts) and e.to_node_id not in (select node_id from win)),
 ctx as (select distinct e.to_node_id nid from public.mwcp_story_edges e join public.mwcp_story_nodes o on o.node_id=e.to_node_id
  where e.type in ('belongs_to','owns') and e.from_node_id in (select node_id from firsts) and o.type<>'chr' and (o.scope is null or o.scope=sc)
   and e.to_node_id not in (select node_id from firsts) and e.to_node_id not in (select nid from speakers)),
 members as (select node_id,'chr' bucket,null::text[] wcids,0::bigint links from win
  union all select node_id,'first_degree',wcids,links from firsts
  union all select nid,'speaker',null,0 from speakers
  union all select nid,'context',null,0 from ctx),
 capped as (select * from members order by case bucket when 'chr' then 0 when 'first_degree' then 1 when 'speaker' then 2 else 3 end,links desc limit 410),
 span as (select m.node_id,min(c.idx) fi,max(c.idx) li from capped m
  join public.mwcp_story_edges e on e.from_node_id=m.node_id or e.to_node_id=m.node_id
  join chrs c on c.node_id=case when e.from_node_id=m.node_id then e.to_node_id else e.from_node_id end
  where m.bucket<>'chr' group by m.node_id),
 assoc as (select m.*,not public.mwcp_current(m) stale from public.mwcp_node_media m where m.node_id in (select node_id from capped)
  order by m.is_primary_thumbnail desc,m.sort_order,m.created_at limit 400),
 wedges as (select e.* from public.mwcp_story_edges e where e.from_node_id in (select node_id from capped) and e.to_node_id in (select node_id from capped)
  order by e.derived,e.ordinal limit 1200)
 select jsonb_build_object(
  'kind','morpheus.chr_window/v1','project_id',p_project,'project_revision',p_revision,'scope',sc,
  'window',jsonb_build_object('start_chr_index',st,'limit',lim,'total_chr',total,'has_prev',st>0,'has_next',st+lim<total,
   'chr_cids',coalesce((select jsonb_agg(cid order by idx) from win),'[]')),
  'chr_events',coalesce((select jsonb_agg(jsonb_build_object('node_id',w.node_id,'cid',w.cid,'scope',null,'type','chr','index',w.idx,'seq',w.idx+1,
    'label',coalesce(w.fields->>'name',w.fields->>'title',w.fields->>'line',w.cid),'lane',w.fields->'lane','lane_seq',w.fields->'lane_seq',
    'summary',left(coalesce(w.body,w.fields->>'line',''),160),'version',w.version,'revision_id',w.revision_id,'is_stale',w.is_stale,
    'media_state',case
     when exists(select 1 from assoc a join public.mwcp_media md on md.asset_id=a.asset_id where a.node_id=w.node_id and a.role='shot_render' and not a.stale and md.mime_type like 'video/%') then 'clip'
     when exists(select 1 from assoc a where a.node_id=w.node_id and a.role in ('director_board','board_cell') and not a.stale) then 'frame'
     else 'written' end) order by w.idx) from win w),'[]'),
  'nodes',coalesce((select jsonb_agg(jsonb_build_object('node_id',n.node_id,'cid',n.cid,'scope',n.scope,'type',n.type,'wave',n.wave,
    'label',coalesce(n.fields->>'name',n.fields->>'title',n.cid),'summary',left(coalesce(n.body,''),160),'version',n.version,'revision_id',n.revision_id,
    'is_stale',n.is_stale,'in_window',c.bucket,'window_chr_cids',coalesce(to_jsonb(c.wcids),'[]'),
    'chr_span',case when s.node_id is null then null else jsonb_build_object('first_index',s.fi,'last_index',s.li) end,
    'primary_thumbnail_asset_id',(select a.asset_id from public.mwcp_node_media a where a.node_id=n.node_id and a.is_primary_thumbnail limit 1))
    order by case c.bucket when 'first_degree' then 1 when 'speaker' then 2 else 3 end,c.links desc,n.cid)
   from capped c join public.mwcp_story_nodes n on n.node_id=c.node_id left join span s on s.node_id=n.node_id where c.bucket<>'chr'),'[]'),
  'edges',coalesce((select jsonb_agg(jsonb_build_object('edge_id',e.edge_id,'from',jsonb_build_object('cid',f.cid,'scope',f.scope),'to',jsonb_build_object('cid',t.cid,'scope',t.scope),
    'type',e.type,'derived',e.derived,'is_stale',e.is_stale))
   from wedges e join public.mwcp_story_nodes f on f.node_id=e.from_node_id join public.mwcp_story_nodes t on t.node_id=e.to_node_id),'[]'),
  'associations',coalesce((select jsonb_agg(jsonb_build_object('association_id',a.association_id,'cid',n.cid,'scope',n.scope,'asset_id',a.asset_id,'role',a.role,
    'is_primary_thumbnail',a.is_primary_thumbnail,'sort_order',a.sort_order,'association_meta',a.association_meta,'is_stale',a.stale))
   from assoc a join public.mwcp_story_nodes n on n.node_id=a.node_id),'[]'),
  'media',coalesce((select jsonb_agg(public.mwcp_media_json(md)) from public.mwcp_media md where md.asset_id in (select asset_id from assoc)),'[]'),
  'truncated',(select count(*) from members)>(select count(*) from capped))
 into out;
 return out;
end $$;

create function public.mwcp_node_link(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare v_role text := coalesce(p->>'role','thumbnail'); a public.mwcp_media; targets jsonb; tg jsonb; n public.mwcp_story_nodes; m public.mwcp_node_media;
 prim boolean; out jsonb := '[]'; removed integer := 0; c jsonb; cnt integer;
begin
 if v_role not in ('reference','thumbnail','shot_render','style_guide','audio_track','director_board','board_cell') then raise exception 'invalid_request'; end if;
 targets := case when jsonb_typeof(p->'targets')='array' then p->'targets'
  else jsonb_build_array(jsonb_build_object('cid',p->>'cid')||case when p ? 'scope' then jsonb_build_object('scope',p->'scope') else '{}'::jsonb end) end;
 if jsonb_array_length(targets) not between 1 and 30 then raise exception 'invalid_request'; end if;
 if p->>'asset_id' is null then
  for tg in select value from jsonb_array_elements(targets) loop
   n := public.mwcp_node_lookup(p_project,tg,false);
   delete from public.mwcp_node_media where node_id=n.node_id and role=v_role;
   get diagnostics cnt = row_count; removed := removed+cnt;
  end loop;
 else
  select * into a from public.mwcp_media where asset_id=(p->>'asset_id')::uuid and project_id=p_project;
  if a.asset_id is null then raise exception 'not_found'; end if;
  if a.status<>'ready' then raise exception 'media_not_ready'; end if;
  prim := coalesce((p->>'is_primary_thumbnail')::boolean,v_role='thumbnail');
  for tg in select value from jsonb_array_elements(targets) loop
   n := public.mwcp_node_lookup(p_project,tg,false);
   if prim then update public.mwcp_node_media set is_primary_thumbnail=false where node_id=n.node_id and is_primary_thumbnail and not (asset_id=a.asset_id and role=v_role); end if;
   insert into public.mwcp_node_media(project_id,owner_user_id,node_id,asset_id,role,is_primary_thumbnail,sort_order,association_meta,node_version_at_link,input_hash)
   values(p_project,p_owner,n.node_id,a.asset_id,v_role,prim,coalesce((tg->>'sort_order')::integer,(p->>'sort_order')::integer,0),
    coalesce(case when jsonb_typeof(tg->'association_meta')='object' then tg->'association_meta' end,case when jsonb_typeof(p->'association_meta')='object' then p->'association_meta' end,'{}'::jsonb),
    n.version,public.mwcp_input_hash(n.node_id,v_role))
   on conflict(node_id,asset_id,role) do update set is_primary_thumbnail=excluded.is_primary_thumbnail,sort_order=excluded.sort_order,
    association_meta=excluded.association_meta,node_version_at_link=excluded.node_version_at_link,input_hash=excluded.input_hash
   returning * into m;
   out := out||jsonb_build_array(public.mwcp_assoc_json(m));
  end loop;
  perform public.mwcp_stage_touch(p_project,p_owner,case v_role when 'style_guide' then 'moodboard' when 'reference' then 'references'
   when 'director_board' then 'frames' when 'board_cell' then 'frames' when 'shot_render' then 'video' when 'audio_track' then 'assembly' else 'story' end);
 end if;
 c := public.mwcp_graph_commit(p_project,p_owner);
 return jsonb_build_object('project_id',p_project,'asset_id',p->'asset_id','role',v_role,'associations',out,'removed',removed,
  'project_revision',c->'project_revision','document_revision',c->'document_revision','stage',public.mwcp_stage_envelope(p_project));
end $$;

create function public.mwcp_node_unlink(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare c jsonb;
begin
 delete from public.mwcp_node_media where association_id=(p->>'association_id')::uuid and project_id=p_project;
 if not found then raise exception 'not_found'; end if;
 c := public.mwcp_graph_commit(p_project,p_owner);
 return jsonb_build_object('project_id',p_project,'association_id',p->'association_id','removed',true,'project_revision',c->'project_revision');
end $$;

create function public.mwcp_node_links(p_project uuid,p jsonb) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare n public.mwcp_story_nodes := public.mwcp_node_lookup(p_project,p,false);
begin
 return jsonb_build_object('project_id',p_project,'cid',n.cid,'scope',n.scope,'node_id',n.node_id,'version',n.version,
  'associations',coalesce((select jsonb_agg(public.mwcp_assoc_json(m) order by m.role,m.sort_order,m.created_at) from public.mwcp_node_media m
   where m.node_id=n.node_id and (p->>'role' is null or m.role=p->>'role')),'[]'),
  'media',coalesce((select jsonb_agg(public.mwcp_media_json(a)) from public.mwcp_media a where a.asset_id in
   (select asset_id from public.mwcp_node_media where node_id=n.node_id and (p->>'role' is null or role=p->>'role'))),'[]'));
end $$;

create function public.mwcp_project_state(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare pr public.mwcp_projects; cut jsonb;
begin
 select * into pr from public.mwcp_projects where id=p_project;
 if jsonb_typeof(p->'known_revision')='number' and (p->>'known_revision')::integer=pr.revision then
  return jsonb_build_object('kind','morpheus.project_state/v1','project_id',p_project,'not_modified',true,'project_revision',pr.revision);
 end if;
 select case when jsonb_typeof(content::jsonb)='object' then content::jsonb end into cut from public.mwcp_documents where project_id=p_project and path='story/cut.json';
 return jsonb_build_object('kind','morpheus.project_state/v1','project_id',p_project,
  'project',jsonb_build_object('id',pr.id,'name',pr.manifest->>'name','revision',pr.revision,'story_revision',pr.story_revision,
   'scope',public.mwcp_project_scope(p_project),'app_scope',pr.manifest->>'scope','updated_at',pr.updated_at),
  'stage',public.mwcp_stage_envelope(p_project),
  'counts',jsonb_build_object('nodes',(select count(*) from public.mwcp_story_nodes where project_id=p_project),
   'edges',(select count(*) from public.mwcp_story_edges where project_id=p_project),
   'chr',(select count(*) from public.mwcp_story_nodes where project_id=p_project and type='chr' and scope is null),
   'stale_nodes',(select count(*) from public.mwcp_story_nodes where project_id=p_project and is_stale),
   'associations',(select count(*) from public.mwcp_node_media where project_id=p_project),
   'media',(select count(*) from public.mwcp_media where project_id=p_project),
   'documents',(select count(*) from public.mwcp_documents where project_id=p_project)),
  'stale',coalesce((select jsonb_agg(jsonb_build_object('cid',cid,'scope',scope,'stale_reason',stale_reason) order by cid) from
   (select cid,scope,stale_reason from public.mwcp_story_nodes where project_id=p_project and is_stale order by cid limit 20) s),'[]'),
  'cut',case when cut is null then null else jsonb_build_object('moments',jsonb_array_length(coalesce(cut->'moments','[]')),'blocks',jsonb_array_length(coalesce(cut->'blocks','[]')),
   'duration_seconds',cut->'duration_seconds','story_revision',cut->'story_revision') end,
  'recent',coalesce((select jsonb_agg(jsonb_build_object('action',action,'idempotency_key',key,'at',created_at) order by created_at desc) from
   (select action,key,created_at from public.mwcp_receipts where owner_user_id=p_owner and payload->>'project_id'=p_project::text order by created_at desc limit 10) r),'[]'),
  'jobs','[]'::jsonb,'budgets','[]'::jsonb);
end $$;

create function public.mwcp_stage_complete(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare v_stage text := p->>'stage'; st public.mwcp_stage_state; unmet jsonb; env jsonb;
begin
 if not exists(select 1 from public.mwcp_stage_list() where id=v_stage) then raise exception 'invalid_request'; end if;
 if coalesce(p->>'approved_by_user','false')<>'true' then raise exception 'APPROVAL_REQUIRED' using detail=jsonb_build_object('stage',v_stage,'reason','Completing a stage needs the person''s approval')::text; end if;
 perform public.mwcp_stage_require(p_project,v_stage,'complete_stage');
 select * into st from public.mwcp_stage_state where project_id=p_project and stage_id=v_stage for update;
 if coalesce(st.version,0)<>coalesce((p->>'expected_stage_version')::integer,-1) then
  raise exception 'REVISION_CONFLICT' using detail=jsonb_build_object('stage',v_stage,'expected_version',p->'expected_stage_version','current_version',coalesce(st.version,0))::text;
 end if;
 unmet := public.mwcp_stage_unmet(p_project,v_stage,p);
 if jsonb_array_length(unmet)>0 then
  env := public.mwcp_stage_envelope(p_project);
  raise exception 'STAGE_DEPENDENCY_MISSING' using detail=jsonb_build_object('tool','complete_stage','requested_stage',v_stage,
   'missing_dependencies',jsonb_build_array(jsonb_build_object('stage',v_stage,'status',(select x->>'status' from jsonb_array_elements(env->'stages') x where x->>'id'=v_stage),
    'requirement',(select requirement from public.mwcp_stage_list() where id=v_stage),'unmet',unmet)),
   'next_allowed_stages',env->'next_allowed_stages','current_stage',env->'current_stage')::text;
 end if;
 insert into public.mwcp_stage_state(project_id,owner_user_id,stage_id,status,version,completed_story_revision,evidence,completed_at)
 values(p_project,p_owner,v_stage,'completed',1,(select story_revision from public.mwcp_projects where id=p_project),
  case when jsonb_typeof(p->'evidence')='object' then p->'evidence' else '{}'::jsonb end,now())
 on conflict(project_id,stage_id) do update set status='completed',version=mwcp_stage_state.version+1,completed_story_revision=excluded.completed_story_revision,
  evidence=excluded.evidence,completed_at=now(),updated_at=now();
 update public.mwcp_projects set revision=revision+1,updated_at=now() where id=p_project;
 return jsonb_build_object('project_id',p_project,'stage_id',v_stage,'stage',public.mwcp_stage_envelope(p_project),'project_revision',(select revision from public.mwcp_projects where id=p_project));
end $$;

create function public.mwcp_stage_reopen(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare v_stage text := p->>'stage'; st public.mwcp_stage_state;
begin
 select * into st from public.mwcp_stage_state where project_id=p_project and stage_id=v_stage for update;
 if st.status is distinct from 'completed' then raise exception 'invalid_request'; end if;
 if st.version<>coalesce((p->>'expected_stage_version')::integer,-1) then
  raise exception 'REVISION_CONFLICT' using detail=jsonb_build_object('stage',v_stage,'expected_version',p->'expected_stage_version','current_version',st.version)::text;
 end if;
 update public.mwcp_stage_state set status='in_progress',version=version+1,completed_at=null,completed_story_revision=null,updated_at=now() where project_id=p_project and stage_id=v_stage;
 update public.mwcp_projects set revision=revision+1,updated_at=now() where id=p_project;
 return jsonb_build_object('project_id',p_project,'stage_id',v_stage,'stage',public.mwcp_stage_envelope(p_project),'project_revision',(select revision from public.mwcp_projects where id=p_project));
end $$;

-- The cut (the baseline's story/cut.json) and its Director Board blocks (director_boards._blocks): consecutive moments
-- sharing a place and a lane, up to 30 s, each moment an equal share of the agreed duration.
create function public.mwcp_cut_set(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare moments text[]; cnt integer; dur numeric; per integer; m record; blocks jsonb := '[]'; cur jsonb; k integer := 0; cut jsonb; r integer; srev integer;
 cut_rev integer; offset_ms integer := 0;
begin
 perform public.mwcp_stage_require(p_project,'cut','set_cut');
 if jsonb_typeof(p->'moments')<>'array' or jsonb_array_length(p->'moments') not between 1 and 500 then raise exception 'invalid_request'; end if;
 if exists(select 1 from jsonb_array_elements_text(p->'moments') c where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and cid=c and type='chr' and scope is null)) then
  raise exception 'NODE_NOT_FOUND' using detail=jsonb_build_object('cids',(select jsonb_agg(c) from jsonb_array_elements_text(p->'moments') c
   where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and cid=c and type='chr' and scope is null)))::text;
 end if;
 select coalesce(revision,0) into cut_rev from public.mwcp_documents where project_id=p_project and path='story/cut.json';
 if jsonb_typeof(p->'expected_cut_revision')='number' and coalesce(cut_rev,0)<>(p->>'expected_cut_revision')::integer then
  raise exception 'REVISION_CONFLICT' using detail=jsonb_build_object('path','story/cut.json','expected_version',p->'expected_cut_revision','current_version',coalesce(cut_rev,0))::text;
 end if;
 select array_agg(cid order by (cid ~ '^chr_[0-9]{1,18}$') desc,nullif(substring(cid from '^chr_([0-9]{1,18})$'),'')::numeric,cid) into moments
  from (select distinct c cid from jsonb_array_elements_text(p->'moments') c) s;
 cnt := array_length(moments,1);
 dur := coalesce((p->>'duration_seconds')::numeric,5*cnt);
 if dur<=0 or dur>7200 then raise exception 'invalid_request'; end if;
 per := floor(dur*1000/cnt);
 for m in select c.cid,c.fields->>'lane' lane,
   (select o.cid from public.mwcp_story_edges e join public.mwcp_story_nodes o on o.node_id=e.from_node_id
    where e.to_node_id=c.node_id and e.type='participates_in' and o.type in ('loc','subloc') order by o.type desc,o.cid limit 1) place
   from unnest(moments) with ordinality u(cid,ord) join public.mwcp_story_nodes c on c.project_id=p_project and c.cid=u.cid and c.scope is null and c.type='chr' order by u.ord loop
  if cur is null or cur->>'place' is distinct from m.place or cur->>'lane' is distinct from m.lane or (cur->>'duration_ms')::integer+per>30000 then
   if cur is not null then blocks := blocks||jsonb_build_array(cur); end if;
   k := k+1;
   cur := jsonb_build_object('board_id','board_'||lpad(k::text,2,'0'),'cids','[]'::jsonb,'place',m.place,'lane',m.lane,'start_ms',offset_ms,'duration_ms',0,'slices','[]'::jsonb);
  end if;
  cur := jsonb_set(jsonb_set(jsonb_set(cur,'{cids}',(cur->'cids')||to_jsonb(m.cid)),'{slices}',(cur->'slices')||jsonb_build_array(jsonb_build_object('cid',m.cid,
   'clip_start_ms',(cur->>'duration_ms')::integer,'clip_duration_ms',per))),'{duration_ms}',to_jsonb((cur->>'duration_ms')::integer+per));
  offset_ms := offset_ms+per;
 end loop;
 blocks := blocks||jsonb_build_array(cur);
 update public.mwcp_projects set story_revision=story_revision+1 where id=p_project returning story_revision into srev;
 cut := jsonb_build_object('kind','morpheus.cut/v1','moments',to_jsonb(moments),'duration_seconds',dur,'moment_ms',per,'blocks',blocks,'story_revision',srev);
 r := public.mwcp_doc_put(p_project,p_owner,'story/cut.json',cut::text,'application/json');
 perform public.mwcp_stage_touch(p_project,p_owner,'cut');
 update public.mwcp_projects set revision=revision+1,updated_at=now() where id=p_project;
 return jsonb_build_object('project_id',p_project,'cut',cut,'document_revision',r,'project_revision',(select revision from public.mwcp_projects where id=p_project),
  'stage',public.mwcp_stage_envelope(p_project));
end $$;

create function public.mwcp_story(p_project uuid,p_owner uuid,p_action text,p jsonb,p_revision integer) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
begin
 return case p_action
  when 'story_write' then public.mwcp_story_write(p_project,p_owner,p)
  when 'story_get' then public.mwcp_story_get(p_project,p)
  when 'chr_window' then public.mwcp_chr_window(p_project,p,p_revision)
  when 'node_link' then public.mwcp_node_link(p_project,p_owner,p)
  when 'node_unlink' then public.mwcp_node_unlink(p_project,p_owner,p)
  when 'node_links' then public.mwcp_node_links(p_project,p)
  when 'project_state' then public.mwcp_project_state(p_project,p_owner,p)
  when 'stage_complete' then public.mwcp_stage_complete(p_project,p_owner,p)
  when 'stage_reopen' then public.mwcp_stage_reopen(p_project,p_owner,p)
  when 'cut_set' then public.mwcp_cut_set(p_project,p_owner,p) end;
end $$;

-- ---------------------------------------------------------------- the gateway (same signature as v0.2)
create or replace function public.mwcp_gateway(p_hash text,p_action text,p jsonb,p_resource text) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u uuid; pid uuid; pr public.mwcp_projects; d public.mwcp_documents; r public.mwcp_receipts; a public.mwcp_media;
 answer jsonb; original jsonb:=p; g jsonb; i int; lim int; offst int; selection_revision int;
 mutation boolean; scope text; idem text; aid uuid; cfg jsonb;
begin
 mutation:=p_action in ('create_project','write_document','save_graph','reserve_media_upload','finalize_media_upload','select_media',
  'story_write','node_link','node_unlink','stage_complete','stage_reopen','cut_set');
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
   -- v0.6: rows come from the scoped story tables; data keeps the document shape (node and edge objects).
   if p->>'kind'='edges' then
    select jsonb_build_object('edges',coalesce(jsonb_agg(x),'[]'),'project_revision',pr.revision) into answer from
    (select e.edge_id,e.source_revision,e.version,e.is_stale,e.derived,public.mwcp_edge_json(e) as data
     from public.mwcp_story_edges e join public.mwcp_story_nodes f on f.node_id=e.from_node_id join public.mwcp_story_nodes t on t.node_id=e.to_node_id
     where e.project_id=pid and (p->>'from_cid' is null or f.cid=p->>'from_cid') and (p->>'to_cid' is null or t.cid=p->>'to_cid')
     order by e.derived,e.ordinal,e.created_at limit lim offset offst) x;
   else
    select jsonb_build_object('nodes',coalesce(jsonb_agg(x),'[]'),'project_revision',pr.revision) into answer from
    (select n.cid,n.scope,n.node_id,n.version,n.revision_id,n.is_stale,n.source_revision,public.mwcp_node_json(n) as data from public.mwcp_story_nodes n
     where n.project_id=pid and (p->>'prefix' is null or left(n.cid,length(p->>'prefix'))=p->>'prefix')
      and (not p ? 'scope' or n.scope is not distinct from public.mwcp_scope_key(p->>'scope'))
     order by n.cid,n.scope nulls first limit lim offset offst) x;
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
    perform public.mwcp_graph_sync(pid,u,g,i,jsonb_build_object('author','chat'));
    perform public.mwcp_stage_touch(pid,u,'story');
   end if;
   insert into public.mwcp_documents values(pid,u,p->>'path',i,p->>'content',p->>'mime_type',now())
    on conflict(project_id,path) do update set revision=excluded.revision,content=excluded.content,mime_type=excluded.mime_type,updated_at=excluded.updated_at;
   insert into public.mwcp_document_versions select * from public.mwcp_documents where project_id=pid and path=p->>'path';
   update public.mwcp_projects set revision=revision+1,updated_at=now() where id=pid returning * into pr;
   answer:=jsonb_build_object('project_id',pid,'project_revision',pr.revision,'path',p->>'path','document_revision',i);
  elsif p_action in ('story_write','story_get','chr_window','node_link','node_unlink','node_links','project_state','stage_complete','stage_reopen','cut_set') then
   answer:=public.mwcp_story(pid,u,p_action,p,pr.revision);
   select * into pr from public.mwcp_projects where id=pid;
  elsif p_action='list_media' then
   select jsonb_build_object('project_id',pid,'project_revision',pr.revision,'session_id',coalesce(p->>'session_id','default'),'selection_revision',coalesce((select revision from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=coalesce(p->>'session_id','default')),0),'media',coalesce(jsonb_agg(x),'[]'),'selection',(select asset_id from public.mwcp_selections where project_id=pid and owner_user_id=u and session_id=coalesce(p->>'session_id','default'))) into answer from
    (select asset_id,mime_type,size,status,metadata,object_path,source,provider,width,height,duration_ms from public.mwcp_media where project_id=pid and owner_user_id=u order by asset_id limit lim offset offst) x;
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

-- The homepage project view, now from the scoped tables (same shape: node and edge objects).
create or replace function public.mwcp_portal_snapshot(p_owner uuid,p_project uuid) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare pr public.mwcp_projects;
begin
 select * into pr from public.mwcp_projects where id=p_project and owner_user_id=p_owner;
 if not found then raise exception 'not_found'; end if;
 return jsonb_build_object(
  'project',jsonb_build_object('id',pr.id,'name',pr.manifest->>'name','revision',pr.revision,'updated_at',pr.updated_at,'manifest',pr.manifest,'story_revision',pr.story_revision),
  'documents',coalesce((select jsonb_agg(jsonb_build_object('path',path,'revision',revision,'mime_type',mime_type,'bytes',octet_length(content)) order by path)
   from public.mwcp_documents where project_id=pr.id and owner_user_id=p_owner),'[]'),
  'nodes',coalesce((select jsonb_agg(public.mwcp_node_json(n) order by n.ordinal,n.cid) from (select * from public.mwcp_story_nodes where project_id=pr.id and owner_user_id=p_owner order by ordinal,cid limit 2000) n),'[]'),
  'edges',coalesce((select jsonb_agg(public.mwcp_edge_json(e) order by e.derived,e.ordinal) from (select * from public.mwcp_story_edges where project_id=pr.id and owner_user_id=p_owner order by derived,ordinal limit 6000) e),'[]'),
  'media',coalesce((select jsonb_agg(jsonb_build_object('asset_id',asset_id,'mime_type',mime_type,'size',size,'status',status,'metadata',metadata,'object_path',object_path) order by asset_id)
   from public.mwcp_media where project_id=pr.id and owner_user_id=p_owner),'[]'));
end $$;

-- Backfill: each project's graph document into the scoped tables (fields.media_id becomes a primary thumbnail).
do $$
declare doc record;
begin
 for doc in select project_id,owner_user_id,revision,content from public.mwcp_documents where path='graph/project_graph.json' order by project_id loop
  perform public.mwcp_graph_sync(doc.project_id,doc.owner_user_id,doc.content::jsonb,doc.revision,'{"author":"migration"}'::jsonb);
 end loop;
 update public.mwcp_projects set story_revision=0;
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
