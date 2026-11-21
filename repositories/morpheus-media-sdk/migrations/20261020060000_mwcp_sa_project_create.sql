begin;

-- Morpheus keeps onboarding configuration; Story Atom remains the sole owner of project identity and graph data.
create table if not exists public.mwcp_project_settings (
  project_id text primary key references public.sa_projects(id) on delete cascade,
  owner_user_id uuid not null,
  manifest jsonb not null,
  onboarding jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
revoke all on public.mwcp_project_settings from public, anon, authenticated;
grant select, insert, update on public.mwcp_project_settings to service_role;

create or replace function public.mwcp_create_project(p_hash text, p_payload jsonb, p_resource text default null)
returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog
as $$
declare
  u uuid;
  v_sa_user text;
  idem text;
  manifest jsonb;
  cfg jsonb;
  project_name text;
  slug text;
  project_key text;
  existing public.mwcp_receipts;
  pr public.sa_projects;
  answer jsonb;
begin
  u := public.mwcp_owner(p_hash, 'projects:write', p_resource);
  idem := p_payload->>'idempotency_key';
  manifest := p_payload->'manifest';
  cfg := p_payload->'onboarding';
  if idem is null or length(idem) not between 8 and 128 then raise exception 'invalid_idempotency_key'; end if;
  if jsonb_typeof(manifest) is distinct from 'object'
     or jsonb_typeof(cfg) is distinct from 'object'
     or coalesce(length(btrim(manifest->>'name')), 0) not between 1 and 120
     or not (manifest ?& array['scope','mediaStyle','aspectRatio','creativeFreedom'])
     or manifest->>'scope' not in ('agnostic','film','short_story','comic','trailer','music_video')
     or manifest->>'creativeFreedom' not in ('strict','balanced','creative','unbounded')
     or cfg->>'projectScope' is distinct from manifest->>'scope'
     or cfg->>'mediaStyle' is distinct from manifest->>'mediaStyle'
     or cfg->>'aspectRatio' is distinct from manifest->>'aspectRatio'
     or cfg->>'creativeFreedom' is distinct from manifest->>'creativeFreedom' then
    raise exception 'invalid_onboarding';
  end if;

  perform pg_advisory_xact_lock(hashtextextended('mwcp:mutation:'||u::text,0));
  select * into existing from public.mwcp_receipts where owner_user_id=u and key=idem;
  if found then
    if existing.action <> 'create_project' or existing.payload <> p_payload then raise exception 'idempotency_conflict'; end if;
    return existing.result;
  end if;

  v_sa_user := public.sa_ensure_user(u);
  project_name := btrim(manifest->>'name');
  slug := regexp_replace(lower(project_name), '[^a-z0-9]+', '_', 'g');
  slug := trim(both '_' from slug);
  if slug = '' then slug := 'story'; end if;
  project_key := 'project_' || slug || '_' || substr(replace(gen_random_uuid()::text,'-',''),1,12);

  insert into public.sa_projects(id, owner_id, name)
  values (project_key, v_sa_user, project_name)
  returning * into pr;

  insert into public.mwcp_project_settings(project_id, owner_user_id, manifest, onboarding)
  values (pr.id, u, manifest, cfg);

  answer := jsonb_build_object(
    'id', pr.id,
    'name', pr.name,
    'created_at', pr.created_at,
    'updated_at', pr.updated_at
  );
  insert into public.mwcp_receipts(owner_user_id,key,action,payload,result)
  values (u,idem,'create_project',p_payload,answer);
  return answer;
end
$$;

create or replace function public.mwcp_workspace_snapshot(p_hash text, p_project text, p_resource text default null)
returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog
as $$
declare
  u uuid;
  v_sa_user text;
  pr public.sa_projects;
  settings public.mwcp_project_settings;
  graph jsonb;
  assets jsonb;
begin
  u := public.mwcp_owner(p_hash, 'projects:read', p_resource);
  v_sa_user := public.sa_ensure_user(u);
  select * into pr from public.sa_projects where id=p_project and owner_id=v_sa_user;
  if not found then raise exception 'not_found'; end if;
  select * into settings from public.mwcp_project_settings where project_id=pr.id and owner_user_id=u;

  select jsonb_build_object(
    'schema','storyatom.graph/v1.5',
    'nodes',coalesce((select jsonb_agg(jsonb_build_object(
      'cid',n.id,'node_id',n.id,'scope',null,'version',n.version,'is_stale',n.stale,
      'type',n.kind,'fields',coalesce(n.fields,'{}'::jsonb)||jsonb_build_object('name',n.name,'time_points',n.time_points),
      'body',coalesce(n.description,n.name)
    ) order by n.level,n.id) from public.sa_nodes n where n.project_id=pr.id),'[]'::jsonb),
    'edges',coalesce((select jsonb_agg(jsonb_build_object(
      'from_cid',e.child_id,'to_cid',e.parent_id,'type',e.relation
    ) order by e.child_id,e.parent_id) from public.sa_edges e where e.project_id=pr.id),'[]'::jsonb)
  ) into graph;

  select coalesce(jsonb_agg(jsonb_build_object(
    'asset_id',m.asset_id,'mime_type',m.mime_type,'size',m.size,'status',m.status,
    'metadata',m.metadata,'object_path',m.object_path,'tagged_object_path',m.tagged_object_path,
    'source',m.source,'provider',m.provider,'width',m.width,'height',m.height,'duration_ms',m.duration_ms
  ) order by m.created_at desc),'[]'::jsonb)
  into assets from public.mwcp_media m where m.project_id::text=pr.id and m.owner_user_id=u;

  return jsonb_build_object(
    'project',jsonb_build_object(
      'id',pr.id,'name',pr.name,'revision',0,
      'manifest',coalesce(settings.manifest,jsonb_build_object('name',pr.name)),
      'updated_at',pr.updated_at
    ),
    'documents','[]'::jsonb,
    'graph',graph,
    'media',assets,
    'selection',null,
    'chr_window',jsonb_build_object('project_id',pr.id,'points',coalesce((
      select jsonb_agg(jsonb_build_object('id',tp.id,'order',tp."order",'text',tp.text,'location',tp.location,
        'cast',tp."cast",'props',tp.props,'action',tp.action,'dialogue',tp.dialogue,'time_of_day',tp.time_of_day)
        order by tp."order") from public.sa_time_points tp where tp.project_id=pr.id
    ),'[]'::jsonb))
  );
end
$$;

revoke all on function public.mwcp_create_project(text,jsonb,text) from public, anon, authenticated;
revoke all on function public.mwcp_workspace_snapshot(text,text,text) from public, anon, authenticated;
grant execute on function public.mwcp_create_project(text,jsonb,text) to service_role;
grant execute on function public.mwcp_workspace_snapshot(text,text,text) to service_role;

commit;
