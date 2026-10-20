import {PGlite} from '@electric-sql/pglite';
import {readFile} from 'node:fs/promises';
export const resource='https://plugin.test/mcp';
export const users=['11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222'];
export const MIGRATIONS=['20261015082149_mwcp_workspace_oauth','20261015200000_mwcp_v03_router','20261015220000_mwcp_v04_providers','20261015230000_mwcp_v05_provider_return','20261016010000_mwcp_v06_story_atom','20261016023000_mwcp_execution_jobs','20261016040000_mwcp_v07_vault_skeleton','20261016174942_mwcp_v08_story_atom_auto_pass','20261016200000_mwcp_v09_provider_io','20261016210000_mwcp_v10_prune_legacy','20261016220000_mwcp_v11_generation_waves','20261016234000_mwcp_v12_agent_tasks','20261016234500_mwcp_v13_agent_worker'];
// beforeV06(db): seed data the way v0.5 wrote it, so the v0.6 backfill runs over it.
export async function fixture({beforeV06}={}){
 const db=new PGlite();
 await db.exec("create role anon;create role authenticated;create role service_role bypassrls;create schema auth;create schema storage;grant usage on schema public,auth,storage to anon,authenticated,service_role;create table auth.users(id uuid primary key);revoke all on auth.users from public,anon,authenticated,service_role;create table public.beta_terms_acceptances(id uuid default gen_random_uuid(),user_id uuid,terms_version text);create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);create table storage.objects(id uuid default gen_random_uuid(),bucket_id text,name text,metadata jsonb);alter table storage.objects enable row level security;grant select on storage.objects to service_role;");
 for(const id of users)await db.query('insert into auth.users values($1)',[id]);
 const seeded=async()=>{
 await db.query("insert into public.mwcp_clients values('client','Local test','[\"https://chatgpt.com/connector_platform_oauth_redirect\"]')");
 for(let i=0;i<2;i++){
  const c=(await db.query("insert into public.mwcp_connections(owner_user_id,client_id,resource,scopes) values($1,'client','https://plugin.test/mcp',array['projects:read','projects:write','media:read','media:write']) returning id",[users[i]])).rows[0];
  await db.query("insert into public.mwcp_tokens values($1,$2,gen_random_uuid(),'access',now()+interval '1 hour',null,null)",['token'+i,c.id]);
 }
 };
 for(const name of MIGRATIONS){
  if(name==='20261016010000_mwcp_v06_story_atom'&&beforeV06){await seeded();await beforeV06(db);}
  await db.exec(await readFile(new URL('../migrations/'+name+'.sql',import.meta.url),'utf8'));
  if(name==='20261015230000_mwcp_v05_provider_return'&&!beforeV06)await seeded();
 }
 await db.exec(`
  create table public.sa_users(id text primary key,auth_user_id uuid unique);
  create table public.sa_projects(
   id text primary key,owner_id text not null,name text not null,updated_at timestamptz not null default now(),
   living_stage_completed_at timestamptz,default_media_style text,cover_media_id text,current_workspace_id text,
   graph_pass jsonb not null default '{}'::jsonb,created_at timestamptz not null default now()
  );
  grant all on public.sa_projects to service_role;
  create function public.sa_ensure_user(p_auth_user_id uuid,p_email text default null,p_display_name text default null)
   returns text language plpgsql security definer set search_path=public as $$
   declare v_id text;
   begin
    insert into public.sa_users(id,auth_user_id) values('user_'||replace(p_auth_user_id::text,'-',''),p_auth_user_id)
     on conflict(auth_user_id) do update set auth_user_id=excluded.auth_user_id returning id into v_id;
    return v_id;
   end
   $$;
 `);
 await db.exec(await readFile(new URL('../migrations/20261020050000_mwcp_sa_project_reader.sql',import.meta.url),'utf8'));
 await db.exec(`
  create table public.sa_nodes(project_id text not null,id text not null,kind text not null,level smallint not null,version integer not null default 1,stale boolean not null default false,fields jsonb not null default '{}'::jsonb,name text not null,description text,time_points text[] not null default '{}',primary key(project_id,id));
  create table public.sa_edges(project_id text not null,child_id text not null,parent_id text not null,relation text not null,primary key(project_id,child_id,parent_id));
  create table public.sa_time_points(project_id text not null,id text not null,"order" integer not null,text text not null,location text,"cast" text[] not null default '{}',props text[] not null default '{}',action text,dialogue text[] not null default '{}',time_of_day text,primary key(project_id,id));
  grant all on public.sa_nodes,public.sa_edges,public.sa_time_points to service_role;
 `);
 await db.exec("alter table public.mwcp_media add column if not exists tagged_object_path text, add column if not exists width integer, add column if not exists height integer, add column if not exists duration_ms integer, add column if not exists source text default 'upload', add column if not exists provider text;");
 await db.exec(await readFile(new URL('../migrations/20261020060000_mwcp_sa_project_create.sql',import.meta.url),'utf8'));
 return db;
}
export async function gateway(db,action,p={},token='token0',audience=resource){
 const {_view,...result}=(await db.query('select public.mwcp_gateway($1,$2,$3::jsonb,$4) result',[token,action,JSON.stringify(p),audience])).rows[0].result;return result;
}
// The v0.6 tests build wave-graph (v1.5) projects; vault tests pass skeleton 'vault-v1'.
export const createPayload=(key='create-0001',skeleton='v1.5')=>({idempotency_key:key,graph_skeleton:skeleton,manifest:{name:'Test',scope:'film',mediaStyle:'live_clear',aspectRatio:'16:9',creativeFreedom:'balanced'},
 onboarding:{projectScope:'film',mediaStyle:'live_clear',aspectRatio:'16:9',creativeFreedom:'balanced'}});
export const oauth=async(db,action,p)=>(await db.query('select public.mwcp_oauth($1,$2::jsonb) result',[action,JSON.stringify(p)])).rows[0].result;
