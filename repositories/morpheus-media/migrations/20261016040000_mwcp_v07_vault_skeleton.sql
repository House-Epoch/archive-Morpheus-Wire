-- v0.7: the six-level Story Atom vault (docs/contracts/vault-skeleton.md).
-- New projects are 'vault-v1': notes are typed by kind (character, point, span, ...) at levels 1–6, bound to time with
-- fields.at (points) and fields.during (spans), and linked with fields.depends_on / fields.relates_to, which derive edges.
-- Existing projects stay 'v1.5' and keep every v0.6 behaviour: gates dual-read through mwcp_atom_class(type), and the
-- v1.5 media input hash is unchanged so no existing association turns stale.
begin;

alter table public.mwcp_projects add column graph_skeleton text not null default 'v1.5' check (graph_skeleton in ('v1.5','vault-v1'));

-- One confirmation per level (complete_level).
create table public.mwcp_level_pass(project_id uuid not null,owner_user_id uuid not null,
 level smallint not null check(level between 1 and 6),status text not null check(status in ('open','confirmed')),
 version integer not null default 1,confirmed_at timestamptz,graph_revision integer,updated_at timestamptz not null default now(),
 primary key(project_id,level),foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id) on delete cascade);

-- Vault reads (query.py's log shape): operation, budget, hits.
create table public.mwcp_vault_queries(id bigint generated always as identity primary key,project_id uuid not null,owner_user_id uuid not null,
 operation text not null check(length(operation) between 1 and 40),budget integer,hits integer,detail jsonb not null default '{}' check(jsonb_typeof(detail)='object'),
 created_at timestamptz not null default now(),foreign key(project_id,owner_user_id) references public.mwcp_projects(id,owner_user_id) on delete cascade);
create index mwcp_vault_queries_project on public.mwcp_vault_queries(project_id,id);

do $$
declare t text;
begin
 foreach t in array array['level_pass','vault_queries'] loop
  execute format('alter table public.mwcp_%I enable row level security',t);
  execute format('create policy mwcp_owner on public.mwcp_%I to authenticated using (auth.uid()=owner_user_id) with check (auth.uid()=owner_user_id)',t);
  execute format('revoke all on public.mwcp_%I from public,anon,authenticated',t);
  execute format('grant select on public.mwcp_%I to authenticated',t);
  execute format('grant all on public.mwcp_%I to service_role',t);
 end loop;
end $$;
grant usage,select on sequence public.mwcp_vault_queries_id_seq to service_role;

-- ---------------------------------------------------------------- vocabulary
-- The kind's level; null for anything that is not a vault kind.
create function public.mwcp_vault_level(t text) returns integer language sql immutable set search_path=pg_catalog as $$
 select case when t in ('span','point','genre','theme') then 1 when t in ('setting','era','principles','tone') then 2
  when t in ('world','culture','existence','advancement','event','ambience') then 3 when t in ('character','location','prop','faction','narrative') then 4
  when t in ('goal','conflict','arc','plot','perspective','wardrobe','relationship') then 5
  when t in ('color','media_style','sound','progression','movement','dialogue') then 6 end $$;
-- Gates, derive and the input hash read classes, never raw prefixes. Unknown types return themselves.
create function public.mwcp_atom_class(t text) returns text language sql immutable set search_path=pg_catalog as $$
 select case t when 'lane' then 'span' when 'chr' then 'point' when 'thm' then 'theme' when 'vis' then 'setting' when 'aes' then 'principles'
  when 'lore' then 'world' when 'cul' then 'culture' when 'spc' then 'existence' when 'ke' then 'event' when 'cast' then 'character'
  when 'loc' then 'location' when 'fac' then 'faction' when 'nar' then 'narrative' when 'cfl' then 'conflict' when 'vw' then 'perspective'
  when 'state' then 'wardrobe' when 'rel' then 'relationship' when 'mov' then 'movement' when 'dlg' then 'dialogue' when 'dlgx' then 'dialogue'
  else t end $$;
create function public.mwcp_production_type(t text) returns boolean language sql immutable set search_path=pg_catalog as $$
 select coalesce(t in ('scene','page','cut','beat','evt','panel','frame','media','image','sound','video','comic_page'),false) $$;
create function public.mwcp_is_vault(p_project uuid) returns boolean language sql stable set search_path=pg_catalog as $$
 select coalesce((select graph_skeleton='vault-v1' from public.mwcp_projects where id=p_project),false) $$;
-- On a vault project, sound is the level-6 expression note (shared), not the wave-8 media unit.
create function public.mwcp_scoped_for(p_project uuid,t text) returns boolean language sql stable set search_path=pg_catalog as $$
 select public.mwcp_scoped_type(t) and not (t='sound' and public.mwcp_is_vault(p_project)) $$;
-- Window and cut order: point_NNNN numeric, then leftover chr_NNNN numeric, then any other point cid.
create function public.mwcp_point_rank(c text) returns integer language sql immutable set search_path=pg_catalog as $$
 select case when c ~ '^point_[0-9]{1,18}$' then 0 when c ~ '^chr_[0-9]{1,18}$' then 1 else 2 end $$;
create function public.mwcp_point_num(c text) returns numeric language sql immutable set search_path=pg_catalog as $$
 select nullif(substring(c from '^(?:point|chr)_([0-9]{1,18})$'),'')::numeric $$;
create function public.mwcp_style_id(s text) returns boolean language sql immutable set search_path=pg_catalog as $$
 select coalesce(s in ('new_digital_anime','live_retro_grain','chiaroscuro_live','chiaroscuro_3d','chiaroscuro_anime','black_ink_anime',
  'live_soft_light','live_clear','claymation','2d_animation','western_comic'),false) $$;

create or replace function public.mwcp_wave(t text) returns numeric language sql immutable set search_path=pg_catalog as $$
 select case when t in ('syn','aes','vis','cul','spc') then 1 when t in ('cast','age','loc','subloc','prop','mode') then 2 when t='dlg' then 2.5
  when t in ('chr','lane','rel','fac','nar','ke','cfl','thm','lore') then 3 when t='dlgx' then 3.2
  when t in ('arc','vw','mov','state','state_trigger','xtr','crd') then 3.5 when t in ('scene','page','cut','beat','evt','panel','frame') then 4
  when t in ('media','image','sound','video','comic_page') then 8 else public.mwcp_vault_level(t) end $$;

create or replace function public.mwcp_identity(p_project uuid,p_cid text,p_has_scope boolean,p_scope text,p_type text,p_lenient boolean) returns text language plpgsql stable set search_path=pg_catalog as $$
declare n int; s text; ps text := public.mwcp_project_scope(p_project); scoped boolean := public.mwcp_scoped_for(p_project,p_type);
begin
 if p_has_scope then
  if p_lenient then s := public.mwcp_scope_key_or_null(p_scope); else s := public.mwcp_scope_key(p_scope); end if;
  if p_lenient and p_type is not null then
   if not scoped then s := null; elsif s is null then s := ps; end if;
  end if;
  return s;
 end if;
 select count(*),min(scope) into n,s from public.mwcp_story_nodes where project_id=p_project and cid=p_cid;
 if n=1 then return s; end if;
 if n>1 then
  if exists(select 1 from public.mwcp_story_nodes where project_id=p_project and cid=p_cid and scope is not distinct from case when scoped then ps end) then
   return case when scoped then ps end;
  end if;
  raise exception 'AMBIGUOUS_SCOPE' using detail=jsonb_build_object('cid',p_cid,'scopes',(select jsonb_agg(scope) from public.mwcp_story_nodes where project_id=p_project and cid=p_cid))::text;
 end if;
 return case when scoped then ps end;
end $$;

-- ---------------------------------------------------------------- media currency
-- v1.5 projects: the v0.6 hash, byte for byte. Vault projects: every reference (base, age, place, mode, condition) on
-- one-hop character, location, prop and wardrobe notes (and leftover age/state/mode), keyed by plate and slug.
create or replace function public.mwcp_input_hash(p_node uuid,p_role text) returns text language sql stable set search_path=pg_catalog as $$
 select case when p_role in ('thumbnail','audio_track') then null
  when not public.mwcp_is_vault(n.project_id) then
  encode(sha256(convert_to(concat_ws('|','morpheus.unit_input/v1',n.revision_id::text,
   case when p_role in ('director_board','board_cell','shot_render') then
    'refs:'||coalesce((select string_agg(x,',' order by x) from (select distinct o.cid||'@'||coalesce(o.scope,'')||'='||coalesce((
      select m.asset_id::text from public.mwcp_node_media m where m.node_id=o.node_id and m.role='reference' order by m.sort_order,m.created_at limit 1),'') x
     from public.mwcp_story_edges e join public.mwcp_story_nodes o on o.node_id=case when e.from_node_id=n.node_id then e.to_node_id else e.from_node_id end
     where (e.from_node_id=n.node_id or e.to_node_id=n.node_id) and e.type in ('participates_in','spoken_by','belongs_to')
      and o.type in ('cast','loc','subloc','prop','age','state','mode')) r),'')
    ||'|style:'||coalesce((select string_agg(m.asset_id::text,',' order by m.asset_id::text) from public.mwcp_node_media m where m.project_id=n.project_id and m.role='style_guide'),'')
   end),'UTF8')),'hex')
  else
  encode(sha256(convert_to(concat_ws('|','morpheus.unit_input/v2',n.revision_id::text,
   case when p_role in ('director_board','board_cell','shot_render') then
    'refs:'||coalesce((select string_agg(x,',' order by x) from (select distinct o.cid||'@'||coalesce(o.scope,'')||'='||coalesce(m.association_meta->>'plate','base')
       ||':'||coalesce(m.association_meta->>'slug','')||':'||m.asset_id::text x
     from public.mwcp_story_edges e join public.mwcp_story_nodes o on o.node_id=case when e.from_node_id=n.node_id then e.to_node_id else e.from_node_id end
      join public.mwcp_node_media m on m.node_id=o.node_id and m.role='reference'
     where (e.from_node_id=n.node_id or e.to_node_id=n.node_id) and e.type in ('participates_in','spoken_by','belongs_to')
      and (public.mwcp_atom_class(o.type) in ('character','location','prop','wardrobe') or o.type in ('age','state','mode'))) r),'')
    ||'|style:'||coalesce((select string_agg(m.asset_id::text,',' order by m.asset_id::text) from public.mwcp_node_media m where m.project_id=n.project_id and m.role='style_guide'),'')
   end),'UTF8')),'hex') end
 from public.mwcp_story_nodes n where n.node_id=p_node $$;

-- ---------------------------------------------------------------- derived edges
-- Envelope bindings carry extra.binding so staleness can tell a time binding from a dependency.
create function public.mwcp_add_bound(p_project uuid,p_owner uuid,p_from uuid,p_to uuid,p_type text,p_src uuid,p_binding text) returns void language sql security invoker set search_path=pg_catalog as $$
 insert into public.mwcp_story_edges(project_id,owner_user_id,from_node_id,to_node_id,type,derived,derived_from,extra)
 select p_project,p_owner,p_from,p_to,p_type,true,p_src,jsonb_build_object('binding',p_binding) where p_from is not null and p_to is not null and p_from<>p_to
 on conflict(from_node_id,to_node_id,type) do nothing $$;

create or replace function public.mwcp_derive(p_project uuid,p_nodes uuid[]) returns void language plpgsql security invoker set search_path=pg_catalog as $$
declare n public.mwcp_story_nodes; c text; k text; cls text;
begin
 delete from public.mwcp_story_edges where project_id=p_project and derived and (p_nodes is null or derived_from=any(p_nodes));
 for n in select * from public.mwcp_story_nodes where project_id=p_project and (p_nodes is null or node_id=any(p_nodes)) loop
  cls := public.mwcp_atom_class(n.type);
  if cls='point' then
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
  if cls='dialogue' then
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
  -- Vault envelope: at (points), during (spans), depends_on, relates_to.
  if jsonb_typeof(n.fields->'level')='number' then
   if cls<>'point' then
    for c in select public.mwcp_cids(n.fields->'at') loop
     perform public.mwcp_add_bound(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),
      case when cls in ('character','location','prop','wardrobe') then 'participates_in' else 'occurs_at' end,n.node_id,'at');
    end loop;
   end if;
   for c in select public.mwcp_cids(n.fields->'during') loop perform public.mwcp_add_bound(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'belongs_to',n.node_id,'during'); end loop;
   for c in select public.mwcp_cids(n.fields->'depends_on') loop perform public.mwcp_add_bound(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'depends_on',n.node_id,'depends_on'); end loop;
   for c in select public.mwcp_cids(n.fields->'relates_to') loop perform public.mwcp_add_bound(p_project,n.owner_user_id,n.node_id,public.mwcp_find(p_project,c,n.scope),'relates_to',n.node_id,'relates_to'); end loop;
  end if;
 end loop;
end $$;

-- Time bindings (at, during) and peer links (relates_to) never carry staleness; depends_on does (possibly_wrong).
create or replace function public.mwcp_mark_stale(p_project uuid,p_changed uuid[],p_exclude uuid[]) returns void language plpgsql security invoker set search_path=pg_catalog as $$
declare ids uuid[]; reasons text[]; walked uuid[];
begin
 with recursive walk(node_id,root,depth,path,verdict) as (
  select n.node_id,n.cid||' changed to v'||n.version,0,array[n.node_id],null::text from public.mwcp_story_nodes n where n.node_id=any(p_changed)
  union all
  select e.from_node_id,w.root,w.depth+1,w.path||e.from_node_id,case when e.type in ('cites','depicts','delivers') then 'stale' else 'possibly_wrong' end
  from walk w join public.mwcp_story_edges e on e.to_node_id=w.node_id
  where w.depth<4 and e.type not in ('participates_in','appears_in','spoken_by','occurs_at') and coalesce(e.extra->>'binding','') not in ('at','during','relates_to')
   and not e.from_node_id=any(w.path))
 select coalesce(array_agg(h.node_id),'{}'),coalesce(array_agg(h.reason),'{}'),(select coalesce(array_agg(distinct node_id),'{}') from walk)
  into ids,reasons,walked
  from (select distinct on (node_id) node_id,verdict||': '||root reason from walk where depth>0 and not node_id=any(p_exclude) order by node_id,depth,verdict desc) h;
 update public.mwcp_story_nodes s set is_stale=true,stale_reason=x.reason from unnest(ids,reasons) as x(node_id,reason) where s.node_id=x.node_id;
 update public.mwcp_story_edges set is_stale=true where project_id=p_project and from_node_id=any(ids) and to_node_id=any(walked)
  and type not in ('participates_in','appears_in','spoken_by','occurs_at') and coalesce(extra->>'binding','') not in ('at','during','relates_to');
end $$;

-- ---------------------------------------------------------------- one node write
-- v0.6 plus, on a vault project: a new row must be a vault kind or a production type and its cid must start with the
-- kind; fields.level is set from the kind; a timeless note (no at, no during) is marked unresolved, except genre,
-- theme and span; a principles revision needs approved_by_user; a root-span media_style sets the project's mediaStyle.
create or replace function public.mwcp_node_put(p_project uuid,p_owner uuid,n jsonb,o jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare v_cid text := n->>'cid'; v_type text; sc text; cur public.mwcp_story_nodes; fin public.mwcp_story_nodes; f jsonb; b text; ex jsonb; lk jsonb;
 k text; v jsonb; ev integer; changed boolean := false; created boolean := false; media uuid; media_set boolean := false; hits text[];
 v_replace boolean := o->>'mode'='replace'; approved boolean := coalesce(o->>'approved_by_user','false')='true';
 vault boolean := public.mwcp_is_vault(p_project); lvl integer; root text;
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
  if vault and public.mwcp_vault_level(v_type) is null and not public.mwcp_production_type(v_type) then
   raise exception 'KIND_NOT_IN_VAULT' using detail=jsonb_build_object('cid',v_cid,'type',v_type)::text;
  end if;
  if vault and public.mwcp_vault_level(v_type) is not null and left(v_cid,length(v_type)+1)<>v_type||'_' then
   raise exception 'KIND_NOT_IN_VAULT' using detail=jsonb_build_object('cid',v_cid,'type',v_type,'reason','cid must start with '||v_type||'_')::text;
  end if;
 else
  if v_type is not null and v_type<>cur.type then
   raise exception 'TYPE_IMMUTABLE' using detail=jsonb_build_object('cid',v_cid,'scope',sc,'stored_type',cur.type,'requested_type',v_type)::text;
  end if;
  v_type := cur.type;
 end if;
 if length(v_type) not between 1 and 160 then raise exception 'invalid_request'; end if;
 if sc is not null and not public.mwcp_scoped_for(p_project,v_type) then raise exception 'invalid_scope'; end if;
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
 lvl := public.mwcp_vault_level(v_type);
 if vault and lvl is not null then
  f := f||jsonb_build_object('level',lvl);
  if v_type not in ('genre','theme','span') and coalesce(jsonb_array_length(case when jsonb_typeof(f->'at')='array' then f->'at' end),0)=0
     and coalesce(jsonb_array_length(case when jsonb_typeof(f->'during')='array' then f->'during' end),0)=0 then
   f := f||'{"unresolved":true}'::jsonb;
  else f := f-'unresolved'; end if;
  if v_type='media_style' and f ? 'style_id' and not public.mwcp_style_id(f->>'style_id') then
   raise exception 'KIND_NOT_IN_VAULT' using detail=jsonb_build_object('cid',v_cid,'type',v_type,'reason','style_id must be one of the media style ids')::text;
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
  if public.mwcp_atom_class(cur.type)='principles' and vault and (f is distinct from cur.fields or b is distinct from cur.body) and not approved then
   raise exception 'APPROVAL_REQUIRED' using detail=jsonb_build_object('cid',v_cid,'reason','Revising principles needs the person''s approval')::text;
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
 -- The project's mediaStyle is the one source the prompt compiler reads; a root-span media_style note sets it.
 if changed and vault and fin.type='media_style' and public.mwcp_style_id(fin.fields->>'style_id') then
  select cid into root from public.mwcp_story_nodes where project_id=p_project and public.mwcp_atom_class(type)='span' and fields->>'root'='true' and scope is null limit 1;
  if root is not null and exists(select 1 from public.mwcp_cids(fin.fields->'during') d where d=root) then
   update public.mwcp_projects set manifest=manifest||jsonb_build_object('mediaStyle',fin.fields->>'style_id') where id=p_project and manifest->>'mediaStyle' is distinct from fin.fields->>'style_id';
  end if;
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

-- ---------------------------------------------------------------- stages
create or replace function public.mwcp_stage_list() returns table(id text,ord integer,requires text[],name text,requirement text) language sql immutable set search_path=pg_catalog as $$
 values ('brief',1,'{}'::text[],'Conversation, source and live graph','The person approves the premise (questionnaire with approved_by_user)'),
  ('story',2,'{brief}'::text[],'Story authoring','Vault projects: a root span holding the synopsis, a character, a point and confirmed level passes 1–6. Older projects: a syn, cast and chr node. No stale shared node'),
  ('moodboard',3,'{story}'::text[],'Style moodboard','A current style_guide association'),
  ('references',4,'{story}'::text[],'Reference plates','A current base reference for every character, location and prop that takes part in a point'),
  ('cut',5,'{story}'::text[],'Select the cut','A cut: ordered points, an agreed duration and board blocks (set_cut)'),
  ('frames',6,'{cut,references}'::text[],'Director Boards','A current director_board for every board block of the cut'),
  ('video',7,'{frames}'::text[],'Video direction and clip inspection','A current clip (shot_render, video) for every board block'),
  ('assembly',8,'{video}'::text[],'Optional voiceover and final assembly','An assembled cut is recorded') $$;

create or replace function public.mwcp_stage_unmet(p_project uuid,p_stage text,p jsonb) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare out jsonb := '[]'; brief jsonb; cut jsonb; v_role text;
begin
 if p_stage='brief' then
  select case when jsonb_typeof(content::jsonb)='object' then content::jsonb end into brief from public.mwcp_documents where project_id=p_project and path='story/questionnaire.json';
  if coalesce(length(trim(brief->>'premise')),0)=0 or coalesce(brief->>'approved_by_user','false')<>'true' then
   out := '["A premise the person approved (questionnaire with approved_by_user: true)"]'; end if;
 elsif p_stage='story' and public.mwcp_is_vault(p_project) then
  select coalesce(jsonb_agg(x),'[]') into out from (
   select 'a root span with the synopsis in its body' x where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null
     and public.mwcp_atom_class(type)='span' and fields->>'root'='true' and length(trim(coalesce(body,'')))>0)
   union all select 'a character' where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and public.mwcp_atom_class(type)='character')
   union all select 'a point' where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and public.mwcp_atom_class(type)='point')
   union all (select 'level '||l||' pass confirmed (complete_level)' from generate_series(1,6) l
     where not exists(select 1 from public.mwcp_level_pass where project_id=p_project and level=l and status='confirmed') order by l)
   union all (select 'stale: '||cid from public.mwcp_story_nodes where project_id=p_project and scope is null and is_stale order by cid limit 20)) s;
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
  -- The identity plate: plate base (or unset), not an age, place, mode or condition edit.
  select coalesce(jsonb_agg(distinct n.cid),'[]') into out from public.mwcp_story_nodes n
   join public.mwcp_story_edges e on e.from_node_id=n.node_id and e.type='participates_in'
   join public.mwcp_story_nodes c on c.node_id=e.to_node_id and public.mwcp_atom_class(c.type)='point'
   where n.project_id=p_project and public.mwcp_atom_class(n.type) in ('character','location','prop')
    and not exists(select 1 from public.mwcp_node_media m join public.mwcp_media a on a.asset_id=m.asset_id
     where m.node_id=n.node_id and m.role='reference' and coalesce(m.association_meta->>'plate','base')='base' and a.status='ready' and public.mwcp_current(m));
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

-- ---------------------------------------------------------------- level passes
create function public.mwcp_level_complete(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare lvl integer; st public.mwcp_level_pass; missing jsonb := '[]'; pr integer;
begin
 if not public.mwcp_is_vault(p_project) then raise exception 'invalid_request'; end if;
 if jsonb_typeof(p->'level')<>'number' then raise exception 'invalid_request'; end if;
 lvl := (p->>'level')::integer;
 if lvl not between 1 and 6 then raise exception 'invalid_request'; end if;
 if coalesce(p->>'approved_by_user','false')<>'true' then
  raise exception 'APPROVAL_REQUIRED' using detail=jsonb_build_object('level',lvl,'reason','Confirming a level needs the person''s yes after they see the graph')::text;
 end if;
 select coalesce(jsonb_agg('level '||l||' pass'),'[]') into missing from generate_series(1,lvl-1) l
  where not exists(select 1 from public.mwcp_level_pass where project_id=p_project and level=l and status='confirmed');
 if lvl=1 then
  if not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and type='span' and fields->>'root'='true') then missing := missing||'["a root span (fields.root: true)"]'; end if;
  if not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and type='point') then missing := missing||'["a point"]'; end if;
 elsif not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and public.mwcp_vault_level(type)=lvl and coalesce(fields->>'unresolved','false')<>'true') then
  missing := missing||jsonb_build_array('a level '||lvl||' note bound to time');
 end if;
 if jsonb_array_length(missing)>0 then
  raise exception 'LEVEL_PASS_MISSING' using detail=jsonb_build_object('level',lvl,'missing',missing)::text;
 end if;
 select * into st from public.mwcp_level_pass where project_id=p_project and level=lvl for update;
 if jsonb_typeof(p->'expected_version')='number' and coalesce(st.version,0)<>(p->>'expected_version')::integer then
  raise exception 'REVISION_CONFLICT' using detail=jsonb_build_object('level',lvl,'expected_version',p->'expected_version','current_version',coalesce(st.version,0))::text;
 end if;
 update public.mwcp_projects set revision=revision+1,updated_at=now() where id=p_project returning revision into pr;
 insert into public.mwcp_level_pass(project_id,owner_user_id,level,status,version,confirmed_at,graph_revision)
 values(p_project,p_owner,lvl,'confirmed',1,now(),pr)
 on conflict(project_id,level) do update set status='confirmed',version=mwcp_level_pass.version+1,confirmed_at=now(),graph_revision=excluded.graph_revision,updated_at=now();
 return jsonb_build_object('project_id',p_project,'level',lvl,'project_revision',pr,'levels',public.mwcp_levels(p_project),'stage',public.mwcp_stage_envelope(p_project));
end $$;

create function public.mwcp_levels(p_project uuid) returns jsonb language sql stable set search_path=pg_catalog as $$
 select coalesce(jsonb_agg(jsonb_build_object('level',l,'status',coalesce(x.status,'open'),'version',coalesce(x.version,0),'confirmed_at',x.confirmed_at,
   'notes',(select count(*) from public.mwcp_story_nodes n where n.project_id=p_project and public.mwcp_vault_level(n.type)=l))
  order by l),'[]'::jsonb)
 from generate_series(1,6) l left join public.mwcp_level_pass x on x.project_id=p_project and x.level=l $$;

-- ---------------------------------------------------------------- vault reads
-- The whole shared vault for the service's budgeted walks (src/core/vault). Capped; truncated says so.
create function public.mwcp_vault_read(p_project uuid,p jsonb,p_revision integer) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare pr public.mwcp_projects; out jsonb;
begin
 select * into pr from public.mwcp_projects where id=p_project;
 if jsonb_typeof(p->'known_revision')='number' and (p->>'known_revision')::integer=p_revision then
  return jsonb_build_object('kind','morpheus.vault/v1','project_id',p_project,'not_modified',true,'project_revision',p_revision);
 end if;
 with ns as (select * from public.mwcp_story_nodes where project_id=p_project order by ordinal,cid limit 3000),
  es as (select e.* from public.mwcp_story_edges e where e.project_id=p_project and e.from_node_id in (select node_id from ns) and e.to_node_id in (select node_id from ns)
   order by e.derived,e.ordinal limit 9000)
 select jsonb_build_object('kind','morpheus.vault/v1','project_id',p_project,'project_revision',p_revision,'story_revision',pr.story_revision,
  'skeleton',pr.graph_skeleton,'media_style',pr.manifest->>'mediaStyle','scope',public.mwcp_project_scope(p_project),'name',pr.manifest->>'name',
  'levels',public.mwcp_levels(p_project),
  'nodes',coalesce((select jsonb_agg(jsonb_build_object('cid',n.cid,'scope',n.scope,'type',n.type,'class',public.mwcp_atom_class(n.type),'title',n.title,
    'fields',n.fields,'body',n.body,'version',n.version,'is_stale',n.is_stale,'stale_reason',n.stale_reason,'ordinal',n.ordinal,
    'media',(select coalesce(jsonb_agg(jsonb_build_object('asset_id',m.asset_id,'role',m.role,'plate',m.association_meta->>'plate','slug',m.association_meta->>'slug',
      'is_primary_thumbnail',m.is_primary_thumbnail,'current',public.mwcp_current(m)) order by m.role,m.sort_order),'[]'::jsonb) from public.mwcp_node_media m where m.node_id=n.node_id))
   order by n.ordinal,n.cid) from ns n),'[]'::jsonb),
  'edges',coalesce((select jsonb_agg(jsonb_build_object('from',f.cid,'from_scope',f.scope,'to',t.cid,'to_scope',t.scope,'type',e.type,'derived',e.derived,
    'binding',e.extra->>'binding','is_stale',e.is_stale))
   from es e join public.mwcp_story_nodes f on f.node_id=e.from_node_id join public.mwcp_story_nodes t on t.node_id=e.to_node_id),'[]'::jsonb),
  'truncated',(select count(*) from public.mwcp_story_nodes where project_id=p_project)>3000)
 into out;
 return out;
end $$;

create function public.mwcp_vault_log(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
begin
 insert into public.mwcp_vault_queries(project_id,owner_user_id,operation,budget,hits,detail)
 values(p_project,p_owner,left(coalesce(p->>'operation','read'),40),(p->>'budget')::integer,(p->>'hits')::integer,
  case when jsonb_typeof(p->'detail')='object' and octet_length((p->'detail')::text)<=4096 then p->'detail' else '{}'::jsonb end);
 return jsonb_build_object('logged',true);
end $$;

-- ---------------------------------------------------------------- the time window (chr-window.md, dual-read)
create or replace function public.mwcp_chr_window(p_project uuid,p jsonb,p_revision integer) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare sc text; lim integer; st integer; total integer; aidx integer; out jsonb; kind text := case when public.mwcp_is_vault(p_project) then 'morpheus.time_window/v1' else 'morpheus.chr_window/v1' end;
begin
 if jsonb_typeof(p->'known_revision')='number' and (p->>'known_revision')::integer=p_revision then
  return jsonb_build_object('kind',kind,'project_id',p_project,'not_modified',true,'project_revision',p_revision);
 end if;
 sc := case when p ? 'scope' and p->>'scope' is not null then public.mwcp_scope_key(p->>'scope') else public.mwcp_project_scope(p_project) end;
 lim := coalesce((p->>'limit')::integer,10);
 st := coalesce((p->>'start_chr_index')::integer,0);
 if lim not between 1 and 10 or st<0 then raise exception 'invalid_request'; end if;
 select count(*) into total from public.mwcp_story_nodes where project_id=p_project and public.mwcp_atom_class(type)='point' and scope is null;
 if p->>'anchor_cid' is not null then
  select idx into aidx from (select cid,(row_number() over (order by public.mwcp_point_rank(cid),public.mwcp_point_num(cid),cid)-1)::integer idx
   from public.mwcp_story_nodes where project_id=p_project and public.mwcp_atom_class(type)='point' and scope is null) o where cid=p->>'anchor_cid';
  if aidx is null then raise exception 'NODE_NOT_FOUND' using detail=jsonb_build_object('cid',p->>'anchor_cid','scope',null)::text; end if;
  st := greatest(0,least(aidx-4,total-lim));
 end if;
 with chrs as (
  select n.*,(row_number() over (order by public.mwcp_point_rank(n.cid),public.mwcp_point_num(n.cid),n.cid)-1)::integer idx
  from public.mwcp_story_nodes n where n.project_id=p_project and public.mwcp_atom_class(n.type)='point' and n.scope is null),
 win as (select * from chrs where idx>=st and idx<st+lim),
 adj as (select case when e.from_node_id=w.node_id then e.to_node_id else e.from_node_id end nid,w.cid wcid
  from win w join public.mwcp_story_edges e on e.from_node_id=w.node_id or e.to_node_id=w.node_id),
 firsts as (select n.node_id,array_agg(distinct a.wcid order by a.wcid) wcids,count(distinct a.wcid) links
  from adj a join public.mwcp_story_nodes n on n.node_id=a.nid
  where public.mwcp_atom_class(n.type)<>'point' and (n.scope is null or n.scope=sc) group by n.node_id order by count(distinct a.wcid) desc,n.node_id limit 400),
 speakers as (select distinct e.to_node_id nid from public.mwcp_story_edges e join public.mwcp_story_nodes d on d.node_id=e.from_node_id
  where e.type='spoken_by' and public.mwcp_atom_class(d.type)='dialogue' and (e.from_node_id in (select node_id from firsts) or e.from_node_id in (select node_id from win))
   and e.to_node_id not in (select node_id from firsts) and e.to_node_id not in (select node_id from win)),
 ctx as (select distinct e.to_node_id nid from public.mwcp_story_edges e join public.mwcp_story_nodes o on o.node_id=e.to_node_id
  where e.type in ('belongs_to','owns') and e.from_node_id in (select node_id from firsts) and public.mwcp_atom_class(o.type)<>'point' and (o.scope is null or o.scope=sc)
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
  order by e.derived,e.ordinal limit 1200),
 events as (select coalesce(jsonb_agg(jsonb_build_object('node_id',w.node_id,'cid',w.cid,'scope',null,'type',w.type,'index',w.idx,'seq',w.idx+1,
    'label',coalesce(w.fields->>'name',w.fields->>'title',w.fields->>'line',w.cid),'lane',coalesce(w.fields->'lane',w.fields->'during'->0),'lane_seq',w.fields->'lane_seq',
    'during',w.fields->'during','summary',left(coalesce(w.body,w.fields->>'line',''),160),'version',w.version,'revision_id',w.revision_id,'is_stale',w.is_stale,
    'media_state',case
     when exists(select 1 from assoc a join public.mwcp_media md on md.asset_id=a.asset_id where a.node_id=w.node_id and a.role='shot_render' and not a.stale and md.mime_type like 'video/%') then 'clip'
     when exists(select 1 from assoc a where a.node_id=w.node_id and a.role in ('director_board','board_cell') and not a.stale) then 'frame'
     else 'written' end) order by w.idx),'[]'::jsonb) j from win w)
 select jsonb_build_object(
  'kind',kind,'project_id',p_project,'project_revision',p_revision,'scope',sc,
  'window',jsonb_build_object('start_chr_index',st,'limit',lim,'total_chr',total,'has_prev',st>0,'has_next',st+lim<total,
   'chr_cids',coalesce((select jsonb_agg(cid order by idx) from win),'[]')),
  'points',(select j from events),
  'chr_events',(select j from events),
  'nodes',coalesce((select jsonb_agg(jsonb_build_object('node_id',n.node_id,'cid',n.cid,'scope',n.scope,'type',n.type,'wave',n.wave,
    'kind',n.type,'level',n.fields->'level','at',n.fields->'at','during',n.fields->'during',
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

-- ---------------------------------------------------------------- project state and the cut
create or replace function public.mwcp_project_state(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql stable set search_path=pg_catalog as $$
declare pr public.mwcp_projects; cut jsonb; pts bigint;
begin
 select * into pr from public.mwcp_projects where id=p_project;
 if jsonb_typeof(p->'known_revision')='number' and (p->>'known_revision')::integer=pr.revision then
  return jsonb_build_object('kind','morpheus.project_state/v1','project_id',p_project,'not_modified',true,'project_revision',pr.revision);
 end if;
 select case when jsonb_typeof(content::jsonb)='object' then content::jsonb end into cut from public.mwcp_documents where project_id=p_project and path='story/cut.json';
 select count(*) into pts from public.mwcp_story_nodes where project_id=p_project and public.mwcp_atom_class(type)='point' and scope is null;
 return jsonb_build_object('kind','morpheus.project_state/v1','project_id',p_project,
  'project',jsonb_build_object('id',pr.id,'name',pr.manifest->>'name','revision',pr.revision,'story_revision',pr.story_revision,
   'scope',public.mwcp_project_scope(p_project),'app_scope',pr.manifest->>'scope','updated_at',pr.updated_at,'skeleton',pr.graph_skeleton,'media_style',pr.manifest->>'mediaStyle'),
  'stage',public.mwcp_stage_envelope(p_project),
  'levels',case when pr.graph_skeleton='vault-v1' then public.mwcp_levels(p_project) else '[]'::jsonb end,
  'counts',jsonb_build_object('nodes',(select count(*) from public.mwcp_story_nodes where project_id=p_project),
   'edges',(select count(*) from public.mwcp_story_edges where project_id=p_project),
   'chr',pts,'points',pts,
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

create or replace function public.mwcp_cut_set(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare moments text[]; cnt integer; dur numeric; per integer; m record; blocks jsonb := '[]'; cur jsonb; k integer := 0; cut jsonb; r integer; srev integer;
 cut_rev integer; offset_ms integer := 0;
begin
 perform public.mwcp_stage_require(p_project,'cut','set_cut');
 if jsonb_typeof(p->'moments')<>'array' or jsonb_array_length(p->'moments') not between 1 and 500 then raise exception 'invalid_request'; end if;
 if exists(select 1 from jsonb_array_elements_text(p->'moments') c where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and cid=c and public.mwcp_atom_class(type)='point' and scope is null)) then
  raise exception 'NODE_NOT_FOUND' using detail=jsonb_build_object('cids',(select jsonb_agg(c) from jsonb_array_elements_text(p->'moments') c
   where not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and cid=c and public.mwcp_atom_class(type)='point' and scope is null)))::text;
 end if;
 select coalesce(revision,0) into cut_rev from public.mwcp_documents where project_id=p_project and path='story/cut.json';
 if jsonb_typeof(p->'expected_cut_revision')='number' and coalesce(cut_rev,0)<>(p->>'expected_cut_revision')::integer then
  raise exception 'REVISION_CONFLICT' using detail=jsonb_build_object('path','story/cut.json','expected_version',p->'expected_cut_revision','current_version',coalesce(cut_rev,0))::text;
 end if;
 select array_agg(cid order by public.mwcp_point_rank(cid),public.mwcp_point_num(cid),cid) into moments
  from (select distinct c cid from jsonb_array_elements_text(p->'moments') c) s;
 cnt := array_length(moments,1);
 dur := coalesce((p->>'duration_seconds')::numeric,5*cnt);
 if dur<=0 or dur>7200 then raise exception 'invalid_request'; end if;
 per := floor(dur*1000/cnt);
 for m in select c.cid,coalesce(c.fields->>'lane',c.fields->'during'->>0) lane,
   (select o.cid from public.mwcp_story_edges e join public.mwcp_story_nodes o on o.node_id=e.from_node_id
    where e.to_node_id=c.node_id and e.type='participates_in' and (public.mwcp_atom_class(o.type)='location' or o.type='subloc') order by o.type desc,o.cid limit 1) place
   from unnest(moments) with ordinality u(cid,ord) join public.mwcp_story_nodes c on c.project_id=p_project and c.cid=u.cid and c.scope is null and public.mwcp_atom_class(c.type)='point' order by u.ord loop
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

create or replace function public.mwcp_story(p_project uuid,p_owner uuid,p_action text,p jsonb,p_revision integer) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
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
  when 'cut_set' then public.mwcp_cut_set(p_project,p_owner,p)
  when 'level_complete' then public.mwcp_level_complete(p_project,p_owner,p)
  when 'vault_read' then public.mwcp_vault_read(p_project,p,p_revision)
  when 'vault_log' then public.mwcp_vault_log(p_project,p_owner,p) end;
end $$;

-- ---------------------------------------------------------------- the gateway (same signature as v0.2)
-- v0.6 plus: create_project takes graph_skeleton (default 'vault-v1'); level_complete, vault_read and vault_log.
create or replace function public.mwcp_gateway(p_hash text,p_action text,p jsonb,p_resource text) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare u uuid; pid uuid; pr public.mwcp_projects; d public.mwcp_documents; r public.mwcp_receipts; a public.mwcp_media;
 answer jsonb; original jsonb:=p; g jsonb; i int; lim int; offst int; selection_revision int;
 mutation boolean; scope text; idem text; aid uuid; cfg jsonb;
begin
 mutation:=p_action in ('create_project','write_document','save_graph','reserve_media_upload','finalize_media_upload','select_media',
  'story_write','node_link','node_unlink','stage_complete','stage_reopen','cut_set','level_complete');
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
   (select id,revision,manifest->>'name' as name,updated_at,graph_skeleton as skeleton from public.mwcp_projects where owner_user_id=u order by id limit lim offset offst) x;
 elsif p_action='create_project' then
  cfg:=p->'onboarding';
  if jsonb_typeof(p->'manifest') is distinct from 'object' or coalesce(length(p->'manifest'->>'name'),0) not between 1 and 120
   or jsonb_typeof(cfg) is distinct from 'object' or not(p->'manifest' ?& array['scope','mediaStyle','aspectRatio','creativeFreedom'])
   or p->'manifest'->>'creativeFreedom' not in ('strict','balanced','creative','unbounded')
   or cfg->>'projectScope' is distinct from p->'manifest'->>'scope'
   or cfg->>'mediaStyle' is distinct from p->'manifest'->>'mediaStyle'
   or cfg->>'aspectRatio' is distinct from p->'manifest'->>'aspectRatio'
   or cfg->>'creativeFreedom' is distinct from p->'manifest'->>'creativeFreedom'
   or coalesce(p->>'graph_skeleton','vault-v1') not in ('v1.5','vault-v1') then raise exception 'invalid_onboarding'; end if;
  insert into public.mwcp_projects(owner_user_id,manifest,graph_skeleton) values(u,p->'manifest',coalesce(p->>'graph_skeleton','vault-v1')) returning * into pr;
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
  elsif p_action in ('story_write','story_get','chr_window','node_link','node_unlink','node_links','project_state','stage_complete','stage_reopen','cut_set',
    'level_complete','vault_read','vault_log') then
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

do $$
declare f regprocedure;
begin
 for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname like 'mwcp\_%' loop
  execute format('revoke all on function %s from public,anon,authenticated',f);
  execute format('grant execute on function %s to service_role',f);
 end loop;
end $$;
commit;
