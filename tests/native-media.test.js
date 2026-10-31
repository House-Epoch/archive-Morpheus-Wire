import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { callNativeMedia, nativeMediaCatalog } from '../src/core/native-media.js';
import { internalRoutes } from '../src/core/internal.js';
const scopes=['projects:read','projects:write','media:read','media:write'];
const project='project_native_test',workspace='workspace_test',owner='user_owner';
test('native catalog exposes real schemas, scopes and conservative annotations; no graph or approval handlers',()=>{
  const tools=nativeMediaCatalog(scopes).tools;
  const prepare=tools.find(t=>t.name==='prepare_provider_job');
  assert.ok(prepare.inputSchema.properties.route);
  assert.equal(prepare.annotations.readOnlyHint,false);
  assert.ok(prepare.securitySchemes[0].scopes.includes('media:write'));
  assert.ok(tools.some(t=>t.name==='request_wave_approval'));
  assert.ok(['reserve_media_upload','finalize_media_upload'].every(n=>tools.some(t=>t.name===n)),'uploads for hosts that hold bytes');
  assert.ok(!tools.some(t=>['select_media','refresh_media_preview'].includes(t.name)));
  assert.ok(!Object.keys(tools.find(t=>t.name==='import_exploration_image').inputSchema.properties).includes('safety'),'safety is the Studio only');
  assert.ok(tools.every(t=>!['save_graph','graph_node','approve','approve_wave','assemble_workspace'].includes(t.name)));
  assert.ok(!nativeMediaCatalog(['projects:read','media:read']).tools.some(t=>t.name==='prepare_provider_job'));
});
test('native calls enforce allowlist/scopes/schema and dispatch the actual board planner',async()=>{
  const who={owner,scopes};
  await assert.rejects(callNativeMedia({},who,'save_graph',{}),/unknown_tool/);
  await assert.rejects(callNativeMedia({},who,'approve',{}),/unknown_tool/);
  await assert.rejects(callNativeMedia({},{owner,scopes:['projects:read']},'request_wave_approval',{}),/invalid_scope/);
  await assert.rejects(callNativeMedia({},who,'plan_boards',{project_id:'bad',workspace_id:workspace,time_points:[]}));
  const out=await callNativeMedia({},who,'plan_boards',{project_id:project,workspace_id:workspace,time_points:[{time_point:'time_point_0001',location:'location_room'}]});
  assert.equal(out.data.boards.length,1);
  assert.equal(out.data.project_id,project);
});
test('native repository uses verified owner and unapproved jobs never dispatch',async()=>{
  let calls=[];
  const deps={config:{executionEnabled:true},repo:{
    wave:async(user,action,p)=>{calls.push({user,action,p});return {waves:[]};},
    execution:async(user,action,p)=>{calls.push({user,action,p});return {state:'prepared'};},
  },providers:{session:()=>assert.fail('unapproved request reached provider')}};
  await callNativeMedia(deps,{owner,scopes},'read_wave',{project_id:project,workspace_id:workspace});
  assert.equal(calls[0].user,owner);
  await assert.rejects(callNativeMedia(deps,{owner,scopes},'execute_provider_job',{project_id:project,job_id:'job_'+'a'.repeat(32),expected_version:1}),/APPROVAL_REQUIRED/);
  assert.deepEqual(calls.map(c=>c.user),[owner,owner]);
});
test('private native route requires service authentication and valid user; body cannot substitute owner',async t=>{
  const token='test-native-service-0123456789abcdef01234567';
  const app=express();app.use(express.json());
  internalRoutes(app,{config:{serviceToken:token},repo:{}});
  app.use((e,_q,res,_next)=>res.status(e.name==='ZodError'?400:e.status||500).json({error:e.name==='ZodError'?'invalid_request':e.message}));
  const server=app.listen(0,'127.0.0.1');await new Promise(r=>server.on('listening',r));t.after(()=>new Promise(r=>server.close(r)));
  const url='http://127.0.0.1:'+server.address().port+'/internal/native_media';
  const post=(headers,body)=>fetch(url,{method:'POST',headers:{'content-type':'application/json',...headers},body:JSON.stringify(body)});
  const body={action:'catalog',scopes};
  assert.equal((await post({},body)).status,401);
  assert.equal((await post({authorization:'Bearer '+token},body)).status,400);
  assert.equal((await post({authorization:'Bearer '+token,'x-user-id':owner},{...body,owner:'user_attacker'})).status,400);
  const r=await post({authorization:'Bearer '+token,'x-user-id':owner},body);
  assert.equal(r.status,200);assert.equal((await r.json()).contract,'morpheus.native-media/v1');
});
