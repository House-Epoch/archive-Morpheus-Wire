import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { createHash } from 'node:crypto';
import { modelTools, runTool } from './tools.mjs';
import { SHARED_CONTRACT } from './chat-instructions.mjs';
import { EXTERNAL_PERSON, EXTERNAL_BEARER, executeExternalTool, createExternalIdentity, mountExternalAgent, resolveOperation, apiCatalog } from './external-agent.mjs';
const secret='s'.repeat(40),token='t'.repeat(43),scopes=['projects:read','projects:write','media:read','media:write'];
const person={id:'owner',email:'owner@example.test',scopes,[EXTERNAL_BEARER]:token};
const auth={authorization:'Bearer '+token,'x-studio-service-authorization':'Bearer '+secret,'content-type':'application/json'};

test('successful project deletion never recreates its erased chat with an external receipt',async()=>{
  let writes=0;
  const result=await executeExternalTool({person,project:'project_p',ctx:{store:{appendChat:async()=>{writes++;}}},
    name:'projects',args:{action:'delete',project_id:'project_p',confirm_project_id:'project_p'},
    runTool:async ctx=>{assert.equal(ctx.external,true);return {ok:true,data:{deleted:true}};},formatResult:()=>{throw Error('must not persist after deletion');}});
  assert.equal(writes,0);assert.equal(result.external_receipt.status,'project_deleted');
});

test('OAuth identity uses the verified connection owner and confirmed account',async()=>{
  let digest,owner;
  const verify=createExternalIdentity({profileFor:async t=>{assert.equal(t,token);return {user_id:'native_owner',scopes};},connectionFor:async h=>{digest=h;return {owner_user_id:'owner',resource:'https://sdk.test/mcp'};},userFor:async id=>{owner=id;return {id,email_confirmed_at:'2026-01-01'};},audiences:new Set(['https://sdk.test/mcp'])});
  const p=await verify({headers:auth});assert.equal(owner,'owner');assert.equal(digest,createHash('sha256').update(token).digest('hex'));assert.equal(p.id,'owner');assert.equal(p[EXTERNAL_BEARER],token);
  await assert.rejects(()=>verify({headers:{authorization:'Bearer forged'}}),/invalid_token/);
  const denied=createExternalIdentity({profileFor:async()=>({user_id:'native',scopes}),connectionFor:async()=>({owner_user_id:'other',resource:'https://wrong.test/mcp'}),userFor:async()=>({id:'owner',email_confirmed_at:'yes'}),audiences:new Set(['https://sdk.test/mcp'])});
  await assert.rejects(()=>denied({headers:auth}),/invalid_audience/);
});

test('real handlers, scopes, frozen approvals, concurrency and binary delivery',async t=>{
  const app=express();let origin,ran=0,snapshot={image_id:'i_1',manifest_hash:'hash_1',cost:5};
  const external=mountExternalAgent(app,{json:express.json({limit:'36mb'}),serviceToken:secret,verifyPerson:async req=>req.headers.authorization==='Bearer '+token?person:{...person,id:'other',scopes:['projects:read','media:read']},modelTools:()=>[{type:'function',function:{name:'fill_fields',description:'Fill fields',parameters:{type:'object',properties:{node:{type:'string'}},required:['node'],additionalProperties:false}}}],executeTool:async(p,b)=>({same_context:p.id,args:b.arguments}),publicOrigin:'https://studio.test',loopbackOrigin:'http://127.0.0.1:1',fetchImpl:(u,o)=>fetch(String(u).replace('http://127.0.0.1:1/',origin+'/'),o),sourceCommit:'commit'});
  app.use(express.json());
  const own=req=>assert.equal(req[EXTERNAL_PERSON].id,'owner');
  app.get('/studio-api/projects',(req,res)=>{own(req);res.json({projects:[{project_id:'project_1'}]});});
  app.patch('/studio-api/projects/:id',(req,res)=>{own(req);res.json({id:req.params.id,body:req.body});});
  app.get('/studio-api/images/:id',(req,res)=>{own(req);res.json(snapshot);});
  app.post('/studio-api/images/:id/approve',async(req,res)=>{own(req);ran++;await new Promise(r=>setTimeout(r,30));res.json({approved:true,body:req.body});});
  app.get('/studio-api/images/:id/file',(req,res)=>{own(req);res.type('image/png').send(Buffer.from([1,2,3,4]));});
  app.post('/studio-api/providers/:id/connect',(_req,res)=>res.json({should_not_run:true}));
  app.post('/studio-api/chat',(_req,res)=>res.json({should_not_run:true}));
  app.post('/studio-api/serve/openai',(_req,res)=>res.json({should_not_run:true}));
  const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.once('listening',r));origin='http://127.0.0.1:'+server.address().port;t.after(()=>new Promise(r=>server.close(r)));
  const send=async(path,body,headers=auth)=>{const r=await fetch(origin+'/studio-api/external/'+path,{method:body===undefined?'GET':'POST',headers,...(body===undefined?{}:{body:JSON.stringify(body)})});return {status:r.status,value:await r.json()};};
  assert.equal((await send('catalog',undefined,{})).status,403);
  const c=(await send('catalog')).value;
  assert.ok(c.api_operations.some(x=>x.operation==='GET /studio-api/projects'));
  assert.ok(!c.api_operations.some(x=>/connect|serve|chat$/.test(x.operation)));
  assert.equal((await send('invoke',{operation:'GET /studio-api/projects'})).value.projects[0].project_id,'project_1');
  const patch=await send('invoke',{operation:'PATCH /studio-api/projects/:id',path_parameters:{id:'project_1'},body:{name:'new'}});assert.equal(patch.value.body.name,'new');
  assert.throws(()=>resolveOperation(apiCatalog(app),{operation:'PATCH /studio-api/projects/:id',path_parameters:{id:'../other'}}),/invalid_path_parameter/);
  assert.equal((await send('invoke',{operation:'POST /studio-api/images/:id/approve',path_parameters:{id:'i_1'},body:{manifest_hash:'hash_1'}})).status,409);assert.equal(ran,0);
  const direct=await fetch(origin+'/studio-api/external/api/images/i_1/approve',{method:'POST',headers:auth,body:'{}'});assert.equal(direct.status,409);
  assert.equal((await send('tool',{name:'fill_fields',arguments:{node:'cast_1'}})).value.same_context,'owner');
  assert.equal((await send('tool',{name:'fill_fields',arguments:{}},{...auth,authorization:'Bearer '+'r'.repeat(43)})).status,403);
  const request={operation:'POST /studio-api/images/:id/approve',path_parameters:{id:'i_1'},body:{manifest_hash:'hash_1'}};
  const presented=(await send('action',{action:'present',request})).value;assert.equal(presented.canonical_review.cost,5);
  const confirmation={action:'confirm',presentation_id:presented.presentation_id,decision:'approve',channel:'chat',person_quote:'Sí, apruébala.',in_reply_to_presented_review:true};
  assert.equal((await send('action',{...confirmation,in_reply_to_presented_review:false})).status,400);
  const both=await Promise.all([send('action',confirmation),send('action',confirmation)]);assert.equal(ran,1);assert.ok(both.some(r=>r.value.status==='delivered'));
  await send('action',confirmation);assert.equal(ran,1);
  const stale=(await send('action',{action:'present',request})).value;snapshot={...snapshot,manifest_hash:'changed'};
  assert.equal((await send('action',{...confirmation,presentation_id:stale.presentation_id})).status,409);assert.equal(ran,1);
  const declined=(await send('action',{action:'present',request})).value;assert.equal((await send('action',{...confirmation,presentation_id:declined.presentation_id,decision:'decline',person_quote:'No.'})).value.status,'declined');assert.equal(ran,1);
  const binary=(await send('invoke',{operation:'GET /studio-api/images/:id/file',path_parameters:{id:'i_1'}})).value;assert.equal(binary.mime_type,'image/png');assert.equal(binary.bytes,4);
  const url=binary.delivery_url.replace('https://studio.test',origin);const delivered=await fetch(url);assert.deepEqual([...new Uint8Array(await delivered.arrayBuffer())],[1,2,3,4]);
});


test('external calls save Studio card receipts and source context without starting the Studio agent',async()=>{
  const entries=[];let calls=0,invalidated=0;
  const ctx={store:{readChat:async()=>[{role:'user',content:'previous person message'}],appendChat:async(_u,_p,rows)=>entries.push(...rows)},onLateToolResult:()=>{throw Error('Studio model must not run');},invalidateStoryCache:()=>{invalidated++;}};
  const formatResult=(c,r)=>({row:{role:'tool',tool_call_id:c.id,name:c.name,ok:r.ok,content:JSON.stringify(r.data),structured:r.data}});
  const runTool=async(c,name,args)=>{calls++;assert.equal(c.onLateToolResult,undefined);assert.equal(c.message,'Exact person source');assert.equal((await c.store.readChat('owner','project_1')).at(-1).content,'Exact person source');assert.equal(name,'fill_fields');assert.equal(args.node,'cast_1');return {ok:true,data:{card:'saved_card'}};};
  const r=await executeExternalTool({person,project:'project_1',ctx,name:'fill_fields',args:{node:'cast_1'},message:'Exact person source',runTool,formatResult});
  assert.equal(r.external_receipt.status,'saved');assert.equal(calls,1);assert.equal(invalidated,1);assert.equal(entries[0].content,'Exact person source');assert.equal(entries[1].tool_calls[0].id,entries[2].tool_call_id);assert.equal(entries[2].structured.card,'saved_card');
  let writes=0;
  const lost=await executeExternalTool({person,project:'project_1',ctx:{...ctx,store:{readChat:async()=>[],appendChat:async()=>{writes++;throw Error('lost receipt');}}},name:'fill_fields',args:{node:'cast_1'},message:'Exact person source',runTool,formatResult});
  assert.equal(lost.ok,true);assert.equal(lost.external_receipt.status,'persistence_pending');assert.equal(lost.external_receipt.retry_operation,false);assert.equal(calls,2);
});


test('concurrent operations persist adjacent call/result pairs in completion order',async()=>{
  const entries=[],release={};const person={id:'owner'};let readyResolve,started=0;const ready=new Promise(r=>{readyResolve=r;});
  const ctx={store:{readChat:async()=>[{role:'user',content:'previous person message'}],appendChat:async(_u,_p,rows)=>entries.push(...rows)}};
  const formatResult=(c,r)=>({row:{role:'tool',tool_call_id:c.id,ok:r.ok,structured:r.data}});
  const runTool=async(_ctx,_name,args)=>{await new Promise(r=>{release[args.node]=r;if(++started===2)readyResolve();});return {ok:true,data:{node:args.node}};};
  const a=executeExternalTool({person,project:'p',ctx,name:'fill_fields',args:{node:'a'},message:'First',runTool,formatResult});
  const b=executeExternalTool({person,project:'p',ctx,name:'fill_fields',args:{node:'b'},message:'Second',runTool,formatResult});
  await ready;release.b();await b;release.a();await a;
  assert.equal(entries[0].content,'Second');assert.equal(entries[1].tool_calls[0].id,entries[2].tool_call_id);
  assert.equal(entries[3].content,'First');assert.equal(entries[4].tool_calls[0].id,entries[5].tool_call_id);
});


test('external workspace plan_trailer uses the registered typed tool and preserves owner polling/errors',async t=>{
  const app=express();let origin,mode='running';const ownerCalls=[];
  const external=mountExternalAgent(app,{json:express.json({limit:'36mb'}),serviceToken:secret,
    verifyPerson:async()=>person,modelTools,executeTool:async(p,b)=>{
      assert.equal(p.id,'owner');
      assert.equal(b.project_id,'project_1');
      const ctx={person:p,project:b.project_id,workspaceId:'workspace_1',store:{appendChat:async()=>{}},
        sa:async(name,args)=>{ownerCalls.push(['sa',name,args]);return {structuredContent:{current_workspace_id:'workspace_1'}};},
        morpheus:async(name,args)=>{ownerCalls.push(['mw',name,args]);if(mode==='error')throw Error('owner_unavailable');return {structuredContent:{status:'running',poll_after_seconds:9,next_action:'poll_plan',arrangement:{time_points:['time_point_0001']}}};}};
      const result=await runTool(ctx,b.name,b.arguments);
      return {ok:result.ok,data:result.data};
    },publicOrigin:'https://studio.test',loopbackOrigin:'http://127.0.0.1:1',sourceCommit:'commit'});
  app.use(express.json());
  const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.once('listening',r));origin='http://127.0.0.1:'+server.address().port;t.after(()=>new Promise(r=>server.close(r)));
  const catalogResponse=await fetch(origin+'/studio-api/external/catalog',{headers:auth});const catalog=await catalogResponse.json();
  const schemas=catalog.tools.map(t=>t.function??t);
  const workspace=schemas.find(t=>t.name==='workspace');
  assert.ok(workspace);assert.ok(workspace.parameters.properties.action.enum.includes('plan_trailer'));
  assert.ok(!schemas.some(t=>['studio_workspace','morpheus_plan_trailer'].includes(t.name)));
  // One contract (owner decision 2026-11-11): the catalog's instructions are the shared contract plus a pointer to the Story Atom connector.
  assert.ok(catalog.instructions.startsWith(SHARED_CONTRACT));
  assert.match(catalog.instructions,/Story Atom connector: its contract \(get_workflow_contract, get_skill\) is the one rule set/);
  assert.doesNotMatch(catalog.instructions,/Recommended flow|Three-layer model|Pre-graph & direct graph/);
  const invoke=async()=>fetch(origin+'/studio-api/external/tool',{method:'POST',headers:auth,body:JSON.stringify({name:'workspace',project_id:'project_1',arguments:{action:'plan_trailer',runtime_seconds:60}})});
  let response=await invoke(),value=await response.json();
  assert.equal(response.status,200);assert.equal(value.data.status,'running');assert.equal(value.data.poll_after_seconds,9);assert.equal(value.data.next_action,'poll_plan');
  assert.deepEqual(ownerCalls.filter(c=>c[0]==='mw').at(-1),['mw','plan_trailer',{project_id:'project_1',workspace_id:'workspace_1',target_seconds:60}]);
  assert.ok(ownerCalls.some(c=>c[0]==='sa'&&c[1]==='story_atom_workspace'&&c[2].action==='arrangement'));
  mode='error';response=await invoke();value=await response.json();
  assert.equal(response.status,200);assert.equal(value.data.error,'owner_unavailable');assert.equal(value.ok,false);
});
