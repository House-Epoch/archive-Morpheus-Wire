-- 01 sections 1/4/5; 03 sections 4/5; 10 WORKSPACES/SEAMS and slot 7.
-- Workspace pointers are separate from immutable core story/source/media truth.
begin;
alter table public.sa_workspaces add column if not exists version integer not null default 1 check (version>0);
alter table public.sa_runs add column if not exists workspace_id text;
do $$ begin
 if not exists(select 1 from pg_constraint where conrelid='public.sa_runs'::regclass and conname='sa_runs_workspace') then
  alter table public.sa_runs add constraint sa_runs_workspace foreign key(project_id,workspace_id) references public.sa_workspaces(project_id,id);
 end if;
end $$;
create table if not exists public.sa_workspace_forms (
 project_id text not null references public.sa_projects(id),
 id text not null check(public.sa_canonical_id(id) and left(id,15)='form_workspace_'),
 workspace_id text,
 expected_version integer not null check(expected_version>=0),
 form jsonb not null check(jsonb_typeof(form)='object'),
 submitted_hash text check(submitted_hash ~ '^[a-f0-9]{64}$'),
 result jsonb check(result is null or jsonb_typeof(result)='object'),
 created_at timestamptz not null default now(),
 primary key(project_id,id),
 foreign key(project_id,workspace_id) references public.sa_workspaces(project_id,id),
 check((submitted_hash is null)=(result is null))
);
create table if not exists public.sa_project_default_style (
 project_id text primary key references public.sa_projects(id),
 media_style text not null,
 style_ref jsonb not null check(jsonb_typeof(style_ref)='array'),
 foreign key(project_id,media_style) references public.sa_nodes(project_id,id)
);
create table if not exists public.sa_project_style_usage (
 project_id text not null,
 form_id text not null,
 media_style text not null,
 style_ref jsonb not null check(jsonb_typeof(style_ref)='array'),
 created_at timestamptz not null default now(),
 primary key(project_id,form_id),
 foreign key(project_id,form_id) references public.sa_workspace_forms(project_id,id),
 foreign key(project_id,media_style) references public.sa_nodes(project_id,id)
);

create or replace function public.sa_read_workspace(p_owner text,p_project text,p_workspace text) returns jsonb
language plpgsql stable security invoker set search_path='' as $$
declare workspace public.sa_workspaces;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into workspace from public.sa_workspaces where project_id=p_project and id=p_workspace and deleted_at is null;
 if not found then raise exception 'WORKSPACE_NOT_FOUND' using errcode='P0002'; end if;
 return to_jsonb(workspace)||jsonb_build_object('time_points',(select coalesce(jsonb_agg(t.time_point_id order by t.ordinal),'[]'::jsonb)
  from public.sa_workspace_time_points t where t.project_id=p_project and t.workspace_id=p_workspace));
end $$;
create or replace function public.sa_list_workspaces(p_owner text,p_project text) returns jsonb
language plpgsql stable security invoker set search_path='' as $$
begin
 perform public.sa_owned_project(p_owner,p_project);
 return (select coalesce(jsonb_agg(public.sa_read_workspace(p_owner,p_project,w.id) order by w.id),'[]'::jsonb)
  from public.sa_workspaces w where w.project_id=p_project and w.deleted_at is null);
end $$;
create or replace function public.sa_read_style_library(p_owner text,p_project text) returns jsonb
language plpgsql stable security invoker set search_path='' as $$
begin
 perform public.sa_owned_project(p_owner,p_project);
 return jsonb_build_object('default_style',(select to_jsonb(d) from public.sa_project_default_style d where d.project_id=p_project),
  'styles',(select coalesce(jsonb_agg(jsonb_build_object('media_style',u.media_style,'style_ref',u.style_ref) order by u.created_at,u.form_id),'[]'::jsonb)
  from (select distinct on(media_style,style_ref) * from public.sa_project_style_usage where project_id=p_project order by media_style,style_ref,created_at,form_id) u));
end $$;
create or replace function public.sa_read_workspace_form(p_owner text,p_project text,p_form text) returns jsonb
language plpgsql stable security invoker set search_path='' as $$
declare result public.sa_workspace_forms;
begin
 perform public.sa_owned_project(p_owner,p_project);
 select * into result from public.sa_workspace_forms where project_id=p_project and id=p_form;
 if not found then raise exception 'WORKSPACE_FORM_NOT_FOUND' using errcode='P0002'; end if;
 return to_jsonb(result);
end $$;
create or replace function public.sa_issue_workspace_form(p_owner text,p_project text,p_form jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare workspace public.sa_workspaces; expected integer:=(p_form->>'expected_version')::integer;
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for update;
 if p_form->>'workspace_id' is not null then
  select * into workspace from public.sa_workspaces where project_id=p_project and id=p_form->>'workspace_id' and deleted_at is null;
  if not found then raise exception 'WORKSPACE_NOT_FOUND' using errcode='P0002'; end if;
  if workspace.version<>expected then raise exception 'WORKSPACE_VERSION_CONFLICT' using errcode='23514'; end if;
 elsif expected<>0 then raise exception 'INVALID_WORKSPACE_VERSION' using errcode='23514'; end if;
 insert into public.sa_workspace_forms(project_id,id,workspace_id,expected_version,form)
  values(p_project,p_form->>'form_id',p_form->>'workspace_id',expected,p_form) on conflict do nothing;
 if not found then raise exception 'WORKSPACE_FORM_ALREADY_EXISTS' using errcode='23505'; end if;
 return public.sa_read_workspace_form(p_owner,p_project,p_form->>'form_id');
end $$;
create or replace function public.sa_reject_workspace_form(p_owner text,p_project text,p_form text,p_code text,p_target text) returns jsonb
language plpgsql security invoker set search_path='' as $$
begin
 perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object('id','flag_workspace_'||p_form||'_'||lower(p_code),
  'source','system','kind','workspace_failure','target',coalesce(p_target,p_project),'message',p_code));
 return jsonb_build_object('rejected',p_code);
end $$;

create or replace function public.sa_commit_workspace_form(p_owner text,p_project text,p_form text,p_hash text,p_change jsonb,p_flags jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare receipt public.sa_workspace_forms; workspace public.sa_workspaces; selected_style text:=p_change->>'media_style';
 style_references jsonb:=coalesce(p_change->'style_ref','[]'::jsonb); target text:=p_change->>'workspace_id'; point record; media text; flag jsonb; commit_result jsonb;
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for update;
 select * into receipt from public.sa_workspace_forms where project_id=p_project and id=p_form for update;
 if not found then raise exception 'WORKSPACE_FORM_NOT_FOUND' using errcode='P0002'; end if;
 if receipt.result is not null then
  if receipt.submitted_hash=p_hash then return receipt.result||jsonb_build_object('replayed',true); end if;
  return public.sa_reject_workspace_form(p_owner,p_project,p_form,'SUBMISSION_CONFLICT',target);
 end if;
 if (p_change->>'expected_version')::integer<>receipt.expected_version or (receipt.workspace_id is not null and target<>receipt.workspace_id)
  then return public.sa_reject_workspace_form(p_owner,p_project,p_form,'WORKSPACE_FORM_CONFLICT',target); end if;
 select * into workspace from public.sa_workspaces where project_id=p_project and id=target for update;
 if receipt.expected_version=0 then
  if found then return public.sa_reject_workspace_form(p_owner,p_project,p_form,'WORKSPACE_ALREADY_EXISTS',target); end if;
  if coalesce((p_change->>'remove')::boolean,false) then return public.sa_reject_workspace_form(p_owner,p_project,p_form,'WORKSPACE_NOT_FOUND',target); end if;
 elsif not found or workspace.deleted_at is not null then
  return public.sa_reject_workspace_form(p_owner,p_project,p_form,'WORKSPACE_NOT_FOUND',target);
 elsif workspace.version<>receipt.expected_version then
  return public.sa_reject_workspace_form(p_owner,p_project,p_form,'WORKSPACE_VERSION_CONFLICT',target);
 end if;
 if coalesce((p_change->>'remove')::boolean,false) then
  update public.sa_workspaces set deleted_at=now(),version=version+1 where project_id=p_project and id=target;
  delete from public.sa_workspace_time_points where project_id=p_project and workspace_id=target;
  commit_result:=jsonb_build_object('accepted',true,'workspace_id',target,'deleted',true);
 else
  if jsonb_typeof(p_change->'time_points') is distinct from 'array' or jsonb_array_length(p_change->'time_points')=0
   then return public.sa_reject_workspace_form(p_owner,p_project,p_form,'INVALID_WORKSPACE_MOMENTS',target); end if;
  for point in select value from jsonb_array_elements_text(p_change->'time_points') loop
   if not exists(select 1 from public.sa_time_points where project_id=p_project and id=point.value)
    then return public.sa_reject_workspace_form(p_owner,p_project,p_form,'UNKNOWN_WORKSPACE_MOMENT',target); end if;
  end loop;
  if selected_style is not null and not exists(select 1 from public.sa_nodes n join public.sa_node_versions v
   on(v.project_id,v.node_id,v.version)=(n.project_id,n.id,n.current_version)
   where n.project_id=p_project and n.id=selected_style and n.kind='media_style' and not v.removed)
   then return public.sa_reject_workspace_form(p_owner,p_project,p_form,'INVALID_MEDIA_STYLE',target); end if;
  if selected_style is null and jsonb_array_length(style_references)>0 then return public.sa_reject_workspace_form(p_owner,p_project,p_form,'STYLE_REFERENCE_WITHOUT_STYLE',target); end if;
  for media in select jsonb_array_elements_text(style_references) loop
   -- The core-media owner provides this shared ownership check; no URL or second media store.
   perform public.sa_assert_core_media(p_owner,p_project,media);
  end loop;
  if receipt.expected_version=0 then
   insert into public.sa_workspaces(project_id,id,name,output,media_style,style_ref)
    values(p_project,target,p_change->>'name',p_change->>'output',selected_style,style_references);
  else
   update public.sa_workspaces set name=p_change->>'name',output=p_change->>'output',media_style=selected_style,style_ref=style_references,version=version+1
    where project_id=p_project and id=target;
  end if;
  delete from public.sa_workspace_time_points where project_id=p_project and workspace_id=target;
  for point in select value,ordinality from jsonb_array_elements_text(p_change->'time_points') with ordinality loop
   insert into public.sa_workspace_time_points(project_id,workspace_id,ordinal,time_point_id) values(p_project,target,point.ordinality-1,point.value);
  end loop;
  if selected_style is not null then
   insert into public.sa_project_style_usage(project_id,form_id,media_style,style_ref) values(p_project,p_form,selected_style,style_references);
   if jsonb_array_length(style_references)>0 then
    insert into public.sa_project_default_style(project_id,media_style,style_ref) values(p_project,selected_style,style_references) on conflict(project_id) do nothing;
   end if;
  end if;
  for flag in select value from jsonb_array_elements(p_flags) loop perform public.sa_raise_storage_flag(p_owner,p_project,flag); end loop;
  commit_result:=jsonb_build_object('accepted',true,'workspace',public.sa_read_workspace(p_owner,p_project,target));
 end if;
 update public.sa_workspace_forms set submitted_hash=p_hash,result=commit_result where project_id=p_project and id=p_form;
 return commit_result;
end $$;

-- Capture the explicit workspace before any background loading; no user-global/chat-global selector.
create or replace function public.sa_open_workspace_run(p_owner text,p_project text,p_run text,p_name text,p_pipeline_kind text,p_workspace text default null) returns jsonb
language plpgsql security invoker set search_path='' as $$
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for update;
 if p_workspace is not null then perform public.sa_read_workspace(p_owner,p_project,p_workspace); end if;
 perform public.sa_open_run(p_owner,p_project,p_run,p_name,p_pipeline_kind);
 update public.sa_runs set workspace_id=p_workspace where project_id=p_project and id=p_run;
 return public.sa_read_run(p_owner,p_project,p_run);
end $$;

-- Replaces only the source-ready transaction; source segmentation/pipeline planning remain code-owned.
create or replace function public.sa_source_ready(p_owner text,p_project text,p_run text,p_source text,p_text text,p_hash text,p_time_points jsonb,p_pipeline jsonb default null,p_graph_revision bigint default null) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare run public.sa_runs; point jsonb; next_ordinal integer;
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
 if run.workspace_id is not null then
  if exists(select 1 from public.sa_workspaces where project_id=p_project and id=run.workspace_id and deleted_at is null) then
   select coalesce(max(ordinal),-1)+1 into next_ordinal from public.sa_workspace_time_points where project_id=p_project and workspace_id=run.workspace_id;
   for point in select value from jsonb_array_elements(p_time_points) loop
    insert into public.sa_workspace_time_points(project_id,workspace_id,ordinal,time_point_id) values(p_project,run.workspace_id,next_ordinal,point->>'id');
    next_ordinal:=next_ordinal+1;
   end loop;
   update public.sa_workspaces set version=version+1 where project_id=p_project and id=run.workspace_id;
  else
   perform public.sa_raise_storage_flag(p_owner,p_project,jsonb_build_object('id','flag_source_workspace_'||run.id,'source','system',
    'kind','workspace_deleted','target',run.workspace_id,'message','The source was stored in the core. Its selected workspace was deleted, so no workspace was changed.'));
  end if;
 end if;
 update public.sa_runs set source_id=p_source,source_status='ready',pipeline=p_pipeline,version=version+1 where project_id=p_project and id=p_run;
 update public.sa_projects set graph_revision=graph_revision+1 where id=p_project;
 return public.sa_read_run(p_owner,p_project,p_run);
end $$;

-- Keep the existing private creation seam consistent with the same core-default rule.
create or replace function public.sa_create_workspace(p_owner text,p_project text,p_workspace text,p_name text,p_output text,p_time_points jsonb) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare point record; selected public.sa_project_default_style;
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for update;
 select * into selected from public.sa_project_default_style where project_id=p_project;
 insert into public.sa_workspaces(project_id,id,name,output,media_style,style_ref)
  values(p_project,p_workspace,p_name,p_output,selected.media_style,coalesce(selected.style_ref,'[]'::jsonb));
 for point in select value,ordinality from jsonb_array_elements_text(p_time_points) with ordinality loop
  insert into public.sa_workspace_time_points(project_id,workspace_id,ordinal,time_point_id) values(p_project,p_workspace,point.ordinality-1,point.value);
 end loop;
 return public.sa_read_workspace(p_owner,p_project,p_workspace);
end $$;
create or replace function public.sa_read_workspace_generation_context(p_owner text,p_project text,p_workspace text) returns jsonb
language plpgsql security invoker set search_path='' as $$
declare base jsonb; workspace jsonb; graph jsonb;
begin
 perform public.sa_owned_project(p_owner,p_project);
 perform 1 from public.sa_projects where id=p_project for share;
 workspace:=public.sa_read_workspace(p_owner,p_project,p_workspace);
 base:=public.sa_workspace_media_context(p_owner,p_project,p_workspace);
 if base ? 'rejected' then return base; end if;
 graph:=public.sa_read_graph(p_owner,p_project);
 return base||jsonb_build_object('workspace',workspace,'nodes',(select coalesce(jsonb_agg(node),'[]'::jsonb)
  from jsonb_array_elements(graph->'nodes') node where node->>'id'=workspace->>'media_style' or exists(
   select 1 from jsonb_array_elements_text(node->'time_points') point where (workspace->'time_points') ? point)),
  'core_default_style',(select to_jsonb(d) from public.sa_project_default_style d where d.project_id=p_project));
end $$;

do $$ declare object record; begin
 for object in select tablename from pg_tables where schemaname='public' and tablename in
  ('sa_workspace_forms','sa_project_default_style','sa_project_style_usage') loop
  execute format('alter table public.%I enable row level security',object.tablename);
  execute format('revoke all on table public.%I from public, anon, authenticated',object.tablename);
  execute format('grant select, insert, update, delete on table public.%I to service_role',object.tablename);
 end loop;
 for object in select p.oid::regprocedure as signature from pg_proc p join pg_namespace n on n.oid=p.pronamespace
  where n.nspname='public' and p.proname in ('sa_read_workspace','sa_list_workspaces','sa_read_style_library','sa_read_workspace_form',
   'sa_issue_workspace_form','sa_reject_workspace_form','sa_commit_workspace_form','sa_open_workspace_run','sa_source_ready','sa_create_workspace','sa_read_workspace_generation_context') loop
  execute format('revoke all on function %s from public, anon, authenticated',object.signature);
  execute format('grant execute on function %s to service_role',object.signature);
 end loop;
end $$;
commit;
