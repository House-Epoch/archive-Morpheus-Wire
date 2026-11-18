import crypto from 'node:crypto';
import { canonicalizeJcs } from '@morpheus/contracts';
import { materializeShotRequest } from './shot-packet/compiler.mjs';

const digest = value => crypto.createHash('sha256').update(canonicalizeJcs(value)).digest('hex');
const fault = code => Object.assign(new Error(code), {code,status:409});
const resultOf = receipt => receipt.result ?? receipt;

/** Media-owned single-job execution. Reconciliation never submits a new job. */
export function createMediaExecutionPort({ store, assets, providerFor }) {
  if (!store || !assets || typeof providerFor !== 'function') throw new TypeError('Media execution ports required');
  async function state(ctx, jobId) {
    const current = await store.getJobState(ctx,jobId);
    if (!current) return null;
    const attempt = current.attempts.at(-1);
    const diagnosticCode = attempt?.prepared_request?.submissionReceipt?.code ?? attempt?.uncertainty_reason ?? null;
    const flagged = ['higgsfield_request_changed','collected_media_unreadable'].includes(diagnosticCode);
    const command = current.job.prepared_command;
    const output = attempt?.output_asset_id ? await assets.read(ctx,attempt.output_asset_id) : null;
    const asset = output ? {assetId:output.assetId,sha256:output.sha256,mimeType:output.mimeType,byteSize:output.byteSize} : null;
    return {jobId,status:current.job.status,inputFingerprint:current.job.input_fingerprint,kind:command?.kind,
      requestId:command?.requestId,packetId:current.job.shot_packet_id,modelId:current.job.model_id,
      connectionProvider:command?.connectionProvider,metadata:command?.metadata ?? {},asset,
      providerJobId:attempt?.provider_job_id ?? null,attemptId:attempt?.attempt_id ?? null,
      preparedRequest:attempt?.prepared_request?.preparedRequest ?? null,
      providerRequestId:attempt?.provider_request_id ?? null,
      uncertaintyReason:attempt?.uncertainty_reason ?? null,permitId:attempt?.prepared_request?.submissionReceipt?.permitId ?? null,
      retriesUsed:current.retryEpisode?.attempt_count ?? 0,attemptCount:current.attempts.length,diagnosticCode,reviewStatus:flagged?'flagged':'not_run'};
  }
  const port = {
    async prepare(ctx,{requestId,compiled,metadata={}}) {
      const packetId='packet_'+digest({projectId:ctx.projectId,requestId});
      const styleDigest=compiled.styleDigest ?? digest({styleReferences:compiled.shotPacket.orderedSlots.filter(slot=>slot.role==='style_sheet')});
      await store.freezeExecutionPacket(ctx,{requestId,packetId,packet:compiled.shotPacket,manifest:compiled.dispatchManifest,styleDigest,metadata});
      const row=await store.getExecutionPacket(ctx,packetId);
      return {packetId:row.shot_packet_id,packetDigest:row.dependency_digest,manifest:row.dispatch_manifest,metadata:row.packet_metadata};
    },
    async getPacket(ctx,packetId){const row=await store.getExecutionPacket(ctx,packetId);return row?{packetId:row.shot_packet_id,packetDigest:row.dependency_digest,manifest:row.dispatch_manifest,metadata:row.packet_metadata}:null;},
    get:state,
    findByRequest:(ctx,requestId)=>state(ctx,'job_'+digest({owner:ctx.ownerAuthId,project:ctx.projectId,requestId})),
    async submit(ctx,{requestId,packetId=null,kind,connectionProvider,request=null,metadata={},retry=false}) {
      if (!requestId) throw fault('request_id_required');
      const frozen=packetId?await store.getExecutionPacket(ctx,packetId):null;
      const selected=frozen?.dispatch_manifest?.[kind==='video'?'video':'image'] ?? request;
      if (!selected) throw fault('owned_prepared_request_required');
      const expectedKind=kind==='tts'?'tts':kind==='video'?'video':'image';
      if(!['tts','video','image','storyboard','comic_page'].includes(kind)||selected.kind!==expectedKind)throw fault('invalid_execution_kind');
      const command={requestId,packetId,kind,connectionProvider,request:selected,metadata};
      const fingerprint=digest(command),jobId='job_'+digest({owner:ctx.ownerAuthId,project:ctx.projectId,requestId});
      let existing=await store.getJobState(ctx,jobId);
      if (existing && existing.job.input_fingerprint!==fingerprint) throw fault('request_payload_conflict');
      await store.createJob(ctx,{requestId:'create:'+requestId,jobId,modelId:selected.modelId,kind:selected.kind,
        medium:metadata.medium ?? (kind==='tts'?'audio':'film_cut'),shotPacketId:packetId,inputFingerprint:fingerprint,skipAccountCheck:true,preparedCommand:command});
      existing=await store.getJobState(ctx,jobId);
      const lastAttempt=existing.attempts.at(-1);
      const abandonedPreparation=lastAttempt?.status==='claimed' && Date.parse(lastAttempt.lease_expires_at)<=Date.now();
      if (existing.attempts.length && !abandonedPreparation && !(retry && ['blocked','retrying','retry_queued'].includes(existing.job.status))) return port.reconcile(ctx,{jobId});
      if (existing.job.status==='gave_up') return state(ctx,jobId);
      if(retry && existing.job.status==='blocked'){
        await store.requeueUnsentExecution(ctx,{requestId:'requeue:'+lastAttempt.attempt_id,jobId,attemptId:lastAttempt.attempt_id});
      }
      let attempt;
      try {attempt=resultOf(await store.claimJobAttempt(ctx,{requestId:'claim:'+jobId+':'+crypto.randomUUID(),jobId,leaseTtlMs:120000}));}
      catch(error){if(error.code==='attempt_lease_conflict')return state(ctx,jobId);throw error;}
      let provider;
      const connection={provider:connectionProvider};
      let materialized,prepared;
      try {
        provider=providerFor(ctx,{jobId,connectionProvider});
        materialized=selected.references ? await materializeShotRequest(selected,async ref=>{
          const asset=await assets.read(ctx,ref.assetId);
          if(asset.sha256!==ref.derivativeSha256)throw fault('shot_reference_digest_mismatch');
          const uploaded=await provider.uploadMedia({ownerAuthId:ctx.ownerAuthId,connection,bytes:asset.bytes,contentType:asset.mimeType});
          return {value:uploaded.mediaId ?? uploaded.public_url,sha256:asset.sha256};
        }) : selected;
        prepared=provider.prepareJob({connection,...materialized});
      } catch(error) {
        await store.recordExecutionBlocked(ctx,{requestId:'blocked:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,reason:error.code ?? 'preparation_failed'});
        return state(ctx,jobId);
      }
      const providerRequestId='mw_'+digest({jobId,attemptId:attempt.attempt_id});
      await store.recordExecutionIntent(ctx,{requestId:'intent:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,
        leaseToken:attempt.lease_token,preparedRequest:prepared,materialized,providerRequestId,connectionProvider});
      let submitted;
      try {submitted=await provider.submitJob({ownerAuthId:ctx.ownerAuthId,connection,requestId:providerRequestId,...materialized,expectedRequestDigestSha256:prepared.requestDigestSha256});}
      catch(error){submitted={status:'dispatch_uncertain',uncertaintyReason:error.code ?? 'submit_outcome_unknown'};}
      await store.saveExecutionReceipt(ctx,{requestId:'receipt:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,receipt:submitted});
      if(submitted.providerJobId){
        await store.markAttemptSubmitted(ctx,{requestId:'submitted:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,leaseToken:attempt.lease_token,providerJobId:submitted.providerJobId});
      }else if(submitted.status==='rejected'){
        await store.recordExecutionBlocked(ctx,{requestId:'blocked:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,reason:submitted.code ?? 'provider_rejected'});
      }else{
        await store.markAttemptNeedsCheck(ctx,{requestId:'uncertain:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,uncertaintyReason:submitted.uncertaintyReason ?? 'submit_outcome_unknown',status:'dispatch_uncertain'});
      }
      return state(ctx,jobId);
    },
    async reconcile(ctx,{jobId}) {
      const current=await store.getJobState(ctx,jobId);
      if(!current)throw fault('media_job_not_found');
      const attempt=current.attempts.at(-1),command=current.job.prepared_command;
      if(!attempt || !['submitted','dispatch_uncertain'].includes(attempt.status))return state(ctx,jobId);
      const provider=providerFor(ctx,{jobId,connectionProvider:command.connectionProvider});
      if(!attempt.provider_job_id && command.connectionProvider==='higgsfield_connector')return state(ctx,jobId);
      const polled=await provider.pollJob({ownerAuthId:ctx.ownerAuthId,connection:{provider:command.connectionProvider},
        providerJobId:attempt.provider_job_id,requestId:attempt.provider_request_id});
      // A transient/missing lookup is not proof that an unknown send failed.
      if(!polled.terminal)return state(ctx,jobId);
      if(polled.status!=='completed'){
        await store.recordAttemptFailure(ctx,{requestId:'terminal:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,
          reason:String(polled.failureReason ?? polled.status),retryable:polled.status==='failed'});
        return state(ctx,jobId);
      }
      const output=polled.outputs?.[0];if(!output?.url)throw fault('provider_output_missing');
      const downloaded=await provider.downloadOutput({url:output.url});
      const outputSha=crypto.createHash('sha256').update(downloaded.bytes).digest('hex');
      if(output.sha256 && output.sha256!==outputSha)throw fault('provider_output_sha256_mismatch');
      const assetId='output_'+digest({jobId,attemptId:attempt.attempt_id});
      await assets.register(ctx,{requestId:'output:'+attempt.attempt_id,assetId,bytes:downloaded.bytes,mimeType:downloaded.mimeType,
        expectedSha256:outputSha,assetRole:command.kind==='tts'?'AudioMaster':'CleanOriginal',
        ...(command.kind==='tts'?{audioBinding:{sourceId:command.metadata.sourceId,tpId:command.metadata.tpId,anchorMode:'audio_first_tts',...(Number.isSafeInteger(command.metadata.tpRevision)?{tpRevision:command.metadata.tpRevision}:{})}}:{})});
      await store.recordExecutionOutput(ctx,{requestId:'output-ref:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,assetId});
      const inspected=await assets.readMediaMetadata(ctx,{assetId,expectedSha256:outputSha}).catch(()=>null);
      const stream=inspected?.metadata?.streams?.find(item=>item.codec_type===(command.kind==='tts'?'audio':'video'));
      const duration=Number(stream?.duration ?? inspected?.metadata?.format?.duration);
      if(!stream || (command.kind==='video'||command.kind==='tts') && (!Number.isFinite(duration)||duration<=0)
          || command.kind!=='tts' && (!Number.isFinite(stream.width)||!Number.isFinite(stream.height)||stream.width<=0||stream.height<=0)){
        await store.recordExecutionBlocked(ctx,{requestId:'invalid-output:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,reason:'collected_media_unreadable'});
        return state(ctx,jobId);
      }
      await store.markAttemptCollected(ctx,{requestId:'collected:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,assetId,assetSha256:outputSha,
        linkedToStory:false,linkTarget:command.metadata});
      return state(ctx,jobId);
    },
    async markLinked(ctx,{jobId,linkReceipt}) {
      if(!linkReceipt)throw fault('story_link_receipt_required');
      const current=await store.getJobState(ctx,jobId),attempt=current?.attempts.at(-1);
      if(!attempt?.output_asset_id)throw fault('media_output_unavailable');
      const asset=await assets.read(ctx,attempt.output_asset_id);
      await store.markAttemptCollected(ctx,{requestId:'linked:'+attempt.attempt_id,jobId,attemptId:attempt.attempt_id,
        assetId:asset.assetId,assetSha256:asset.sha256,linkedToStory:true,linkTarget:linkReceipt});
      return state(ctx,jobId);
    },
  };
  return port;
}
