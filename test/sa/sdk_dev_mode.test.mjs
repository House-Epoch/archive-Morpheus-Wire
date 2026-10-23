import test from 'node:test';
import assert from 'node:assert/strict';
import {createSdkBridge} from '../../service/sdk/bridge.mjs';
import {createMemoryStore} from '../../service/sa/store/memory.mjs';
import {createUser,createProject} from '../../service/sa/projects.mjs';
import {issueToken} from '../../service/sa/auth.mjs';
import {startStoryAtom} from '../helpers/sa_server.mjs';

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
