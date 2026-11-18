import { it } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import { createAssetRegistrationPort } from '../src/v2/asset-registration.mjs';

const owner='aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa';
const ctx={ownerAuthId:owner,projectId:'project_audio',expectedEpoch:7};
const sha=(bytes)=>crypto.createHash('sha256').update(bytes).digest('hex');
function fixture({probe}={}){
  const rows=new Map(),objects=new Map(),receipts=new Map();
  const calls=[];
  const mediaStore={
    async assertWriteContext(context){
      calls.push('fence');
      if(context.ownerAuthId!==owner||context.expectedEpoch!==7)throw Object.assign(new Error('stale_authority_epoch'),{code:'stale_authority_epoch'});
    },
    async registerAsset(context,params){
      await this.assertWriteContext(context);calls.push('register');
      if(receipts.has(params.requestId)){
        const prior=receipts.get(params.requestId);
        if(JSON.stringify(prior.params)!==JSON.stringify(params))throw Object.assign(new Error('idempotency_conflict'),{code:'idempotency_conflict'});
        return {replayed:true,result:prior.row};
      }
      const row={asset_id:params.assetId,project_id:context.projectId,owner_auth_id:context.ownerAuthId,
        asset_role:params.assetRole,bucket_id:params.bucketId,object_path:params.objectPath,
        sha256:params.sha256,mime_type:params.mimeType,byte_size:params.byteSize,metadata:params.metadata};
      rows.set(params.assetId,row);receipts.set(params.requestId,{params,row});
      return {result:row};
    },
    async getAsset(context,id){const row=rows.get(id);return row?.owner_auth_id===context.ownerAuthId&&row.project_id===context.projectId?row:null;},
  };
  const assetStore={
    async putObject(params){calls.push('put');objects.set(params.objectPath,{bytes:params.bytes,sha256:sha(params.bytes)});},
    async getObject(params){return objects.get(params.objectPath)??null;},
  };
  return {port:createAssetRegistrationPort({mediaStore,assetStore,probeMedia:probe}),calls,objects,rows};
}
const input={requestId:'register-1',assetId:'audio-1',assetRole:'AudioMaster',mimeType:'audio/wav',bytes:Buffer.from('metadata-port-fixture')};

it('fences immutable bytes before registration and replays identical input without rewriting storage',async()=>{
  const {port,calls}=fixture();
  const first=await port.register(ctx,input);
  const second=await port.register(ctx,input);
  assert.deepEqual(second,first);
  assert.deepEqual(calls.slice(0,4),['fence','put','fence','register']);
  assert.equal(calls.filter(c=>c==='put').length,1);
  assert.equal(first.sha256,sha(input.bytes));
  assert.ok(first.objectPath.startsWith(owner+'/project_audio/'));
});
it('rejects stale authority and invalid metadata before staging bytes',async()=>{
  const {port,calls}=fixture();
  await assert.rejects(port.register({...ctx,expectedEpoch:6},input),{code:'stale_authority_epoch'});
  await assert.rejects(port.register(ctx,{...input,assetRole:'arbitrary'}),{code:'invalid_asset_role'});
  await assert.rejects(port.register(ctx,{...input,expectedSha256:'0'.repeat(64)}),{code:'sha256_mismatch'});
  assert.equal(calls.includes('put'),false);
});
it('read access remains scoped and changed stored bytes are rejected',async()=>{
  const {port,objects}=fixture();const asset=await port.register(ctx,input);
  await assert.rejects(port.read({...ctx,projectId:'other_project'},input.assetId),{code:'media_asset_not_found'});
  objects.get(asset.objectPath).bytes=Buffer.from('corrupted');
  await assert.rejects(port.read(ctx,input.assetId),{code:'stored_asset_digest_mismatch'});
});
it('audio observation binds the registered digest and a measured clock without speech claims',async()=>{
  // This injected probe is a contract fixture, not real audio evidence.
  const {port}=fixture({probe:async()=>({streams:[{codec_type:'audio',sample_rate:'16000',channels:1,duration:'3.5'}]})});
  const asset=await port.register(ctx,input);
  const observed=await port.readAudioMeasurement(ctx,{assetId:input.assetId,expectedSha256:asset.sha256});
  assert.equal(observed.durationSeconds,3.5);assert.equal(observed.sampleRate,16000);
  assert.equal(observed.sampleCount,56000);assert.equal(observed.revision,asset.sha256);
  assert.equal(observed.measurementKind,'container_probe');assert.equal(observed.transcript,undefined);
  await assert.rejects(port.readAudioMeasurement(ctx,{assetId:input.assetId,expectedSha256:'0'.repeat(64)}),{code:'audio_asset_digest_mismatch'});
});
it('missing audio stream never manufactures a duration',async()=>{
  const {port}=fixture({probe:async()=>({format:{duration:'4'},streams:[]})});
  await port.register(ctx,input);
  await assert.rejects(port.readAudioMeasurement(ctx,{assetId:input.assetId}),{code:'audio_measurement_unavailable'});
});
it('a whole asset duration becomes a Story observation only for its registered source/TP/mode',async()=>{
  const {port}=fixture({probe:async()=>({streams:[{codec_type:'audio',sample_rate:'16000',duration:'3.5'}]})});
  const audioBinding={sourceId:'source-fixture',tpId:'tp_0001',anchorMode:'supplied_audio',tpRevision:2,sourceAssetId:'recorded_parent',sourceAssetSha256:sha(input.bytes)};
  const bound=await port.register(ctx,{...input,audioBinding});assert.deepEqual(bound.metadata.audioBinding,audioBinding);
  const observed=await port.readAudioObservation(ctx,{assetId:input.assetId,...audioBinding});
  assert.equal(observed.startSeconds,0);assert.equal(observed.endSeconds,3.5);
  await assert.rejects(port.readAudioObservation(ctx,{assetId:input.assetId,...audioBinding,tpId:'tp_0002'}),{code:'audio_time_point_binding_mismatch'});
  await assert.rejects(port.readAudioObservation(ctx,{assetId:input.assetId,...audioBinding,sourceId:'other-source'}),{code:'audio_time_point_binding_mismatch'});
});
