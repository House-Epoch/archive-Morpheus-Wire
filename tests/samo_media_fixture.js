import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile,readdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';

const execute=(command,args,input='')=>new Promise((resolve,reject)=>{
 const child=spawn(command,args,{stdio:['pipe','pipe','pipe'],windowsHide:true});
 let output='',errors='';
 child.stdout.on('data',chunk=>output+=chunk);child.stderr.on('data',chunk=>errors+=chunk);
 child.on('error',reject);child.on('close',code=>code===0?resolve(output.trim()):reject(new Error(errors.trim()||output.trim()||'process failed')));
 child.stdin.on('error',()=>{});child.stdin.end(input);
});
export const literal=value=>value===null?'null':typeof value==='number'||typeof value==='boolean'?String(value):
 "'"+(typeof value==='object'?JSON.stringify(value):String(value)).replaceAll("'","''")+"'"+(typeof value==='object'?'::jsonb':'');
export async function createMediaFixture({legacy=false}={}){
 const container='samo_media_contract_'+process.pid+'_'+Date.now();let started=false;
 const query=(statement,role='postgres')=>{
  assert.ok(['postgres','service_role','anon','authenticated'].includes(role));
  return execute('docker',['exec','-i',container,'psql','-X','-q','-A','-t','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres'],
   (role==='postgres'?'':'set role '+role+';\n')+statement);
 };
 const rpc=async(name,args)=>{
  assert.match(name,/^mw_media_[a-z_]+$/);
  const result=await query('select public.'+name+'('+Object.entries(args).map(([key,value])=>{
   assert.match(key,/^[a-z_]+$/);return key+'=>'+literal(value);
  }).join(',')+');','service_role');
  return result?JSON.parse(result):null;
 };
 const waitReady=async()=>{
  for(let attempt=0;attempt<100;attempt++){
   try {await execute('docker',['exec',container,'pg_isready','-h','127.0.0.1','-U','postgres']);return;} catch {await delay(200);}
  } throw new Error('Disposable PostgreSQL did not become ready');
 };
 const close=async()=>{if(started){await execute('docker',['rm','--force',container]);started=false;}};
 try{
  await execute('docker',['run','--detach','--rm','--name',container,'-e','POSTGRES_HOST_AUTH_METHOD=trust','postgres:17-alpine']);
  started=true;await waitReady();
  await query("create role anon; create role authenticated; create role service_role bypassrls; create schema auth; create table auth.users(id uuid primary key); insert into auth.users values ('11111111-1111-4111-8111-111111111111'),('22222222-2222-4222-8222-222222222222');");
  let legacySnapshot=null;
  if(legacy){
   // Match the legacy helpers.js auth/storage fixture; never use hosted credentials.
   await query("create schema storage;grant usage on schema public,auth,storage to anon,authenticated,service_role;revoke all on auth.users from public,anon,authenticated,service_role;create table public.beta_terms_acceptances(id uuid default gen_random_uuid(),user_id uuid,terms_version text);create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);create table storage.objects(id uuid default gen_random_uuid(),bucket_id text,name text,metadata jsonb);alter table storage.objects enable row level security;grant select on storage.objects to service_role;");
   const {MIGRATIONS}=await import('./helpers.js');
   assert.equal(MIGRATIONS.length,13,'Bootstrap the entire legacy migration history');
   for(const name of MIGRATIONS)await query(await readFile(new URL('../migrations/'+name+'.sql',import.meta.url),'utf8'));
   await query("insert into public.mwcp_projects(id,owner_user_id,manifest) values ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','11111111-1111-4111-8111-111111111111','{}'::jsonb);");
   legacySnapshot=JSON.parse(await query(`
    select jsonb_build_object(
     'tables',(select jsonb_agg(tablename order by tablename) from pg_tables where schemaname='public' and tablename ~ '^mwcp_'),
     'functions',(select jsonb_agg(p.proname order by p.proname) from pg_proc p join pg_namespace n on n.oid=p.pronamespace where n.nspname='public' and p.proname ~ '^mwcp_'),
     'credit_columns',(select jsonb_agg(table_name||'.'||column_name order by table_name,column_name) from information_schema.columns where table_schema='public' and table_name ~ '^mwcp_' and column_name ~ '(credits|ceiling)'),
     'legacy_projects',(select count(*) from public.mwcp_projects)
    );
   `));
   legacySnapshot.migrations=[...MIGRATIONS];
  }
  const root=fileURLToPath(new URL('..',import.meta.url));
  const authority=resolve(process.env.SAMO_STORY_ATOM_REPO||resolve(root,'../../Story Atom/storyatom-cloud-mcp'),'supabase/migrations');
  const authorityFiles=(await readdir(authority)).filter(name=>name.endsWith('_samo_authority.sql'));assert.equal(authorityFiles.length,1);
  await query(await readFile(resolve(authority,authorityFiles[0]),'utf8'));
  const folder=new URL('../supabase/migrations/',import.meta.url);
  const mediaFiles=(await readdir(folder)).filter(name=>name.endsWith('_samo_media_queue.sql'));assert.equal(mediaFiles.length,1);
  const migration=await readFile(new URL(mediaFiles[0],folder),'utf8');
  await query(migration);await query(migration);
  await query("begin; insert into public.sa_users(id,auth_subject) values ('user_media_owner','11111111-1111-4111-8111-111111111111'),('user_media_other','22222222-2222-4222-8222-222222222222');"+
   "insert into public.sa_projects(id,owner_user_id,title) values ('project_media_owner','user_media_owner','media_owner'),('project_media_other','user_media_other','media_other');"+
   "insert into public.sa_sources(project_id,id,text,content_hash) values ('project_media_owner','source_media_fixture','The fixture source.',repeat('a',64)),('project_media_other','source_media_fixture','Other source.',repeat('b',64));"+
   "insert into public.sa_time_points(project_id,id,source_id,source_ordinal,timeline_order,text,source_span) select id,'time_point_0001','source_media_fixture',0,0,'Verbatim fixture source.', '{}'::jsonb from public.sa_projects;"+
   "insert into public.sa_workspaces(project_id,id,name,output) select id,'workspace_media_fixture','media_fixture','film' from public.sa_projects;"+
   "insert into public.sa_workspace_time_points(project_id,workspace_id,ordinal,time_point_id) select id,'workspace_media_fixture',0,'time_point_0001' from public.sa_projects;"+
   "insert into public.sa_nodes(project_id,id,kind,current_version) select id,'character_evan_mercer','cast',1 from public.sa_projects;"+
   "insert into public.sa_node_versions(project_id,node_id,version,fields,born_from_pending) select id,'character_evan_mercer',1,'{}'::jsonb,true from public.sa_projects; commit;");
  const scope={owner_user_id:'user_media_owner',project_id:'project_media_owner',workspace_id:'workspace_media_fixture'};
  return {rpc,query,close,scope,migration,legacySnapshot,restart:async()=>{await execute('docker',['restart',container]);await waitReady();}};
 }catch(error){await close();throw error;}
}
