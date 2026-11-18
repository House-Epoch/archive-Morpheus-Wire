import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import express from 'express';
import { createV2CompositionStore } from '../studio/v2-store.mjs';
import { createV2Router } from '../studio/v2-routes.mjs';

test('supplied audio registers with Media then adopts only a measured owner observation through Story',async()=>{
  const dataDir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-owned-audio-'));
  try{
    const events=[];const owner='aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa';
    const owned=new Map();
    const mediaAssets={
      async register(ctx,params){events.push({type:'register',ctx,params});const dto={assetId:params.assetId,sha256:crypto.createHash('sha256').update(params.bytes).digest('hex'),byteSize:params.bytes.length,mimeType:'audio/wav',metadata:{audioBinding:params.audioBinding}};owned.set(params.assetId,dto);return dto;},
      async readAudioMeasurement(ctx,args){events.push({type:'measure',ctx,args});return {assetId:args.assetId,sha256:args.expectedSha256,revision:args.expectedSha256,durationSeconds:3.5,measurementKind:'container_probe',evidenceScope:'local_file'};},
      async read(ctx,assetId){const asset=owned.get(assetId);if(!asset)throw Object.assign(new Error('not_found'),{code:'media_asset_not_found'});events.push({type:'read',ctx,assetId});return {...asset,bytes:Buffer.from('fixture')};},
    };
    const store=createV2CompositionStore({dataDir,env:{MORPHEUS_VAULT_MASTER_KEY:'0'.repeat(64)},mediaAssets,
      mediaContext:async(projectId,userId)=>({projectId,ownerAuthId:userId,callerImpl:'candidate',expectedEpoch:7}),
      storyOwner:{async patchTimePoint(command){events.push({type:'adopt',command});return {result:{timePoint:{tp_id:command.tpId,revision:3,...command.patch}}};}},
    });
    const project=await store.createProject('audio fixture');
    const projectFile=path.join(dataDir,'v2-store/projects',project.project_id+'.json');
    const state=JSON.parse(await fs.readFile(projectFile,'utf8'));
    state.story.source_id='source-fixture';state.story.timePoints=[{tp_id:'tp_0001',revision:2,duration_seconds:5,timeAnchorMode:'opus_context'}];
    await fs.writeFile(projectFile,JSON.stringify(state));
    const result=await store.uploadSuppliedAudio(project.project_id,{tpId:'tp_0001',requestId:'audio-fixture',fileName:'fixture.wav',contentBase64:Buffer.from('contract-only-fixture').toString('base64')},owner);
    assert.deepEqual(events.map(x=>x.type),['register','measure','adopt']);
    assert.deepEqual(events[0].params.audioBinding,{sourceId:'source-fixture',tpId:'tp_0001',tpRevision:2,anchorMode:'supplied_audio'});
    assert.equal(events[0].ctx.ownerAuthId,owner);assert.equal(events[0].ctx.expectedEpoch,7);
    assert.equal(events[2].command.expectedRevision,2);assert.equal(events[2].command.patch.duration_seconds,3.5);
    assert.equal(result.timePoint.revision,3);assert.equal(result.timePoint.duration_source,'measured_audio');
    const replay=await store.uploadSuppliedAudio(project.project_id,{tpId:'tp_0001',requestId:'audio-fixture',fileName:'fixture.wav',contentBase64:Buffer.from('contract-only-fixture').toString('base64')},owner);
    assert.equal(replay.audioAsset.assetId,result.audioAsset.assetId);assert.equal(events.length,3);
    await assert.rejects(store.uploadSuppliedAudio(project.project_id,{tpId:'tp_0001',requestId:'audio-fixture',fileName:'fixture.wav',contentBase64:Buffer.from('changed-fixture').toString('base64')},owner),/request_payload_conflict/);
    // Lose the projection receipt after a later edit. The Media binding keeps
    // the original expected revision; a replay must not roll back that edit.
    const later=JSON.parse(await fs.readFile(projectFile,'utf8'));
    delete later.production.audio_uploads;later.story.timePoints[0].revision=4;
    await fs.writeFile(projectFile,JSON.stringify(later));
    await store.uploadSuppliedAudio(project.project_id,{tpId:'tp_0001',requestId:'audio-fixture',fileName:'fixture.wav',contentBase64:Buffer.from('contract-only-fixture').toString('base64')},owner);
    assert.equal(events.filter(e=>e.type==='register').length,1);
    assert.equal(events.filter(e=>e.type==='adopt').at(-1).command.expectedRevision,2);
    assert.equal((await store.loadProject(project.project_id)).story.timePoints[0].revision,4);
    await store.readAsset(project.project_id,result.audioAsset.assetId,owner);
    assert.equal(events.at(-1).ctx.ownerAuthId,owner);
  }finally{await fs.rm(dataDir,{recursive:true,force:true});}
});

test('a source without an owned media service cannot spend on voice generation',async()=>{
  const dataDir=await fs.mkdtemp(path.join(os.tmpdir(),'studio-no-media-'));
  try{
    const store=createV2CompositionStore({dataDir,env:{MORPHEUS_VAULT_MASTER_KEY:'0'.repeat(64)}});
    await assert.rejects(store.generateAudioFirst('project_fixture',{live:true}),/owned_audio_observation_unavailable/);
  }finally{await fs.rm(dataDir,{recursive:true,force:true});}
});

test('signed media reads bind the authenticated principal, asset and project',async()=>{
  const owner='aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa';const reads=[];
  const app=express();
  app.use('/studio-api/v2',createV2Router({
    v2Store:{
      async buildOverviewPayload(){return {image:'/studio-api/v2/projects/project_fixture/assets/asset_fixture'};},
      async readAsset(projectId,assetId,userId){reads.push({projectId,assetId,userId});return {contentType:'text/plain',bytes:Buffer.from('fixture')};},
    },
    personFor:async(req)=>{
      if(req.headers['x-fixture-owner']!==owner)throw Object.assign(new Error('authentication_required'),{status:401});
      return {id:owner};
    },
    canonicalProjectId:async(person,id)=>{
      if(person.id!==owner||id!=='project_fixture')throw Object.assign(new Error('not_found'),{status:404});
      return id;
    },
    assetSigningKey:Buffer.alloc(32,1),
  }));
  const server=app.listen(0,'127.0.0.1');await new Promise(resolve=>server.once('listening',resolve));
  const base='http://127.0.0.1:'+server.address().port;
  try{
    const response=await fetch(base+'/studio-api/v2/projects/project_fixture/overview',{headers:{'x-fixture-owner':owner}});
    assert.equal(response.status,200);const {image}=await response.json();
    assert.ok(image.includes('principal='+owner));
    assert.equal((await fetch(base+image)).status,200);
    assert.deepEqual(reads,[{projectId:'project_fixture',assetId:'asset_fixture',userId:owner}]);
    assert.equal((await fetch(base+image.replace(owner,'bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb'))).status,401);
    assert.equal((await fetch(base+image.replace('project_fixture','other_project'))).status,401);
    assert.equal((await fetch(base+image.replace('asset_fixture','other_asset'))).status,401);
    assert.equal(reads.length,1);
  }finally{await new Promise((resolve,reject)=>server.close(error=>error?reject(error):resolve()));}
});
