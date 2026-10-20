import test from 'node:test';
import assert from 'node:assert/strict';
import {PGlite} from '@electric-sql/pglite';
import {readFile} from 'node:fs/promises';
import {MIGRATIONS} from './helpers.js';

test('legacy upgrade preserves installed tokens/providers and installs owner-isolated media',async()=>{
 const db=new PGlite();
 try {
  await db.exec("create role anon;create role authenticated;create role service_role bypassrls;create schema auth;create schema storage;grant usage on schema public,auth,storage to anon,authenticated,service_role;create table auth.users(id uuid primary key);revoke all on auth.users from public,anon,authenticated,service_role;create table public.beta_terms_acceptances(id uuid default gen_random_uuid(),user_id uuid,terms_version text);create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);create table storage.objects(id uuid default gen_random_uuid(),bucket_id text,name text,metadata jsonb);alter table storage.objects enable row level security;grant select on storage.objects to service_role;");
  for(const name of MIGRATIONS){
   if(name.includes('v14'))break;
   await db.exec(await readFile(new URL('../migrations/'+name+'.sql',import.meta.url),'utf8'));
  }
  const owner='10000000-0000-4000-8000-000000000001';
  await db.exec("create table public.sa_users(id text primary key,auth_user_id uuid);");
  await db.query("insert into auth.users(id) values($1)",[owner]);
  await db.query("insert into public.sa_users values('user_owner',$1)",[owner]);
  await db.query("insert into public.mwcp_clients values('preserved','Existing client','[\"https://chatgpt.com/connector_platform_oauth_redirect\"]')");
  const conn=(await db.query("insert into public.mwcp_connections(owner_user_id,client_id,resource,scopes) values($1,'preserved','https://sdk.example/mcp',array['projects:read']) returning id",[owner])).rows[0].id;
  await db.query("insert into public.mwcp_tokens values('preserved-hash',$1,gen_random_uuid(),'access',now()+interval '1 hour',null,null)",[conn]);
  await db.query("select public.mwcp_provider('conn_put',$1::jsonb)",[JSON.stringify({owner,provider:'higgsfield',authorization_server:'https://provider.test',client_id:'existing',access_enc:'sealed-existing',scope:'media',expires_at:'2030-01-01T00:00:00Z'})]);
  await db.query("insert into public.mwcp_receipts(owner_user_id,key,action,payload,result) values($1,'old-receipt','old','{}','{}')",[owner]);
  const upgrade=await readFile(new URL('../deployment/upgrade_legacy_media.sql',import.meta.url),'utf8');
  await db.exec(upgrade);
  assert.equal((await db.query("select count(*)::int n from public.mwcp_tokens where hash='preserved-hash'")).rows[0].n,1);
  const provider=(await db.query("select public.mwcp_provider('conn_get','{\"owner\":\"user_owner\",\"provider\":\"higgsfield\"}') r")).rows[0].r;
  assert.equal(provider.access_enc,'sealed-existing');
  assert.equal((await db.query("select count(*)::int n from public.mwcp_receipts where key='old-receipt'")).rows[0].n,1);
  assert.equal((await db.query("select to_regclass('legacy_mwcp.mwcp_media') t")).rows[0].t,'legacy_mwcp.mwcp_media');
  const args={project_id:'project_any',filename:'reference.png',mime_type:'image/png',size:10,idempotency_key:'reserve-any-project'};
  const call=async(user,action,p)=>(await db.query("select public.mwcp_media_gateway($1,$2,$3::jsonb) r",[user,action,JSON.stringify(p)])).rows[0].r;
  const m=await call('user_owner','reserve_media_upload',args);
  assert.match(m.media_id,/^media_/);
  assert.deepEqual(await call('user_owner','reserve_media_upload',args),m);
  assert.equal((await call('user_other','list_media',{project_id:'project_any'})).media.length,0);
  await db.exec('set role anon');
  await assert.rejects(db.query('select * from legacy_mwcp.mwcp_media'),/permission denied/);
  await assert.rejects(db.query('select * from public.mwcp_media_receipts'),/permission denied/);
  await db.exec('reset role');
  await db.exec(upgrade); // rerun preserves the newly reserved media too
  assert.equal((await db.query('select count(*)::int n from public.mwcp_media')).rows[0].n,1);
 }finally{await db.close();}
});
