-- SAMO 01 §§4,5,7; 02 v0.3; 03 §§0,2; 07; 09 ownership override.
-- Additive foundation only. No legacy tables or platform data are dropped here.
begin;

create or replace function public.sa_canonical_id(value text) returns boolean
language sql immutable strict security invoker set search_path = ''
as $$ select value ~ '^[a-z][a-z0-9]*(_[a-z0-9]+)*$' $$;

create table if not exists public.sa_users (
 id text primary key check (public.sa_canonical_id(id) and left(id,5)='user_'),
 auth_subject uuid not null unique references auth.users(id),
 created_at timestamptz not null default now()
);
create table if not exists public.sa_projects (
 id text primary key check (public.sa_canonical_id(id) and left(id,8)='project_'),
 owner_user_id text not null references public.sa_users(id),
 title text not null check (public.sa_canonical_id(title)),
 graph_revision bigint not null default 0 check (graph_revision >= 0),
 created_at timestamptz not null default now(),
 unique (id, owner_user_id)
);
create table if not exists public.sa_sources (
 project_id text not null references public.sa_projects(id) on delete cascade,
 id text not null check (public.sa_canonical_id(id) and left(id,7)='source_'),
 text text not null check (length(btrim(text)) > 0),
 content_hash text not null check (content_hash ~ '^[a-f0-9]{64}$'),
 created_at timestamptz not null default now(),
 primary key (project_id,id)
);
create table if not exists public.sa_time_points (
 project_id text not null,
 id text not null check (id ~ '^time_point_[0-9]{4,}$'),
 source_id text not null,
 source_ordinal integer not null check (source_ordinal >= 0),
 timeline_order bigint not null check (timeline_order >= 0),
 text text not null check (length(btrim(text)) > 0),
 source_span jsonb not null check (jsonb_typeof(source_span) = 'object'),
 primary key (project_id,id),
 unique (project_id,source_id,source_ordinal),
 foreign key (project_id,source_id) references public.sa_sources(project_id,id) on delete cascade
);
create index if not exists sa_time_points_timeline on public.sa_time_points(project_id,timeline_order);
create table if not exists public.sa_nodes (
 project_id text not null references public.sa_projects(id) on delete cascade,
 id text not null check (public.sa_canonical_id(id)),
 kind text not null check (kind ~ '^[a-z]+(_[a-z]+)*$'),
 current_version integer not null check (current_version > 0),
 primary key (project_id,id)
);
create table if not exists public.sa_node_versions (
 project_id text not null,
 node_id text not null,
 version integer not null check (version > 0),
 fields jsonb not null check (jsonb_typeof(fields) = 'object'),
 born_from_pending boolean not null,
 removed boolean not null default false,
 created_at timestamptz not null default now(),
 primary key (project_id,node_id,version),
 foreign key (project_id,node_id) references public.sa_nodes(project_id,id) on delete cascade
);
do $$ begin
 if not exists (select 1 from pg_constraint where conrelid='public.sa_nodes'::regclass and conname='sa_nodes_current_version') then
  alter table public.sa_nodes add constraint sa_nodes_current_version
   foreign key (project_id,id,current_version) references public.sa_node_versions(project_id,node_id,version)
   deferrable initially deferred;
 end if;
end $$;
create table if not exists public.sa_edges (
 project_id text not null,
 child_id text not null,
 child_version integer not null,
 edge_ordinal integer not null check (edge_ordinal>=0),
 relation text not null check (relation ~ '^[a-z]+(_[a-z]+)*$'),
 parent_node_id text,
 parent_time_point_id text,
 position text,
 check (num_nonnulls(parent_node_id,parent_time_point_id)=1),
 check (relation <> 'time_point' or parent_time_point_id is not null),
 check (relation in ('born_from','time_point') or parent_node_id is not null),
 check (position is null or relation='positioned_at'),
 primary key (project_id,child_id,child_version,edge_ordinal),
 foreign key (project_id,child_id,child_version) references public.sa_node_versions(project_id,node_id,version) on delete cascade,
 foreign key (project_id,parent_node_id) references public.sa_nodes(project_id,id),
 foreign key (project_id,parent_time_point_id) references public.sa_time_points(project_id,id)
);
create table if not exists public.sa_edge_time_points (
 project_id text not null,child_id text not null,child_version integer not null,edge_ordinal integer not null,time_point_id text not null,
 primary key (project_id,child_id,child_version,edge_ordinal,time_point_id),
 foreign key (project_id,child_id,child_version,edge_ordinal) references public.sa_edges(project_id,child_id,child_version,edge_ordinal) on delete cascade,
 foreign key (project_id,time_point_id) references public.sa_time_points(project_id,id)
);
create index if not exists sa_edges_parent_node on public.sa_edges(project_id,parent_node_id) where parent_node_id is not null;
create index if not exists sa_edges_parent_time_point on public.sa_edges(project_id,parent_time_point_id) where parent_time_point_id is not null;
create table if not exists public.sa_workspaces (
 project_id text not null references public.sa_projects(id) on delete cascade,
 id text not null check (public.sa_canonical_id(id) and left(id,10)='workspace_'),
 name text not null check (public.sa_canonical_id(name)),
 output text not null check (output in ('film','trailer','social','comic','music_video')),
 media_style text,
 style_ref jsonb not null default '[]'::jsonb check (jsonb_typeof(style_ref)='array'),
 deleted_at timestamptz,
 primary key (project_id,id),
 foreign key (project_id,media_style) references public.sa_nodes(project_id,id)
);
create table if not exists public.sa_workspace_time_points (
 project_id text not null, workspace_id text not null,
 ordinal integer not null check (ordinal>=0), time_point_id text not null,
 primary key (project_id,workspace_id,ordinal),
 foreign key (project_id,workspace_id) references public.sa_workspaces(project_id,id) on delete cascade,
 foreign key (project_id,time_point_id) references public.sa_time_points(project_id,id)
);
create index if not exists sa_workspace_time_points_point on public.sa_workspace_time_points(project_id,time_point_id);
create table if not exists public.sa_flags (
 project_id text not null references public.sa_projects(id) on delete cascade,
 id text not null check (public.sa_canonical_id(id) and left(id,5)='flag_'),
 source text not null check (source in ('system','user')),
 kind text not null check (kind ~ '^[a-z]+(_[a-z]+)*$'),
 target text not null check (public.sa_canonical_id(target)),
 message text not null,
 status text not null default 'open' check (status in ('open','resolved','dismissed')),
 created_at timestamptz not null default now(),
 primary key (project_id,id)
);
create index if not exists sa_flags_open on public.sa_flags(project_id,created_at) where status='open';
create table if not exists public.sa_runs (
 project_id text not null references public.sa_projects(id) on delete cascade,
 id text not null check (public.sa_canonical_id(id) and left(id,4)='run_'),
 name text not null check (public.sa_canonical_id(name)),
 source_id text,
 source_status text not null default 'preparing' check (source_status in ('preparing','ready','failed')),
 source_error jsonb,
 pipeline_kind text not null default 'initial_source' check (pipeline_kind in ('initial_source','additional_source','graph_change')),
 pipeline jsonb check (pipeline is null or jsonb_typeof(pipeline)='object'),
 issued_form jsonb check (issued_form is null or jsonb_typeof(issued_form)='object'),
 version integer not null default 1 check (version > 0),
 cursor integer not null default 0 check (cursor >= 0),
 paused boolean not null default false,
 notes jsonb not null default '[]'::jsonb check (jsonb_typeof(notes)='array'),
 created_at timestamptz not null default now(),
 primary key (project_id,id),
 foreign key (project_id,source_id) references public.sa_sources(project_id,id),
 check ((source_status='ready')=(source_id is not null or pipeline_kind='graph_change')),
 check (pipeline_kind<>'graph_change' or (source_id is null and source_status='ready')),
 check ((source_status='failed')=(source_error is not null))
);
create table if not exists public.sa_run_submissions (
 project_id text not null, run_id text not null,
 job_index integer not null check (job_index>=0),
 run_version integer not null check (run_version>0),
 submission_hash text not null check (submission_hash ~ '^[a-f0-9]{64}$'),
 issued_form jsonb,
 form_hash text check (form_hash is null or form_hash ~ '^[a-f0-9]{64}$'),
 audit jsonb not null default '[]'::jsonb check (jsonb_typeof(audit)='array'),
 result jsonb not null check (jsonb_typeof(result)='object'),
 created_at timestamptz not null default now(),
 primary key (project_id,run_id,run_version),
 foreign key (project_id,run_id) references public.sa_runs(project_id,id) on delete cascade
);

create or replace function public.sa_version_immutable() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin raise exception 'NODE_VERSION_IMMUTABLE' using errcode='23514'; end $$;
drop trigger if exists sa_node_versions_immutable on public.sa_node_versions;
create trigger sa_node_versions_immutable before update on public.sa_node_versions
 for each row execute function public.sa_version_immutable();

-- Owner comes exclusively from the authenticated Story Atom server, not a widget argument.
create or replace function public.sa_owned_project(p_owner text,p_project text) returns public.sa_projects
language plpgsql security invoker set search_path = '' as $$
declare project public.sa_projects;
begin
 select * into project from public.sa_projects where id=p_project and owner_user_id=p_owner;
 if not found then raise exception 'PROJECT_NOT_FOUND' using errcode='42501'; end if;
 return project;
end $$;
create or replace function public.sa_assert_project_owner(p_owner text,p_project text) returns jsonb
language sql stable security invoker set search_path = '' as $$
 select to_jsonb(public.sa_owned_project(p_owner,p_project))
$$;
create or replace function public.sa_create_user(p_user text,p_auth_subject uuid) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare result public.sa_users;
begin
 insert into public.sa_users(id,auth_subject) values(p_user,p_auth_subject)
 on conflict (auth_subject) do nothing;
 select * into result from public.sa_users where auth_subject=p_auth_subject;
 return to_jsonb(result);
end $$;
create or replace function public.sa_create_project(p_owner text,p_project text,p_title text) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare result public.sa_projects;
begin
 insert into public.sa_projects(id,owner_user_id,title) values(p_project,p_owner,p_title)
 on conflict (id) do nothing;
 if not found then raise exception 'PROJECT_ALREADY_EXISTS' using errcode='23505'; end if;
 result:=public.sa_owned_project(p_owner,p_project);
 return to_jsonb(result);
end $$;
create or replace function public.sa_user_for_subject(p_auth_subject uuid) returns jsonb
language sql stable security invoker set search_path = '' as $$
 select to_jsonb(u) from public.sa_users u where auth_subject=p_auth_subject
$$;
create or replace function public.sa_list_projects(p_owner text) returns jsonb
language sql stable security invoker set search_path = '' as $$
 select coalesce(jsonb_agg(to_jsonb(p) order by p.created_at,p.id),'[]'::jsonb) from public.sa_projects p where p.owner_user_id=p_owner
$$;
create or replace function public.sa_list_runs(p_owner text,p_project text) returns jsonb
language plpgsql stable security invoker set search_path = '' as $$
begin
 perform public.sa_owned_project(p_owner,p_project);
 return (select coalesce(jsonb_agg(jsonb_build_object('id',r.id,'name',r.name,'source_id',r.source_id,'source_status',r.source_status,
  'cursor',r.cursor,'version',r.version,'paused',r.paused,'pipeline_kind',r.pipeline_kind,'created_at',r.created_at) order by r.created_at,r.id),'[]'::jsonb)
  from public.sa_runs r where r.project_id=p_project);
end $$;
create or replace function public.sa_read_source(p_owner text,p_project text,p_source text) returns jsonb
language plpgsql stable security invoker set search_path = '' as $$
declare result public.sa_sources;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into result from public.sa_sources where project_id=p_project and id=p_source;
 if not found then raise exception 'SOURCE_NOT_FOUND' using errcode='P0002'; end if;
 return to_jsonb(result);
end $$;
create or replace function public.sa_read_flags(p_owner text,p_project text) returns jsonb
language plpgsql stable security invoker set search_path = '' as $$
begin
 perform public.sa_owned_project(p_owner,p_project);
 return (select coalesce(jsonb_agg(to_jsonb(f) order by case when f.source='user' then 0 else 1 end,f.created_at,f.id),'[]'::jsonb)
  from public.sa_flags f where f.project_id=p_project and f.status='open');
end $$;
create or replace function public.sa_create_workspace(p_owner text,p_project text,p_workspace text,p_name text,p_output text,p_time_points jsonb) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare point record;
begin
 perform public.sa_owned_project(p_owner,p_project);
 insert into public.sa_workspaces(project_id,id,name,output) values(p_project,p_workspace,p_name,p_output);
 for point in select value,ordinality from jsonb_array_elements_text(p_time_points) with ordinality loop
  insert into public.sa_workspace_time_points(project_id,workspace_id,ordinal,time_point_id) values(p_project,p_workspace,point.ordinality-1,point.value);
 end loop;
 return jsonb_build_object('project_id',p_project,'workspace_id',p_workspace);
end $$;
create or replace function public.sa_open_run(p_owner text,p_project text,p_run text,p_name text,p_pipeline_kind text default 'initial_source') returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare result public.sa_runs;
begin
 perform public.sa_owned_project(p_owner,p_project);
 insert into public.sa_runs(project_id,id,name,pipeline_kind) values(p_project,p_run,p_name,p_pipeline_kind) on conflict do nothing;
 if not found then raise exception 'RUN_ALREADY_EXISTS' using errcode='23505'; end if;
 select * into result from public.sa_runs where project_id=p_project and id=p_run;
 return to_jsonb(result);
end $$;
create or replace function public.sa_validate_pipeline(p_project text,p_kind text,p_pipeline jsonb) returns void
language plpgsql stable security invoker set search_path = '' as $$
declare job jsonb; reference text;
begin
 if jsonb_typeof(p_pipeline) is distinct from 'object' or p_pipeline->>'kind' is distinct from p_kind or jsonb_typeof(p_pipeline->'jobs') is distinct from 'array'
  then raise exception 'INVALID_PIPELINE' using errcode='23514'; end if;
 for job in select value from jsonb_array_elements(p_pipeline->'jobs') loop
  if job->>'stage' is null or job->>'stage' not in ('extract','cleanup','development','validation','living','rehydrate','graph_change','completion_validation') or jsonb_typeof(job->'time_points') is distinct from 'array'
   then raise exception 'INVALID_PIPELINE_JOB' using errcode='23514'; end if;
  for reference in select jsonb_array_elements_text(job->'time_points') loop
   if not exists(select 1 from public.sa_time_points where project_id=p_project and id=reference) then raise exception 'UNKNOWN_PIPELINE_TIME_POINT' using errcode='23503'; end if;
  end loop;
 end loop;
end $$;
create or replace function public.sa_open_form_run(p_owner text,p_project text,p_run text,p_name text,p_pipeline jsonb) returns jsonb
language plpgsql security invoker set search_path = '' as $$
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for share;
 perform public.sa_validate_pipeline(p_project,'graph_change',p_pipeline);
 insert into public.sa_runs(project_id,id,name,pipeline_kind,source_status,pipeline)
  values(p_project,p_run,p_name,'graph_change','ready',p_pipeline) on conflict do nothing;
 if not found then raise exception 'RUN_ALREADY_EXISTS' using errcode='23505'; end if;
 return public.sa_read_run(p_owner,p_project,p_run);
end $$;
create or replace function public.sa_read_run(p_owner text,p_project text,p_run text) returns jsonb
language plpgsql stable security invoker set search_path = '' as $$
declare result public.sa_runs;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into result from public.sa_runs where project_id=p_project and id=p_run;
 if not found then raise exception 'RUN_NOT_FOUND' using errcode='P0002'; end if;
 return to_jsonb(result)||jsonb_build_object('source',
  (select to_jsonb(s) from public.sa_sources s where s.project_id=p_project and s.id=result.source_id),
  'time_points',(select coalesce(jsonb_agg(to_jsonb(t) order by t.timeline_order,t.id),'[]'::jsonb)
  from public.sa_time_points t where t.project_id=p_project));
end $$;
create or replace function public.sa_read_graph(p_owner text,p_project text) returns jsonb
language plpgsql stable security invoker set search_path = '' as $$
declare project public.sa_projects;
begin
 project:=public.sa_owned_project(p_owner,p_project);
 return jsonb_build_object('revision',project.graph_revision,'nodes',
  (select coalesce(jsonb_agg(jsonb_build_object('id',n.id,'kind',n.kind,'version',v.version,
   'fields',v.fields,'born_from_pending',v.born_from_pending,
   'born_from',(select coalesce(jsonb_agg(coalesce(e.parent_node_id,e.parent_time_point_id) order by coalesce(e.parent_node_id,e.parent_time_point_id)),'[]'::jsonb)
    from public.sa_edges e where e.project_id=n.project_id and e.child_id=n.id and e.child_version=v.version and e.relation='born_from'),
   'time_points',(select coalesce(jsonb_agg(e.parent_time_point_id order by e.parent_time_point_id),'[]'::jsonb)
    from public.sa_edges e where e.project_id=n.project_id and e.child_id=n.id and e.child_version=v.version and e.relation='time_point'),
   'relations',(select coalesce(jsonb_agg(jsonb_strip_nulls(jsonb_build_object('relation',e.relation,'target_id',e.parent_node_id,'position',e.position,
    'time_points',(select coalesce(jsonb_agg(et.time_point_id order by et.time_point_id),'[]'::jsonb) from public.sa_edge_time_points et
     where (et.project_id,et.child_id,et.child_version,et.edge_ordinal)=(e.project_id,e.child_id,e.child_version,e.edge_ordinal)))) order by e.edge_ordinal),'[]'::jsonb)
    from public.sa_edges e where e.project_id=n.project_id and e.child_id=n.id and e.child_version=v.version and e.relation not in ('born_from','time_point'))) order by n.id),'[]'::jsonb)
   from public.sa_nodes n join public.sa_node_versions v on (v.project_id,v.node_id,v.version)=(n.project_id,n.id,n.current_version) where n.project_id=p_project and not v.removed),
  'time_points',(select coalesce(jsonb_agg(to_jsonb(t) order by t.timeline_order,t.id),'[]'::jsonb) from public.sa_time_points t where t.project_id=p_project));
end $$;

create or replace function public.sa_raise_storage_flag(p_owner text,p_project text,p_flag jsonb) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare result public.sa_flags;
begin
 perform public.sa_owned_project(p_owner,p_project);
 insert into public.sa_flags(project_id,id,source,kind,target,message)
 values(p_project,p_flag->>'id',p_flag->>'source',p_flag->>'kind',p_flag->>'target',p_flag->>'message')
 on conflict (project_id,id) do nothing;
 select * into result from public.sa_flags where project_id=p_project and id=p_flag->>'id';
 return to_jsonb(result);
end $$;

-- Source and every time point commit before the run can become ready. Exceptions roll all back.
create or replace function public.sa_source_ready(p_owner text,p_project text,p_run text,p_source text,p_text text,p_hash text,p_time_points jsonb,p_pipeline jsonb default null,p_graph_revision bigint default null) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare run public.sa_runs; point jsonb;
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for update;
 select * into run from public.sa_runs where project_id=p_project and id=p_run for update;
 if not found then raise exception 'RUN_NOT_FOUND' using errcode='P0002'; end if;
 if run.source_status='ready' then
  if run.source_id=p_source and exists(select 1 from public.sa_sources where project_id=p_project and id=p_source and content_hash=p_hash and text=p_text)
   then return public.sa_read_run(p_owner,p_project,p_run); end if;
  raise exception 'SOURCE_REQUEST_CONFLICT' using errcode='23514';
 end if;
 if run.source_status<>'preparing' then raise exception 'SOURCE_RUN_NOT_PREPARING' using errcode='23514'; end if;
 if p_graph_revision is not null and not exists(select 1 from public.sa_projects where id=p_project and graph_revision=p_graph_revision)
  then return jsonb_build_object('revalidate',true); end if;
 if jsonb_typeof(p_time_points)<>'array' or jsonb_array_length(p_time_points)=0 then raise exception 'EMPTY_TIME_POINTS' using errcode='23514'; end if;
 insert into public.sa_sources(project_id,id,text,content_hash) values(p_project,p_source,p_text,p_hash);
 for point in select value from jsonb_array_elements(p_time_points) loop
  insert into public.sa_time_points(project_id,id,source_id,source_ordinal,timeline_order,text,source_span)
   values(p_project,point->>'id',p_source,(point->>'source_ordinal')::integer,(point->>'timeline_order')::bigint,point->>'text',point->'source_span');
 end loop;
 if p_pipeline is not null then perform public.sa_validate_pipeline(p_project,run.pipeline_kind,p_pipeline); end if;
 update public.sa_runs set source_id=p_source,source_status='ready',pipeline=p_pipeline,version=version+1 where project_id=p_project and id=p_run;
 update public.sa_projects set graph_revision=graph_revision+1 where id=p_project;
 return public.sa_read_run(p_owner,p_project,p_run);
end $$;

-- The first server-issued template for a version is durable. Repeated next returns that template.
create or replace function public.sa_issue_form(p_owner text,p_project text,p_run text,p_run_version integer,p_job integer,p_form jsonb) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare run public.sa_runs;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into run from public.sa_runs where project_id=p_project and id=p_run for update;
 if not found then raise exception 'RUN_NOT_FOUND' using errcode='P0002'; end if;
 if run.source_status<>'ready' or run.paused then return jsonb_build_object('rejected','RUN_NOT_READY'); end if;
 if run.version<>p_run_version or run.cursor<>p_job then return jsonb_build_object('rejected','RUN_VERSION_CONFLICT'); end if;
 if run.issued_form is null then
  if jsonb_typeof(p_form) is distinct from 'object' then raise exception 'INVALID_FORM' using errcode='23514'; end if;
  update public.sa_runs set issued_form=p_form where project_id=p_project and id=p_run;
 end if;
 return public.sa_read_run(p_owner,p_project,p_run);
end $$;
create or replace function public.sa_read_submission(p_owner text,p_project text,p_run text,p_run_version integer) returns jsonb
language plpgsql stable security invoker set search_path = '' as $$
begin
 perform public.sa_owned_project(p_owner,p_project);
 return (select to_jsonb(s) from public.sa_run_submissions s where s.project_id=p_project and s.run_id=p_run and s.run_version=p_run_version);
end $$;
create or replace function public.sa_source_failed(p_owner text,p_project text,p_run text,p_code text,p_message text) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare run public.sa_runs;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into run from public.sa_runs where project_id=p_project and id=p_run for update;
 if not found then raise exception 'RUN_NOT_FOUND' using errcode='P0002'; end if;
 if run.source_status='ready' then raise exception 'SOURCE_ALREADY_READY' using errcode='23514'; end if;
 if run.source_status='preparing' then
  update public.sa_runs set source_status='failed',source_error=jsonb_build_object('code',p_code,'message',p_message),version=version+1 where project_id=p_project and id=p_run;
  perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object('id','flag_source_failure_'||p_run,'source','system','kind','source_failure','target',p_run,'message',p_message));
 end if;
 return public.sa_read_run(p_owner,p_project,p_run);
end $$;

-- Trusted video-template context: source is verbatim; workspace ordinal, not core timeline, orders it.
create or replace function public.sa_workspace_media_context(p_owner text,p_project text,p_workspace text) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare genres integer; genre jsonb; problem text;
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for share;
 if not exists(select 1 from public.sa_workspaces where project_id=p_project and id=p_workspace and deleted_at is null) then
  raise exception 'WORKSPACE_NOT_FOUND' using errcode='P0002';
 end if;
 select count(*) into genres from public.sa_nodes n join public.sa_node_versions v on (v.project_id,v.node_id,v.version)=(n.project_id,n.id,n.current_version)
  where n.project_id=p_project and n.kind='genre' and not v.removed;
 if genres=1 then
  select jsonb_build_object('name',v.fields->>'name','description',v.fields->>'description') into genre
   from public.sa_nodes n join public.sa_node_versions v on (v.project_id,v.node_id,v.version)=(n.project_id,n.id,n.current_version)
   where n.project_id=p_project and n.kind='genre' and not v.removed;
  if nullif(btrim(genre->>'name'),'') is null or nullif(btrim(genre->>'description'),'') is null then problem:='GENRE_FIELDS_MISSING'; end if;
 else problem:=case when genres=0 then 'GENRE_MISSING' else 'MULTIPLE_GENRES' end;
 end if;
 if problem is not null then
  perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object('id','flag_workspace_genre_'||p_workspace,'source','system','kind','genre_context','target',p_workspace,'message',problem));
  return jsonb_build_object('rejected',problem);
 end if;
 return jsonb_build_object('project_id',p_project,'workspace_id',p_workspace,'genre',genre,'time_points',
  (select coalesce(jsonb_agg(jsonb_build_object('id',t.id,'source_text',t.text) order by w.ordinal),'[]'::jsonb)
   from public.sa_workspace_time_points w join public.sa_time_points t on (t.project_id,t.id)=(w.project_id,w.time_point_id)
   where w.project_id=p_project and w.workspace_id=p_workspace));
end $$;

-- p_nodes is built by storage.mjs after shared-registry validation. Never expose this RPC to widgets.
-- Project revision binds that validation snapshot to this transaction; node versions decide conflicts.
create or replace function public.sa_commit_form(p_owner text,p_project text,p_run text,p_job integer,p_hash text,
 p_run_version integer,p_graph_revision bigint,p_nodes jsonb,p_flags jsonb,p_advance boolean default true,p_removals jsonb default '[]'::jsonb,p_form_hash text default null,p_audit jsonb default '[]'::jsonb) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare project public.sa_projects; run public.sa_runs; receipt public.sa_run_submissions;
 node jsonb; parent text; existing public.sa_nodes; next_version integer; result jsonb; flag jsonb; link jsonb; edge_index integer; accepted_form jsonb;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into project from public.sa_projects where id=p_project for update;
 select * into run from public.sa_runs where project_id=p_project and id=p_run for update;
 if not found then raise exception 'RUN_NOT_FOUND' using errcode='P0002'; end if;
 select * into receipt from public.sa_run_submissions where project_id=p_project and run_id=p_run and run_version=p_run_version;
 if found then
  if receipt.submission_hash=p_hash then return receipt.result; end if;
  perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object('id','flag_submission_conflict_'||p_run||'_'||p_run_version,'source','system','kind','submission_conflict','target',p_run,'message','A different form was already accepted for this run version.'));
  return jsonb_build_object('rejected','SUBMISSION_CONFLICT');
 end if;
 if run.source_status<>'ready' or run.paused then return jsonb_build_object('rejected','RUN_NOT_READY'); end if;
 if run.cursor<>p_job or run.version<>p_run_version then
  perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object('id','flag_run_conflict_'||p_run||'_'||p_job,'source','system','kind','run_conflict','target',p_run,'message','The run advanced before this form was accepted.'));
  return jsonb_build_object('rejected','RUN_VERSION_CONFLICT');
 end if;
 if jsonb_typeof(p_nodes)<>'array' or jsonb_typeof(p_flags)<>'array' then raise exception 'INVALID_COMMIT_SHAPE' using errcode='23514'; end if;
 if jsonb_typeof(p_removals) is distinct from 'array' then raise exception 'INVALID_REMOVALS' using errcode='23514'; end if;
 if jsonb_typeof(p_audit) is distinct from 'array' then raise exception 'INVALID_AUDIT' using errcode='23514'; end if;
 if (select count(*) from jsonb_array_elements(p_nodes))<>(select count(distinct value->>'id') from jsonb_array_elements(p_nodes)) then raise exception 'DUPLICATE_NODE' using errcode='23514'; end if;
 if (select count(*) from jsonb_array_elements(p_nodes||p_removals))<>(select count(distinct value->>'id') from jsonb_array_elements(p_nodes||p_removals)) then raise exception 'DUPLICATE_NODE' using errcode='23514'; end if;
 for node in select value from jsonb_array_elements(p_removals) loop
  select * into existing from public.sa_nodes where project_id=p_project and id=node->>'id';
  if existing.id is null or existing.current_version<>(node->>'expected_version')::integer then
   perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object('id','flag_node_conflict_'||p_run||'_'||p_run_version||'_'||(node->>'id'),'source','system','kind','node_version_conflict','target',node->>'id','message','Another graph write was accepted first. Reload the node and fill a new form.'));
   return jsonb_build_object('rejected','NODE_VERSION_CONFLICT','node',node->>'id','current_version',coalesce(existing.current_version,0));
  end if;
 end loop;
 for node in select value from jsonb_array_elements(p_nodes) loop
  select * into existing from public.sa_nodes where project_id=p_project and id=node->>'id';
  if coalesce(existing.current_version,0)<>(node->>'expected_version')::integer then
   perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object('id','flag_node_conflict_'||p_run||'_'||p_run_version||'_'||(node->>'id'),'source','system','kind','node_version_conflict','target',node->>'id','message','Another graph write was accepted first. Reload the node and fill a new form.'));
   return jsonb_build_object('rejected','NODE_VERSION_CONFLICT','node',node->>'id','current_version',coalesce(existing.current_version,0));
  end if;
  if existing.id is not null and existing.kind<>node->>'kind' then raise exception 'NODE_KIND_IMMUTABLE' using errcode='23514'; end if;
 end loop;
 if project.graph_revision<>p_graph_revision then return jsonb_build_object('revalidate',true); end if;
 -- Removal is a new immutable version, never loss of history. Every changed survivor is separately CAS-checked.
 for node in select value from jsonb_array_elements(p_removals) loop
  next_version:=(node->>'expected_version')::integer+1;
  insert into public.sa_node_versions(project_id,node_id,version,fields,born_from_pending,removed)
   select project_id,node_id,next_version,fields,born_from_pending,true from public.sa_node_versions
   where project_id=p_project and node_id=node->>'id' and version=next_version-1;
  update public.sa_nodes set current_version=next_version where project_id=p_project and id=node->>'id';
 end loop;
 -- Create all headers before edges so a batch can refer to another node in that same batch.
 for node in select value from jsonb_array_elements(p_nodes) loop
  next_version:=(node->>'expected_version')::integer+1;
  insert into public.sa_nodes(project_id,id,kind,current_version) values(p_project,node->>'id',node->>'kind',next_version)
   on conflict (project_id,id) do update set current_version=excluded.current_version;
  insert into public.sa_node_versions(project_id,node_id,version,fields,born_from_pending)
   values(p_project,node->>'id',next_version,node->'fields',(node->>'born_from_pending')::boolean);
 end loop;
 for node in select value from jsonb_array_elements(p_nodes) loop
  next_version:=(node->>'expected_version')::integer+1;
  edge_index:=0;
  for parent in select jsonb_array_elements_text(node->'born_from') loop
   insert into public.sa_edges(project_id,child_id,child_version,edge_ordinal,relation,parent_node_id,parent_time_point_id)
    values(p_project,node->>'id',next_version,edge_index,'born_from',case when parent like 'time_point_%' then null else parent end,case when parent like 'time_point_%' then parent else null end);
   edge_index:=edge_index+1;
  end loop;
  for parent in select jsonb_array_elements_text(node->'time_points') loop
   insert into public.sa_edges(project_id,child_id,child_version,edge_ordinal,relation,parent_time_point_id)
    values(p_project,node->>'id',next_version,edge_index,'time_point',parent);
   edge_index:=edge_index+1;
  end loop;
  for link in select value from jsonb_array_elements(coalesce(node->'relations','[]'::jsonb)) loop
   if link->>'relation' in ('born_from','time_point') then raise exception 'INVALID_SEMANTIC_RELATION' using errcode='23514'; end if;
   insert into public.sa_edges(project_id,child_id,child_version,edge_ordinal,relation,parent_node_id,position)
    values(p_project,node->>'id',next_version,edge_index,link->>'relation',link->>'target_id',link->>'position');
   for parent in select jsonb_array_elements_text(link->'time_points') loop
    insert into public.sa_edge_time_points(project_id,child_id,child_version,edge_ordinal,time_point_id)
     values(p_project,node->>'id',next_version,edge_index,parent);
   end loop;
   edge_index:=edge_index+1;
  end loop;
 end loop;
 if exists(select 1 from public.sa_edges e
  join public.sa_nodes child on (child.project_id,child.id,child.current_version)=(e.project_id,e.child_id,e.child_version)
  join public.sa_node_versions cv on (cv.project_id,cv.node_id,cv.version)=(child.project_id,child.id,child.current_version)
  join public.sa_nodes parent on (parent.project_id,parent.id)=(e.project_id,e.parent_node_id)
  join public.sa_node_versions pv on (pv.project_id,pv.node_id,pv.version)=(parent.project_id,parent.id,parent.current_version)
  where e.project_id=p_project and not cv.removed and pv.removed)
  then raise exception 'DANGLING_ACTIVE_REFERENCE' using errcode='23514'; end if;
 for flag in select value from jsonb_array_elements(p_flags) loop
  perform public.sa_raise_storage_flag(p_owner,p_project,flag);
 end loop;
 accepted_form:=run.issued_form;
 update public.sa_runs set cursor=cursor+case when p_advance then 1 else 0 end,version=version+1,issued_form=null where project_id=p_project and id=p_run returning * into run;
 update public.sa_projects set graph_revision=graph_revision+1 where id=p_project returning * into project;
 result:=jsonb_build_object('accepted',true,'run_id',p_run,'cursor',run.cursor,'run_version',run.version,'graph_revision',project.graph_revision);
 insert into public.sa_run_submissions(project_id,run_id,job_index,run_version,submission_hash,issued_form,form_hash,audit,result)
  values(p_project,p_run,p_job,p_run_version,p_hash,accepted_form,p_form_hash,p_audit,result);
 return result;
end $$;

-- Every table is private to the server: RLS enabled and no browser grants/policies.
do $$ declare object record; begin
 for object in select tablename from pg_tables where schemaname='public' and tablename in
  ('sa_users','sa_projects','sa_sources','sa_time_points','sa_nodes','sa_node_versions','sa_edges','sa_edge_time_points','sa_workspaces','sa_workspace_time_points','sa_flags','sa_runs','sa_run_submissions') loop
  execute format('alter table public.%I enable row level security',object.tablename);
  execute format('revoke all on table public.%I from public, anon, authenticated',object.tablename);
  execute format('grant select, insert, update, delete on table public.%I to service_role',object.tablename);
 end loop;
 for object in select p.oid::regprocedure as signature from pg_proc p join pg_namespace n on n.oid=p.pronamespace
  where n.nspname='public' and p.proname in ('sa_canonical_id','sa_version_immutable','sa_owned_project','sa_assert_project_owner','sa_create_user','sa_user_for_subject','sa_create_project','sa_list_projects','sa_list_runs','sa_read_source','sa_read_flags','sa_create_workspace','sa_workspace_media_context','sa_open_run','sa_validate_pipeline','sa_open_form_run','sa_read_run','sa_read_graph','sa_raise_storage_flag','sa_source_ready','sa_source_failed','sa_issue_form','sa_read_submission','sa_commit_form') loop
  execute format('revoke all on function %s from public, anon, authenticated',object.signature);
  execute format('grant execute on function %s to service_role',object.signature);
 end loop;
end $$;
commit;
