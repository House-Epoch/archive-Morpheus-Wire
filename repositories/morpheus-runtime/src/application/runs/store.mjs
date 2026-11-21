import crypto from 'node:crypto';
import { canonicalizeJcs } from '@morpheus/contracts';
import { sanitizeTelemetryPayload } from '../../observability/trace-and-report.mjs';

export async function withRuntimeTx(sql, ownerAuthId, fn) {
  if (!sql) {
    throw new Error('Postgres sql client is required for runtime_private operations');
  }
  if (!ownerAuthId) {
    throw new Error('ownerAuthId is required for RLS-scoped runtime_private transaction');
  }
  return sql.begin(async (tx) => {
    await tx.unsafe('SET LOCAL ROLE role_runtime_app');
    const claimsJson = JSON.stringify({ sub: ownerAuthId, role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
    return fn(tx);
  });
}

export function buildCommandReceiptId({ ownerNamespace = 'runtime', principalId, projectId, requestId }) {
  const hash = crypto
    .createHash('sha256')
    .update(canonicalizeJcs({ ownerNamespace, principalId, projectId, requestId }), 'utf8')
    .digest('hex')
    .slice(0, 40);
  return `cmdrcpt_${hash}`;
}

export function commandLifecycleEventId(receiptId) {
  const hex=crypto.createHash('sha256').update('command-lifecycle:'+receiptId).digest('hex');
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-5${hex.slice(13,16)}-8${hex.slice(17,20)}-${hex.slice(20,32)}`;
}

export async function ensureCommandLifecycleInTx(tx,{receiptId,projectId,ownerAuthId,operation,requestId,requestDigestSha256,result}){
  return insertOutboxEventInTx(tx,{eventId:commandLifecycleEventId(receiptId),projectId,ownerAuthId,
    aggregateId:receiptId,eventType:'runtime.command.receipt_committed',committedReceiptId:receiptId,
    payload:{receiptId,requestId,operation,requestDigestSha256,outcome:result?.outcome??'applied',runId:result?.data?.run?.runId??'run_none'}});
}

/**
 * Checks or claims an idempotent command receipt inside an active runtime_private transaction.
 * Enforces `(ownerNamespace, principalId, projectId, requestId)` + requestDigestSha256 conflict detection.
 */
export async function findOrClaimCommandReceiptInTx(tx, {
  ownerNamespace = 'runtime',
  principalId,
  projectId,
  ownerAuthId,
  requestId,
  requestDigestSha256,
}) {
  const receiptId = buildCommandReceiptId({ ownerNamespace, principalId, projectId, requestId });
  const [existing] = await tx`
    SELECT * FROM runtime_private.hook_receipts
    WHERE receipt_id = ${receiptId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
    FOR UPDATE
  `;
  if (!existing) {
    return { status: 'new', receiptId, existing: null };
  }
  if (existing.payload?.requestDigestSha256 !== requestDigestSha256) {
    return {
      status: 'conflict',
      receiptId,
      existing: existing.payload,
    };
  }
  return {
    status: 'replay',
    receiptId,
    existing: existing.payload,
  };
}

export async function saveCommandReceiptInTx(tx, {
  receiptId,
  projectId,
  ownerAuthId,
  operation,
  requestId,
  requestDigestSha256,
  result,
}) {
  const payload = sanitizeTelemetryPayload({
    kind: 'command_receipt',
    operation,
    requestId,
    requestDigestSha256,
    result,
  });
  const [row] = await tx`
    INSERT INTO runtime_private.hook_receipts (
      receipt_id, project_id, owner_auth_id, hook_name, event_key, payload
    ) VALUES (
      ${receiptId},
      ${projectId},
      ${ownerAuthId}::uuid,
      'runtime.command_receipt',
      ${requestId},
      ${tx.json(payload)}
    )
    ON CONFLICT (receipt_id) DO NOTHING
    RETURNING *
  `;
  if(row)await ensureCommandLifecycleInTx(tx,{receiptId,projectId,ownerAuthId,operation,requestId,requestDigestSha256,result});
  return row ?? null;
}

/**
 * Inserts a durable transactional outbox event in the same transaction as the state mutation (H07).
 */
export async function insertOutboxEventInTx(tx, {
  eventId = crypto.randomUUID(),
  projectId,
  ownerAuthId,
  aggregateId,
  aggregateRev = 1,
  ownerEpoch = 1,
  eventType,
  payload,
  committedReceiptId = null,
  turnEndInput = null,
  postHookBoundary = null, postHookInput = null,
}) {
  const cleanPayload = sanitizeTelemetryPayload(payload);
  const payloadDigest = crypto
    .createHash('sha256')
    .update(canonicalizeJcs(cleanPayload), 'utf8')
    .digest('hex');

  const receiptId = `outbox_${eventId}`;
  const body = {
    kind: 'outbox_event',
    eventId,
    projectId,
    aggregateId,
    aggregateRev,
    ownerEpoch,
    eventType,
    payloadDigest,
    payload: cleanPayload,
    deliveredAt: null,
    ...(committedReceiptId?{committedReceiptId,commitHookPending:true}:{}),
    ...(turnEndInput?{turnEndInput:sanitizeTelemetryPayload(turnEndInput),turnEndHookPending:true}:{}),
    ...(postHookBoundary?{postHookBoundary,postHookInput:sanitizeTelemetryPayload(postHookInput??{}),postHookPending:true}:{}),
  };

  const [row] = await tx`
    INSERT INTO runtime_private.hook_receipts (
      receipt_id, project_id, owner_auth_id, hook_name, event_key, payload
    ) VALUES (
      ${receiptId},
      ${projectId},
      ${ownerAuthId}::uuid,
      'runtime.outbox',
      ${eventId},
      ${tx.json(body)}
    )
    ON CONFLICT(receipt_id) DO NOTHING
    RETURNING *
  `;
  if(!row){
    const [existing]=await tx`SELECT * FROM runtime_private.hook_receipts WHERE receipt_id=${receiptId} AND project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid`;
    if(!existing||existing.payload?.payloadDigest!==payloadDigest)throw Object.assign(new Error('outbox_event_digest_conflict'),{code:'outbox_event_digest_conflict'});
    return {row:existing,event:existing.payload};
  }
  return { row, event: body };
}

export async function listPendingOutboxEvents(sql, { projectId, ownerAuthId }) {
  return withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const rows = await tx`
      SELECT * FROM runtime_private.hook_receipts
      WHERE project_id = ${projectId}
        AND owner_auth_id = ${ownerAuthId}::uuid
        AND hook_name = 'runtime.outbox'
        AND ((payload->>'deliveredAt') IS NULL OR payload->>'deliveryHookPending'='true' OR payload->>'commitHookPending'='true' OR payload->>'turnEndHookPending'='true' OR payload->>'postHookPending'='true')
      ORDER BY created_at ASC
    `;
    return rows.map((r) => r.payload);
  });
}

export async function listAllOutboxEvents(sql, { projectId, ownerAuthId }) {
  return withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const rows = await tx`
      SELECT * FROM runtime_private.hook_receipts
      WHERE project_id = ${projectId}
        AND owner_auth_id = ${ownerAuthId}::uuid
        AND hook_name = 'runtime.outbox'
      ORDER BY created_at ASC
    `;
    return rows.map((r) => r.payload);
  });
}

/** Update Runtime-owned delivery state only; never touch the command or its domain result. */
export async function patchOutboxEvent(sql,{projectId,ownerAuthId,eventId,patch}){
  return withRuntimeTx(sql,ownerAuthId,async tx=>{
    const [row]=await tx`UPDATE runtime_private.hook_receipts SET payload=payload||${tx.json(sanitizeTelemetryPayload(patch))}
      WHERE receipt_id=${'outbox_'+eventId} AND project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid RETURNING payload`;
    if(!row)throw Object.assign(new Error('outbox_event_missing'),{code:'outbox_event_missing'});
    return row.payload;
  });
}

/**
 * Applies an outbox event into a consumer's transactional inbox with idempotent dedup (H07, H18).
 */
export async function applyInboxEvent(sql, {
  consumerName,
  producerDomain = 'runtime',
  eventId,
  projectId,
  ownerAuthId,
  payloadDigest,
  eventPayload,
}) {
  if(!projectId||projectId==='__legacy_unscoped__')throw new Error('Explicit owned project is required for delivery');
  return withRuntimeTx(sql, ownerAuthId, async (tx) => {
    const inboxId = `inbox_${consumerName}_${producerDomain}_${eventId}`;
    const body = sanitizeTelemetryPayload({
      kind: 'inbox_receipt',
      consumerName,
      producerDomain,
      eventId,
      payloadDigest,
      status: 'applied',
      appliedAt: new Date().toISOString(),
      eventPayload,
    });

    const inserted = await tx`
      INSERT INTO runtime_private.hook_receipts (
        receipt_id, project_id, owner_auth_id, hook_name, event_key, payload
      ) VALUES (
        ${inboxId},
        ${projectId},
        ${ownerAuthId}::uuid,
        'runtime.inbox',
        ${eventId},
        ${tx.json(body)}
      )
      ON CONFLICT (receipt_id) DO NOTHING
      RETURNING *
    `;

    if (inserted.length === 0) {
      const [existing] = await tx`
        SELECT * FROM runtime_private.hook_receipts
        WHERE receipt_id = ${inboxId}
          AND project_id = ${projectId}
          AND owner_auth_id = ${ownerAuthId}::uuid
      `;
      if (!existing) {
        return { ok: false, code: 'cross_project_inbox_collision', deduplicated: false };
      }
      if (existing.payload?.payloadDigest !== payloadDigest) {
        return { ok: false, conflict: true, code: 'inbox_digest_mismatch', deduplicated: false };
      }
      return { ok: true, deduplicated: true, receipt: existing.payload };
    }

    await tx`
      INSERT INTO runtime_private.outbox_delivery_cursors (
        consumer_name, producer_domain, owner_auth_id, project_id, last_event_id, last_delivered_at, updated_at
      ) VALUES (
        ${consumerName},
        ${producerDomain},
        ${ownerAuthId}::uuid,
        ${projectId},
        ${eventId}::uuid,
        now(),
        now()
      )
      ON CONFLICT (owner_auth_id, project_id, consumer_name, producer_domain) DO UPDATE SET
        last_event_id     = EXCLUDED.last_event_id,
        last_delivered_at = EXCLUDED.last_delivered_at,
        updated_at        = now()
    `;

    // Mark outbox event delivered if it lives in runtime_private
    const outboxId = `outbox_${eventId}`;
    const deliveredAt = new Date().toISOString();
    await tx`
      UPDATE runtime_private.hook_receipts
      SET payload = jsonb_set(payload, '{deliveredAt}', to_jsonb(${deliveredAt}::text), true)||${tx.json({deliveryHookPending:true})}
      WHERE receipt_id = ${outboxId}
        AND project_id = ${projectId}
        AND owner_auth_id = ${ownerAuthId}::uuid
    `;

    return { ok: true, deduplicated: false, receipt: body };
  });
}

export async function insertRunInTx(tx, {
  runId,
  projectId,
  ownerAuthId,
  mode,
  status = 'running',
  policySnapshotId,
}) {
  const [row] = await tx`
    INSERT INTO runtime_private.runs (
      run_id, project_id, owner_auth_id, mode, status, policy_snapshot_id
    ) VALUES (
      ${runId},
      ${projectId},
      ${ownerAuthId}::uuid,
      ${mode},
      ${status},
      ${policySnapshotId}
    )
    RETURNING *
  `;
  return row;
}

export async function getRunInTx(tx, { runId, projectId, ownerAuthId }) {
  const [row] = await tx`
    SELECT * FROM runtime_private.runs
    WHERE run_id = ${runId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
  `;
  return row ?? null;
}

export async function updateRunStatusInTx(tx, { runId, projectId, ownerAuthId, status }) {
  const [row] = await tx`
    UPDATE runtime_private.runs
    SET status = ${status}, updated_at = now()
    WHERE run_id = ${runId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
    RETURNING *
  `;
  return row ?? null;
}

export async function insertStepInTx(tx, {
  stepId,
  runId,
  projectId,
  ownerAuthId,
  stepName,
  ordinal,
  status = 'ready',
}) {
  const [row] = await tx`
    INSERT INTO runtime_private.steps (
      step_id, run_id, project_id, owner_auth_id, step_name, ordinal, status
    ) VALUES (
      ${stepId},
      ${runId},
      ${projectId},
      ${ownerAuthId}::uuid,
      ${stepName},
      ${ordinal},
      ${status}
    )
    RETURNING *
  `;
  return row;
}

export async function listStepsInTx(tx, { runId, projectId, ownerAuthId }) {
  return tx`
    SELECT * FROM runtime_private.steps
    WHERE run_id = ${runId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
    ORDER BY ordinal ASC
  `;
}

export async function updateStepStatusInTx(tx, { stepId, runId, projectId, ownerAuthId, status }) {
  const [row] = await tx`
    UPDATE runtime_private.steps
    SET status = ${status}, updated_at = now()
    WHERE step_id = ${stepId}
      AND run_id = ${runId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
    RETURNING *
  `;
  return row ?? null;
}

export async function insertAttemptInTx(tx, {
  attemptId,
  stepId,
  runId,
  projectId,
  ownerAuthId,
  attemptNumber,
  status = 'leased',
  errorDetail = null,
}) {
  const [row] = await tx`
    INSERT INTO runtime_private.attempts (
      attempt_id, step_id, run_id, project_id, owner_auth_id, attempt_number, status, error_detail
    ) VALUES (
      ${attemptId},
      ${stepId},
      ${runId},
      ${projectId},
      ${ownerAuthId}::uuid,
      ${attemptNumber},
      ${status},
      ${errorDetail}
    )
    RETURNING *
  `;
  return row;
}

export async function listAttemptsInTx(tx, { runId, projectId, ownerAuthId }) {
  return tx`
    SELECT * FROM runtime_private.attempts
    WHERE run_id = ${runId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
    ORDER BY created_at ASC
  `;
}

export async function updateAttemptStatusInTx(tx, { attemptId, projectId, ownerAuthId, status, errorDetail = null }) {
  const [row] = await tx`
    UPDATE runtime_private.attempts
    SET status = ${status}, error_detail = ${errorDetail}, updated_at = now()
    WHERE attempt_id = ${attemptId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
    RETURNING *
  `;
  return row ?? null;
}

export async function upsertAgentSessionInTx(tx, {
  sessionId,
  projectId,
  ownerAuthId,
  runId,
  agentName,
  provider,
  hostGeneration = 1,
  status = 'attached',
}) {
  const [row] = await tx`
    INSERT INTO runtime_private.agent_sessions (
      session_id, project_id, owner_auth_id, run_id, agent_name, provider, host_generation, status
    ) VALUES (
      ${sessionId},
      ${projectId},
      ${ownerAuthId}::uuid,
      ${runId},
      ${agentName},
      ${provider},
      ${hostGeneration},
      ${status}
    )
    ON CONFLICT (session_id) DO UPDATE SET
      status     = EXCLUDED.status,
      updated_at = now()
    WHERE runtime_private.agent_sessions.project_id = EXCLUDED.project_id
      AND runtime_private.agent_sessions.owner_auth_id = EXCLUDED.owner_auth_id
    RETURNING *
  `;
  return row ?? null;
}

export async function getAgentSessionInTx(tx, { sessionId, projectId, ownerAuthId }) {
  const [row] = await tx`
    SELECT * FROM runtime_private.agent_sessions
    WHERE session_id = ${sessionId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
  `;
  return row ?? null;
}

export async function listSessionsForRunInTx(tx, { runId, projectId, ownerAuthId }) {
  return tx`
    SELECT * FROM runtime_private.agent_sessions
    WHERE run_id = ${runId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
    ORDER BY host_generation ASC, created_at ASC
  `;
}

/**
 * Atomically freezes and replaces an active session ONLY if host_generation matches expectedFromGeneration (H14).
 */
export async function advanceSessionGenerationInTx(tx, {
  sessionId,
  projectId,
  ownerAuthId,
  expectedFromGeneration,
  nextStatus = 'replaced',
}) {
  const [row] = await tx`
    UPDATE runtime_private.agent_sessions
    SET host_generation = host_generation + 1,
        status = ${nextStatus},
        updated_at = now()
    WHERE session_id = ${sessionId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
      AND host_generation = ${expectedFromGeneration}
      AND status NOT IN ('replaced', 'ended')
    RETURNING *
  `;
  return row ?? null;
}

export async function insertCheckpointInTx(tx, {
  checkpointId,
  runId,
  stepId,
  projectId,
  ownerAuthId,
  payload,
}) {
  const [row] = await tx`
    INSERT INTO runtime_private.checkpoints (
      checkpoint_id, run_id, step_id, project_id, owner_auth_id, payload
    ) VALUES (
      ${checkpointId},
      ${runId},
      ${stepId},
      ${projectId},
      ${ownerAuthId}::uuid,
      ${tx.json(sanitizeTelemetryPayload(payload))}
    )
    ON CONFLICT (checkpoint_id) DO NOTHING
    RETURNING *
  `;
  if (row) return row;
  const [existing] = await tx`
    SELECT * FROM runtime_private.checkpoints
    WHERE checkpoint_id = ${checkpointId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
  `;
  return existing ?? null;
}

export async function getLatestCheckpointInTx(tx, { runId, projectId, ownerAuthId }) {
  const [row] = await tx`
    SELECT * FROM runtime_private.checkpoints
    WHERE run_id = ${runId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
    ORDER BY created_at DESC
    LIMIT 1
  `;
  return row ?? null;
}

export async function getCheckpointByIdInTx(tx, { checkpointId, projectId, ownerAuthId }) {
  const [row] = await tx`
    SELECT * FROM runtime_private.checkpoints
    WHERE checkpoint_id = ${checkpointId}
      AND project_id = ${projectId}
      AND owner_auth_id = ${ownerAuthId}::uuid
  `;
  return row ?? null;
}

export async function insertHandoffInTx(tx, {
  handoffId,
  projectId,
  ownerAuthId,
  runId,
  fromAgent,
  toAgent,
  payload,
  status = 'completed',
}) {
  const [row] = await tx`
    INSERT INTO runtime_private.handoffs (
      handoff_id, project_id, owner_auth_id, run_id, from_agent, to_agent, payload, status
    ) VALUES (
      ${handoffId},
      ${projectId},
      ${ownerAuthId}::uuid,
      ${runId},
      ${fromAgent},
      ${toAgent},
      ${tx.json(sanitizeTelemetryPayload(payload))},
      ${status}
    )
    RETURNING *
  `;
  return row;
}
