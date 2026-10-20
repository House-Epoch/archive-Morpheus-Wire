import test from 'node:test';
import assert from 'node:assert/strict';
import {createSdkBridge} from '../../service/sdk/bridge.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createSupabaseStore} from '../../service/sa/store/supabase.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {issueToken} from '../../service/sa/auth.mjs';

async function fixture(){
  const store=createMemoryStore(),u=await createUser(store,{name:'Owner'}),other=await createUser(store,{name:'Other'});
  const p=await createProject(store,{owner_id:u.id,name:'Any new story'});
  const q=await createProject(store,{owner_id:other.id,name:'Private'});
  const token=(await issueToken(store,{user_id:u.id})).access_token;
  const env={SERVICE_TOKEN:'service_secret_1234567890',SDK_RESOURCE:'https://sdk.example/mcp',MW_INTERNAL_URL:'http://media.internal',RAILWAY_GIT_COMMIT_SHA:'test-sha'};
  const bridge=createSdkBridge({store,env,morpheus:{},deps:{widgetHtml:'<html>navigator</html>',fetchImpl:async(url)=>Response.json(url.endsWith('/internal/project_media')?{media:[],links:[],previews:{}}:{status:'ok'})}});
  const headers={authorization:'Bearer '+env.SERVICE_TOKEN,'x-storyatom-authorization':'Bearer '+token};
  const call=async(name,args={})=>(await bridge(headers,{jsonrpc:'2.0',id:1,method:'tools/call',params:{name,arguments:args}})).body.result;
  return {store,u,p,q,env,bridge,headers,call};
}
test('adapter preserves canonical project ids, checks ownership, and retires old graph writes',async()=>{
  const x=await fixture();
  const state=await x.call('get_project_state',{project_id:x.p.id});
  assert.equal(state.isError,undefined); assert.equal(state.structuredContent.project_id,x.p.id);
  assert.equal(state.structuredContent.workflow.stage,'waiting_for_source');
  const denied=await x.call('get_project_state',{project_id:x.q.id});
  assert.equal(denied.structuredContent.code,'NO_SUCH_PROJECT');
  const retired=await x.call('save_graph',{project_id:x.p.id,content:'ignored'});
  assert.equal(retired.structuredContent.code,'RETIRED_OR_UNKNOWN_TOOL');
  const singleton=await x.call('open_workspace',{});
  assert.equal(singleton.isError,undefined);
  assert.equal(singleton.structuredContent.project_id,x.p.id);
  assert.equal(singleton._meta.graph.project.id,x.p.id);
  const newProject=await createProject(x.store,{owner_id:x.u.id,name:'Another project'});
  const library=await x.call('open_workspace',{});
  assert.equal(library.structuredContent.selection_required,true);
  assert.deepEqual(library.structuredContent.projects.map(p=>p.project_id),[x.p.id,newProject.id]);
  const ws=await x.call('open_workspace',{project_id:x.p.id});
  assert.equal(ws._meta.graph.project.id,x.p.id);
  assert.equal(ws.structuredContent._meta,undefined);
});
test('bridge requires BOTH the adapter secret and a user credential; no identity header bypass',async()=>{
  const x=await fixture(),m={id:1,method:'tools/call',params:{name:'list_projects'}};
  assert.equal((await x.bridge({'x-user-id':x.u.id},m)).status,403);
  assert.equal((await x.bridge({authorization:x.headers.authorization,'x-user-id':x.u.id},m)).status,401);
  assert.equal((await x.bridge({...x.headers,authorization:'Bearer forged_service_1234567'},m)).status,403);
  const ro=(await issueToken(x.store,{user_id:x.u.id,scopes:['projects:read']})).access_token;
  const r=await x.bridge({...x.headers,'x-storyatom-authorization':'Bearer '+ro},{id:1,method:'tools/call',params:{name:'story_atom_projects',arguments:{action:'create',name:'No'}}});
  assert.equal(r.body.result.structuredContent.code,'FORBIDDEN_SCOPE');
});
test('verification receipt is durable, scoped and honest about untested generation',async()=>{
  const x=await fixture(),r=await x.call('verify_workspace',{project_id:x.p.id}),v=r.structuredContent;
  assert.equal(v.status,'connected');assert.equal(v.workflow_verified,false);
  assert.equal(v.checks.media_generation.status,'untested');
  assert.equal(v.git_sha,'test-sha');
  assert.equal((await x.store.get('sa_connection_checks',{id:v.id})).project_id,x.p.id);
  assert.equal((await x.call('get_connection_status',{project_id:x.q.id,verification_id:v.id})).structuredContent.code,'NO_SUCH_PROJECT');
  assert.equal((await x.call('get_connection_status',{project_id:x.p.id,verification_id:v.id})).structuredContent.id,v.id);
});
test('only canonical tools and explicit read aliases are listed',async()=>{
  const x=await fixture();
  const r=await x.bridge(x.headers,{id:1,method:'tools/list'});
  const names=r.body.result.tools.map(t=>t.name);
  assert.ok(names.includes('story_atom_submit'));assert.ok(names.includes('get_connection_status'));assert.ok(!names.includes('save_graph'));
  const widget=r.body.result.tools.find(t=>t.name==='open_workspace');
  assert.ok(!widget.inputSchema.required?.includes('project_id'));
  assert.match(widget._meta['openai/outputTemplate'],/^ui:\/\/morpheus-wire\/workspace-[a-f0-9]+\.html$/);
});
test('Supabase legacy verification enforces resource binding, account mapping, and hashes bearer',async()=>{
  const token='a'.repeat(43),calls=[];
  const make=(resource,users=[{id:'user_owner'}])=>createSupabaseStore({url:'https://db.example',key:'sb_secret_test',fetchImpl:async(url,init)=>{
    calls.push({url,init});
    return Response.json(url.includes('/rpc/')?{resource,sa_user_id:'user_owner',owner:'account',scopes:['projects:read']}:users);
  }});
  assert.equal((await make('https://wrong/mcp').verifyLegacySdkToken(token,'https://right/mcp')).active,false);
  assert.equal((await make('https://right/mcp',[]).verifyLegacySdkToken(token,'https://right/mcp')).active,false);
  assert.equal((await make('https://right/mcp').verifyLegacySdkToken(token,'https://right/mcp')).user_id,'user_owner');
  assert.ok(!JSON.stringify(calls).includes(token));
});
test('Supabase pagination handles a server cap smaller than the requested page and explicit limits',async()=>{
  const rows=Array.from({length:1203},(_,i)=>({id:String(i).padStart(6,'0'),project_id:'project_generic'})),calls=[];
  const s=createSupabaseStore({url:'https://db.example',key:'sb_secret_test',fetchImpl:async url=>{
    const u=new URL(url);calls.push(u);const offset=Number(u.searchParams.get('offset')||0);
    return Response.json(rows.slice(offset,offset+Math.min(137,Number(u.searchParams.get('limit')))));
  }});
  assert.equal((await s.list('sa_nodes',{project_id:'project_generic'})).length,1203);
  assert.equal((await s.list('sa_nodes',{}, {limit:250})).length,250);
  assert.deepEqual(await s.list('sa_nodes',{}, {limit:0}),[]);
  assert.ok(calls.every(u=>u.searchParams.get('order')==='project_id.asc,id.asc'));
});

test('Graph Navigator receives clean signed thumbnails from owner-scoped Morpheus handoff',async()=>{
 const x=await fixture();
 await x.store.insert('sa_nodes',{project_id:x.p.id,id:'character_test',name:'Test',kind:'characters',level:4,fields:{},time_points:[]});
 const requests=[];
 const bridge=createSdkBridge({store:x.store,env:x.env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async(url,init)=>{
   requests.push({url,init});
   return Response.json({media:[{media_id:'media_clean',status:'ready',mime_type:'image/png'}],links:[{node:'character_test',time_point:'time_point_0001',media_id:'media_clean',role:'reference'}],previews:{media_clean:'https://storage.example/clean.png'}});
 }}});
 const r=await bridge(x.headers,{id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}});
 assert.equal(r.body.result._meta.graph.nodes[0].thumbnail_url,'https://storage.example/clean.png');
 assert.ok(!JSON.stringify(r.body.result.structuredContent).includes('clean.png'));
 assert.equal(requests[0].init.headers['x-user-id'],x.u.id);
 assert.equal(JSON.parse(requests[0].init.body).project_id,x.p.id);
});

test('navigator stream ticket stays widget-only and CSP allows only its configured origin',async()=>{
 const x=await fixture();
 const bridge=createSdkBridge({store:x.store,env:{...x.env,SA_PUBLIC_URL:'https://sa.example'},morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async()=>Response.json({media:[],links:[],previews:{}})}});
 const result=(await bridge(x.headers,{id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}})).body.result;
 assert.equal(result._meta.stream.url,'https://sa.example/sdk/graph-stream');
 assert.equal(result._meta.stream.project_id,x.p.id);
 assert.ok(!JSON.stringify(result.structuredContent).includes(result._meta.stream.token));
 assert.ok(!JSON.stringify(result.content).includes(result._meta.stream.token));
 const catalog=(await bridge(x.headers,{id:2,method:'resources/list'})).body.result;
 const resource=(await bridge(x.headers,{id:3,method:'resources/read',params:{uri:catalog.resources[0].uri}})).body.result;
 assert.deepEqual(resource.contents[0]._meta['openai/widgetCSP'].connect_domains,['https://sa.example']);
});

test('connection verification probes the public SSE route without exposing its ticket',async()=>{
 const x=await fixture();
 const bridge=createSdkBridge({store:x.store,env:{...x.env,SA_PUBLIC_URL:'https://sa.example'},morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async url=>{
  if(url.endsWith('/sdk/graph-stream'))return new Response('event: snapshot\ndata: '+JSON.stringify({revision:'test',graph:{project:{id:x.p.id}}})+'\n\n',{headers:{'content-type':'text/event-stream'}});
  return Response.json(url.endsWith('/internal/project_media')?{media:[],links:[],previews:{}}:{status:'ok'});
 }}});
 const out=(await bridge(x.headers,{id:1,method:'tools/call',params:{name:'get_connection_status',arguments:{project_id:x.p.id}}})).body.result.structuredContent;
 assert.equal(out.checks.graph_stream.status,'passed');
 assert.equal(out.checks.widget_display.status,'untested');
 assert.equal(out.workflow_verified,false);
});
