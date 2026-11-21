import crypto from 'node:crypto';
import { assembleAgentWorkPacket, verifyReadSetFreshness } from '../../context/index.mjs';
import { evaluateEffectPolicy, fetchLatestPolicySnapshot } from '../../policy/index.mjs';
import { createSpanContext } from '../../observability/trace-and-report.mjs';
import {
  withRuntimeTx,
  getRunInTx,
  updateRunStatusInTx,
  listStepsInTx,
  listSessionsForRunInTx,
  getLatestCheckpointInTx,
  insertOutboxEventInTx,
} from './store.mjs';

/**
 * Resumes a run from durable receipts and last checkpoint (H10, H12, H15).
 * Inspects/reconciles uncertain effects by existing request identity without issuing duplicate generation.
 */
export async function resumeRun({
  sql,
  hookDispatcher,
  projectId,
  ownerAuthId,
  runId,
  role = 'worker',
  objective = null,
  uncertainEffects = [],
  reconcileEffectFn = null,
  skillBindings = [],
  skillStatuses = {},
  currentRevisions = null,
  contextItems = [],
  requiredContextIds = [],
  readRevision = 1,
  budget = {},
  pinnedSnapshot = null,
  policyContext = null,
  spanContext = createSpanContext(),
}) {
  const state = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const runRow = await getRunInTx(tx, { runId, projectId, ownerAuthId });
    if (!runRow) return null;
    const [steps, sessions, latestCheckpoint] = await Promise.all([
      listStepsInTx(tx, { runId, projectId, ownerAuthId }),
      listSessionsForRunInTx(tx, { runId, projectId, ownerAuthId }),
      getLatestCheckpointInTx(tx, { runId, projectId, ownerAuthId }),
    ]);
    return { runRow, steps, sessions, latestCheckpoint };
  });

  if (!state) {
    return { ok: false, outcome: 'blocked', code: 'run_not_found' };
  }

  const checkpointPayload = state.latestCheckpoint?.payload ?? null;
  const allUncertain = [
    ...uncertainEffects,
    ...(checkpointPayload?.pendingUncertainEffects ?? []),
  ];

  if (hookDispatcher) {
    const prepHook = await hookDispatcher.dispatchBoundary({
      boundary: 'run.resuming',
      projectId,
      ownerAuthId,
      runId,
      input: { uncertainEffects: allUncertain, skillBindings, skillStatuses },
      spanContext,
    });
    if (!prepHook.ok) {
      return { ok: false, outcome: 'blocked', code: prepHook.denialCode, hookResult: prepHook };
    }
  }

  if (pinnedSnapshot && policyContext) {
    const liveSnap = await fetchLatestPolicySnapshot(sql, { projectId, ownerAuthId });
    const decision = evaluateEffectPolicy({
      pinnedSnapshot,
      liveSnapshot: liveSnap ?? pinnedSnapshot,
      context: policyContext,
      effectKind: 'pureCompute',
    });
    if (!decision.allowed) {
      return { ok: false, outcome: 'blocked', code: decision.denialCode, reasons: decision.reasons };
    }
  }

  if (currentRevisions && Array.isArray(checkpointPayload?.readSet)) {
    const freshness = verifyReadSetFreshness(checkpointPayload.readSet, currentRevisions);
    if (!freshness.fresh) {
      return {
        ok: false,
        outcome: 'conflict',
        code: 'stale_read_set_revision',
        staleEntries: freshness.staleEntries,
      };
    }
  }

  // Reconcile uncertain effects strictly by existing request/job identity (never re-generate)
  const reconciledEffects = [];
  for (const eff of allUncertain) {
    if (typeof reconcileEffectFn === 'function') {
      const rec = await reconcileEffectFn(eff);
      reconciledEffects.push({
        ...eff,
        reconciled: true,
        reconcileAction: 'inspect_existing_only',
        newGenerationIssued: false,
        resolution: rec,
      });
    } else {
      reconciledEffects.push({
        ...eff,
        reconciled: false,
        reconcileAction: 'inspect_existing_only',
        newGenerationIssued: false,
        status: 'reconcile_pending',
      });
    }
  }

  const assembled = assembleAgentWorkPacket({
    projectId,
    runId,
    role,
    objective: objective ?? `Resume run ${runId}`,
    skillBindings,
    skillStatuses,
    isExistingRun: true,
    contextItems,
    requiredContextIds,
    readRevision,
    budget,
    acceptedReceiptRefs: checkpointPayload?.acceptedReceiptRefs ?? [],
    checkpointId: checkpointPayload?.checkpointId ?? null,
    pendingUncertainEffects: reconciledEffects.filter((r) => !r.reconciled),
    nextActionCandidates: checkpointPayload?.nextActionCandidates ?? [],
  });

  if (!assembled.ok) {
    return {
      ok: false,
      outcome: 'blocked',
      code: assembled.code,
      detail: assembled.errors ?? null,
    };
  }

  await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    await updateRunStatusInTx(tx, { runId, projectId, ownerAuthId, status: 'running' });
    await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: runId,
      aggregateRev: 2,
      eventType: 'run.resumed',
      payload: {
        runId,
        checkpointId: checkpointPayload?.checkpointId ?? null,
        reconciledCount: reconciledEffects.length,
        packetId: assembled.workPacket.packetId,
      },
    });
  });

  return {
    ok: true,
    outcome: 'applied',
    runId,
    checkpoint: checkpointPayload,
    reconciledEffects,
    steps: state.steps,
    sessions: state.sessions,
    workPacket: assembled.workPacket,
    contextPacket: assembled.contextPacket,
    budget: assembled.budget,
  };
}
