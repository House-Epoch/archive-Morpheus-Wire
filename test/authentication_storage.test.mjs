import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createAuthenticationFixture } from './authentication_fixture.mjs';

const hash=value=>createHash('sha256').update(value).digest('hex');
const resources=['https://storyatom.example.test/mcp','https://morpheus.example.test/mcp'];
const scopes=['projects:read','projects:write','media:read','media:write'];
const redirect='https://chatgpt.com/connector_platform_oauth_redirect';
const challenge=createHash('sha256').update('test_verifier_'.repeat(4)).digest('base64url');
let serial=0;
const identifier=kind=>kind+'_'+hash(String(++serial));
const digested=kind=>hash(identifier(kind));

test('SAMO OAuth storage against disposable PostgreSQL 17',{timeout:180000},async t=>{
 const db=await createAuthenticationFixture();
 const oauth=(action,p)=>db.rpc('sa_oauth',{action,p});
 const context=(access,resource=resources[0],scope='projects:read',project=null)=>db.rpc('sa_token_context',{
  p_hash:access,p_resource:resource,p_scope:scope,p_project_id:project
 });
 const client=async()=>oauth('register',{id:identifier('oauth_client'),name:'authentication_test_client',redirect_uris:[redirect],access_token:'must_not_echo'});
 const request=async(cl,overrides={})=>{
  const requested={hash:digested('request'),client_id:cl.id,redirect_uri:redirect,resources,state:'test_state',challenge,scopes,...overrides};
  await oauth('authorize',requested);return requested;
 };
 const consent=async(cl,overrides={})=>{
  const requested=await request(cl,overrides);
  const accepted={hash:requested.hash,owner:db.owner_user_id,decision:'allow',code_hash:digested('code'),connection_id:identifier('oauth_connection')};
  await oauth('consent',accepted);
  return {requested,accepted};
 };
 const exchange=(cl,accepted,overrides={})=>({
  hash:accepted.code_hash,client_id:cl.id,redirect_uri:redirect,challenge,resource:resources[0],
  access_hash:digested('access'),refresh_hash:digested('refresh'),family_id:identifier('oauth_family'),...overrides
 });
 const issue=async()=>{
  const cl=await client();const {accepted,requested}=await consent(cl);const exchanged=exchange(cl,accepted);
  const response=await oauth('code',exchanged);return {cl,accepted,requested,exchanged,response};
 };
 try {
  await t.test('S256, exact client, redirect and resource bind the single-use authorization code',async()=>{
   const cl=await client();
   assert.deepEqual(Object.keys(cl).sort(),['id','name','redirect_uris']);
   await assert.rejects(request(cl,{redirect_uri:'https://attacker.example.test/callback'}),/invalid_client/);
   await assert.rejects(request(cl,{challenge:'plain_verifier'}),/check constraint/);
   await assert.rejects(request(cl,{resources:[]}),/invalid_request/);
   const {accepted}=await consent(cl);
   for(const changes of [
    {client_id:identifier('oauth_client')},{redirect_uri:'https://attacker.example.test/callback'},
    {challenge:'x'.repeat(43)},{resource:'https://attacker.example.test/mcp'}
   ]) await assert.rejects(oauth('code',exchange(cl,accepted,changes)),/invalid_grant/);
   const contenders=[exchange(cl,accepted),exchange(cl,accepted)];
   const results=await Promise.allSettled(contenders.map(value=>oauth('code',value)));
   assert.equal(results.filter(value=>value.status==='fulfilled').length,1);
   assert.equal(results.filter(value=>value.status==='rejected'&&/invalid_grant/.test(value.reason.message)).length,1);
   assert.equal(await db.query("select count(*) from public.sa_oauth_tokens where connection_id='"+accepted.connection_id+"';"),'2');
   await assert.rejects(oauth('code',exchange(cl,accepted)),/invalid_grant/);
  });

  await t.test('one token authorizes both resources and only its canonical owner project',async()=>{
   const issued=await issue();
   for(const resource of resources) {
    const result=await context(issued.exchanged.access_hash,resource,'projects:read',db.project_id);
    assert.deepEqual(Object.keys(result).sort(),['client_id','client_name','expires_at','owner_user_id','project_id','scopes']);
    assert.equal(result.owner_user_id,db.owner_user_id);assert.equal(result.project_id,db.project_id);
    assert.equal(result.client_id,issued.cl.id);
    assert.deepEqual(result.scopes,[...scopes].sort());
    assert.ok(!JSON.stringify(result).includes(issued.exchanged.access_hash));
   }
   assert.ok(!('project_id' in await context(issued.exchanged.access_hash)));
   await assert.rejects(context(issued.exchanged.access_hash,resources[0],'projects:read',db.other_project_id),/unauthorized/);
   await assert.rejects(context(issued.exchanged.access_hash,resources[0],'projects:read','project_absent'),/unauthorized/);
   await assert.rejects(context(issued.exchanged.access_hash,'https://other.example.test/mcp'),/unauthorized/);
   await assert.rejects(context(issued.exchanged.access_hash,resources[0],'administration:write'),/unauthorized/);
   await assert.rejects(context(digested('absent')),error=>error.code==='unauthorized'&&error.message==='unauthorized');
   await assert.rejects(context(issued.exchanged.refresh_hash),/unauthorized/);
   assert.equal(issued.response.expires_in,900);
   assert.equal(new Date(issued.response.refresh_expires_at)-new Date(issued.response.expires_at),(30*86400-900)*1000);
   assert.equal((await context(issued.exchanged.access_hash)).expires_at,issued.response.expires_at);
  });

  await t.test('re-consent is idempotent across requests and requests are single-use',async()=>{
   const cl=await client();
   const first=await consent(cl);
   const secondRequest=await request(cl,{resources:[...resources].reverse(),scopes:[...scopes].reverse()});
   assert.equal((await oauth('request',{hash:secondRequest.hash,owner:db.owner_user_id})).prior_approval,true);
   assert.equal((await oauth('request',{hash:secondRequest.hash,owner:db.other_owner_user_id})).prior_approval,false);
   const second={hash:secondRequest.hash,owner:db.owner_user_id,decision:'allow',code_hash:digested('code'),connection_id:identifier('oauth_connection')};
   await oauth('consent',second);
   assert.equal(await db.query("select count(*) from public.sa_oauth_connections where client_id='"+cl.id+"';"),'1');
   assert.equal(await db.query("select connection_id from public.sa_oauth_codes where hash='"+second.code_hash+"';"),first.accepted.connection_id);
   await assert.rejects(oauth('consent',second),/invalid_request/);
   const denied=await request(cl);
   await oauth('consent',{hash:denied.hash,owner:db.owner_user_id,decision:'deny'});
   assert.equal(await db.query("select count(*) from public.sa_oauth_connections where client_id='"+cl.id+"';"),'1');
   await assert.rejects(oauth('request',{hash:denied.hash}),/invalid_request/);
  });

  await t.test('expired authorization requests and codes cannot mint tokens',async()=>{
   const cl=await client();
   const requested=await request(cl);
   await db.query("update public.sa_oauth_requests set expires_at=now()-interval '1 second' where hash='"+requested.hash+"';");
   await assert.rejects(oauth('request',{hash:requested.hash}),/invalid_request/);
   const {accepted}=await consent(cl);
   await db.query("update public.sa_oauth_codes set expires_at=now()-interval '1 second' where hash='"+accepted.code_hash+"';");
   await assert.rejects(oauth('code',exchange(cl,accepted)),/invalid_grant/);
  });

  await t.test('refresh preserves scope and both resources; replay durably revokes its token family',async()=>{
   const issued=await issue();
   const refresh={hash:issued.exchanged.refresh_hash,client_id:issued.cl.id,resource:resources[1],
    access_hash:digested('access'),refresh_hash:digested('refresh')};
   assert.deepEqual(await oauth('refresh',{...refresh,resource:'https://other.example.test/mcp'}),{error:'invalid_target'});
   assert.deepEqual(await oauth('refresh',{...refresh,scope:'projects:read'}),{error:'invalid_scope'});
   assert.deepEqual(await oauth('refresh',{...refresh,client_id:identifier('oauth_client')}),{error:'invalid_grant'});
   const result=await oauth('refresh',{...refresh,scope:scopes.join(' ')});
   assert.equal(result.expires_in,900);
   for(const resource of resources) assert.equal((await context(refresh.access_hash,resource)).owner_user_id,db.owner_user_id);
   assert.equal(await db.query("select family_id from public.sa_oauth_tokens where hash='"+refresh.access_hash+"';"),issued.exchanged.family_id);
   assert.deepEqual(await oauth('refresh',{...refresh,access_hash:digested('access'),refresh_hash:digested('refresh')}),{error:'invalid_grant'});
   await assert.rejects(context(refresh.access_hash),/unauthorized/);
   await assert.rejects(context(issued.exchanged.access_hash),/unauthorized/);
   assert.equal(await db.query("select count(*) from public.sa_oauth_tokens where family_id='"+issued.exchanged.family_id+"' and revoked_at is null;"),'0');
  });

  await t.test('concurrent refresh use mints once then commits family revocation',async()=>{
   const issued=await issue();
   const requests=[0,1].map(()=>({hash:issued.exchanged.refresh_hash,client_id:issued.cl.id,resource:resources[0],
    access_hash:digested('access'),refresh_hash:digested('refresh')}));
   const results=await Promise.all(requests.map(value=>oauth('refresh',value)));
   assert.equal(results.filter(value=>value.error==='invalid_grant').length,1);
   assert.equal(results.filter(value=>value.expires_in===900).length,1);
   assert.equal(await db.query("select count(*) from public.sa_oauth_tokens where family_id='"+issued.exchanged.family_id+"';"),'4');
   assert.equal(await db.query("select count(*) from public.sa_oauth_tokens where family_id='"+issued.exchanged.family_id+"' and revoked_at is null;"),'0');
  });

  await t.test('expired/revoked token or grant fails; disconnect and revoke respect ownership/client',async()=>{
   const issued=await issue();
   await oauth('disconnect',{id:issued.accepted.connection_id,owner:db.other_owner_user_id});
   await context(issued.exchanged.access_hash);
   await oauth('revoke',{hash:issued.exchanged.access_hash,client_id:identifier('oauth_client')});
   await context(issued.exchanged.access_hash);
   await db.query("update public.sa_oauth_tokens set expires_at=now()-interval '1 second' where hash='"+issued.exchanged.access_hash+"';");
   await assert.rejects(context(issued.exchanged.access_hash),/unauthorized/);
   await db.query("update public.sa_oauth_tokens set expires_at=now()+interval '1 minute',revoked_at=now() where hash='"+issued.exchanged.access_hash+"';");
   await assert.rejects(context(issued.exchanged.access_hash),/unauthorized/);
   const revoked=await issue();
   await oauth('revoke',{hash:revoked.exchanged.refresh_hash,client_id:revoked.cl.id});
   await assert.rejects(context(revoked.exchanged.access_hash),/unauthorized/);
   assert.deepEqual(await oauth('refresh',{hash:revoked.exchanged.refresh_hash,client_id:revoked.cl.id,resource:resources[0]}),{error:'invalid_grant'});
   const disconnected=await issue();
   await oauth('disconnect',{id:disconnected.accepted.connection_id,owner:db.owner_user_id});
   await assert.rejects(context(disconnected.exchanged.access_hash),/unauthorized/);
   const expired=await issue();
   await db.query("update public.sa_oauth_tokens set expires_at=now()-interval '1 second' where hash='"+expired.exchanged.refresh_hash+"';");
   assert.deepEqual(await oauth('refresh',{hash:expired.exchanged.refresh_hash,client_id:expired.cl.id,resource:resources[0]}),{error:'invalid_grant'});
  });

  await t.test('SQL tables and functions are service-role only, invoker and RLS protected',async()=>{
   for(const role of ['anon','authenticated']) {
    await assert.rejects(db.query('select * from public.sa_oauth_tokens;',role),/permission denied/);
    await assert.rejects(db.query("select public.sa_oauth('connections','{}');",role),/permission denied/);
    await assert.rejects(db.query("select public.sa_token_context('invalid','invalid');",role),/permission denied/);
   }
   assert.equal(await db.query("select count(*) from pg_class where relnamespace='public'::regnamespace and relname like 'sa_oauth_%' and relkind='r' and not relrowsecurity;"),'0');
   assert.equal(await db.query("select count(*) from pg_proc where pronamespace='public'::regnamespace and proname in ('sa_oauth','sa_token_context') and (prosecdef or not coalesce(proconfig @> array['search_path=pg_catalog'],false));"),'0');
   const list=await oauth('connections',{owner:db.owner_user_id});
   assert.ok(list.connections.length>0);
   for(const connection of list.connections) assert.deepEqual(Object.keys(connection).sort(),['client_name','created_at','id','resources','revoked_at','scopes']);
   assert.equal(await db.query("select count(*) from information_schema.columns where table_schema='public' and table_name like 'sa_oauth_%' and column_name in ('access_token','refresh_token','code','code_verifier');"),'0');
  });

  await t.test('database restart preserves authorization and revocation state',async()=>{
   const live=await issue();
   const revoked=await issue();
   await oauth('disconnect',{id:revoked.accepted.connection_id,owner:db.owner_user_id});
   const count=await db.query('select count(*) from public.sa_oauth_tokens;');
   await db.restart();
   assert.equal(await db.query('select count(*) from public.sa_oauth_tokens;'),count);
   for(const resource of resources) assert.equal((await context(live.exchanged.access_hash,resource,'projects:read',db.project_id)).owner_user_id,db.owner_user_id);
   await assert.rejects(context(revoked.exchanged.access_hash),/unauthorized/);
  });
 } finally {await db.close();}
});
