import {PGlite} from '@electric-sql/pglite';
import {readFile} from 'node:fs/promises';
export const resource='https://plugin.test/mcp';
export const users=['11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222'];
export async function fixture(){
 const db=new PGlite();
 await db.exec("create role anon;create role authenticated;create role service_role bypassrls;create schema auth;create schema storage;grant usage on schema public,auth,storage to anon,authenticated,service_role;create table auth.users(id uuid primary key);revoke all on auth.users from public,anon,authenticated,service_role;create table public.beta_terms_acceptances(id uuid default gen_random_uuid(),user_id uuid,terms_version text);create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);create table storage.objects(id uuid default gen_random_uuid(),bucket_id text,name text,metadata jsonb);alter table storage.objects enable row level security;grant select on storage.objects to service_role;");
 for(const id of users)await db.query('insert into auth.users values($1)',[id]);
 await db.exec(await readFile(new URL('../migrations/20261015082149_mwcp_workspace_oauth.sql',import.meta.url),'utf8'));
 await db.exec(await readFile(new URL('../migrations/20261015200000_mwcp_v03_router.sql',import.meta.url),'utf8'));
 await db.exec(await readFile(new URL('../migrations/20261015220000_mwcp_v04_providers.sql',import.meta.url),'utf8'));
 await db.exec(await readFile(new URL('../migrations/20261015230000_mwcp_v05_provider_return.sql',import.meta.url),'utf8'));
 await db.query("insert into public.mwcp_clients values('client','Local test','[\"https://chatgpt.com/connector_platform_oauth_redirect\"]')");
 for(let i=0;i<2;i++){
  const c=(await db.query("insert into public.mwcp_connections(owner_user_id,client_id,resource,scopes) values($1,'client','https://plugin.test/mcp',array['projects:read','projects:write','media:read','media:write']) returning id",[users[i]])).rows[0];
  await db.query("insert into public.mwcp_tokens values($1,$2,gen_random_uuid(),'access',now()+interval '1 hour',null,null)",['token'+i,c.id]);
 }
 return db;
}
export async function gateway(db,action,p={},token='token0',audience=resource){
 const {_view,...result}=(await db.query('select public.mwcp_gateway($1,$2,$3::jsonb,$4) result',[token,action,JSON.stringify(p),audience])).rows[0].result;return result;
}
export const createPayload=(key='create-0001')=>({idempotency_key:key,manifest:{name:'Test',scope:'film',mediaStyle:'live_clear',aspectRatio:'16:9',creativeFreedom:'balanced'},
 onboarding:{projectScope:'film',mediaStyle:'live_clear',aspectRatio:'16:9',creativeFreedom:'balanced'}});
export const oauth=async(db,action,p)=>(await db.query('select public.mwcp_oauth($1,$2::jsonb) result',[action,JSON.stringify(p)])).rows[0].result;
