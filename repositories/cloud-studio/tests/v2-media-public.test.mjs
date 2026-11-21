import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createV2CompositionStore } from '../studio/v2-store.mjs';
import { createMediaHost } from '../studio/v2-media-host.mjs';
import { createMediaRuntimePort } from '../studio/v2-media-runtime-port.mjs';
import { createRuntimeDispatcher, createRuntimeClient, createMcpHost, startHttpServer, runCli, OPERATION_CATALOG, buildToolDescriptors } from '@morpheus/runtime';

const owner='aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa';
const packetDigest='a'.repeat(64);
const query={contract:'media.job_query/1',submissionRequestId:'original_send'};
const submit={contract:'media.submit_prepared/1',packetId:'packet_fixture',packetDigest,kind:'image',connectionProvider:'higgsfield_connector'};
const receipt={media_job_id:'job_fixture',request_id:'original_send',packet_id:'packet_fixture',owner_status:'submitted',model_or_endpoint:'nano_banana_2_1',measured_review_status:'not_run'};
async function removeOwnedTemp(dir){const relative=path.relative(path.resolve(os.tmpdir()),path.resolve(dir));assert.ok(relative&&!relative.startsWith('..')&&!path.isAbsolute(relative));await fs.rm(dir,{recursive:true,force:true});}

test('normal Studio submission reads the frozen owner manifest; stale or caller-overridden packets never submit',async()=>{
 const dataDir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-owned-submit-'));
 try{
  const entries=[];const manifest={image:{kind:'image',modelId:'nano_banana_2_1',payload:{prompt:'frozen complete direction',resolution:'4K'}},timing:{mode:'native'}};
  const execution={
   async getPacket(ctx,id){entries.push({type:'packet',ctx,id});return {packetId:id,packetDigest,manifest,metadata:{storyRevision:3,spatialRevision:4}};},
   async submit(ctx,command){entries.push({type:'submit',ctx,command});return {jobId:'job_fixture',requestId:command.requestId,packetId:command.packetId,kind:command.kind,status:'submitted',modelId:'nano_banana_2_1',reviewStatus:'not_run',metadata:command.metadata};},
   async get(ctx,id){entries.push({type:'read',ctx,id});return {jobId:id,requestId:'original_send',packetId:'packet_fixture',kind:'image',status:'submitted',modelId:'nano_banana_2_1',reviewStatus:'not_run'};},
   async reconcile(ctx,args){entries.push({type:'reconcile',ctx,args});return {jobId:args.jobId,requestId:'original_send',packetId:'packet_fixture',kind:'image',status:'blocked',modelId:'nano_banana_2_1',reviewStatus:'flagged',diagnosticCode:'collected_media_unreadable',asset:{assetId:'invalid_kept_for_inspection',sha256:'b'.repeat(64),byteSize:4,mimeType:'image/png'}};},
  };
  const store=createV2CompositionStore({dataDir,env:{MORPHEUS_VAULT_MASTER_KEY:'0'.repeat(64)},mediaExecution:execution,
   spatialOwner:{async read(){return {revision:4};}},spatialContext:async(projectId,userId)=>({projectId,ownerAuthId:userId}),
   mediaContext:async(projectId,userId,options)=>({projectId,ownerAuthId:userId,expectedEpoch:7,access:options?.access??'write'})});
  const project=await store.createProject('frozen fixture');
  const file=path.join(dataDir,'v2-store/projects',project.project_id+'.json');
  const state=JSON.parse(await fs.readFile(file,'utf8'));state.story.revision=3;state.spatial.revision=4;
  state.production.shot_packets=[{packet_id:'packet_fixture',compiledPromptText:'POISONED DISPLAY CACHE',dispatch_manifest:{image:{payload:{prompt:'POISONED DISPLAY CACHE'}}}}];
  await fs.writeFile(file,JSON.stringify(state));
  const args={...submit,requestId:'original_send'};
  const result=await store.dispatchGeneration(project.project_id,args,owner);
  assert.equal(result.generation.owner_status,'submitted');assert.equal(result.generation.packet_id,'packet_fixture');
  const sent=entries.find(e=>e.type==='submit');assert.equal(sent.ctx.ownerAuthId,owner);assert.equal(sent.command.packetId,'packet_fixture');assert.equal(sent.command.request,undefined);assert.equal(sent.command.requestId,'original_send');
  await assert.rejects(store.dispatchGeneration(project.project_id,{...args,packetDigest:'b'.repeat(64)},owner),/shot_packet_digest_mismatch/);
  await assert.rejects(store.dispatchGeneration(project.project_id,{...args,prompt:'override'},owner),/prepared_input_override_forbidden/);
  state.story.revision=5;await fs.writeFile(file,JSON.stringify(state));
  await assert.rejects(store.dispatchGeneration(project.project_id,args,owner),/current_shot_manifest_required/);
  assert.equal(entries.filter(e=>e.type==='submit').length,1);
  await store.readGenerationJob(project.project_id,{jobId:'job_fixture'},owner);assert.equal(entries.at(-1).ctx.access,'read');
  const collected=await store.pollGenerationJob(project.project_id,{jobId:'job_fixture'},owner);
  assert.equal(collected.generation.status,'blocked','unreadable bytes are not a completed artifact');assert.equal(collected.generation.measured_review_status,'flagged');
 }finally{await removeOwnedTemp(dataDir);}
});

test('hosted Media never silently chooses local filesystem storage',()=>{
 const base={sql:{},mediaApi:{createMediaStore(){throw new Error('must fail before creating owner');},createAssetRegistrationPort(){}},resolveProjectAccess:async()=>({}),dataDir:'unused'};
 for(const env of [{NODE_ENV:'production'},{RAILWAY_PROJECT_ID:'fixture'},{NODE_ENV:'production',MORPHEUS_ASSET_BACKEND:'local-parity-fs'}]){
  assert.throws(()=>createMediaHost({...base,env}),/hosted_media_durable_storage_required/);
 }
});

test('HTTP SDK CLI and MCP use the typed owned submit/read/reconcile adapter, including paused dispatch collection',async()=>{
 const calls=[];let dispatchPaused=false;
 const store={
  async dispatchGeneration(projectId,payload,userId){calls.push({type:'submit',projectId,payload,userId});return {generation:receipt};},
  async readGenerationJob(projectId,payload,userId){calls.push({type:'read',projectId,payload,userId});return {generation:receipt};},
  async pollGenerationJob(projectId,payload,userId){calls.push({type:'reconcile',projectId,payload,userId});return {generation:{...receipt,owner_status:'collected_unlinked',assetId:'owned_output'}};},
 };
 const port=createMediaRuntimePort({store,enabled:true});
 // Hook fixture models a stopped new-send boundary. Real durable/pre-send policy
 // and owner fencing are exercised separately in the Postgres receipt proof.
 const hookDispatcher={async dispatchBoundary({boundary}){return boundary==='effect.prestart'&&dispatchPaused?{ok:false,denialCode:'candidate_emergency_stop'}:{ok:true};}};
 const dispatcher=createRuntimeDispatcher({hookDispatcher,v2Ports:{media:port}});
 const auth={ownerAuthId:owner,principalId:owner,projectId:'project_fixture'};
 const client=createRuntimeClient({dispatcher,authContext:auth});
 const first=await client.media.submitPrepared(submit,{requestId:'original_send'});
 assert.equal(first.outcome,'applied',JSON.stringify(first));assert.equal(first.data.jobId,'job_fixture');assert.equal(calls.at(-1).userId,owner);assert.equal(calls.at(-1).payload.requestId,'original_send');
 const alias=await client.media.prepareShot(submit,{requestId:'legacy_fixture'});assert.equal(alias.data.jobId,first.data.jobId);
 const invalid=await client.media.submitPrepared({...submit,DARK_LAUNCH:false},{requestId:'malicious_policy'});
 assert.equal(invalid.outcome,'failed');assert.equal(invalid.error.code,'invalid_media_operation_contract');assert.equal(calls.filter(c=>c.type==='submit').length,2);
 const missingPort=createRuntimeDispatcher({hookDispatcher});
 const unavailable=await missingPort.dispatch({contract:'runtime.command/1',contractVersion:'1.0.0',operation:'media.reconcileJob',projectId:auth.projectId,requestId:'unavailable',payload:query},auth);
 assert.equal(unavailable.outcome,'blocked');assert.equal(unavailable.error.code,'media_execution_owner_unavailable');
 const http=await startHttpServer({dispatcher,authenticateRequest:async()=>auth});
 try{
  const remote=createRuntimeClient({baseUrl:http.baseUrl,authContext:auth});
  const read=await remote.media.readJob(query,{requestId:'http_read'});assert.equal(read.outcome,'applied');assert.equal(read.data.requestId,'original_send');
  const output=[],errors=[];
  const code=await runCli(['command','--operation','media.readJob','--payload',JSON.stringify(query),'--project',auth.projectId,'--owner',owner,'--request-id','cli_read','--json'],{dispatcher,stdout:x=>output.push(x),stderr:x=>errors.push(x)});
  assert.equal(code,0,errors.join('\n'));assert.equal(JSON.parse(output[0]).data.jobId,'job_fixture');
  const mcp=createMcpHost({dispatcher,authContext:auth});
  const tools=await mcp.handleRpcMessage({jsonrpc:'2.0',id:1,method:'tools/list'});
  const legacy=tools.result.tools.find(x=>x.name==='media.prepareShot');assert.match(legacy.description,/Deprecated legacy alias/);
  const current=tools.result.tools.find(x=>x.name==='media.submitPrepared');assert.equal(current.inputSchema.properties.payload.additionalProperties,false);assert.ok(current.inputSchema.properties.payload.required.includes('packetDigest'));
  const descriptor=buildToolDescriptors().find(x=>x.toolName==='media.prepareShot');assert.equal(descriptor.aliasOf,'media.submitPrepared');assert.equal(descriptor.deprecated,true);
  assert.equal(OPERATION_CATALOG.find(x=>x.operation==='media.reconcileJob').effectClass,'write_domain');
  dispatchPaused=true;
  const denied=await remote.media.submitPrepared(submit,{requestId:'denied_new'});assert.equal(denied.outcome,'blocked');assert.equal(calls.filter(c=>c.type==='submit').length,2);
  const reconciled=await remote.media.reconcileJob(query,{requestId:'collect_after_stop'});assert.equal(reconciled.outcome,'applied');assert.equal(reconciled.data.status,'collected_unlinked');
  const mcpResult=await mcp.handleRpcMessage({jsonrpc:'2.0',id:2,method:'tools/call',params:{name:'media.reconcileJob',arguments:{projectId:auth.projectId,requestId:'mcp_collect_after_stop',payload:query}}});
  assert.equal(mcpResult.result.isError,false,JSON.stringify(mcpResult));assert.equal(calls.filter(c=>c.type==='reconcile').length,2);
  const badQuery=await remote.media.readJob({...query,jobId:'also_specified'},{requestId:'ambiguous_query'});assert.equal(badQuery.outcome,'failed');
 }finally{await http.close();}
});
