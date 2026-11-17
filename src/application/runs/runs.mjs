import crypto from 'node:crypto';
import { validateContract } from '@morpheus/contracts';
import {
  DEFAULT_POLICY_FLAGS,
  computePolicyDigest,
  insertPolicySnapshot,
  fetchLatestPolicySnapshot,
} from '../../policy/index.mjs';
import {
  buildHandoffEvent,
  correlateOutboxEvents,
  createSpanContext,
} from '../../observability/trace-and-report.mjs';
import {
  withRuntimeTx,
  insertRunInTx,
  getRunInTx,
  updateRunStatusInTx,
  insertStepInTx,
  listStepsInTx,
  updateStepStatusInTx,
  insertAttemptInTx,
  listAttemptsInTx,
  updateAttemptStatusInTx,
  listSessionsForRunInTx,
  getLatestCheckpointInTx,
  insertOutboxEventInTx,
  listPendingOutboxEvents,
  listAllOutboxEvents,
  applyInboxEvent,
} from './store.mjs';

function toRunDto(runRow, stepRows = []) {
  const dto = {
    contract: 'runtime.run/1',
    runId: runRow.run_id,
    projectId: runRow.project_id,
    objective: runRow.objective ?? 'Morpheus execution run',
    status: runRow.status,
    stepIds: stepRows.map((s) => s.step_id ?? s.stepId),
    createdAt: new Date(runRow.created_at).toISOString(),
  };
  const check = validateContract('runtime.run/1', dto);
  if (!check.valid) {
    throw new Error(`Invalid runtime.run/1 projection: ${JSON.stringify(check.errors)}`);
  }
  return dto;
}

function toStepDto(stepRow, attemptRows = []) {
  const dto = {
    contract: 'runtime.step/1',
    stepId: stepRow.step_id,
    runId: stepRow.run_id,
    operation: stepRow.step_name,
    status: stepRow.status,
    attemptIds: attemptRows
      .filter((a) => a.step_id === stepRow.step_id)
      .map((a) => a.attempt_id),
  };
  const check = validateContract('runtime.step/1', dto);
  if (!check.valid) {
    throw new Error(`Invalid runtime.step/1 projection: ${JSON.stringify(check.errors)}`);
  }
  return dto;
}

function toAttemptDto(attemptRow) {
  const dto = {
    contract: 'runtime.attempt/1',
    attemptId: attemptRow.attempt_id,
    stepId: attemptRow.step_id,
    leaseToken: `lease_${attemptRow.attempt_id}`,
    leaseExpiresAt: new Date(Date.now() + 60_000).toISOString(),
    status: attemptRow.status,
  };
  const check = validateContract('runtime.attempt/1', dto);
  if (!check.valid) {
    throw new Error(`Invalid runtime.attempt/1 projection: ${JSON.stringify(check.errors)}`);
  }
  return dto;
}

/**
 * Starts a durable run with initial steps and transactional outbox event.
 */
export async function startRun({
  sql,
  hookDispatcher,
  projectId,
  ownerAuthId,
  runId = `run_${crypto.randomUUID()}`,
  objective,
  mode = 'offline',
  policySnapshotId = null,
  policyFlags = DEFAULT_POLICY_FLAGS,
  steps = [],
  spanContext = createSpanContext(),
}) {
  if (!objective || typeof objective !== 'string') {
    throw new Error('startRun requires a non-empty objective');
  }

  let resolvedSnapshotId = policySnapshotId;
  if (!resolvedSnapshotId) {
    const existingSnap = await fetchLatestPolicySnapshot(sql, { projectId, ownerAuthId });
    if (existingSnap && existingSnap.executionMode === mode) {
      resolvedSnapshotId = existingSnap.snapshotId;
    } else {
      const rev = (existingSnap?.policyRevision ?? 0) + 1;
      const snapId = `snap_${crypto.randomUUID()}`;
      const inserted = await insertPolicySnapshot(sql, {
        snapshotId: snapId,
        projectId,
        ownerAuthId,
        policyRevision: rev,
        executionMode: mode,
        flags: policyFlags,
        policyDigest: computePolicyDigest({ policyRevision: rev, executionMode: mode, flags: policyFlags }),
      });
      resolvedSnapshotId = inserted.snapshotId;
    }
  }

  const stepSpecs = steps.length > 0
    ? steps
    : [{ stepId: `step_${crypto.randomUUID()}`, operation: 'run.execute', ordinal: 1, status: 'ready' }];

  const result = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const runRow = await insertRunInTx(tx, {
      runId,
      projectId,
      ownerAuthId,
      mode,
      status: 'running',
      policySnapshotId: resolvedSnapshotId,
    });

    const stepRows = [];
    for (let i = 0; i < stepSpecs.length; i += 1) {
      const s = stepSpecs[i];
      const stepRow = await insertStepInTx(tx, {
        stepId: s.stepId ?? `step_${crypto.randomUUID()}`,
        runId,
        projectId,
        ownerAuthId,
        stepName: s.operation ?? s.stepName ?? 'step.execute',
        ordinal: s.ordinal ?? i + 1,
        status: s.status ?? 'ready',
      });
      stepRows.push(stepRow);
    }

    const { event } = await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: runId,
      aggregateRev: 1,
      eventType: 'run.started',
      payload: { runId, objective, mode, stepCount: stepRows.length },
    });

    return { runRow, stepRows, outboxEvent: event };
  });

  if (hookDispatcher) {
    await hookDispatcher.dispatchBoundary({
      boundary: 'command.receiptCommitted',
      projectId,
      ownerAuthId,
      runId,
      input: { receiptId: runId, outboxEventId: result.outboxEvent.eventId },
      spanContext,
    });
  }

  return {
    run: toRunDto({ ...result.runRow, objective }, result.stepRows),
    steps: result.stepRows.map((s) => toStepDto(s, [])),
    policySnapshotId: resolvedSnapshotId,
    outboxEvent: result.outboxEvent,
  };
}

/**
 * Creates a leased attempt for a step (`run -> step -> attempt`).
 */
export async function startStepAttempt({
  sql,
  projectId,
  ownerAuthId,
  runId,
  stepId,
  attemptId = `att_${crypto.randomUUID()}`,
}) {
  return withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const existingAttempts = await listAttemptsInTx(tx, { runId, projectId, ownerAuthId });
    const stepAttempts = existingAttempts.filter((a) => a.step_id === stepId);
    const attemptNumber = stepAttempts.length + 1;

    await updateStepStatusInTx(tx, { stepId, runId, projectId, ownerAuthId, status: 'claimed' });
    const attemptRow = await insertAttemptInTx(tx, {
      attemptId,
      stepId,
      runId,
      projectId,
      ownerAuthId,
      attemptNumber,
      status: 'running',
    });
    return toAttemptDto(attemptRow);
  });
}

/**
 * Completes or fails an attempt and updates the parent step deterministically.
 */
export async function completeStepAttempt({
  sql,
  projectId,
  ownerAuthId,
  runId,
  stepId,
  attemptId,
  attemptStatus = 'succeeded',
  stepStatus = null,
  errorDetail = null,
}) {
  return withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const attemptRow = await updateAttemptStatusInTx(tx, {
      attemptId,
      projectId,
      ownerAuthId,
      status: attemptStatus,
      errorDetail,
    });
    const resolvedStepStatus = stepStatus ?? (attemptStatus === 'succeeded' ? 'succeeded' : 'failed');
    const stepRow = await updateStepStatusInTx(tx, {
      stepId,
      runId,
      projectId,
      ownerAuthId,
      status: resolvedStepStatus,
    });

    const { event } = await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: stepId,
      aggregateRev: attemptRow?.attempt_number ?? 1,
      eventType: `step.${resolvedStepStatus}`,
      payload: { runId, stepId, attemptId, status: resolvedStepStatus },
    });

    return {
      attempt: attemptRow ? toAttemptDto(attemptRow) : null,
      step: stepRow ? toStepDto(stepRow, attemptRow ? [attemptRow] : []) : null,
      outboxEvent: event,
    };
  });
}

/**
 * Reads canonical run, step, attempt, session, and checkpoint state scoped to (projectId, ownerAuthId).
 */
export async function readRun({ sql, projectId, ownerAuthId, runId, objective = 'Morpheus execution run' }) {
  return withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const runRow = await getRunInTx(tx, { runId, projectId, ownerAuthId });
    if (!runRow) return null;

    const [stepRows, attemptRows, sessionRows, latestCheckpoint] = await Promise.all([
      listStepsInTx(tx, { runId, projectId, ownerAuthId }),
      listAttemptsInTx(tx, { runId, projectId, ownerAuthId }),
      listSessionsForRunInTx(tx, { runId, projectId, ownerAuthId }),
      getLatestCheckpointInTx(tx, { runId, projectId, ownerAuthId }),
    ]);

    return {
      run: toRunDto({ ...runRow, objective }, stepRows),
      steps: stepRows.map((s) => toStepDto(s, attemptRows)),
      attempts: attemptRows.map(toAttemptDto),
      sessions: sessionRows,
      latestCheckpoint: latestCheckpoint?.payload ?? null,
    };
  });
}

/**
 * Reads paged outbox/handoff events with telemetry-gap reporting (H07, H22).
 */
export async function readRunEvents({
  sql,
  projectId,
  ownerAuthId,
  runId = null,
  after = 0,
  limit = 50,
  telemetryEvents = [],
}) {
  const allOutbox = await listAllOutboxEvents(sql, { projectId, ownerAuthId });
  const filtered = runId
    ? allOutbox.filter((ev) => ev.aggregateId === runId || ev.payload?.runId === runId)
    : allOutbox;

  const start = Math.max(0, Number(after) || 0);
  const pageLimit = Math.max(1, Math.min(200, Number(limit) || 50));
  const slice = filtered.slice(start, start + pageLimit);

  const wireEvents = slice.map((ev) =>
    buildHandoffEvent({
      eventId: ev.eventId,
      projectId,
      runId: ev.payload?.runId ?? ev.aggregateId ?? 'run_none',
      eventType: ev.eventType,
      outboxEventId: ev.eventId,
      payload: ev.payload ?? {},
    }),
  );

  const correlation = correlateOutboxEvents({
    outboxEvents: slice,
    telemetryEvents,
  });

  return {
    events: wireEvents,
    cursor: start + slice.length,
    total: filtered.length,
    truncated: start + slice.length < filtered.length,
    telemetryGaps: correlation.telemetryGaps,
  };
}

/**
 * Evaluates run completion strictly from verified step & owner receipts (H13).
 * Host exit=0 or model prose "done" cannot mark a run completed when steps/receipts remain incomplete.
 */
export async function evaluateRunCompletion({
  sql,
  hookDispatcher,
  projectId,
  ownerAuthId,
  runId,
  requiredReceipts = [],
  spanContext = createSpanContext(),
}) {
  const current = await readRun({ sql, projectId, ownerAuthId, runId });
  if (!current) {
    return { ok: false, code: 'run_not_found', status: 'failed' };
  }

  const evalHook = hookDispatcher
    ? await hookDispatcher.dispatchBoundary({
        boundary: 'run.completionEvaluated',
        projectId,
        ownerAuthId,
        runId,
        input: {
          steps: current.steps,
          requiredReceipts,
        },
        spanContext,
      })
    : { ok: current.steps.every((s) => s.status === 'succeeded') && requiredReceipts.every((r) => r.verified) };

  const targetStatus = evalHook.ok ? 'completed' : 'incomplete';
  const updated = await withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const runRow = await updateRunStatusInTx(tx, { runId, projectId, ownerAuthId, status: targetStatus });
    await insertOutboxEventInTx(tx, {
      projectId,
      ownerAuthId,
      aggregateId: runId,
      aggregateRev: 2,
      eventType: `run.${targetStatus}`,
      payload: {
        runId,
        status: targetStatus,
        verified: evalHook.ok,
        blockers: evalHook.blockDetail ?? null,
      },
    });
    return runRow;
  });

  return {
    ok: evalHook.ok,
    status: targetStatus,
    run: toRunDto(updated, current.steps),
    incompleteSteps: current.steps.filter((s) => s.status !== 'succeeded').map((s) => s.stepId),
    missingReceipts: requiredReceipts.filter((r) => !r.verified).map((r) => r.receiptId ?? r.id),
    hookResult: evalHook,
  };
}

/**
 * Delivers pending outbox events to a consumer inbox with bounded retry and never rolls back committed commands (H07).
 */
export async function deliverPendingOutbox({
  sql,
  hookDispatcher = null,
  projectId,
  ownerAuthId,
  consumerName = 'runtime_continuation',
  deliverFn = null,
  maxAttempts = 3,
}) {
  const pending = await listPendingOutboxEvents(sql, { projectId, ownerAuthId });
  const delivered = [];
  const deferred = [];

  for (const ev of pending) {
    let lastError = null;
    let acked = false;
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      try {
        if (typeof deliverFn === 'function') {
          await deliverFn(ev, attempt);
        }
        const inboxRes = await applyInboxEvent(sql, {
          consumerName,
          producerDomain: 'runtime',
          eventId: ev.eventId,
          projectId,
          ownerAuthId,
          payloadDigest: ev.payloadDigest,
          eventPayload: ev.payload,
        });
        if (inboxRes.ok) {
          acked = true;
          delivered.push({ eventId: ev.eventId, deduplicated: inboxRes.deduplicated, attempts: attempt });
          if (hookDispatcher) {
            await hookDispatcher.dispatchBoundary({
              boundary: 'receipt.delivered',
              projectId,
              ownerAuthId,
              runId: ev.payload?.runId ?? ev.aggregateId,
              eventId: ev.eventId,
              deliveryAttempt: attempt,
              input: { eventId: ev.eventId, delivered: true },
            });
          }
          break;
        }
        lastError = inboxRes.code;
      } catch (err) {
        lastError = err?.message ?? 'Outbox delivery failed';
      }
    }
    if (!acked) {
      deferred.push({
        eventId: ev.eventId,
        status: 'pending_delivery',
        reason: lastError,
        committedPreserved: true,
      });
    }
  }

  return {
    delivered,
    deferred,
    pendingCount: deferred.length,
  };
}
