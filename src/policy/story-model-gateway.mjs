import { createHash } from 'node:crypto';
import { createEffectGateway } from './effect-gateway.mjs';
import { fetchLatestPolicySnapshot } from './flags-engine.mjs';

const boundary = 'story.comprehension';

/** A synchronous Story tool uses the current project grant and a durable permit for each paid call. */
export function createStoryModelGateway({ sql, domainSql = sql, readGrant, invokeWithPermit }) {
  if (!sql || typeof readGrant !== 'function' || typeof invokeWithPermit !== 'function') throw new TypeError('Story requires SQL and an admitted transport');
  const gateway = createEffectGateway({sql, domainSql});
  return async (entry) => {
    const {projectId, ownerAuthId, proposalId, stage} = entry;
    const [snapshot, grant] = await Promise.all([fetchLatestPolicySnapshot(sql, {projectId, ownerAuthId}), readGrant(entry)]);
    if (!snapshot || !grant) throw Object.assign(new Error('Story has no active project dispatch grant'), {code:'story_dispatch_not_enrolled'});
    const epoch = Number(grant.epoch), generation = Number(grant.store_generation);
    const requestId = createHash('sha256').update(JSON.stringify([projectId,proposalId,stage,entry.request])).digest('hex');
    const worker = [boundary,projectId,generation].join('/');
    const result = await gateway.authorizeAndStartEffect({
      projectId, ownerAuthId, runId:proposalId, jobId:proposalId, requestId, boundaryId:boundary,
      expectedEpoch:epoch, dispatcherGen:generation, pinnedSnapshot:snapshot, requiredCapabilities:['storyTwoStep'],
      context:{lane:'candidate',mode:snapshot.executionMode,contractsCompatible:true,
        desiredRoute:'candidate',domainActiveImplementation:grant.active_implementation,
        pinnedAuthorityEpoch:epoch,domainActiveEpoch:epoch, claimedWorkerFence:generation,currentWorkerFence:generation,
        claimedWorker:worker,currentWorker:worker,actorAuthorized:true,providerAuthorized:true,
        storeClass:'authoritative',providerTransport:'gateway'},
      executeOutboundEffect:async ({permit}) => {
        const reply=await invokeWithPermit(entry,permit.permit_id);
        return {reply,providerRequestId:reply.receipt?.providerRequestId ?? null};
      },
    });
    if (result.status !== 'submitted') {
      const code=result.denialCode ?? result.status;
      throw Object.assign(new Error('Story provider dispatch: '+code),{code});
    }
    return result.providerResult.reply;
  };
}
