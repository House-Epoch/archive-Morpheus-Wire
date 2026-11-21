import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import {createV2CompositionStore} from '../studio/v2-store.mjs';
import {createMediaRuntimePort} from '../studio/v2-media-runtime-port.mjs';
import {createRuntimeDispatcher,createRuntimeClient,createMcpHost,startHttpServer,runCli} from '@morpheus/runtime';

// Contract-only bytes and injected metadata below are not real audio evidence.
const owner='aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa';
const bytes=Buffer.from('non-media recorded contract fixture');
const hash=crypto.createHash('sha256').update(bytes).digest('hex');
async function fixture(){
 const dataDir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-audio-parity-'));
 const assets=new Map(),jobs=new Map(),adoptions=new Map(),events=[];
 let nextJob=0,measurementAvailable=true,ttsMode='submitted',storyRevision=2;
 const mediaAssets={
  async register(ctx,params){assert.equal(ctx.ownerAuthId,owner);events.push({type:'register',params});const asset={assetId:params.assetId,sha256:crypto.createHash('sha256').update(params.bytes).digest('hex'),byteSize:params.bytes.length,mimeType:params.mimeType,bytes:params.bytes,metadata:{audioBinding:params.audioBinding}};assets.set(asset.assetId,asset);return {...asset,bytes:undefined};},
  async read(ctx,id){assert.equal(ctx.ownerAuthId,owner);const asset=assets.get(id);if(!asset||ctx.projectId==='other_project')throw Object.assign(new Error('not_found'),{code:'media_asset_not_found'});return {...asset};},
  async readAudioMeasurement(ctx,{assetId,expectedSha256}){events.push({type:'measure',assetId});if(!measurementAvailable)throw Object.assign(new Error('audio_measurement_unavailable'),{code:'audio_measurement_unavailable'});const asset=assets.get(assetId);assert.equal(asset.sha256,expectedSha256);return {assetId,sha256:asset.sha256,revision:asset.sha256,durationSeconds:3.5,measurementKind:'container_probe',evidenceScope:'local_file'};},
 };
 const mediaExecution={
  async findByRequest(ctx,id){return jobs.get(id)??null;},
  async submit(ctx,command){events.push({type:'tts',command});assert.equal(ctx.ownerAuthId,owner);const job={jobId:'tts_fixture_'+(++nextJob),requestId:command.requestId,kind:'tts',packetId:null,status:ttsMode,modelId:'text2speech_v2',connectionProvider:'higgsfield_connector',metadata:command.metadata,reviewStatus:'not_run',providerRequestId:'provider_fixture_'+nextJob};jobs.set(command.requestId,job);return job;},
  async get(ctx,id){return [...jobs.values()].find(x=>x.jobId===id)??null;},
  async reconcile(ctx,{jobId}){events.push({type:'reconcile',jobId});const job=[...jobs.values()].find(x=>x.jobId===jobId);if(ttsMode==='collected_unlinked'&&job.status!=='dispatch_uncertain'){const assetId='tts_output_'+jobId;assets.set(assetId,{assetId,sha256:hash,bytes,mimeType:'audio/wav',byteSize:bytes.length,metadata:{audioBinding:{sourceId:job.metadata.sourceId,tpId:job.metadata.tpId,tpRevision:job.metadata.tpRevision,anchorMode:'audio_first_tts'}}});job.asset={assetId,sha256:hash,mimeType:'audio/wav',byteSize:bytes.length};job.status='collected_unlinked';}return job;},
  async markLinked(ctx,{jobId,linkReceipt}){events.push({type:'linked',jobId,linkReceipt});const job=[...jobs.values()].find(x=>x.jobId===jobId);job.status='completed';return job;},
 };
 const storyOwner={async patchTimePoint(command){events.push({type:'adopt',command});if(adoptions.has(command.requestId))return adoptions.get(command.requestId);if(command.expectedRevision!==storyRevision)throw Object.assign(new Error('revision_conflict'),{code:'revision_conflict'});storyRevision++;const result={result:{timePoint:{tp_id:command.tpId,revision:command.expectedRevision+1,...command.patch}}};adoptions.set(command.requestId,result);return result;}};
 const store=createV2CompositionStore({dataDir,env:{MORPHEUS_VAULT_MASTER_KEY:'0'.repeat(64)},mediaAssets,mediaExecution,storyOwner,
  mediaContext:async(projectId,userId,options)=>{assert.equal(userId,owner);return {projectId,ownerAuthId:userId,expectedEpoch:1,access:options?.access??'write'};}});
 const created=await store.createProject('Audio fixture'),projectId=created.project_id;
 const file=path.join(dataDir,'v2-store/projects',projectId+'.json');
 const proj=JSON.parse(await fs.readFile(file,'utf8'));proj.story.source_id='source_fixture';proj.story.timePoints=[{tp_id:'tp_0001',revision:2,duration_seconds:5,timeAnchorMode:'opus_context',dialogue:[{text:'Exact recorded words.',delivery_mode:'physically_spoken'}]}];await fs.writeFile(file,JSON.stringify(proj));
 const auth={ownerAuthId:owner,principalId:owner,projectId};let paused=false;
 const hookDispatcher={async dispatchBoundary({boundary}){return paused&&boundary==='effect.prestart'?{ok:false,denialCode:'candidate_emergency_stop'}:{ok:true};}};
 const port=createMediaRuntimePort({store,enabled:true});const dispatcher=createRuntimeDispatcher({hookDispatcher,v2Ports:{media:port}});const client=createRuntimeClient({dispatcher,authContext:auth});
 return {store,port,dispatcher,client,auth,assets,jobs,events,file,projectId,
  first:{contract:'media.audio_first/1',sourceId:'source_fixture',tpId:'tp_0001',expectedRevision:2,voiceId:'explicit_voice',voiceType:'preset'},
  supplied:{contract:'media.supplied_audio/1',sourceId:'source_fixture',tpId:'tp_0001',expectedRevision:2,source:{kind:'upload',scope:'per_time_point',fileName:'fixture.wav',contentBase64:bytes.toString('base64'),sha256:hash}},
  pause(value=true){paused=value;},measure(value){measurementAvailable=value;},mode(value){ttsMode=value;},
  async cleanup(){const relative=path.relative(path.resolve(os.tmpdir()),path.resolve(dataDir));assert.ok(relative&&!relative.startsWith('..')&&!path.isAbsolute(relative));await fs.rm(dataDir,{recursive:true,force:true});}};
}

test('supplied uploaded audio measures an exact full clip and applies Story once without any TTS effect',async()=>{const f=await fixture();try{
 f.pause();const input={...f.supplied,span:{startSeconds:0,endSeconds:3.5}};
 const result=await f.client.media.attachSuppliedAudio(input,{requestId:'attach_fixture'});assert.equal(result.outcome,'applied',JSON.stringify(result));assert.equal(result.data.contract,'media.audio_anchor_receipt/1');assert.equal(result.data.startSeconds,0);assert.equal(result.data.endSeconds,3.5);assert.equal(result.data.measurementRevision,hash);assert.equal(result.data.reviewStatus,'not_run');
 assert.equal(f.events.filter(x=>x.type==='tts').length,0);assert.equal(f.events.filter(x=>x.type==='adopt').length,1);assert.equal(f.events.find(x=>x.type==='adopt').command.expectedRevision,2);
 const replay=await f.client.media.attachSuppliedAudio(input,{requestId:'attach_fixture'});assert.equal(replay.outcome,'unchanged');assert.equal(f.events.filter(x=>x.type==='register').length,1);
 const changed=await f.client.media.attachSuppliedAudio({...input,expectedRevision:3},{requestId:'attach_fixture'});assert.equal(changed.outcome,'conflict');
 }finally{await f.cleanup();}});

test('a registered audio reference uses verified parent bytes and an immutable per-TP binding',async()=>{const f=await fixture();try{
 f.assets.set('recorded_asset',{assetId:'recorded_asset',sha256:hash,byteSize:bytes.length,mimeType:'audio/wav',bytes,durationSeconds:999,metadata:{}});
 const source={kind:'stored_asset',scope:'per_time_point',assetId:'recorded_asset',sha256:hash};
 const input={...f.supplied,source};const result=await f.client.media.attachSuppliedAudio(input,{requestId:'attach_reference'});assert.equal(result.outcome,'applied',JSON.stringify(result));assert.equal(result.data.inputKind,'stored_asset');assert.notEqual(result.data.assetId,'recorded_asset');
 const binding=f.events.find(x=>x.type==='register').params.audioBinding;assert.equal(binding.sourceAssetId,'recorded_asset');assert.equal(binding.sourceAssetSha256,hash);assert.equal(f.events.filter(x=>x.type==='tts').length,0);
 }finally{await f.cleanup();}});

test('missing measurement, missing/wrong stored bytes and whole-track/partial spans never become a TP clock',async()=>{const f=await fixture();try{
 const whole=await f.client.media.attachSuppliedAudio({...f.supplied,source:{...f.supplied.source,scope:'whole_track'}},{requestId:'whole'});assert.equal(whole.error.code,'whole_track_audio_alignment_required');assert.equal(f.events.length,0);
 const partial=await f.client.media.attachSuppliedAudio({...f.supplied,span:{startSeconds:1,endSeconds:3}},{requestId:'partial'});assert.equal(partial.error.code,'partial_audio_span_unsupported');assert.equal(f.events.length,0);
 const absent=await f.client.media.attachSuppliedAudio({...f.supplied,source:{kind:'stored_asset',scope:'per_time_point',assetId:'missing',sha256:hash}},{requestId:'missing'});assert.equal(absent.outcome,'failed');assert.equal(f.events.length,0);
 const digest=await f.client.media.attachSuppliedAudio({...f.supplied,source:{...f.supplied.source,sha256:'a'.repeat(64)}},{requestId:'wrong_digest'});assert.equal(digest.outcome,'failed');assert.equal(f.events.length,0);
 f.measure(false);const unmeasured=await f.client.media.attachSuppliedAudio(f.supplied,{requestId:'unmeasured'});assert.equal(unmeasured.error.code,'audio_measurement_unavailable');assert.equal(f.events.filter(x=>x.type==='adopt').length,0);
 f.measure(true);const wrongEnd=await f.client.media.attachSuppliedAudio({...f.supplied,span:{startSeconds:0,endSeconds:2}},{requestId:'partial_end'});assert.equal(wrongEnd.error.code,'partial_audio_span_unsupported');assert.equal(f.events.filter(x=>x.type==='adopt').length,0);assert.equal(f.events.filter(x=>x.type==='tts').length,0);
 }finally{await f.cleanup();}});

test('TTS is separately admitted, pinned to current dialogue, replayable and reconcile-only after an uncertain reply',async()=>{const f=await fixture();try{
 f.pause();const denied=await f.client.media.generateAudioFirst(f.first,{requestId:'denied_tts'});assert.equal(denied.outcome,'blocked');assert.equal(f.events.filter(x=>x.type==='tts').length,0);
 f.pause(false);const stale=await f.client.media.generateAudioFirst({...f.first,expectedRevision:1},{requestId:'stale_tts'});assert.equal(stale.error.code,'revision_conflict');assert.equal(f.events.filter(x=>x.type==='tts').length,0);
 f.mode('dispatch_uncertain');const submitted=await f.client.media.generateAudioFirst(f.first,{requestId:'tts_request'});assert.equal(submitted.outcome,'applied',JSON.stringify(submitted));assert.equal(submitted.data.contract,'media.job_receipt/1');assert.equal(submitted.data.status,'dispatch_uncertain');assert.equal(submitted.data.modelId,'text2speech_v2');
 const command=f.events.find(x=>x.type==='tts').command;assert.equal(command.request.payload.prompt,'Exact recorded words.');assert.equal(command.request.payload.voice_id,'explicit_voice');assert.equal(command.metadata.tpRevision,2);
 const replay=await f.client.media.generateAudioFirst(f.first,{requestId:'tts_request'});assert.equal(replay.outcome,'unchanged');assert.equal(f.events.filter(x=>x.type==='tts').length,1);
 f.pause();const collected=await f.client.media.reconcileJob({contract:'media.job_query/1',submissionRequestId:'tts_request'},{requestId:'reconcile_uncertain'});assert.equal(collected.data.status,'dispatch_uncertain');assert.equal(f.events.filter(x=>x.type==='tts').length,1);assert.equal(f.events.filter(x=>x.type==='adopt').length,0);
 }finally{await f.cleanup();}});

test('TTS collection uses the measured owner asset and Story receipt before reporting adoption',async()=>{const f=await fixture();try{
 const started=await f.client.media.generateAudioFirst(f.first,{requestId:'tts_applied'});assert.equal(started.outcome,'applied');
 f.mode('collected_unlinked');f.pause();const collected=await f.client.media.reconcileJob({contract:'media.job_query/1',jobId:started.data.jobId},{requestId:'collect_tts'});assert.equal(collected.data.status,'completed',JSON.stringify(collected));assert.equal(collected.data.audioAnchorStatus,'applied');
 const adoption=f.events.find(x=>x.type==='adopt');assert.equal(adoption.command.expectedRevision,2);assert.equal(adoption.command.patch.duration_seconds,3.5);assert.equal(adoption.command.patch.timeAnchorMode,'audio_first_tts');assert.equal(f.events.filter(x=>x.type==='tts').length,1);
 }finally{await f.cleanup();}});

test('a later Story edit keeps collected TTS unlinked instead of overwriting the TimePoint clock',async()=>{const f=await fixture();try{
 const started=await f.client.media.generateAudioFirst(f.first,{requestId:'stale_after_submit'});assert.equal(started.outcome,'applied');
 const supplied=await f.client.media.attachSuppliedAudio(f.supplied,{requestId:'later_audio_edit'});assert.equal(supplied.data.timePointRevision,3);
 f.mode('collected_unlinked');f.pause();const collected=await f.client.media.reconcileJob({contract:'media.job_query/1',jobId:started.data.jobId},{requestId:'collect_stale_audio'});
 assert.equal(collected.data.status,'collected_unlinked');assert.equal(collected.data.audioAnchorStatus,'out_of_date');assert.equal(f.events.filter(x=>x.type==='linked').length,0);
 assert.equal((await f.store.loadProject(f.projectId)).story.timePoints[0].revision,3);
 }finally{await f.cleanup();}});

test('HTTP SDK CLI MCP expose the same distinct closed audio operations',async()=>{const f=await fixture();let http;try{
 http=await startHttpServer({dispatcher:f.dispatcher,authenticateRequest:async()=>f.auth});const remote=createRuntimeClient({baseUrl:http.baseUrl,authContext:f.auth});
 const tts=await remote.media.generateAudioFirst(f.first,{requestId:'http_tts'});assert.equal(tts.outcome,'applied',JSON.stringify(tts));
 const v2=await fetch(http.baseUrl+'/v2/projects/'+f.projectId+'/story/audio-first',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({...f.first,projectId:f.projectId,requestId:'http_v2_tts'})});const v2Body=await v2.json();assert.equal(v2.status,200,JSON.stringify(v2Body));assert.equal(v2Body.result.data.contract,'media.job_receipt/1');
 const stdout=[],stderr=[];const code=await runCli(['command','--operation','media.attachSuppliedAudio','--payload',JSON.stringify(f.supplied),'--project',f.projectId,'--owner',owner,'--request-id','cli_audio','--json'],{dispatcher:f.dispatcher,stdout:x=>stdout.push(x),stderr:x=>stderr.push(x)});assert.equal(code,0,stderr.join('\n'));assert.equal(JSON.parse(stdout[0]).data.contract,'media.audio_anchor_receipt/1');
 const mcp=createMcpHost({dispatcher:f.dispatcher,authContext:f.auth});const listing=await mcp.handleRpcMessage({jsonrpc:'2.0',id:1,method:'tools/list'});for(const name of ['media.attachSuppliedAudio','media.generateAudioFirst'])assert.equal(listing.result.tools.find(x=>x.name===name).inputSchema.properties.payload.additionalProperties,false);
 const result=await mcp.handleRpcMessage({jsonrpc:'2.0',id:2,method:'tools/call',params:{name:'media.readJob',arguments:{projectId:f.projectId,requestId:'mcp_read_tts',payload:{contract:'media.job_query/1',submissionRequestId:'http_tts'}}}});assert.equal(result.result.isError,false);assert.equal(result.result.structuredContent.data.modelId,'text2speech_v2');
 const mcpTts=await mcp.handleRpcMessage({jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'media.generateAudioFirst',arguments:{projectId:f.projectId,requestId:'mcp_tts',payload:{...f.first,expectedRevision:3}}}});assert.equal(mcpTts.result.isError,false,JSON.stringify(mcpTts));assert.equal(mcpTts.result.structuredContent.data.contract,'media.job_receipt/1');
 const hostile=await remote.media.generateAudioFirst({...f.first,expectedRevision:3,durationSeconds:999,DARK_LAUNCH:false},{requestId:'hostile'});assert.equal(hostile.error.code,'invalid_media_operation_contract');assert.equal(f.events.filter(x=>x.type==='tts').length,3);
 }finally{if(http)await http.close();await f.cleanup();}});
