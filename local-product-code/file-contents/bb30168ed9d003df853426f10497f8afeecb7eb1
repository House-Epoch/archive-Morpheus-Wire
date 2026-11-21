import test from 'node:test';
import assert from 'node:assert/strict';
import {createSdkBridge} from '../../service/sdk/bridge.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {issueToken} from '../../service/sa/auth.mjs';
import {startStoryAtom} from '../helpers/sa_server.mjs';
import {withDevDefaults} from '../../service/app.mjs';

// DEV MODE = SA_DEV_USER set and no SERVICE_TOKEN (service/app.mjs identify, service/sdk/bridge.mjs)
async function fixture(){
  const store=createMemoryStore(),u=await createUser(store,{name:'Dev'}),other=await createUser(store,{name:'Other'});
  const p=await createProject(store,{owner_id:u.id,name:'Dev project'});
  const q=await createProject(store,{owner_id:other.id,name:'Foreign project'});
  return {store,u,p,q};
}
const open=(bridge,headers,project_id)=>bridge(headers,{jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id}}});

test('dev mode: open_workspace for the dev user project returns a local stream with a ticket',async()=>{
  const x=await fixture();
  const env={SA_DEV_USER:x.u.id,SA_PUBLIC_URL:'http://localhost:3210',RAILWAY_GIT_COMMIT_SHA:'dev-sha'};
  const bridge=createSdkBridge({store:x.store,env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async()=>Response.json({media:[],links:[],previews:{}})}});
  const r=await open(bridge,{},x.p.id);
  assert.equal(r.status,200);
  assert.equal(r.body.result.isError,undefined);
  const stream=r.body.result._meta.stream;
  assert.ok(stream,'stream present in dev mode');
  assert.ok(stream.url.startsWith('http://localhost:'),stream.url);
  assert.equal(stream.url,'http://localhost:3210/sdk/graph-stream');
  assert.equal(stream.project_id,x.p.id);
  assert.match(stream.token,/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/,'signed ticket');
  assert.ok(!JSON.stringify(r.body.result.structuredContent).includes(stream.token));
});

test('dev mode: a project owned by someone else is still refused (ownership unchanged)',async()=>{
  const x=await fixture();
  const env={SA_DEV_USER:x.u.id,SA_PUBLIC_URL:'http://localhost:3210'};
  const bridge=createSdkBridge({store:x.store,env,morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async()=>Response.json({media:[],links:[],previews:{}})}});
  const r=await open(bridge,{},x.q.id);
  assert.equal(r.body.result.structuredContent.code,'NO_SUCH_PROJECT');
  assert.equal(r.body.result._meta,undefined);
});

test('dev mode: 127.0.0.1 origin is accepted; a non-local http origin is not',async()=>{
  const x=await fixture();
  const mk=SA_PUBLIC_URL=>createSdkBridge({store:x.store,env:{SA_DEV_USER:x.u.id,SA_PUBLIC_URL},morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async()=>Response.json({media:[],links:[],previews:{}})}});
  const loop=(await open(mk('http://127.0.0.1:3210'),{},x.p.id)).body.result._meta.stream;
  assert.equal(loop.url,'http://127.0.0.1:3210/sdk/graph-stream');
  const remote=(await open(mk('http://storyatom.example'),{},x.p.id)).body.result._meta;
  assert.equal(remote.stream,undefined,'plain http to a remote host never gets a stream');
});

test('outside dev mode: http SA_PUBLIC_URL still has no stream and adapter auth is unchanged',async()=>{
  const x=await fixture();
  const token=(await issueToken(x.store,{user_id:x.u.id})).access_token;
  // SERVICE_TOKEN set => not dev mode, even with SA_DEV_USER present
  const withToken=createSdkBridge({store:x.store,env:{SERVICE_TOKEN:'service_secret_1234567890',SA_DEV_USER:x.u.id,SA_PUBLIC_URL:'http://localhost:3210'},morpheus:{},deps:{widgetHtml:'<html/>',fetchImpl:async()=>Response.json({media:[],links:[],previews:{}})}});
  const ok=await withToken({authorization:'Bearer service_secret_1234567890','x-storyatom-authorization':'Bearer '+token},{jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}});
  assert.equal(ok.body.result._meta.stream,undefined,'no stream outside dev mode');
  const noAdapter=await withToken({'x-storyatom-authorization':'Bearer '+token},{jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}});
  assert.equal(noAdapter.status,403,'no adapter token is still refused outside dev mode');
  // dev-env but without SA_DEV_USER: not dev mode
  const plain=createSdkBridge({store:x.store,env:{SA_PUBLIC_URL:'http://localhost:3210'},morpheus:{},deps:{widgetHtml:'<html/>'}});
  assert.equal((await plain({'x-storyatom-authorization':'Bearer '+token},{id:1,method:'tools/list'})).status,403);
});

// A checkout without the built widget (dist/graph-widget.html is a Dockerfile / CI artifact).
const missingWidget=new URL('./no-such-dir/graph-widget.html',import.meta.url);
const list=bridge=>bridge({},{jsonrpc:'2.0',id:1,method:'tools/list'});

test('dev mode with no SA_PUBLIC_URL and no built widget: tools/list, resources/read and open_workspace still answer',async()=>{
  const x=await fixture();
  const bridge=createSdkBridge({store:x.store,env:{SA_DEV_USER:x.u.id},morpheus:{},deps:{widgetFile:missingWidget,fetchImpl:async()=>Response.json({media:[],links:[],previews:{}})}});
  const r=await list(bridge);
  assert.equal(r.body.error,undefined,JSON.stringify(r.body.error));
  const tool=r.body.result.tools.find(t=>t.name==='open_workspace');
  assert.match(tool._meta.ui.resourceUri,/^ui:\/\/morpheus-wire\/workspace-[a-f0-9]{12}\.html$/);
  const page=await bridge({},{jsonrpc:'2.0',id:2,method:'resources/read',params:{uri:tool._meta.ui.resourceUri}});
  assert.match(page.body.result.contents[0].text,/not built/);
  const opened=await open(bridge,{},x.p.id);
  assert.equal(opened.body.result.isError,undefined);
  assert.ok(opened.body.result._meta.graph,'the graph is served');
  assert.equal(opened.body.result._meta.stream,undefined,'no SA_PUBLIC_URL in the bridge env: no stream origin (server.mjs defaults it, below)');
});

test('outside dev mode a missing widget build still fails tools/list (unchanged)',async()=>{
  const x=await fixture();
  const bridge=createSdkBridge({store:x.store,env:{SERVICE_TOKEN:'service_secret_1234567890',SA_PUBLIC_URL:'https://storyatom.example'},morpheus:{},deps:{widgetFile:missingWidget}});
  const r=await bridge({authorization:'Bearer service_secret_1234567890','x-storyatom-authorization':'Bearer '+(await issueToken(x.store,{user_id:x.u.id})).access_token},{jsonrpc:'2.0',id:1,method:'tools/list'});
  assert.equal(r.body.error.code,-32603);
});

test('withDevDefaults: dev mode with no SA_PUBLIC_URL names the local port (so open_workspace streams); every other env is unchanged',async()=>{
  for(const env of [{SA_DEV_USER:'user_ejdev',SA_PUBLIC_URL:'http://127.0.0.1:9'},{SA_DEV_USER:'user_ejdev',SERVICE_TOKEN:'s'},{SA_PUBLIC_URL:undefined},{}])
    assert.equal(withDevDefaults(env,3226),env);
  const x=await fixture();
  const env=withDevDefaults({SA_DEV_USER:x.u.id},3226);
  assert.equal(env.SA_PUBLIC_URL,'http://localhost:3226');
  const bridge=createSdkBridge({store:x.store,env,morpheus:{},deps:{widgetFile:missingWidget,fetchImpl:async()=>Response.json({media:[],links:[],previews:{}})}});
  assert.equal((await open(bridge,{},x.p.id)).body.result._meta.stream.url,'http://localhost:3226/sdk/graph-stream');
});

test('dev mode over the real HTTP route: POST /internal/sdk/mcp with no adapter secret, no user token, serves a local stream',async()=>{
  const x=await fixture();
  const srv=await startStoryAtom({store:x.store,env:{SERVICE_TOKEN:undefined,SA_DEV_USER:x.u.id,SA_PUBLIC_URL:'http://localhost:3210'},deps:{widgetHtml:'<html/>'}});
  try{
    const r=await fetch(srv.url+'/internal/sdk/mcp',{method:'POST',headers:{'content-type':'application/json'},
      body:JSON.stringify({jsonrpc:'2.0',id:7,method:'tools/call',params:{name:'open_workspace',arguments:{project_id:x.p.id}}})});
    assert.equal(r.status,200);
    const b=await r.json();
    assert.equal(b.id,7);
    assert.ok(b.result._meta.stream.url.startsWith('http://localhost:'),b.result._meta.stream.url);
    assert.ok(b.result._meta.stream.token);
  }finally{await srv.close();}
});
