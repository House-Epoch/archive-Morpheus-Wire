import { sliceSourceToTimePoints } from './slicer.mjs';
import { runTwoStepComprehension } from './two-step-engine.mjs';

/**
 * Prepare a draft from the entire owned source. The host supplies an admitted
 * model transport and a private attempt sink scoped to this project/revision.
 * Graph adoption is a separate owner write.
 */
export async function prepareStoryComprehension({
  projectId,
  sourceId,
  sourceText,
  policyFlags,
  invokeModel,
  recordAttempt,
  expectedSourceSha256 = null,
  existingEntityIdsByCanonical = {},
  lexiconRevision = 1,
  maxParallel,
  poolSize,
  checkpointAfterLexicon = false, resumeFrozenBundle = null, attemptSequenceStart = 0,
}) {
  if (![projectId, sourceId, sourceText].every((value) => typeof value === 'string' && value.trim())) {
    throw new TypeError('Comprehension requires a project, source identity and non-empty source text');
  }
  if (policyFlags?.STORY_ATOM_TWO_STEP_ENABLED !== true) {
    return { status: 'disabled', enabled: false };
  }
  if (typeof invokeModel !== 'function' || typeof recordAttempt !== 'function') {
    return { status: 'unavailable', enabled: true, failure: { code: 'story_comprehension_adapter_required' } };
  }

  const slicesResult = sliceSourceToTimePoints(sourceText, { sourceId });
  if (expectedSourceSha256 !== null && slicesResult.source_sha256 !== expectedSourceSha256) {
    return { status: 'failed', enabled: true, failure: { code: 'source_revision_mismatch' } };
  }
  const transport = (stage) => ({ request: complete, ...scope }) => {
    const { cache_breakpoints, combinedPrefixDigest, ...request } = complete;
    return invokeModel({
      stage,
      ...scope,
      request,
      metadata: { cacheBreakpoints: cache_breakpoints, combinedPrefixDigest },
    });
  };

  const result = await runTwoStepComprehension({
    projectId, sourceId, slicesResult, policyFlags, lexiconRevision,
    existingEntityIdsByCanonical, recordAttempt, maxParallel, poolSize, requireVersionedWire: true,
    checkpointAfterLexicon, resumeFrozenBundle, attemptSequenceStart,
    invokeStep1: transport('lexicon'),
    invokeWarmup: transport('cache_ready'),
    invokeStep2: transport('time_graph'),
  });

  // Raw provider material is available to the owner via recordAttempt only.
  // Consumers get the work proposal, provenance and scoped attempt summaries.
  const { attempts = [], ...proposal } = result;
  return {
    ...proposal,
    sourceId,
    sourceSha256: slicesResult.source_sha256,
    tokenizerVersion: slicesResult.slicer,
    attempts: attempts.map(({ response, ...summary }) => summary),
  };
}

/**
 * Compose Story ownership with a scoped source-storage port and an admitted
 * model transport. Only Story owns adoption, raw responses and graph writes.
 */
export function createStoryComprehensionApplication({ store, readSource, invokeModel, poolSize = 50, maxParallel = 4 }) {
  if (!Number.isInteger(poolSize) || poolSize < 1 || poolSize > 50 || !Number.isInteger(maxParallel) || maxParallel < 1 || maxParallel > 8) {
    throw new RangeError("Story host poolSize must be 1..50 and maxParallel 1..8");
  }
  if (!store || typeof readSource !== 'function' || typeof invokeModel !== 'function') {
    throw new TypeError('The Story application requires source storage, a model transport and the Story store');
  }
  function safeFailure(error) {
    return {status:'failed',failure:{code:typeof error?.code==='string'&&/^[a-z_]{1,80}$/.test(error.code)?error.code:'story_preparation_failed'}};
  }
  return {
    async prepareLexicon(ctx) {
      const {projectId,ownerAuthId,sourceId,proposalId,policyFlags}=ctx;
      if(policyFlags?.STORY_ATOM_TWO_STEP_ENABLED!==true)return {status:'disabled',enabled:false};
      if(typeof store.saveComprehensionLexiconCheckpoint!=='function')throw new Error('Story checkpoint store is unavailable');
      const draft=await store.beginComprehensionProposal(ctx);
      if(!draft.created)return {proposalId,status:draft.result?.checkpointState??draft.status,proposal:draft.result,replayed:true};
      const start={projectId,ownerAuthId,sourceId,proposalId};let result;
      try {
        const sourceText=await readSource({...start,assetId:draft.assetId});
        result=await prepareStoryComprehension({...start,sourceText,policyFlags,poolSize,maxParallel,expectedSourceSha256:draft.sourceSha256,
          existingEntityIdsByCanonical:draft.existingEntityIdsByCanonical,checkpointAfterLexicon:true,
          recordAttempt:entry=>store.recordComprehensionAttempt({...start,entry}),invokeModel:entry=>invokeModel({...start,...entry})});
      } catch(error){result=safeFailure(error);}
      const proposal={...result,sourceId,sourceSha256:draft.sourceSha256};
      return result.status==='lexicon_frozen'
        ? store.saveComprehensionLexiconCheckpoint({...ctx,proposal})
        : store.finishComprehensionProposal({...ctx,proposal});
    },
    async resumeTimeGraph(ctx) {
      const {projectId,ownerAuthId,sourceId,proposalId,policyFlags}=ctx;
      if(policyFlags?.STORY_ATOM_TWO_STEP_ENABLED!==true)return {status:'disabled',enabled:false};
      if(typeof store.claimComprehensionTimeGraph!=='function')throw new Error('Story checkpoint store is unavailable');
      const claimed=await store.claimComprehensionTimeGraph(ctx);
      if(!claimed.claimed)return {proposalId,status:claimed.proposal?.checkpointState??claimed.status,proposal:claimed.proposal,replayed:true};
      const start={projectId,ownerAuthId,sourceId,proposalId},checkpoint=claimed.proposal;let result;
      try {
        const sourceText=await readSource({...start,assetId:claimed.assetId});
        result=await prepareStoryComprehension({...start,sourceText,policyFlags,poolSize,maxParallel,expectedSourceSha256:checkpoint.sourceSha256,
          resumeFrozenBundle:checkpoint.frozenBundle,attemptSequenceStart:claimed.attemptSequenceStart,
          recordAttempt:entry=>store.recordComprehensionAttempt({...start,entry}),invokeModel:entry=>invokeModel({...start,...entry})});
      } catch(error){result=safeFailure(error);}
      const before=checkpoint.usageEvidence??{},after=result.usageEvidence??{};
      const attempts=[...(checkpoint.attempts??[]),...(result.attempts??[])],pricedAttempts=(before.pricedAttempts??0)+(after.pricedAttempts??0);
      const observedSubtotalUsd=(before.observedSubtotalUsd??0)+(after.observedSubtotalUsd??0);
      const usageEvidence={scope:pricedAttempts===0?'unknown':pricedAttempts===attempts.length?'observed':'partial',attempts:attempts.length,pricedAttempts,observedSubtotalUsd};
      const proposal={...checkpoint,...result,sourceId,sourceSha256:checkpoint.sourceSha256,checkpointState:result.status,
        attempts,receipts:[...(checkpoint.receipts??[]),...(result.receipts??[])],usageEvidence,
        totalCostUsd:usageEvidence.scope==='observed'?observedSubtotalUsd:null};
      return store.finishComprehensionProposal({...ctx,proposal});
    },
    async prepare(ctx) {
      const { projectId, ownerAuthId, sourceId, proposalId, policyFlags } = ctx;
      if (policyFlags?.STORY_ATOM_TWO_STEP_ENABLED !== true) {
        return { status: 'disabled', enabled: false };
      }
      const draft = await store.beginComprehensionProposal(ctx);
      if (!draft.created) {
        return { proposalId, status: draft.status, proposal: draft.result };
      }
      const start = { projectId, ownerAuthId, sourceId, proposalId };
      let result;
      try {
        const sourceText = await readSource({ ...start, assetId: draft.assetId });
        result = await prepareStoryComprehension({
          ...start, sourceText, policyFlags, poolSize, maxParallel, expectedSourceSha256: draft.sourceSha256,
          existingEntityIdsByCanonical: draft.existingEntityIdsByCanonical,
          recordAttempt: (entry) => store.recordComprehensionAttempt({ ...start, entry }),
          invokeModel: (entry) => invokeModel({ ...start, ...entry }),
        });
      } catch (error) {
        // Preserve a safe classification; never store arbitrary transport/key errors.
        const code = typeof error?.code === 'string' && /^[a-z_]{1,80}$/.test(error.code)
          ? error.code : 'story_preparation_failed';
        result = { status: 'failed', failure: { code } };
      }
      const saved = await store.finishComprehensionProposal({
        ...ctx,
        proposal: { ...result, sourceId, sourceSha256: draft.sourceSha256 },
      });
      return { proposalId, status: saved.status, proposal: saved.proposal };
    },
    adopt: store.adoptComprehensionProposal,
    read: store.getComprehensionProposal,
  };
}
