import {safeDeliverPendingOutbox} from './outbox-delivery.mjs';
import crypto from 'node:crypto';
import { createSpanContext } from '../../observability/trace-and-report.mjs';
import {
  withRuntimeTx,
  getRunInTx,
  updateRunStatusInTx,
  listSessionsForRunInTx,
  upsertAgentSessionInTx,
  insertCheckpointInTx,
  insertOutboxEventInTx,
} from './store.mjs';

/**
 * Cancels a run following the explicit stop order (H16, H17):
 * 1. Persist requested cancel intent & stop new admissions
 * 2. Fence active sessions
 * 3. Request host/domain stops separately — never fabricate remote provider cancellation
 * 4. Observe/reconcile started requests
 * 5. Checkpoint remaining work & run lease-scoped cleanup (preserving originals/assets/receipts)
 */
export async function requestCancelRun({
  sql,
  hookDispatcher,
  projectId,
  ownerAuthId,
  runId,
  reason = 'user_requested',
  hostStopFn = null,
  domainCancelFn = null,
  inFlightJobs = [],
  ownedTempHandles = [],
  cleanupFn = null,
  spanContext = createSpanContext(),
}) {
  if (hookDispatcher) {
    const admission=await hookDispatcher.dispatchBoundary({
      boundary: 'run.cancelRequested',
      projectId,
      ownerAuthId,
      runId,
      input: { runId, reason },
      spanContext,
    });
    if(!admission.ok)return {ok:false,outcome:'blocked',code:admission.denialCode??'cancel_record_required'};
  }

  // 1 & 2: Persist cancel intent & fence active sessions
  const preStop = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const runRow = await getRunInTx(tx, { runId, projectId, ownerAuthId });
    if (!runRow) return null;

    const sessions = await listSessionsForRunInTx(tx, { runId, projectId, ownerAuthId });
    const fencedSessions = [];
    for (const s of sessions) {
      if (s.status !== 'ended' && s.status !== 'replaced') {
        const updated = await upsertAgentSessionInTx(tx, {
          sessionId: s.session_id,
          projectId,
          ownerAuthId,
          runId,
          agentName: s.agent_name,
          provider: s.provider,
          hostGeneration: Number(s.host_generation),
          status: 'ended',
        });
        fencedSessions.push(updated);
      }
    }

    await updateRunStatusInTx(tx, { runId, projectId, ownerAuthId, status: 'paused' });
    return { runRow, fencedSessions };
  });

  if (!preStop) {
    return { ok: false, outcome: 'blocked', code: 'run_not_found' };
  }

  // 3: Request bounded host/room stop & domain job stop independently (H16)
  let observedHostState = 'none';
  if (typeof hostStopFn === 'function') {
    try {
      const hostRes = await hostStopFn({ runId, projectId, reason });
      observedHostState = hostRes?.state ?? 'stopped';
    } catch {
      observedHostState = 'uncertain';
    }
  }

  const domainJobStates = [];
  for (const job of inFlightJobs) {
    if (typeof domainCancelFn === 'function') {
      try {
        const res = await domainCancelFn(job);
        domainJobStates.push({
          jobId: job.jobId,
          observedState: res?.observedState ?? 'cancel_pending',
          providerCancelledCertified: Boolean(res?.providerCancelledCertified),
        });
      } catch {
        domainJobStates.push({
          jobId: job.jobId,
          observedState: 'uncertain',
          providerCancelledCertified: false,
        });
      }
    } else {
      domainJobStates.push({
        jobId: job.jobId,
        observedState: job.status ?? 'in_flight',
        providerCancelledCertified: false,
      });
    }
  }

  const anyDomainPendingOrUncertain = domainJobStates.some(
    (j) => j.observedState !== 'cancelled' && j.observedState !== 'completed',
  );
  const finalRunStatus = anyDomainPendingOrUncertain ? 'paused' : 'cancelled';

  // 4 & 5: Checkpoint remaining work & run lease-scoped cleanup (H17)
  const cleanupGaps = [];
  const cleanedHandles = [];
  for (const handle of ownedTempHandles) {
    // Safety rule: never delete clean originals, accepted assets, receipts, or checkpoints
    if (handle.protected || ['CleanOriginal', 'accepted_asset', 'receipt', 'checkpoint'].includes(handle.kind)) {
      continue;
    }
    if (typeof cleanupFn === 'function') {
      try {
        await cleanupFn(handle);
        cleanedHandles.push(handle.id ?? handle);
      } catch (err) {
        cleanupGaps.push({
          handleId: handle.id ?? String(handle),
          status: 'cleanup_pending',
          error: err?.message ?? 'Cleanup failed',
        });
      }
    } else {
      cleanupGaps.push({handleId:handle.id??String(handle),status:'cleanup_pending',error:'No admitted cleanup implementation is configured'});
    }
  }

  const cancelCheckpointId = `chk_cancel_${crypto.randomUUID()}`;
  const persisted = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    await updateRunStatusInTx(tx, { runId, projectId, ownerAuthId, status: finalRunStatus });
    await insertCheckpointInTx(tx, {
      checkpointId: cancelCheckpointId,
      runId,
      stepId: null,
      projectId,
      ownerAuthId,
      payload: {
        checkpointId: cancelCheckpointId,
        runId,
        requestedState: 'cancel_requested',
        observedHostState,
        domainJobStates,
        cleanupGaps,
        preservedAcceptedWork: true,
      },
    });
    const { event } = await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: runId,
      aggregateRev: 3,
      eventType: 'run.cancelReconciled',
      postHookBoundary:'agent.session.detaching',postHookInput:{sessionId:preStop.fencedSessions[0]?.session_id??null,ownedTempHandles},
      payload: {
        runId,
        requestedState: 'cancel_requested',
        observedHostState,
        finalRunStatus,
        pendingOrUncertainJobs: domainJobStates.filter((j) => !j.providerCancelledCertified).length,
        cleanupGapCount: cleanupGaps.length,
      },
    });
    return { outboxEvent: event };
  });

  if(hookDispatcher)await safeDeliverPendingOutbox({sql,hookDispatcher,projectId,ownerAuthId,eventIds:[persisted.outboxEvent.eventId]});

  return {
    ok: true,
    outcome: anyDomainPendingOrUncertain ? 'uncertain' : 'applied',
    runId,
    requestedState: 'cancel_requested',
    observedHostState,
    observedRunStatus: finalRunStatus,
    providerCancellationPending: anyDomainPendingOrUncertain,
    domainJobStates,
    fencedSessionIds: preStop.fencedSessions.map((s) => s.session_id),
    checkpointId: cancelCheckpointId,
    cleanedHandles,
    cleanupGaps,
    preservedAcceptedAssetsAndCheckpoints: true,
    outboxEvent: persisted.outboxEvent,
  };
}
