import { createHash } from 'node:crypto';
import { canonicalizeJcs } from '@morpheus/contracts';
import { createEffectGateway } from './effect-gateway.mjs';
import { fetchLatestPolicySnapshot } from './flags-engine.mjs';

/** Server-only transport gate. Owner grants come through the owning port. */
export function createProjectProviderGateway({ sql, domainSql = sql, readGrant, requiredCapabilities = [] }) {
  if (!sql || typeof readGrant !== 'function') throw new TypeError('Provider dispatch requires Runtime SQL and an owner grant port');
  const gateway = createEffectGateway({ sql, domainSql });
  return async (entry) => {
    const { projectId, ownerAuthId, requestId, preparedRequest, send } = entry;
    if (!projectId || !ownerAuthId || !requestId || !preparedRequest?.requestDigestSha256 || typeof send !== 'function') {
      return { allowed: false, status: 'denied', denialCode: 'provider_dispatch_context_required' };
    }
    let snapshot,grant;
    try{[snapshot,grant]=await Promise.all([
      fetchLatestPolicySnapshot(sql,{projectId,ownerAuthId}),readGrant(entry),
    ]);}catch(error){
      // These reads precede permit issuance and any outbound callback.
      return {allowed:false,status:'denied',denialCode:error?.code==='stale_authority_epoch'?'stale_authority_epoch':'provider_dispatch_admission_unavailable'};
    }
    if (!snapshot || !grant) return { allowed: false, status: 'denied', denialCode: 'provider_dispatch_not_enrolled' };
    const epoch = Number(grant.expectedEpoch), generation = Number(grant.storeGeneration);
    if (!Number.isSafeInteger(epoch) || !Number.isSafeInteger(generation) || !grant.boundaryId) {
      return { allowed: false, status: 'denied', denialCode: 'provider_owner_grant_incomplete' };
    }
    // The gateway governs candidate-lane provider effects only (flags-and-rollout:
    // liveEligible requires domainActiveImplementation=candidate). Say so plainly
    // instead of surfacing a generic policy denial after permit bookkeeping.
    if (grant.callerImpl !== 'candidate') {
      return { allowed: false, status: 'denied', denialCode: 'provider_dispatch_requires_candidate_owner' };
    }
    const boundaryId = grant.boundaryId;
    const effectRequestId = createHash('sha256').update(canonicalizeJcs({ projectId, requestId, preparedDigest: preparedRequest.requestDigestSha256 })).digest('hex');
    const worker = [boundaryId, projectId, generation].join('/');
    let observedResponse = null;
    const result = await gateway.authorizeAndStartEffect({
      projectId, ownerAuthId, runId: entry.jobId ?? requestId, jobId: entry.jobId ?? requestId,
      requestId: effectRequestId, boundaryId, callerImpl: grant.callerImpl, expectedEpoch: epoch, dispatcherGen: generation,
      pinnedSnapshot: snapshot, requiredCapabilities,
      context: { lane: 'candidate', mode: snapshot.executionMode, contractsCompatible: true,
        desiredRoute: 'candidate', domainActiveImplementation: grant.callerImpl,
        pinnedAuthorityEpoch: epoch, domainActiveEpoch: epoch,
        claimedWorkerFence: generation, currentWorkerFence: generation,
        claimedWorker: worker, currentWorker: worker, actorAuthorized: true, providerAuthorized: true,
        storeClass: 'authoritative', providerTransport: 'gateway' },
      executeOutboundEffect: async () => {
        const response = await send();
        if (response.status >= 500) {
          observedResponse = response;
          throw new Error('provider_response_uncertain');
        }
        return { response, providerRequestId: response.data?.request_id ?? response.data?.results?.[0]?.id ?? null };
      },
    });
    if (result.status === 'submitted') {
      return { allowed: true, response: result.providerResult.response, permitId: result.permit.permit_id };
    }
    if (result.status === 'dispatch_uncertain') {
      // The send started under a permit that is now durably dispatch_uncertain. Hand the
      // owner port what was observed so it records its own reconcile reason; never retry.
      if (observedResponse) return { allowed: true, response: observedResponse, permitId: result.permit?.permit_id ?? null, dispatchUncertain: true };
      throw Object.assign(new Error('provider_dispatch_uncertain'), { code: 'provider_dispatch_uncertain', permitId: result.permit?.permit_id ?? null });
    }
    return { allowed: false, status: result.status, denialCode: result.denialCode ?? result.status, permitId: result.permit?.permit_id ?? null };
  };
}
