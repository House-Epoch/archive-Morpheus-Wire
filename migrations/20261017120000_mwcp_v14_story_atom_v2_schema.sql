-- v0.14: Story Atom Master Specification v2.0 (35 canonical node types across Levels 1–6, pre-decision model agent-driven lens passes).
begin;

create or replace function public.mwcp_vault_level(t text) returns integer language sql immutable set search_path=pg_catalog as $$
 select case
  when t in ('span','point','time','space','genre','theme') then 1
  when t in ('setting','era','principles','tone','story_time','progression') then 2
  when t in ('world','culture','existence','advancement','advancements','event','events') then 3
  when t in ('character','characters','location','locations','prop','props','faction','factions','narrative','narratives','information') then 4
  when t in ('goal','goals','conflict','conflicts','arc','arcs','plot','perspective','narrator','relationship','relationships','motifs','motif','character_interior') then 5
  when t in ('color','media_style','sound','ambience','wardrobe','camera','movement','dialogue','narrative_voice') then 6
 end $$;

create or replace function public.mwcp_vault_allows_level(t text, l integer) returns boolean language sql immutable set search_path=pg_catalog as $$
 select coalesce(public.mwcp_vault_level(t)=l
  or (t='progression' and l in (2,6))
  or (t='ambience' and l in (6,3))
  or (t='wardrobe' and l in (6,5)),false) $$;

create or replace function public.mwcp_atom_class(t text) returns text language sql immutable set search_path=pg_catalog as $$
 select case t when 'lane' then 'span' when 'chr' then 'point' when 'thm' then 'theme' when 'vis' then 'setting' when 'aes' then 'principles'
  when 'lore' then 'world' when 'cul' then 'culture' when 'spc' then 'existence' when 'advancements' then 'advancement' when 'ke' then 'event' when 'events' then 'event'
  when 'cast' then 'character' when 'characters' then 'character' when 'loc' then 'location' when 'locations' then 'location'
  when 'props' then 'prop' when 'fac' then 'faction' when 'factions' then 'faction' when 'nar' then 'narrative' when 'narratives' then 'narrative'
  when 'goals' then 'goal' when 'cfl' then 'conflict' when 'conflicts' then 'conflict' when 'arcs' then 'arc' when 'vw' then 'perspective'
  when 'state' then 'wardrobe' when 'rel' then 'relationship' when 'relationships' then 'relationship' when 'motif' then 'motifs'
  when 'mov' then 'movement' when 'dlg' then 'dialogue' when 'dlgx' then 'dialogue'
  else t end $$;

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
  if vault and public.mwcp_vault_level(v_type) is not null and left(v_cid,length(v_type)+1)<>v_type||'_' and left(v_cid,length(public.mwcp_atom_class(v_type))+1)<>public.mwcp_atom_class(v_type)||'_'
     and not (v_type in ('point','time') and (v_cid ~ '^time_[0-9]+' or v_cid ~ '^T[0-9]+' or v_cid ~ '^point_[0-9]+')) then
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
 lvl := case when jsonb_typeof(f->'level')='number' and public.mwcp_vault_allows_level(v_type,(f->>'level')::integer)
  then (f->>'level')::integer else public.mwcp_vault_level(v_type) end;
 if vault and lvl is not null then
  f := f||jsonb_build_object('level',lvl);
  if public.mwcp_atom_class(v_type) not in ('genre','theme','span','time','space') and coalesce(jsonb_array_length(case when jsonb_typeof(f->'at')='array' then f->'at' end),0)=0
     and coalesce(jsonb_array_length(case when jsonb_typeof(f->'during')='array' then f->'during' end),0)=0 then
   f := f||'{"unresolved":true}'::jsonb;
  else f := f-'unresolved'; end if;
  if public.mwcp_atom_class(v_type)='media_style' and f ? 'style_id' and not public.mwcp_style_id(f->>'style_id') then
   raise exception 'KIND_NOT_IN_VAULT' using detail=jsonb_build_object('cid',v_cid,'type',v_type,'reason','style_id must be one of the media style ids')::text;
  end if;
 end if;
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
 if changed and vault and public.mwcp_atom_class(fin.type)='media_style' and public.mwcp_style_id(fin.fields->>'style_id') then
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

create or replace function public.mwcp_levels(p_project uuid) returns jsonb language sql stable set search_path=pg_catalog as $$
 select coalesce(jsonb_agg(jsonb_build_object('level',l,'status',coalesce(x.status,'open'),'version',coalesce(x.version,0),'confirmed_at',x.confirmed_at,
   'notes',(select count(*) from public.mwcp_story_nodes n where n.project_id=p_project
    and coalesce(case when jsonb_typeof(n.fields->'level')='number' and public.mwcp_vault_allows_level(n.type,(n.fields->>'level')::integer) then (n.fields->>'level')::integer end,public.mwcp_vault_level(n.type))=l))
  order by l),'[]'::jsonb)
 from generate_series(1,6) l left join public.mwcp_level_pass x on x.project_id=p_project and x.level=l $$;

create or replace function public.mwcp_level_complete(p_project uuid,p_owner uuid,p jsonb) returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare lvl integer; st public.mwcp_level_pass; missing jsonb := '[]'; pr integer;
begin
 if not public.mwcp_is_vault(p_project) then raise exception 'invalid_request'; end if;
 if jsonb_typeof(p->'level')<>'number' then raise exception 'invalid_request'; end if;
 lvl := (p->>'level')::integer;
 if lvl not between 1 and 6 then raise exception 'invalid_request'; end if;
 select coalesce(jsonb_agg('level '||l||' pass'),'[]') into missing from generate_series(1,lvl-1) l
  where not exists(select 1 from public.mwcp_level_pass where project_id=p_project and level=l and status='confirmed');
 if lvl=1 then
  if not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and type='span' and fields->>'root'='true') then missing := missing||'["a root span (fields.root: true)"]'; end if;
  if not exists(select 1 from public.mwcp_story_nodes where project_id=p_project and scope is null and type='point') then missing := missing||'["a point"]'; end if;
 elsif not exists(select 1 from public.mwcp_story_nodes n where n.project_id=p_project and n.scope is null
  and coalesce(case when jsonb_typeof(n.fields->'level')='number' and public.mwcp_vault_allows_level(n.type,(n.fields->>'level')::integer) then (n.fields->>'level')::integer end,public.mwcp_vault_level(n.type))=lvl
  and coalesce(n.fields->>'unresolved','false')<>'true') then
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

commit;
