import {PGlite} from '@electric-sql/pglite';
import {readFile} from 'node:fs/promises';
export const resource='https://plugin.test/mcp';
// Story Atom owns users: ids are full-word lowercase snake_case strings (user_<name>), never uuids.
export const users=['user_julie_writer','user_second_writer'];
export const MIGRATIONS=['20261015082149_mwcp_workspace_oauth','20261015200000_mwcp_v03_router','20261015220000_mwcp_v04_providers','20261015230000_mwcp_v05_provider_return','20261016010000_mwcp_v06_story_atom','20261016023000_mwcp_execution_jobs','20261016040000_mwcp_v07_vault_skeleton','20261016174942_mwcp_v08_story_atom_auto_pass','20261016200000_mwcp_v09_provider_io','20261016210000_mwcp_v10_prune_legacy','20261016220000_mwcp_v11_generation_waves','20261016234000_mwcp_v12_agent_tasks','20261016234500_mwcp_v13_agent_worker','20261019000000_mwcp_v14_samo_media_layer','20261020000000_mwcp_v15_story_atom_users','20261020010000_mwcp_v16_acceptance_reset','20261021000000_mwcp_v17_press_contract','20261022000000_mwcp_shared_oauth_resource_binding','20261022000000_mwcp_v18_assembly_receipts','20261026000000_mwcp_v19_review_and_storyboard_approval','20261026010000_mwcp_v20_list_media_without_boards','20261026020000_mwcp_v21_tagged_copy_retag','20261029110000_mwcp_manual_image_retry','20261031000000_mwcp_v22_all_media_visible','20261109000000_mwcp_v23_no_price_blocking'];
// The Supabase pieces the migrations expect (roles, auth.uid(), storage.objects); scripts/dev-local.mjs boots the same way.
export const BOOTSTRAP_SQL="create role anon;create role authenticated;create role service_role bypassrls;create schema auth;create schema storage;grant usage on schema public,auth,storage to anon,authenticated,service_role;create table auth.users(id uuid primary key);revoke all on auth.users from public,anon,authenticated,service_role;create table public.beta_terms_acceptances(id uuid default gen_random_uuid(),user_id uuid,terms_version text);create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);create table storage.objects(id uuid default gen_random_uuid(),bucket_id text,name text,metadata jsonb);alter table storage.objects enable row level security;grant select on storage.objects to service_role;";
export async function fixture(){
 const db=new PGlite();
 await db.exec(BOOTSTRAP_SQL);
 const seeded=async()=>{
 await db.query("insert into public.mwcp_clients values('client','Local test','[\"https://chatgpt.com/connector_platform_oauth_redirect\"]')");
 for(let i=0;i<2;i++){
  const c=(await db.query("insert into public.mwcp_connections(owner_user_id,client_id,resource,scopes) values($1,'client','https://plugin.test/mcp',array['projects:read','projects:write','media:read','media:write']) returning id",[users[i]])).rows[0];
  await db.query("insert into public.mwcp_tokens values($1,$2,gen_random_uuid(),'access',now()+interval '1 hour',null,null)",['token'+i,c.id]);
 }
 };
 for(const name of MIGRATIONS){
  await db.exec(await readFile(new URL('../migrations/'+name+'.sql',import.meta.url),'utf8'));
 }
 await seeded();
 return db;
}
// The SQL gateways take the owner the service resolved (local OAuth or the shared Story Atom token).
const call=fn=>async(db,action,p={},owner=users[0])=>(await db.query(`select public.${fn}($1,$2,$3::jsonb) result`,[owner,action,JSON.stringify(p)])).rows[0].result;
export const media=call('mwcp_media_gateway');
export const execution=call('mwcp_execution');
export const waves=call('mwcp_waves_gateway');
export const PROJECT='project_julie';
// A ready media item whose storage object exists (size 10).
export async function readyMedia(db,{project_id=PROJECT,owner=users[0],filename='image.png',mime_type='image/png',key='reserve-'+Math.random().toString(36).slice(2,10)}={}){
 const m=await media(db,'reserve_media_upload',{project_id,filename,mime_type,size:10,idempotency_key:key},owner);
 await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2::jsonb)",[m.object_path,JSON.stringify({size:10,mimetype:mime_type})]);
 await media(db,'finalize_media_upload',{project_id,media_id:m.media_id,idempotency_key:key+'-f'},owner);
 return m;
}
export const oauth=async(db,action,p)=>(await db.query('select public.mwcp_oauth($1,$2::jsonb) result',[action,JSON.stringify(p)])).rows[0].result;
