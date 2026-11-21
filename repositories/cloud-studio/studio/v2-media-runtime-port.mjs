import { validateContract } from '@morpheus/contracts';
const fail = (code,status=503) => Object.assign(new Error(code), {code,status});

/** Host-only adapter. Runtime supplies identity; the Media owner supplies frozen input and receipts. */
export function createMediaRuntimePort({ store, enabled }) {
  function identity(entry) {
    if(!enabled)throw fail('media_execution_owner_unavailable');
    if(!entry.ownerAuthId||!entry.projectId||!entry.requestId)throw fail('media_operation_context_required');
    return entry.ownerAuthId;
  }
  function checked(contract,body) {
    const result=validateContract(contract,body);
    if(!result.valid)throw Object.assign(fail('invalid_media_operation_contract',422),{errors:result.errors});
    return body;
  }
  function receipt(generation) {
    const wire={contract:'media.job_receipt/1',jobId:generation.media_job_id,requestId:generation.request_id,
      packetId:generation.packet_id??null,provider:'higgsfield',modelId:generation.model_or_endpoint,
      providerJobId:generation.provider_job_id??null,status:generation.owner_status,
      outputAssetId:generation.assetId??null,reviewStatus:generation.measured_review_status,
      ...(generation.request_digest_sha256?{requestDigestSha256:generation.request_digest_sha256}:{}),
      ...(generation.audio_anchor_status?{audioAnchorStatus:generation.audio_anchor_status}:generation.kind==='tts'&&generation.owner_status==='completed'?{audioAnchorStatus:'applied'}:generation.kind==='tts'&&generation.owner_status==='collected_unlinked'?{audioAnchorStatus:'collected_unlinked'}:{}),
      ...(generation.diagnostic_code?{diagnosticCode:generation.diagnostic_code}:{})};
    if(!validateContract('media.job_receipt/1',wire).valid)throw fail('media_execution_receipt_incomplete');
    return wire;
  }
  return {
    // Server-owned composition capability; it cannot be set in a command payload.
    enforcesPreparedMedia:true,
    async compileShot(entry) {
      const userId=identity(entry);
      const result=await store.compileShotPacket(entry.projectId,{...entry.payload,requestId:entry.requestId},userId);
      const wire={...result.shot_packet,packetId:result.packet_id,packetDigest:result.packet_digest};
      if(!validateContract('media.shot_packet/1',wire).valid)throw fail('media_compile_receipt_incomplete');
      return wire;
    },
    async dispatchGeneration(entry) {
      const userId=identity(entry);
      checked('media.submit_prepared/1',entry.payload);
      const result=await store.dispatchGeneration(entry.projectId,{...entry.payload,requestId:entry.requestId},userId);
      return receipt(result.generation);
    },
    async generateAudioFirst(entry) {
      const userId=identity(entry);
      checked('media.audio_first/1',entry.payload);
      const result=await store.generateAudioFirst(entry.projectId,{...entry.payload,requestId:entry.requestId},userId);
      return receipt(result.generation);
    },
    async attachSuppliedAudio(entry) {
      const userId=identity(entry),payload=checked('media.supplied_audio/1',entry.payload),source=payload.source;
      const result=await store.uploadSuppliedAudio(entry.projectId,{
        sourceId:payload.sourceId,tpId:payload.tpId,expectedRevision:payload.expectedRevision,
        requestId:entry.requestId,expectedSha256:source.sha256,audioScope:source.scope,span:payload.span??null,
        ...(source.kind==='stored_asset'?{existingAssetId:source.assetId}:{fileName:source.fileName,contentBase64:source.contentBase64}),
      },userId);
      const observed=result.audioObservation;
      if(!observed||observed.assetId!==result.audioAsset.assetId||observed.sha256!==result.audioAsset.sha256||observed.startSeconds!==0||observed.endSeconds!==observed.durationSeconds)throw fail('audio_measurement_evidence_required',422);
      const wire={contract:'media.audio_anchor_receipt/1',requestId:entry.requestId,sourceId:payload.sourceId,tpId:payload.tpId,
        timePointRevision:result.timePoint.revision,status:'applied',anchorMode:'supplied_audio',scope:'per_time_point',inputKind:source.kind,
        assetId:observed.assetId,sha256:observed.sha256,measurementRevision:observed.revision,
        startSeconds:observed.startSeconds,endSeconds:observed.endSeconds,durationSeconds:observed.durationSeconds,
        measurementKind:observed.measurementKind,evidenceScope:observed.evidenceScope,reviewStatus:'not_run'};
      if(!validateContract('media.audio_anchor_receipt/1',wire).valid)throw fail('audio_measurement_receipt_incomplete');
      return wire;
    },
    async readJob(entry) {
      const userId=identity(entry);
      checked('media.job_query/1',entry.payload);
      const result=await store.readGenerationJob(entry.projectId,entry.payload,userId);
      return receipt(result.generation);
    },
    async reconcileJob(entry) {
      const userId=identity(entry);
      checked('media.job_query/1',entry.payload);
      // Existing-job reconciliation only. This never calls dispatchGeneration.
      const result=await store.pollGenerationJob(entry.projectId,entry.payload,userId);
      return receipt(result.generation);
    },
  };
}
