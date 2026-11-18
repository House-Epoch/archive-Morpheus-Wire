import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import postgres from 'postgres';
import { createMediaStore } from '../src/v2/media-store.mjs';
import { createLocalParityFsAssetStore } from '../src/v2/asset-store.mjs';
import { createAssetRegistrationPort } from '../src/v2/asset-registration.mjs';
import { createMediaExecutionPort } from '../src/v2/execution.mjs';
import { createHiggsfieldProviderPort } from '../src/v2/higgsfield-port.mjs';
import { compileShotPacket } from '../src/v2/shot-packet/compiler.mjs';

const requestedPort=process.env.MEDIA_EXECUTION_TEST_PORT;
if(requestedPort && requestedPort!=='57422')throw new Error('Media execution proof accepts only the authorized disposable port57422');
// scripts/test-v2-disposable.mjs creates a uniquely named throwaway database and sets MEDIA_DISPOSABLE_DB.
const disposableDb=process.env.MEDIA_DISPOSABLE_DB;
const dbTarget=disposableDb
 ?{host:process.env.MORPHEUS_PG_HOST||'127.0.0.1',port:Number(process.env.MORPHEUS_PG_PORT),database:disposableDb}
 :{host:'127.0.0.1',port:57422,database:'postgres'};

test('owned execution freezes input and reconciles/retries without repeating unknown provider sends',{skip:requestedPort!=='57422'&&!disposableDb},async()=>{
 const sql=postgres({...dbTarget,username:'postgres',password:process.env.PGPASSWORD||'postgres',max:1,connect_timeout:3,onnotice:()=>{}});
 const temp=await fs.mkdtemp(path.join(os.tmpdir(),'media-execution-proof-'));
 try{
  await sql.unsafe(await fs.readFile(new URL('../../morpheus-runtime/migrations/0007_media_execution_owner.sql',import.meta.url),'utf8'));
  const ownerAuthId=crypto.randomUUID(),projectId='exec_'+crypto.randomUUID().replaceAll('-','');
  const store=createMediaStore({sql,callerImpl:'candidate'});
  await store.ensureWriteFence({ownerAuthId,projectId},{activeImplementation:'candidate',epoch:1});
  const ctx=await store.getWriteContext({ownerAuthId,projectId});
  const assets=createAssetRegistrationPort({mediaStore:store,assetStore:createLocalParityFsAssetStore({rootDir:temp}),
   // Explicit metadata fixture: bytes below are not real media or quality proof.
   probeMedia:async()=>({streams:[{codec_type:'video',width:1280,height:720,duration:'4'},{codec_type:'audio',sample_rate:'16000',channels:1,duration:'4'}],format:{duration:'4'}})});
  let sends=0,polls=0,mode='submitted',terminal='pending',lastKind='video';
  const prepareOnly=createHiggsfieldProviderPort({resolveCredential:async()=>{throw new Error('credentials must not be read');}});
  const provider={prepareJob:prepareOnly.prepareJob,
   async submitJob({kind}){lastKind=kind;sends++;if(mode==='blocked')return {status:'rejected',code:'runtime_fixture_stop'};if(mode==='adjusted')return {status:'rejected',code:'higgsfield_request_changed',providerJobId:'adjusted_fixture',permitId:'fake_permit'};return mode==='unknown'?{status:'dispatch_uncertain',uncertaintyReason:'fixture_timeout'}:{status:'submitted',providerJobId:'fake_job_'+sends,permitId:'fake_permit'};},
   async uploadMedia(){throw new Error('fixture does not use references');},
   async pollJob(){polls++;return {status:terminal,terminal:terminal!=='pending',outputs:terminal==='completed'?[{url:'fixture://output'}]:[],failureReason:terminal==='failed'?'fixture_failure':null};},
   async downloadOutput(){return {bytes:Buffer.from('not-media fixture bytes'),mimeType:lastKind==='tts'?'audio/wav':'video/mp4'};}};
  const engine=createMediaExecutionPort({store,assets,providerFor:()=>provider});
  const compiled=await compileShotPacket({projectId,outputWorkspaceId:'workspace_fixture',shotId:'shot_fixture',medium:'film_cut',method:'reference_guided',
   timePoints:[{tp_id:'tp_0001',ordinal:1,duration_seconds:4,action_summary:'Maya turns toward the door.',dialogue:[]}]});
  const packet=await engine.prepare(ctx,{requestId:'freeze_fixture',compiled,metadata:{storyRevision:1,spatialRevision:1}});
  const again=await engine.prepare(ctx,{requestId:'freeze_fixture',compiled,metadata:{storyRevision:1,spatialRevision:1}});
  assert.equal(packet.packetId,again.packetId);
  await assert.rejects(engine.prepare(ctx,{requestId:'freeze_fixture',compiled,metadata:{storyRevision:2,spatialRevision:1}}),{code:'idempotency_conflict'});
  const command={requestId:'request_a',packetId:packet.packetId,kind:'video',connectionProvider:'higgsfield_connector',metadata:{medium:'film_cut'}};
  const first=await engine.submit(ctx,command);assert.equal(first.status,'submitted');assert.equal(sends,1);
  assert.ok(first.providerRequestId);assert.ok(first.preparedRequest);
  await engine.submit(ctx,command);assert.equal(sends,1);assert.equal(polls,1);
  await assert.rejects(engine.submit(ctx,{...command,metadata:{medium:'trailer'}}),{code:'request_payload_conflict'});
  terminal='completed';const collected=await engine.reconcile(ctx,{jobId:first.jobId});
  assert.equal(collected.status,'collected_unlinked');assert.ok(collected.asset);assert.equal(collected.reviewStatus,'not_run');
  await engine.reconcile(ctx,{jobId:first.jobId});assert.equal(sends,1);
  assert.equal(await engine.get({ownerAuthId:crypto.randomUUID(),projectId},first.jobId),null);
  mode='unknown';terminal='pending';const uncertain=await engine.submit(ctx,{...command,requestId:'unknown_a'});
  const pollCount=polls;await engine.submit(ctx,{...command,requestId:'unknown_a'});
  assert.equal(sends,2);assert.equal(polls,pollCount);assert.equal(uncertain.status,'dispatch_uncertain');
  mode='submitted';terminal='failed';let retrying=await engine.submit(ctx,{...command,requestId:'retry_a'});
  for(let attempt=0;attempt<3;attempt++){
   retrying=await engine.reconcile(ctx,{jobId:retrying.jobId});
   if(attempt<2)retrying=await engine.submit(ctx,{...command,requestId:'retry_a',retry:true});
  }
  assert.equal(retrying.status,'gave_up');const before=sends;
  await engine.submit(ctx,{...command,requestId:'retry_a',retry:true});assert.equal(sends,before);
  assert.equal((await store.getJobState(ctx,retrying.jobId)).attempts.length,3);
  // Known no-send rejection can resume explicitly. Unknown acceptance cannot.
  mode='blocked';terminal='pending';const blocked=await engine.submit(ctx,{...command,requestId:'blocked_preflight'});
  assert.equal(blocked.status,'blocked');const rejectedSends=sends;
  mode='submitted';const resumed=await engine.submit(ctx,{...command,requestId:'blocked_preflight',retry:true});
  assert.equal(resumed.jobId,blocked.jobId);assert.equal(resumed.status,'submitted');assert.equal(sends,rejectedSends+1);
  const unknownBefore=sends;await engine.submit(ctx,{...command,requestId:'unknown_a',retry:true});assert.equal(sends,unknownBefore);
  mode='adjusted';const adjusted=await engine.submit(ctx,{...command,requestId:'adjusted_fixture'});
  assert.equal(adjusted.reviewStatus,'flagged');assert.equal(adjusted.diagnosticCode,'higgsfield_request_changed');
  terminal='completed';const adjustedOutput=await engine.reconcile(ctx,{jobId:adjusted.jobId});
  assert.equal(adjustedOutput.status,'collected_unlinked');assert.equal(adjustedOutput.reviewStatus,'flagged');
  mode='submitted';terminal='pending';const concurrentBefore=sends;
  const concurrent=await Promise.all([engine.submit(ctx,{...command,requestId:'race_fixture'}),engine.submit(ctx,{...command,requestId:'race_fixture'})]);
  assert.equal(concurrent[0].jobId,concurrent[1].jobId);assert.equal(sends,concurrentBefore+1);
  mode='submitted';terminal='pending';const tts=await engine.submit(ctx,{requestId:'audio_owner_fixture',kind:'tts',connectionProvider:'higgsfield_connector',request:{provider:'higgsfield',modelId:'text2speech_v2',kind:'tts',payload:{prompt:'Exact fixture words',voice_id:'fixture_voice',voice_type:'preset',variant:'elevenlabs'}},metadata:{medium:'audio',sourceId:'source_fixture',tpId:'tp_0001',tpRevision:2}});
  terminal='completed';const audio=await engine.reconcile(ctx,{jobId:tts.jobId});assert.equal(audio.status,'collected_unlinked');
  const registeredAudio=await assets.read(ctx,audio.asset.assetId);assert.deepEqual(registeredAudio.metadata.audioBinding,{sourceId:'source_fixture',tpId:'tp_0001',anchorMode:'audio_first_tts',tpRevision:2});
  const measuredAudio=await assets.readAudioObservation(ctx,{assetId:audio.asset.assetId,sourceId:'source_fixture',tpId:'tp_0001',anchorMode:'audio_first_tts'});assert.equal(measuredAudio.startSeconds,0);assert.equal(measuredAudio.endSeconds,4);
  await assert.rejects(assets.readAudioObservation(ctx,{assetId:audio.asset.assetId,sourceId:'source_fixture',tpId:'tp_0002',anchorMode:'audio_first_tts'}),{code:'audio_time_point_binding_mismatch'});
  const leaseJobId='lease_fixture_'+crypto.randomUUID();
  await store.createJob(ctx,{requestId:'create_lease_fixture',jobId:leaseJobId,modelId:'seedance_2_5',kind:'video',medium:'film_cut',shotPacketId:packet.packetId,inputFingerprint:'c'.repeat(64),skipAccountCheck:true,preparedCommand:{requestId:'lease_fixture'}});
  const oldLease=(await store.claimJobAttempt(ctx,{requestId:'claim_old_fixture',jobId:leaseJobId})).result;
  await sql`UPDATE media_private.job_attempts SET lease_expires_at=now()-interval '1 second' WHERE attempt_id=${oldLease.attempt_id}::uuid`;
  const newLease=(await store.claimJobAttempt(ctx,{requestId:'claim_new_fixture',jobId:leaseJobId})).result;
  assert.notEqual(newLease.attempt_id,oldLease.attempt_id);
  await assert.rejects(store.recordExecutionIntent(ctx,{requestId:'intent_old_fixture',jobId:leaseJobId,attemptId:oldLease.attempt_id,leaseToken:oldLease.lease_token,preparedRequest:{},materialized:{},providerRequestId:'expired_fixture',connectionProvider:'higgsfield_connector'}),{code:'attempt_lease_invalid'});
  await assert.rejects(store.recordExecutionBlocked(ctx,{requestId:'block_old_fixture',jobId:leaseJobId,attemptId:oldLease.attempt_id,reason:'late_prepare_failure'}),{code:'stale_execution_attempt'});
  assert.equal((await store.getJobState(ctx,leaseJobId)).job.status,'running');
  await store.ensureWriteFence({ownerAuthId,projectId},{activeImplementation:'candidate',epoch:2});
  await assert.rejects(engine.submit(ctx,{...command,requestId:'stale_a'}),{code:'stale_authority_epoch'});
 }finally{
  await sql.end();const relative=path.relative(path.resolve(os.tmpdir()),path.resolve(temp));
  if(!relative||relative.startsWith('..')||path.isAbsolute(relative))throw new Error('unsafe test cleanup');
  await fs.rm(temp,{recursive:true,force:true});
 }
});
