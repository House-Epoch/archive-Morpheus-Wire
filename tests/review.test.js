import {test} from 'node:test';
import assert from 'node:assert/strict';
import {fixture,gateway,oauth,users,resource,createPayload} from './helpers.js';
import {stack,makeRepo} from './stack.js';
import {createApp,safeError} from '../src/app.js';
import {runTool} from '../src/repository.js';
const redirect='https://chatgpt.com/connector_platform_oauth_redirect';
async function issue(db,key,scopes=['projects:read','projects:write']){
 await oauth(db,'authorize',{hash:key,client_id:'client',redirect_uri:redirect,resource,state:key,challenge:'challenge',scopes});
 await oauth(db,'consent',{hash:key,decision:'allow',owner:users[0],code_hash:key+'-code'});
 await oauth(db,'code',{hash:key+'-code',client_id:'client',redirect_uri:redirect,resource,challenge:'challenge',access_hash:key+'-access',refresh_hash:key+'-refresh'});
}
const post=async(s,path,body,origin,token)=>{
 const r=await fetch(s.url+path,{method:'POST',headers:{'content-type':'application/json',accept:'application/json, text/event-stream',...(origin?{origin}:{}),...(token?{authorization:'Bearer '+token}:{})},body:JSON.stringify(body)});
 return {status:r.status,headers:r.headers,body:await r.json().catch(()=>({}))};
};
const mcp=(s,method,params,token)=>post(s,'/mcp',{jsonrpc:'2.0',id:1,method,params},undefined,token);
test('stored grant audience is mandatory for owner, gateway and refresh; refresh scope must match grant',async()=>{
 const db=await fixture();try{
 await issue(db,'audience');
 for(const audience of [null,'https://other.test/mcp']){
  await assert.rejects(gateway(db,'list_projects',{},'audience-access',audience),/unauthorized/);
  await assert.rejects(db.query('select public.mwcp_owner($1,$2,$3)',['audience-access','projects:read',audience]),/unauthorized/);
 }
 const base={hash:'audience-refresh',client_id:'client',resource,access_hash:'next-access',refresh_hash:'next-refresh'};
 assert.equal((await oauth(db,'refresh',{...base,resource:'https://other.test/mcp'})).error,'invalid_target');
 for(const scope of ['projects:read media:write','projects:read','projects:read projects:read'])
  assert.equal((await oauth(db,'refresh',{...base,scope})).error,'invalid_scope');
 assert.equal((await db.query("select used_at from public.mwcp_tokens where hash='audience-refresh'")).rows[0].used_at,null);
 assert.equal((await oauth(db,'refresh',{...base,scope:'projects:write projects:read'})).scope,'projects:read projects:write');
 assert.equal((await gateway(db,'list_projects',{},'next-access',resource)).projects.length,0);
 }finally{await db.close();}
});
test('selection revision rejects stale writes, increments atomically, and replays original receipt',async()=>{
 const db=await fixture();try{
 const p=await gateway(db,'create_project',createPayload());
 const asset=await gateway(db,'reserve_media_upload',{project_id:p.id,filename:'a.png',mime_type:'image/png',size:1,idempotency_key:'reserve-revision'});
 await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":1,\"mimetype\":\"image/png\"}')",[asset.object_path]);
 await gateway(db,'finalize_media_upload',{project_id:p.id,asset_id:asset.asset_id,idempotency_key:'finalize-revision'});
 const args={project_id:p.id,asset_id:asset.asset_id,session_id:'chat',expected_selection_revision:0,idempotency_key:'select-revision'};
 assert.equal((await gateway(db,'list_media',{project_id:p.id,session_id:'chat'})).selection_revision,0);
 const receipt=await gateway(db,'select_media',args);assert.equal(receipt.selection_revision,1);
 assert.deepEqual(await gateway(db,'select_media',args),receipt);
 await assert.rejects(gateway(db,'select_media',{...args,idempotency_key:'select-stale'}),/selection_revision_conflict/);
 assert.equal((await gateway(db,'list_media',{project_id:p.id,session_id:'chat'})).selection_revision,1);
 assert.equal((await gateway(db,'select_media',{...args,expected_selection_revision:1,idempotency_key:'select-next'})).selection_revision,2);
 assert.deepEqual(await gateway(db,'select_media',args),receipt);
 }finally{await db.close();}
});
test('fixture enforces production service-role auth.users denial and storage.objects SELECT',async()=>{
 const db=await fixture();try{
 await db.exec('set role service_role');
 assert.deepEqual((await db.query("select has_table_privilege(current_user,'auth.users','SELECT') s,has_table_privilege(current_user,'auth.users','UPDATE') u,has_table_privilege(current_user,'storage.objects','SELECT') o")).rows[0],{s:false,u:false,o:true});
 await assert.rejects(db.query('select * from auth.users'),/permission denied/);
 await assert.rejects(db.query('update auth.users set id=id'),/permission denied/);
 await db.query('select * from storage.objects');
 await gateway(db,'create_project',createPayload());
 }finally{await db.close();}
});
test('wire catalog carries top-level security/profile/output schema and descriptive auth challenges',async()=>{
 const s=await stack();try{
 const list=(await mcp(s,'tools/list',{})).body.result.tools;
 for(const t of list)assert.deepEqual(t.securitySchemes,t._meta.securitySchemes);
 assert.deepEqual(list.find(t=>t.name==='service_status').securitySchemes,[{type:'noauth'}]);
 assert.equal(list.find(t=>t.name==='list_projects').securitySchemes[0].type,'oauth2');
 const profile=list.find(t=>t.name==='get_profile');
 assert.equal(profile._meta['openai/profile'],true);assert.ok(profile.outputSchema.properties.id);assert.equal(profile.inputSchema.additionalProperties,false);
 const status=(await mcp(s,'tools/call',{name:'service_status',arguments:{}})).body.result;
 assert.equal(JSON.parse(status.content[0].text).status,'online');assert.equal(status.structuredContent.authenticated,false);
 const missing=await mcp(s,'tools/call',{name:'get_profile',arguments:{}});
 assert.equal(missing.status,401);assert.match(missing.headers.get('www-authenticate'),/error="/);assert.match(missing.headers.get('www-authenticate'),/error_description="/);
 const p=(await mcp(s,'tools/call',{name:'get_profile',arguments:{}},s.token)).body.result.structuredContent;
 assert.deepEqual(p,{id:users[0]});
 const forged=await mcp(s,'tools/call',{name:'get_profile',arguments:{user_id:users[1]}},s.token);
 assert.equal(forged.body.result.isError,true);
 await s.db.query("update public.mwcp_connections set scopes=array['media:read']");
 const denied=(await mcp(s,'tools/call',{name:'list_projects',arguments:{}},s.token)).body.result;
 assert.equal(denied.isError,true);assert.match(denied._meta['mcp/www_authenticate'][0],/error_description="/);
 }finally{await s.close();}
});
test('fresh server/repository accepts right audience and rejects the same valid token at another resource',async()=>{
 const s=await stack();let server;
 try{
 server=createApp({env:{...s.env,PLUGIN_ORIGIN:'https://other.test'},repo:makeRepo(s.db)}).listen(0,'127.0.0.1');
 await new Promise(r=>server.on('listening',r));
 assert.equal((await mcp({url:'http://127.0.0.1:'+server.address().port},'tools/call',{name:'get_profile',arguments:{}},s.token)).status,401);
 await new Promise(r=>server.close(r));
 await new Promise(r=>s.server.close(r));
 server=createApp({env:s.env,repo:makeRepo(s.db)}).listen(0,'127.0.0.1');await new Promise(r=>server.on('listening',r));
 assert.deepEqual((await mcp({url:'http://127.0.0.1:'+server.address().port},'tools/call',{name:'get_profile',arguments:{}},s.token)).body.result.structuredContent,{id:users[0]});
 }finally{if(server)await new Promise(r=>server.close(r));await s.close();}
});
test('DCR ignores harmless standard metadata but rejects unsupported grant/auth methods; origins and terms are scoped',async()=>{
 const allowed=['https://morpheuswire.io','https://app.morpheuswire.io'];
 const s=await stack({HOMEPAGE_ORIGIN:allowed[0],HOMEPAGE_ALLOWED_ORIGINS_JSON:JSON.stringify(allowed),TERMS_VERSION:'new-terms'});
 try{
 const dcr=await post(s,'/oauth/register',{client_name:'Metadata client',redirect_uris:[redirect],scope:'projects:read',
  client_uri:'https://example.invalid/never-fetch-client',logo_uri:'https://example.invalid/never-fetch-logo'});
 assert.equal(dcr.status,201);const client=dcr.body.client_id;
 for(const bad of [{grant_types:['password']},{token_endpoint_auth_method:'client_secret_basic'}])
  assert.equal((await post(s,'/oauth/register',{redirect_uris:[redirect],...bad})).status,400);
 const authorize=async(state)=>{
  const {challenge}=await import('../src/repository.js');
  const r=await fetch(s.url+'/oauth/authorize?'+new URLSearchParams({client_id:client,redirect_uri:redirect,resource,response_type:'code',state,
   code_challenge:challenge('v'.repeat(43)),code_challenge_method:'S256',scope:'projects:read projects:write'}),{redirect:'manual'});
  assert.equal(r.status,302);const loc=new URL(r.headers.get('location'));assert.equal(loc.origin,allowed[0]);return new URLSearchParams(loc.hash.split('?')[1]).get('request');
 };
 for(const origin of allowed){
  const r=await fetch(s.url+'/oauth/connections',{headers:{origin,authorization:'Bearer fixture-supabase'}});
  assert.equal(r.status,200);assert.equal(r.headers.get('access-control-allow-origin'),origin);
 }
 assert.equal((await fetch(s.url+'/oauth/connections',{headers:{origin:'https://evil.test',authorization:'Bearer fixture-supabase'}})).status,403);
 const denied=await post(s,'/oauth/consent',{request:await authorize('deny'),decision:'deny'},allowed[1],'fixture-supabase');
 assert.equal(new URL(denied.body.redirect).searchParams.get('error'),'access_denied');
 const pending=await authorize('allow');
 assert.equal((await post(s,'/oauth/consent',{request:pending,decision:'allow'},allowed[1],'fixture-supabase')).status,403);
 assert.equal((await post(s,'/oauth/connections/revoke',{id:(await s.db.query('select id from public.mwcp_connections limit 1')).rows[0].id},allowed[0],'fixture-supabase')).status,200);
 await s.db.query('insert into public.beta_terms_acceptances(user_id,terms_version) values($1,$2)',[users[0],'new-terms']);
 const grant=await post(s,'/oauth/consent',{request:pending,decision:'allow'},allowed[0],'fixture-supabase');
 assert.equal(grant.status,200);
 const exchange=async request=>{
  const grant=await post(s,'/oauth/consent',{request,decision:'allow'},allowed[0],'fixture-supabase');
  return post(s,'/oauth/token',{grant_type:'authorization_code',client_id:client,resource,redirect_uri:redirect,code:new URL(grant.body.redirect).searchParams.get('code'),code_verifier:'v'.repeat(43)});
 };
 const token=await post(s,'/oauth/token',{grant_type:'authorization_code',client_id:client,resource,redirect_uri:redirect,code:new URL(grant.body.redirect).searchParams.get('code'),code_verifier:'v'.repeat(43)});
 const profile=async token=>(await mcp(s,'tools/call',{name:'get_profile',arguments:{}},token)).body.result.structuredContent;
 assert.deepEqual(await profile(token.body.access_token),{id:users[0]});
 const refresh={grant_type:'refresh_token',client_id:client,resource,refresh_token:token.body.refresh_token};
 assert.equal((await post(s,'/oauth/token',{...refresh,scope:'projects:read media:write'})).body.error,'invalid_scope');
 const rotated=await post(s,'/oauth/token',{...refresh,scope:'projects:write projects:read'});
 assert.deepEqual(await profile(rotated.body.access_token),{id:users[0]});
 await post(s,'/oauth/revoke',{token:rotated.body.access_token,client_id:client});
 assert.equal((await mcp(s,'tools/call',{name:'get_profile',arguments:{}},rotated.body.access_token)).status,401);
 const reconnected=await exchange(await authorize('reconnect'));
 assert.deepEqual(await profile(reconnected.body.access_token),{id:users[0]});
 }finally{await s.close();}
});
test('SQL exceptions are redacted unless they match a bounded public error category',()=>{
 for(const message of ['duplicate key value violates constraint: secret-content','invalid_path SECRET','SQLSTATE secret','password=not-a-real-secret'])
  assert.equal(safeError(Error(message)),'Operation failed; retry or reconnect. Reference: request ID.');
 assert.equal(safeError(Error('selection_revision_conflict')),'selection_revision_conflict');
});

test('actual authorized media results carry project hints and signed previews only in visual metadata',async()=>{
 const s=await stack();try{
 const project=await s.repo.gateway(s.token,'create_project',createPayload('media-context-create'),resource);
 const asset=await s.repo.gateway(s.token,'reserve_media_upload',{project_id:project.id,filename:'preview.png',mime_type:'image/png',size:1,idempotency_key:'media-context-reserve'},resource);
 await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":1,\"mimetype\":\"image/png\"}')",[asset.object_path]);
 await s.repo.gateway(s.token,'finalize_media_upload',{project_id:project.id,asset_id:asset.asset_id,idempotency_key:'media-context-final'},resource);
 // Only external Storage URL signing is mocked. Authorization/domain SQL uses the production repository.
 const repo={...s.repo,previews:async paths=>paths.map(path=>({path,signedUrl:'https://fixture.invalid/signed-preview'})),preview:async()=> 'https://fixture.invalid/signed-preview'};
 const selected=await runTool(repo,s.token,'select_media',{project_id:project.id,asset_id:asset.asset_id,expected_selection_revision:0,idempotency_key:'media-context-select'},resource);
 assert.equal(selected.meta.view.project.id,project.id);assert.equal(selected.meta.view.tool,'select_media');assert.equal(selected.data.selection_revision,1);
 const listing=await runTool(repo,s.token,'list_media',{project_id:project.id},resource);
 assert.equal(listing.data.project_id,project.id);assert.equal(listing.data.selection_revision,1);assert.equal(listing.meta.previews[asset.asset_id],'https://fixture.invalid/signed-preview');
 assert.equal(JSON.stringify(listing.data).includes('signed-preview'),false);assert.equal(JSON.stringify(listing.data).includes('_view'),false);
 const preview=await runTool(repo,s.token,'refresh_media_preview',{project_id:project.id,asset_id:asset.asset_id},resource);
 assert.equal(preview.meta.view.project.id,project.id);assert.equal(preview.data.project_id,project.id);
 const {applyToolResult,initialView}=await import('../src/view-state.js');
 const state=applyToolResult(initialView(),{structuredContent:listing.data,_meta:listing.meta},{source:'host'});
 assert.equal(state.project.id,project.id);assert.equal(state.tab,'Media');assert.equal(state.preview.asset.asset_id,asset.asset_id);
 }finally{await s.close();}
});
