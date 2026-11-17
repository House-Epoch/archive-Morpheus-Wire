import crypto from 'node:crypto';
import { canonicalizeJcs, validateContract } from '@morpheus/contracts';
import { createSpanContext } from '../../observability/trace-and-report.mjs';
import {
  withRuntimeTx,
  findOrClaimCommandReceiptInTx,
  saveCommandReceiptInTx,
  getAgentSessionInTx,
  insertCheckpointInTx,
  insertOutboxEventInTx,
} from './store.mjs';

/**
 * Saves an idempotent, generation-checked `runtime.agent_checkpoint/1` (H11, H14).
 * Crash before ack + retry with same requestId & payload returns the exact saved receipt
 * without duplicating step claims or resetting remaining retry attempts.
 */
export async function saveCheckpoint({
  sql,
  hookDispatcher,
  projectId,
  ownerAuthId,
  principalId,
  requestId = `req_${crypto.randomUUID()}`,
  runId,
  stepId,
  sessionId = null,
  expectedGeneration = null,
  checkpointId = `chk_${crypto.randomUUID()}`,
  acceptedReceiptRefs = [],
  remainingAttempts = 2,
  nextActionCandidates = [],
  readSet = [],
  pendingUncertainEffects = [],
  notes = '',
  spanContext = createSpanContext(),
}) {
  // Clamp remainingAttempts to [0, 2] per RetryEpisode initial+2 invariant (agents cannot reset limits)
  const clampedRemaining = Math.max(0, Math.min(2, Number.isInteger(remainingAttempts) ? remainingAttempts : 2));
  const generationValue = Number.isInteger(expectedGeneration) && expectedGeneration >= 1 ? expectedGeneration : 1;

  const semanticBody = {
    runId,
    stepId,
    sessionId,
    attachmentGeneration: generationValue,
    acceptedReceiptRefs: [...acceptedReceiptRefs],
    remainingAttempts: clampedRemaining,
    nextActionCandidates: [...nextActionCandidates],
    readSet,
    pendingUncertainEffects,
    notes,
  };
  const requestDigestSha256 = crypto
    .createHash('sha256')
    .update(canonicalizeJcs(semanticBody), 'utf8')
    .digest('hex');

  if (hookDispatcher) {
    const yieldHook = await hookDispatcher.dispatchBoundary({
      boundary: 'agent.turn.yielding',
      projectId,
      ownerAuthId,
      runId,
      input: { checkpointId, stepId },
      spanContext,
    });
    if (!yieldHook.ok) {
      return { ok: false, outcome: 'blocked', code: yieldHook.denialCode, hookResult: yieldHook };
    }
  }

  const txResult = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const claim = await findOrClaimCommandReceiptInTx(tx, {
      ownerNamespace: 'runtime.checkpoint',
      principalId: principalId ?? ownerAuthId,
      projectId,
      ownerAuthId,
      requestId,
      requestDigestSha256,
    });

    if (claim.status === 'conflict') {
      return {
        ok: false,
        outcome: 'conflict',
        code: 'checkpoint_idempotency_digest_mismatch',
        requestDigestSha256,
      };
    }

    if (claim.status === 'replay') {
      return {
        ok: true,
        outcome: 'unchanged',
        replayed: true,
        requestDigestSha256,
        ...claim.existing.result,
      };
    }

    let actualGeneration = generationValue;
    if (sessionId) {
      const session = await getAgentSessionInTx(tx, { sessionId, projectId, ownerAuthId });
      if (!session) {
        return { ok: false, outcome: 'blocked', code: 'session_not_found' };
      }
      actualGeneration = Number(session.host_generation);
      if (expectedGeneration !== null && actualGeneration !== Number(expectedGeneration)) {
        return {
          ok: false,
          outcome: 'conflict',
          code: 'stale_session_generation',
          expectedGeneration,
          observedGeneration: actualGeneration,
        };
      }
      if (session.status === 'replaced' || session.status === 'ended') {
        return {
          ok: false,
          outcome: 'conflict',
          code: 'stale_session_status',
          status: session.status,
        };
      }
    }

    const checkpointDto = {
      contract: 'runtime.agent_checkpoint/1',
      checkpointId,
      runId,
      stepId,
      attachmentGeneration: actualGeneration,
      acceptedReceiptRefs: [...acceptedReceiptRefs],
      remainingAttempts: clampedRemaining,
      nextActionCandidates: [...nextActionCandidates],
    };

    const check = validateContract('runtime.agent_checkpoint/1', checkpointDto);
    if (!check.valid) {
      throw new Error(`Invalid runtime.agent_checkpoint/1: ${JSON.stringify(check.errors)}`);
    }

    const storedPayload = {
      ...checkpointDto,
      readSet,
      pendingUncertainEffects,
      notes,
      requestDigestSha256,
    };

    await insertCheckpointInTx(tx, {
      checkpointId,
      runId,
      stepId,
      projectId,
      ownerAuthId,
      payload: storedPayload,
    });

    const { event } = await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: checkpointId,
      aggregateRev: actualGeneration,
      eventType: 'agent.checkpoint.saved',
      payload: { runId, stepId, checkpointId, attachmentGeneration: actualGeneration },
    });

    const resultPayload = {
      checkpoint: checkpointDto,
      readSet,
      pendingUncertainEffects,
      outboxEventId: event.eventId,
    };

    await saveCommandReceiptInTx(tx, {
      receiptId: claim.receiptId,
      projectId,
      ownerAuthId,
      operation: 'agent.checkpoint',
      requestId,
      requestDigestSha256,
      result: resultPayload,
    });

    return {
      ok: true,
      outcome: 'applied',
      replayed: false,
      requestDigestSha256,
      ...resultPayload,
    };
  });

  if (txResult.ok && !txResult.replayed && hookDispatcher) {
    await hookDispatcher.dispatchBoundary({
      boundary: 'command.receiptCommitted',
      projectId,
      ownerAuthId,
      runId,
      input: { receiptId: checkpointId, outboxEventId: txResult.outboxEventId },
      spanContext,
    });
  }

  return txResult;
}
