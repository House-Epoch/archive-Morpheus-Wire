import test from 'node:test';
import assert from 'node:assert/strict';
import {validateContract} from '../src/index.mjs';
const base={sourceId:'source_fixture',tpId:'tp_0001',expectedRevision:2};
const first={contract:'media.audio_first/1',...base,voiceId:'chosen_voice',voiceType:'preset'};
const supplied={contract:'media.supplied_audio/1',...base,source:{kind:'upload',scope:'per_time_point',fileName:'fixture.wav',sha256:'a'.repeat(64),contentBase64:'Zml4dHVyZQ=='}};
test('new speech is a closed pinned command without caller text, model, duration or policy authority',()=>{
 assert.equal(validateContract(first.contract,first).valid,true);
 for(const field of ['prompt','text','durationSeconds','duration_seconds','modelId','DARK_LAUNCH','ownerAuthId','expectedEpoch','live','requestId','approved'])assert.equal(validateContract(first.contract,{...first,[field]:'untrusted'}).valid,false,field);
 assert.equal(validateContract(first.contract,{...first,expectedRevision:0}).valid,false);
 assert.equal(validateContract(first.contract,{...first,voiceType:'invented'}).valid,false);
 assert.equal(validateContract(first.contract,{...first,retry:true}).valid,false);
 assert.equal(validateContract(first.contract,{...first,retry:true,submissionRequestId:'original'}).valid,true);
});
test('stored audio reference and uploaded bytes are mutually exclusive closed sources with explicit scope and digest',()=>{
 assert.equal(validateContract(supplied.contract,supplied).valid,true);
 const ref={...supplied,source:{kind:'stored_asset',scope:'per_time_point',assetId:'owned_audio',sha256:'b'.repeat(64)}};
 assert.equal(validateContract(ref.contract,ref).valid,true);
 for(const source of [{...ref.source,contentBase64:'Zml4dHVyZQ=='},{...supplied.source,assetId:'mixed'},{...ref.source,sha256:'unknown'},{...supplied.source,contentBase64:'bad base64!'},{kind:'stored_asset',assetId:'a',sha256:'b'.repeat(64)}])assert.equal(validateContract(supplied.contract,{...supplied,source}).valid,false);
 for(const field of ['durationSeconds','duration_seconds','provider','modelId','ownerAuthId','flags','requestId'])assert.equal(validateContract(supplied.contract,{...supplied,[field]:'untrusted'}).valid,false,field);
 // Scope and span are representable so the runtime can return a precise
 // unsupported-alignment response instead of pretending to measure a clip.
 assert.equal(validateContract(supplied.contract,{...ref,source:{...ref.source,scope:'whole_track'}}).valid,true);
 assert.equal(validateContract(supplied.contract,{...ref,span:{startSeconds:1,endSeconds:3}}).valid,true);
});
test('an applied audio anchor receipt contains measured byte identity and a full per-TimePoint interval, never a TTS job',()=>{
 const receipt={contract:'media.audio_anchor_receipt/1',requestId:'attach_fixture',...base,timePointRevision:3,status:'applied',anchorMode:'supplied_audio',scope:'per_time_point',inputKind:'stored_asset',assetId:'owned_anchor',sha256:'a'.repeat(64),measurementRevision:'a'.repeat(64),startSeconds:0,endSeconds:3.5,durationSeconds:3.5,measurementKind:'container_probe',evidenceScope:'local_file',reviewStatus:'not_run'};
 delete receipt.expectedRevision;
 assert.equal(validateContract(receipt.contract,receipt).valid,true);
 for(const patch of [{measurementKind:'model_estimate'},{evidenceScope:'unknown'},{reviewStatus:'passed'},{startSeconds:1},{durationSeconds:0},{providerJobId:'invented'}])assert.equal(validateContract(receipt.contract,{...receipt,...patch}).valid,false);
 const {measurementRevision,...missing}=receipt;assert.equal(validateContract(receipt.contract,missing).valid,false);
});
