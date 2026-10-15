import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createApp} from '../src/app.js';
import {hash,challenge,nonce,runTool} from '../src/repository.js';
import {fixture,gateway,oauth,users} from './helpers.js';
const issuer='https://plugin.test',home='https://home.test',redirect='https://chatgpt.com/connector_platform_oauth_redirect';
import {stack,makeRepo} from './stack.js';
test('HTTP health/readiness/discovery and actual MCP initialize/tool/resource envelopes',async()=>{
 const s=await stack();try{
 assert.equal((await fetch(s.url+'/health')).status,200);assert.equal((await fetch(s.url+'/readyz')).status,200);
 const d=await (await fetch(s.url+'/.well-known/oauth-protected-resource')).json();assert.equal(d.resource,issuer+'/mcp');
 const m=await (await fetch(s.url+'/.well-known/oauth-authorization-server')).json();assert.equal(m.issuer,issuer);assert.equal(m.authorization_response_iss_parameter_supported,true);
 const mcp=async(method,params={},token)=>{const response=await fetch(s.url+'/mcp',{method:'POST',headers:{'content-type':'application/json',accept:'application/json, text/event-stream',...(token?{authorization:'Bearer '+token}:{})},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params})});return {status:response.status,headers:response.headers,body:await response.json()};};
 const init=await mcp('initialize',{protocolVersion:'2025-06-18',capabilities:{},clientInfo:{name:'test',version:'1'}});
 assert.equal(init.status,200);assert.equal(init.body.result.serverInfo.name,'morpheus-cloud-mcp');
 const list=await mcp('tools/list');assert.ok(list.body.result.tools.some(t=>t.name==='save_graph'));
 assert.ok(list.body.result.tools.find(t=>t.name==='list_projects')._meta.securitySchemes);
 const resources=await mcp('resources/list');assert.equal(resources.body.result.resources[0].mimeType,'text/html;profile=mcp-app');
 const read=await mcp('resources/read',{uri:'ui://morpheus/workspace.html'});assert.match(read.body.result.contents[0].text,/<!doctype html>/);
 assert.equal((await mcp('tools/call',{name:'list_projects',arguments:{}})).status,401);
 assert.equal((await mcp('tools/call',{name:'service_status',arguments:{}},'x'.repeat(43))).status,401);
 const create=await mcp('tools/call',{name:'create_project',arguments:{name:'HTTP project',idempotency_key:'http-create-001'}},s.token);
 assert.equal(create.status,200);assert.equal(create.body.result.isError,undefined);assert.ok(create.body.result.structuredContent.id);
 const project=create.body.result.structuredContent;
 assert.equal((await mcp('tools/call',{name:'open_project',arguments:{project_id:project.id,owner_user_id:users[1]}},s.token)).body.result.isError,true);
 const instructions=await mcp('tools/call',{name:'read_workflow_instruction',arguments:{path:'skills/graph_cast/emit.md',length:100}},s.token);
 assert.equal(instructions.body.result.structuredContent.text.length,100);assert.match(instructions.body.result.structuredContent.adaptation,/cannot see complete ChatGPT history/);
 assert.equal((await fetch(s.url+'/widget/../reference/manifest.json')).status,404);
 assert.equal((await fetch(s.url+'/oauth/connections',{headers:{origin:'https://evil.test',authorization:'Bearer fixture-supabase'}})).status,403);
 }finally{await s.close();}
});
test('HTTP OAuth flow with explicitly mocked external Supabase identity and real database state',async()=>{
 const s=await stack();try{
 const post=async(path,body,origin,token)=>{const r=await fetch(s.url+path,{method:'POST',headers:{'content-type':'application/json',...(origin?{origin}:{}),...(token?{authorization:'Bearer '+token}:{})},body:JSON.stringify(body)});return {status:r.status,body:await r.json().catch(()=>({}))};};
 for(const uri of ['https://evil.test/callback','https://user@chatgpt.com/connector_platform_oauth_redirect','https://chatgpt.com/connector_platform_oauth_redirect#fragment'])assert.equal((await post('/oauth/register',{redirect_uris:[uri]})).status,400);
 assert.equal((await post('/oauth/consent',{request:'x'.repeat(43),decision:'allow'},undefined,'fixture-supabase')).status,403);
 const client=(await post('/oauth/register',{redirect_uris:[redirect]})).body.client_id;
 const verifier='v'.repeat(43),params={client_id:client,redirect_uri:redirect,resource:issuer+'/mcp',response_type:'code',state:'state',code_challenge:challenge(verifier),code_challenge_method:'S256',scope:'projects:read projects:write'};
 const authorize=async p=>fetch(s.url+'/oauth/authorize?'+new URLSearchParams(p),{redirect:'manual'});
 assert.equal((await authorize({...params,code_challenge_method:'plain'})).status,400);
 assert.equal((await authorize({...params,client_id:'missing'})).headers.get('location'),null);
 const response=await authorize(params);assert.equal(response.status,302);
 const request=new URLSearchParams(new URL(response.headers.get('location')).hash.split('?')[1]).get('request');
 const consent=await post('/oauth/consent',{request,decision:'allow'},home,'fixture-supabase');
 assert.equal(consent.status,200);const result=new URL(consent.body.redirect);assert.equal(result.searchParams.get('iss'),issuer);
 const exchange={grant_type:'authorization_code',client_id:client,redirect_uri:redirect,resource:issuer+'/mcp',code:result.searchParams.get('code'),code_verifier:verifier};
 assert.equal((await post('/oauth/token',{...exchange,resource:'https://evil.test/mcp'})).status,400);
 assert.equal((await post('/oauth/token',{...exchange,code_verifier:'b'.repeat(43)})).status,400);
 const tokens=await post('/oauth/token',exchange);assert.equal(tokens.status,200);assert.equal(tokens.body.expires_in,900);
 assert.equal((await post('/oauth/token',exchange)).status,400);
 assert.equal((await s.repo.gateway(tokens.body.access_token,'list_projects',{},issuer+'/mcp')).projects.length,0);
 assert.equal((await post('/oauth/token',{grant_type:'refresh_token',client_id:'wrong-client',resource:issuer+'/mcp',refresh_token:tokens.body.refresh_token})).status,400);
 const rotated=await post('/oauth/token',{grant_type:'refresh_token',client_id:client,resource:issuer+'/mcp',refresh_token:tokens.body.refresh_token});
 assert.equal(rotated.status,200);
 const denialResponse=await authorize({...params,state:'denied-state'});
 const denyRequest=new URLSearchParams(new URL(denialResponse.headers.get('location')).hash.split('?')[1]).get('request');
 const denied=new URL((await post('/oauth/consent',{request:denyRequest,decision:'deny'},home,'fixture-supabase')).body.redirect);
 assert.equal(denied.searchParams.get('error'),'access_denied');assert.equal(denied.searchParams.get('state'),'denied-state');assert.equal(denied.searchParams.get('iss'),issuer);assert.equal(denied.searchParams.has('code'),false);
 assert.equal((await post('/oauth/token',{grant_type:'refresh_token',client_id:client,resource:issuer+'/mcp',refresh_token:tokens.body.refresh_token})).status,400);
 await assert.rejects(s.repo.gateway(rotated.body.access_token,'list_projects',{},issuer+'/mcp'),/unauthorized/);
 }finally{await s.close();}
});

test('fresh HTTP service instance retains DB-backed capabilities and durable projects',async()=>{
 const s=await stack();let restarted;try{
 const project=await s.repo.gateway(s.token,'create_project',{idempotency_key:'restart-0001',manifest:{name:'Retained',scope:'film',mediaStyle:'live_clear',aspectRatio:'16:9',creativeFreedom:'balanced'},onboarding:{projectScope:'film',mediaStyle:'live_clear',aspectRatio:'16:9',creativeFreedom:'balanced'}},issuer+'/mcp');
 assert.equal((await s.db.query('select hash from public.mwcp_tokens where hash=$1',[s.token])).rows.length,0);
 await new Promise(r=>s.server.close(r));
 restarted=createApp({env:{PLUGIN_ORIGIN:issuer,HOMEPAGE_ORIGIN:home,NODE_ENV:'test'},repo:makeRepo(s.db)}).listen(0,'127.0.0.1');
 await new Promise(r=>restarted.on('listening',r));
 const response=await fetch('http://127.0.0.1:'+restarted.address().port+'/mcp',{method:'POST',headers:{'content-type':'application/json',accept:'application/json, text/event-stream',authorization:'Bearer '+s.token},body:JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'open_project',arguments:{project_id:project.id}}})});
 const result=await response.json();assert.equal(result.result.structuredContent.id,project.id);
 }finally{if(restarted)await new Promise(r=>restarted.close(r));await s.close();}
});
