import test from 'node:test';
import assert from 'node:assert/strict';
import { validateContract } from '../src/index.mjs';

test('prepared media submit selects immutable input without accepting client policy or authority',()=>{
 const command={contract:'media.submit_prepared/1',packetId:'packet_fixture',packetDigest:'a'.repeat(64),kind:'video',approvalToken:'approved_profile'};
 assert.equal(validateContract(command.contract,command).valid,true);
 for(const field of ['ownerAuthId','projectId','expectedEpoch','DARK_LAUNCH','policyContext','prompt','modelId','leaseToken','requestId']){
  assert.equal(validateContract(command.contract,{...command,[field]:'client_owned'}).valid,false,field);
 }
 assert.equal(validateContract(command.contract,{...command,packetDigest:'unknown'}).valid,false);
 const {packetDigest,...missing}=command;assert.equal(validateContract(command.contract,missing).valid,false);
});


test('job queries select exactly one owner job or stable original submission identity',()=>{
 for(const query of [{jobId:'job_fixture'},{submissionRequestId:'original_request'}])assert.equal(validateContract('media.job_query/1',{contract:'media.job_query/1',...query}).valid,true);
 for(const query of [{},{jobId:'a',submissionRequestId:'b'},{jobId:'a',ownerAuthId:'client'},{submissionRequestId:'a',retry:true}])assert.equal(validateContract('media.job_query/1',{contract:'media.job_query/1',...query}).valid,false);
});


test('retry keeps original submission identity distinct from its new command envelope',()=>{
 const base={contract:'media.submit_prepared/1',packetId:'packet_fixture',packetDigest:'a'.repeat(64),kind:'video'};
 assert.equal(validateContract(base.contract,{...base,retry:true,submissionRequestId:'original_send'}).valid,true);
 assert.equal(validateContract(base.contract,{...base,retry:true}).valid,false);
 assert.equal(validateContract(base.contract,{...base,submissionRequestId:'original_send'}).valid,false);
 assert.equal(validateContract(base.contract,{...base,retry:false,submissionRequestId:'original_send'}).valid,false);
});
