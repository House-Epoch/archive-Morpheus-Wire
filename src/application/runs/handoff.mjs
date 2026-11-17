import crypto from 'node:crypto';
import { validateContract } from '@morpheus/contracts';
import { evaluateEffectPolicy } from '../../policy/index.mjs';
import { assembleAgentWorkPacket, verifyReadSetFreshness } from '../../context/index.mjs';
import {
  createSpanContext,
  recordHandoffTrace,
} from '../../observability/trace-and-report.mjs';
import {
  withRuntimeTx,
  getCheckpointByIdInTx,
  getAgentSessionInTx,
  advanceSessionGenerationInTx,
  upsertAgentSessionInTx,
  insertHandoffInTx,
  insertOutboxEventInTx,
} from './store.mjs';
import { saveCheckpoint } from './checkpoint.mjs';

/**
 * Executes the 5-step crash-safe `agent.handoff` sequence (H14):
 * 1. Save/read back checkpoint and reconcile unresolved outcomes by stable request identity.
 * 2. Atomically freeze old session generation (fromGeneration -> toGeneration) and persist handoff receipt.
 * 3. Assemble bounded replacement `runtime.agent_work_packet/1`.
 * 4. Validate live policy, read revisions, and skill compatibility before activating replacement session.
 * 5. Record `runtime_private.handoff_traces` and emit transactional outbox event.
 */
export async function handoffAgent({
  sql,
  hookDispatcher,
  projectId,
  ownerAuthId,
  principalId,
  runId,
  stepId,
  fromSessionId,
  toSessionId = `sess_${crypto.randomUUID()}`,
  fromAgent,
  toAgent,
  toRole = 'worker',
  toProvider = 'external',
  expectedFromGeneration,
  checkpointId = null,
  objective,
  acceptedReceiptRefs = [],
  remainingAttempts = 2,
  nextActionCandidates = [],
  readSet = [],
  currentRevisions = null,
  skillBindings = [],
  skillStatuses = {},
  contextItems = [],
  requiredContextIds = [],
  readRevision = 1,
  budget = {},
  requestedTools = null,
  allowedWriteFacets = [],
  pendingUncertainEffects = [],
  pinnedSnapshot = null,
  liveSnapshot = null,
  policyContext = null,
  reconcileFn = null,
  spanContext = createSpanContext(),
}) {
  // Step 1: Save or read back checkpoint & reconcile unresolved outcomes
  let resolvedCheckpoint = null;
  let resolvedCheckpointId = checkpointId;

  if (checkpointId) {
    resolvedCheckpoint = await withRuntimeTx(sql, ownerAuthId, (tx) =>
      getCheckpointByIdInTx(tx, { checkpointId, projectId, ownerAuthId }),
    );
    if (!resolvedCheckpoint) {
      return { ok: false, outcome: 'blocked', code: 'handoff_checkpoint_not_found' };
    }
  } else {
    resolvedCheckpointId = `chk_${crypto.randomUUID()}`;
    const saved = await saveCheckpoint({
      sql,
      hookDispatcher,
      projectId,
      ownerAuthId,
      principalId,
      requestId: `req_handoff_chk_${resolvedCheckpointId}`,
      runId,
      stepId,
      sessionId: fromSessionId,
      expectedGeneration: expectedFromGeneration,
      checkpointId: resolvedCheckpointId,
      acceptedReceiptRefs,
      remainingAttempts,
      nextActionCandidates,
      readSet,
      pendingUncertainEffects,
      notes: `Pre-handoff checkpoint from ${fromAgent} to ${toAgent}`,
      spanContext,
    });
    if (!saved.ok) {
      return saved;
    }
    resolvedCheckpoint = { payload: { ...saved.checkpoint, readSet, pendingUncertainEffects } };
  }

  let reconciledEffects = [];
  if (typeof reconcileFn === 'function' && pendingUncertainEffects.length > 0) {
    reconciledEffects = await reconcileFn(pendingUncertainEffects);
  }

  // Step 4 pre-check (live policy, read revisions, skill pins) before mutating generations
  if (pinnedSnapshot && policyContext) {
    const policyDecision = evaluateEffectPolicy({
      pinnedSnapshot,
      liveSnapshot: liveSnapshot ?? pinnedSnapshot,
      context: policyContext,
      effectKind: 'pureCompute',
    });
    if (!policyDecision.allowed) {
      return { ok: false, outcome: 'blocked', code: policyDecision.denialCode, reasons: policyDecision.reasons };
    }
  }

  if (currentRevisions && Array.isArray(resolvedCheckpoint.payload?.readSet ?? readSet)) {
    const freshness = verifyReadSetFreshness(resolvedCheckpoint.payload?.readSet ?? readSet, currentRevisions);
    if (!freshness.fresh) {
      return {
        ok: false,
        outcome: 'conflict',
        code: 'stale_read_set_revision',
        staleEntries: freshness.staleEntries,
      };
    }
  }

  // Step 3: Assemble bounded replacement work packet
  const assembled = assembleAgentWorkPacket({
    projectId,
    runId,
    role: toRole,
    objective,
    requestedTools,
    allowedWriteFacets,
    skillBindings,
    skillStatuses,
    isExistingRun: true,
    contextItems,
    requiredContextIds,
    readRevision,
    budget,
    acceptedReceiptRefs: resolvedCheckpoint.payload?.acceptedReceiptRefs ?? acceptedReceiptRefs,
    checkpointId: resolvedCheckpointId,
    pendingUncertainEffects,
    nextActionCandidates,
  });

  if (!assembled.ok) {
    return {
      ok: false,
      outcome: 'blocked',
      code: assembled.code,
      detail: assembled.errors ?? assembled.deniedTools ?? null,
    };
  }

  if (hookDispatcher) {
    const existingSession = await withRuntimeTx(sql, ownerAuthId, (tx) =>
      getAgentSessionInTx(tx, { sessionId: fromSessionId, projectId, ownerAuthId }),
    );
    const guard = await hookDispatcher.dispatchBoundary({
      boundary: 'agent.handoff.requested',
      projectId,
      ownerAuthId,
      runId,
      input: {
        checkpointId: resolvedCheckpointId,
        fromGeneration: expectedFromGeneration,
        currentGeneration: existingSession ? Number(existingSession.host_generation) : -1,
      },
      spanContext,
    });
    if (!guard.ok) {
      return { ok: false, outcome: 'blocked', code: guard.denialCode, hookResult: guard };
    }
  }

  const handoffId = `hof_${crypto.randomUUID()}`;

  // Step 2 + Step 4 activation inside one atomic runtime_private transaction
  const txRes = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const frozenOld = await advanceSessionGenerationInTx(tx, {
      sessionId: fromSessionId,
      projectId,
      ownerAuthId,
      expectedFromGeneration,
      nextStatus: 'replaced',
    });

    if (!frozenOld) {
      return {
        ok: false,
        outcome: 'conflict',
        code: 'stale_session_generation',
      };
    }

    const toGeneration = Number(frozenOld.host_generation);
    const handoffDto = {
      contract: 'runtime.agent_handoff/1',
      handoffId,
      runId,
      checkpointId: resolvedCheckpointId,
      fromGeneration: expectedFromGeneration,
      toGeneration,
    };

    const check = validateContract('runtime.agent_handoff/1', handoffDto);
    if (!check.valid) {
      throw new Error(`Invalid runtime.agent_handoff/1: ${JSON.stringify(check.errors)}`);
    }

    await insertHandoffInTx(tx, {
      handoffId,
      projectId,
      ownerAuthId,
      runId,
      fromAgent,
      toAgent,
      payload: {
        ...handoffDto,
        fromSessionId,
        toSessionId,
        workPacketId: assembled.workPacket.packetId,
        reconciledEffects,
      },
      status: 'completed',
    });

    const newSessionRow = await upsertAgentSessionInTx(tx, {
      sessionId: toSessionId,
      projectId,
      ownerAuthId,
      runId,
      agentName: toAgent,
      provider: toProvider,
      hostGeneration: toGeneration,
      status: 'attached',
    });

    const { event } = await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: handoffId,
      aggregateRev: toGeneration,
      eventType: 'agent.handoff.completed',
      payload: {
        runId,
        handoffId,
        checkpointId: resolvedCheckpointId,
        fromSessionId,
        toSessionId,
        fromGeneration: expectedFromGeneration,
        toGeneration,
      },
    });

    return {
      ok: true,
      outcome: 'applied',
      handoff: handoffDto,
      newSession: newSessionRow,
      outboxEvent: event,
    };
  });

  if (!txRes.ok) {
    return txRes;
  }

  // Step 5: Record handoff trace in runtime_private.handoff_traces
  await recordHandoffTrace(sql, {
    traceId: `trc_${crypto.randomUUID()}`,
    handoffId,
    projectId,
    ownerAuthId,
    eventType: 'agent.handoff.completed',
    detail: {
      runId,
      fromSessionId,
      toSessionId,
      fromGeneration: expectedFromGeneration,
      toGeneration: txRes.handoff.toGeneration,
      checkpointId: resolvedCheckpointId,
      traceparent: spanContext.traceparent,
    },
  });

  return {
    ok: true,
    outcome: 'applied',
    handoff: txRes.handoff,
    checkpointId: resolvedCheckpointId,
    reconciledEffects,
    replacementSession: {
      contract: 'runtime.agent_session/1',
      sessionId: txRes.newSession.session_id,
      projectId,
      runId,
      generation: Number(txRes.newSession.host_generation),
      state: txRes.newSession.status,
    },
    workPacket: assembled.workPacket,
    contextPacket: assembled.contextPacket,
    budget: assembled.budget,
    outboxEvent: txRes.outboxEvent,
  };
}
