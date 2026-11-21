import test from 'node:test';
import assert from 'node:assert/strict';
import {PGlite} from '@electric-sql/pglite';
import {readFile} from 'node:fs/promises';
import {MIGRATIONS,fixture,users,oauth} from './helpers.js';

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

const BASE="create role anon;create role authenticated;create role service_role bypassrls;create schema auth;create schema storage;grant usage on schema public,auth,storage to anon,authenticated,service_role;create table auth.users(id uuid primary key);revoke all on auth.users from public,anon,authenticated,service_role;create table public.beta_terms_acceptances(id uuid default gen_random_uuid(),user_id uuid,terms_version text);create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);create table storage.objects(id uuid default gen_random_uuid(),bucket_id text,name text,metadata jsonb);alter table storage.objects enable row level security;grant select on storage.objects to service_role;";
const sql=name=>readFile(new URL(name,import.meta.url),'utf8');

test('owner bridge resolves Story Atom owners through sa_users.auth_subject on the production-shaped legacy chain',async()=>{
 const db=new PGlite();
 try {
  await db.exec(BASE);
  for(const name of MIGRATIONS){
   if(name.includes('v14'))break;
   await db.exec(await sql('../migrations/'+name+'.sql'));
  }
  const owner='20000000-0000-4000-8000-000000000002';
  // Production shape: auth_user_id is empty, Story Atom wrote the uuid string into auth_subject.
  await db.exec("create table public.sa_users(id text primary key,auth_user_id uuid,email text,display_name text,created_at timestamptz default now(),auth_subject text);");
  await db.query("insert into auth.users(id) values($1)",[owner]);
  await db.query("insert into public.sa_users(id,auth_user_id,auth_subject) values('user_x',null,$1)",[owner]);
  await db.query("insert into public.sa_users(id,auth_user_id,auth_subject) values('user_nolink',null,'not-a-uuid')");
  await db.query("insert into public.mwcp_clients values('preserved','Existing client','[\"https://chatgpt.com/connector_platform_oauth_redirect\"]')");
  const conn=(await db.query("insert into public.mwcp_connections(owner_user_id,client_id,resource,scopes) values($1,'preserved','https://sdk.example/mcp',array['projects:read']) returning id",[owner])).rows[0].id;
  await db.query("insert into public.mwcp_tokens values('preserved-hash',$1,gen_random_uuid(),'access',now()+interval '1 hour',null,null)",[conn]);
  await db.exec(await sql('../deployment/upgrade_legacy_media.sql'));
  // The shared-oauth migration applies on this chain (uuid owners keep their casts).
  await db.exec(await sql('../migrations/20261022000000_mwcp_shared_oauth_resource_binding.sql'));
  const oauthDef=async()=>(await db.query("select pg_get_functiondef('public.mwcp_oauth(text,jsonb)'::regprocedure) d")).rows[0].d;
  assert.ok((await oauthDef()).includes("(p->>'owner')::uuid"));
  const one=async(q,a=[])=>(await db.query(q,a)).rows[0].r;
  const ownerOf=()=>db.query("select public.sa_provider_auth_owner('user_x') r");
  const conns=()=>one("select public.mwcp_oauth('connections','{\"owner\":\"user_x\"}') r");
  // Before the bridge: both fail.
  await assert.rejects(ownerOf(),/provider account not linked/);
  await assert.rejects(conns(),/invalid input syntax for type uuid/);
  const bridge=await sql('../deployment/upgrade_story_atom_owner_bridge.sql');
  const snapshot=async()=>JSON.stringify([(await db.query("select hash,connection_id,kind from public.mwcp_tokens order by hash")).rows,(await db.query("select id,owner_user_id,client_id,resource,scopes from public.mwcp_connections order by id")).rows]);
  const before=await snapshot();
  await db.exec(bridge);
  assert.equal((await ownerOf()).rows[0].r,owner);
  await assert.rejects(db.query("select public.sa_provider_auth_owner('user_nolink')"),/provider account not linked/);
  assert.equal((await one("select public.sa_provider_auth_owner($1) r",[owner])),owner);
  const listed=await one("select public.mwcp_provider('conn_list','{\"owner\":\"user_x\"}') r");
  assert.ok(Array.isArray(listed.connections));
  const c=await conns();
  assert.equal(c.connections.length,1);
  assert.equal(c.connections[0].id,conn);
  assert.equal(c.connections[0].client_name,'Existing client');
  // Legacy callers that still pass the uuid keep working.
  assert.equal((await one("select public.mwcp_oauth('connections',$1::jsonb) r",[JSON.stringify({owner})])).connections.length,1);
  const defAfter=await oauthDef();
  assert.ok(!defAfter.includes("(p->>'owner')::uuid"));
  await db.exec(bridge); // idempotent
  assert.equal(await oauthDef(),defAfter);
  assert.equal((await ownerOf()).rows[0].r,owner);
  assert.equal(await snapshot(),before);
  assert.equal((await db.query("select count(*)::int n from public.mwcp_tokens where hash='preserved-hash'")).rows[0].n,1);
 }finally{await db.close();}
});

test('owner bridge falls back to auth_user_id when sa_users has no auth_subject column',async()=>{
 const db=new PGlite();
 try {
  await db.exec(BASE);
  for(const name of MIGRATIONS){
   if(name.includes('v14'))break;
   await db.exec(await sql('../migrations/'+name+'.sql'));
  }
  const owner='30000000-0000-4000-8000-000000000003';
  await db.exec("create table public.sa_users(id text primary key,auth_user_id uuid);");
  await db.query("insert into public.sa_users values('user_y',$1)",[owner]);
  await db.exec(await sql('../deployment/upgrade_legacy_media.sql'));
  const bridge=await sql('../deployment/upgrade_story_atom_owner_bridge.sql');
  await db.exec(bridge);
  await db.exec(bridge);
  assert.equal((await db.query("select public.sa_provider_auth_owner('user_y') r")).rows[0].r,owner);
  await assert.rejects(db.query("select public.sa_provider_auth_owner('user_missing')"),/provider account not linked/);
 }finally{await db.close();}
});

test('fresh chain (includes shared oauth migration): mwcp_oauth works with user_<name> owners',async()=>{
 const db=await fixture();
 try {
  const owner=users[0];
  const def=(await db.query("select pg_get_functiondef('public.mwcp_oauth(text,jsonb)'::regprocedure) d")).rows[0].d;
  assert.ok(!def.includes('::uuid)')||!def.includes("(p->>'owner')::uuid"));
  assert.ok(!def.includes('sa_ensure_user'));
  const listed=await oauth(db,'connections',{owner});
  assert.equal(listed.connections.length,1);
  assert.equal(listed.connections[0].client_name,'Local test');
  assert.equal((await oauth(db,'connections',{owner:users[1]})).connections.length,1);
  // consent: register request, review, allow with a user_<name> owner
  await oauth(db,'authorize',{client_id:'client',redirect_uri:'https://chatgpt.com/connector_platform_oauth_redirect',resource:'https://other.test/mcp',state:'s',challenge:'c',scopes:['projects:read'],hash:'req1'});
  const review=await oauth(db,'request',{hash:'req1',owner});
  assert.equal(review.prior_approval,false); // seeded connection is bound to another resource
  await oauth(db,'consent',{hash:'req1',owner,decision:'allow',code_hash:'code1'});
  const after=await oauth(db,'connections',{owner});
  assert.equal(after.connections.length,2);
  const fresh=after.connections.find(c=>c.resource==='https://other.test/mcp');
  await oauth(db,'disconnect',{owner,id:fresh.id});
  assert.ok((await oauth(db,'connections',{owner})).connections.find(c=>c.id===fresh.id).revoked_at);
  // another owner cannot disconnect it
  const other=(await oauth(db,'connections',{owner:users[1]})).connections[0];
  await oauth(db,'disconnect',{owner,id:other.id});
  assert.equal((await oauth(db,'connections',{owner:users[1]})).connections[0].revoked_at,null);
 }finally{await db.close();}
});
