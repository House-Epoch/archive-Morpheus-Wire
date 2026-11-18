import crypto from 'node:crypto';
import {AsyncLocalStorage} from 'node:async_hooks';
import { canonicalizeJcs, validateContract } from '@morpheus/contracts';
import {
  buildFailureReport,
  buildHandoffEvent,
  createSpanContext,
  sanitizeTelemetryPayload,
} from '../observability/trace-and-report.mjs';

function computeSha256Jcs(value) {
  return crypto.createHash('sha256').update(canonicalizeJcs(value), 'utf8').digest('hex');
}

function deriveInvocationId({ eventId, hookId, handlerRelease, boundary, runStepAttempt }) {
  return `inv_${computeSha256Jcs({
    v: 1,
    eventId,
    hookId,
    handlerRelease,
    boundary,
    runStepAttempt,
  }).slice(0, 32)}`;
}

async function runWithDeadline(fn, deadlineMs) {
  let timerId = null;
  try {
    const timeoutPromise = new Promise((_, reject) => {
      timerId = setTimeout(() => {
        const err = new Error(`Hook execution exceeded deadline (${deadlineMs}ms)`);
        err.code = 'HOOK_TIMEOUT';
        reject(err);
      }, deadlineMs);
    });
    return await Promise.race([Promise.resolve().then(fn), timeoutPromise]);
  } finally {
    if (timerId !== null) clearTimeout(timerId);
  }
}

async function withRuntimeTx(sql, ownerAuthId, fn) {
  return sql.begin(async (tx) => {
    await tx.unsafe('SET LOCAL ROLE role_runtime_app');
    const claimsJson = JSON.stringify({ sub: ownerAuthId, role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
    return fn(tx);
  });
}

/**
 * Dispatches admitted lifecycle hooks with strict <250ms pure guard deadlines,
 * reentrancy detection (H18), transactional dedup in `runtime_private.hook_receipts` (H02),
 * required-vs-advisory failure semantics (H05, H06), and secret-redacted telemetry.
 */
export function createHookDispatcher({
  registry,
  sql = null,
  onTelemetryEvent = null,
} = {}) {
  const memoryReceipts = new Map();
  const boundaryScope = new AsyncLocalStorage();

  async function persistOrDeduplicateReceipt({
    receiptId,
    projectId,
    ownerAuthId,
    hookName,
    eventKey,
    inputDigest,
    recordPayload,
    retryFailedPost = false,
  }) {
    if (!sql || !ownerAuthId) {
      const existing = memoryReceipts.get(receiptId);
      if (existing) {
        if (existing.inputDigest !== inputDigest) {
          return { conflict: true, existing };
        }
        if(retryFailedPost && Number(existing.record.deliveryAttempt??1)<recordPayload.deliveryAttempt){
          recordPayload.attemptHistory=[...(existing.record.attemptHistory??[]),{deliveryAttempt:existing.record.deliveryAttempt??1,hookResult:existing.record.hookResult}].slice(-10);
          memoryReceipts.set(receiptId,{inputDigest,record:recordPayload});
          return {deduplicated:false,receipt:recordPayload};
        }
        return { deduplicated: true, receipt: existing.record };
      }
      const entry = { inputDigest, record: recordPayload };
      memoryReceipts.set(receiptId, entry);
      return { deduplicated: false, receipt: recordPayload };
    }

    return withRuntimeTx(sql, ownerAuthId, async (tx) => {
      const storedBody = sanitizeTelemetryPayload({
        inputDigest,
        ...recordPayload,
      });
      const inserted = await tx`
        INSERT INTO runtime_private.hook_receipts (
          receipt_id, project_id, owner_auth_id, hook_name, event_key, payload
        ) VALUES (
          ${receiptId},
          ${projectId},
          ${ownerAuthId}::uuid,
          ${hookName},
          ${eventKey},
          ${tx.json(storedBody)}
        )
        ON CONFLICT (receipt_id) DO NOTHING
        RETURNING *
      `;

      if (inserted.length > 0) {
        return { deduplicated: false, receipt: storedBody, row: inserted[0] };
      }

      const [existing] = await tx`
        SELECT * FROM runtime_private.hook_receipts
        WHERE receipt_id = ${receiptId}
          AND project_id = ${projectId}
          AND owner_auth_id = ${ownerAuthId}::uuid
      `;
      if (!existing) {
        return { conflict: true, code: 'cross_project_or_owner_receipt_collision' };
      }
      if (existing.payload?.inputDigest !== inputDigest) {
        return { conflict: true, code: 'hook_invocation_digest_mismatch', existing: existing.payload };
      }
      if(retryFailedPost && Number(existing.payload.deliveryAttempt??1)<recordPayload.deliveryAttempt){
        const updated={...storedBody,attemptHistory:[...(existing.payload.attemptHistory??[]),{deliveryAttempt:existing.payload.deliveryAttempt??1,hookResult:existing.payload.hookResult}].slice(-10)};
        const [row]=await tx`UPDATE runtime_private.hook_receipts SET payload=${tx.json(updated)}
          WHERE receipt_id=${receiptId} AND project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid
            AND coalesce((payload->>'deliveryAttempt')::integer,1)<${recordPayload.deliveryAttempt}
            AND payload->'hookResult'->>'outcome' IN ('block','defer','failed','timed_out') RETURNING *`;
        if(row)return {deduplicated:false,receipt:updated,row};
        const [winner]=await tx`SELECT * FROM runtime_private.hook_receipts WHERE receipt_id=${receiptId} AND project_id=${projectId} AND owner_auth_id=${ownerAuthId}::uuid`;
        return {deduplicated:true,receipt:winner.payload,row:winner};
      }
      return { deduplicated: true, receipt: existing.payload, row: existing };
    });
  }

  async function readReceipt({ projectId, ownerAuthId, receiptId }) {
    if (!sql) {
      const rec = memoryReceipts.get(receiptId);
      if (!rec || rec.record?.projectId !== projectId || rec.record?.ownerAuthId!==ownerAuthId) return null;
      return {
        receiptId,
        projectId,
        inputDigest: rec.inputDigest,
        ...rec.record,
      };
    }
    return withRuntimeTx(sql, ownerAuthId, async (tx) => {
      const [row] = await tx`
        SELECT * FROM runtime_private.hook_receipts
        WHERE receipt_id = ${receiptId}
          AND project_id = ${projectId}
          AND owner_auth_id = ${ownerAuthId}::uuid
      `;
      if (!row) return null;
      return {
        receiptId: row.receipt_id,
        projectId: row.project_id,
        hookName: row.hook_name,
        eventKey: row.event_key,
        createdAt: row.created_at,
        ...(row.payload ?? {}),
      };
    });
  }

  async function dispatchBoundary(args) {
    return boundaryScope.run(new Set(boundaryScope.getStore()??[]),()=>dispatchBoundaryInScope(args));
  }

  async function dispatchBoundaryInScope({
    boundary,
    phase = null,
    eventId = `evt_${crypto.randomUUID()}`,
    projectId,
    ownerAuthId,
    runId = 'run_none',
    runStepAttempt = 'step_none:0',
    deliveryAttempt = 1,
    input = {},
    spanContext = createSpanContext(),
  }) {
    const activeBoundaries=boundaryScope.getStore();
    const definitions = registry.getHooksForBoundary(boundary, phase);
    const results = [];
    let blocked = false;
    let blockDetail = null;
    const advisoryFailures = [];

    const reentrancyKey = `${projectId}:${runId}:${boundary}:${runStepAttempt}`;
    if (activeBoundaries.has(reentrancyKey)) {
      const report = buildFailureReport({
        stage: 'hook_dispatch',
        code: 'reentrant_hook_invocation',
        boundary,
        observedFacts: [`Reentrant invocation blocked at ${boundary} (${reentrancyKey})`],
        traceContext: spanContext,
      });
      return {
        ok: false,
        boundary,
        blocked: true,
        denialCode: 'reentrant_hook_invocation',
        results: [],
        advisoryFailures: [],
        failureReport: report,
      };
    }

    activeBoundaries.add(reentrancyKey);
    try {
      const safeInputDigest = computeSha256Jcs(sanitizeTelemetryPayload(input));

      for (const def of definitions) {
        const invocationId = deriveInvocationId({
          eventId,
          hookId: def.hookId,
          handlerRelease: def.release,
          boundary,
          runStepAttempt,
        });

        const invocationDto = {
          contract: 'runtime.hook_invocation/1',
          invocationId,
          eventId,
          definitionRef: `${def.hookId}@${def.release}`,
          phase: def.phase,
          projectId,
          runId,
          deliveryAttempt,
          inputDigest: safeInputDigest,
        };
        const invCheck = validateContract('runtime.hook_invocation/1', invocationDto);
        if (!invCheck.valid) {
          throw new Error(`Invalid hook_invocation DTO: ${JSON.stringify(invCheck.errors)}`);
        }

        // Check existing receipt first for deduplication / digest conflict (H02)
        const existingReceipt = await readReceipt({ projectId, ownerAuthId, receiptId: invocationId });
        if (existingReceipt) {
          if (existingReceipt.inputDigest !== safeInputDigest) {
            const report = buildFailureReport({
              stage: 'hook_dedup',
              code: 'hook_invocation_digest_mismatch',
              boundary,
              expected: { inputDigest: existingReceipt.inputDigest },
              observed: { inputDigest: safeInputDigest },
              observedFacts: [`Duplicate invocationId ${invocationId} arrived with conflicting inputDigest`],
              traceContext: spanContext,
            });
            return {
              ok: false,
              conflict: true,
              blocked: true,
              boundary,
              denialCode: 'hook_invocation_digest_mismatch',
              results,
              advisoryFailures,
              failureReport: report,
            };
          }
          const cachedResult = existingReceipt.hookResult ?? existingReceipt;
          const retryFailedPost=def.phase==='post' && ['required_record','required_delivery'].includes(def.requirement)
            && ['block','defer','failed','timed_out'].includes(cachedResult.outcome)
            && deliveryAttempt>Number(existingReceipt.deliveryAttempt??1);
          if(!retryFailedPost){
          results.push({ ...cachedResult, deduplicated: true });
          if (['block', 'defer'].includes(cachedResult.outcome) && def.requirement !== 'advisory') {
            blocked = true;
            blockDetail = {
              hookId: def.hookId,
              handlerId: def.handlerId,
              outcome: cachedResult.outcome,
              diagnosticCodes: cachedResult.diagnosticCodes ?? [],
              detail: existingReceipt.detail ?? {},
            };
            break;
          }
          continue;
          }
        }

        const retryFailedPost=Boolean(existingReceipt);
        const handler = registry.resolveHandler(def.handlerId);
        let rawOutcome;
        let executionError = null;
        const effectiveDeadline = def.requirement === 'required_guard'
          ? Math.min(def.deadlineMs ?? 250, 250)
          : (def.deadlineMs ?? 5000);

        if (!handler) {
          executionError = { code: 'missing_admitted_handler', message: `Missing handler ${def.handlerId}` };
        } else {
          try {
            rawOutcome = await runWithDeadline(() => handler({
              ...input,
              boundary,
              projectId,
              ownerAuthId,
              runId,
              invocationId,
              eventId,deliveryAttempt,
              dispatchNestedBoundary: (nestedArgs) => dispatchBoundary(nestedArgs),
            }), effectiveDeadline);
          } catch (err) {
            executionError = {
              code: err?.code === 'HOOK_TIMEOUT' ? 'hook_timeout' : 'hook_handler_error',
              message: err?.message ?? 'Hook handler threw',
            };
          }
        }

        const isAdvisory = def.requirement === 'advisory';
        let resultDto;

        if (executionError) {
          resultDto = {
            contract: 'runtime.hook_result/1',
            invocationId,
            handlerRelease: def.release,
            outcome: isAdvisory
              ? (executionError.code === 'hook_timeout' ? 'timed_out' : 'failed')
              : 'block',
            diagnosticCodes: [executionError.code],
            receiptRef: invocationId,
          };
        } else {
          const validOutcomes = isAdvisory
            ? ['observed', 'unsupported', 'failed', 'timed_out']
            : ['continue', 'block', 'defer'];
          const candidateOutcome = rawOutcome?.outcome;
          if (!validOutcomes.includes(candidateOutcome)) {
            resultDto = {
              contract: 'runtime.hook_result/1',
              invocationId,
              handlerRelease: def.release,
              outcome: isAdvisory ? 'failed' : 'block',
              diagnosticCodes: ['invalid_hook_handler_output'],
              receiptRef: invocationId,
            };
          } else {
            resultDto = {
              contract: 'runtime.hook_result/1',
              invocationId,
              handlerRelease: def.release,
              outcome: candidateOutcome,
              diagnosticCodes: Array.isArray(rawOutcome?.diagnosticCodes) ? rawOutcome.diagnosticCodes : [],
              receiptRef: invocationId,
            };
          }
        }

        const resCheck = validateContract('runtime.hook_result/1', resultDto);
        if (!resCheck.valid) {
          throw new Error(`Invalid runtime.hook_result/1: ${JSON.stringify(resCheck.errors)}`);
        }

        const persisted = await persistOrDeduplicateReceipt({
          receiptId: invocationId,
          projectId,
          ownerAuthId,
          hookName: `${boundary}:${def.hookId}`,
          eventKey: eventId,
          inputDigest: safeInputDigest,
          retryFailedPost,
          recordPayload: {
            projectId,ownerAuthId,deliveryAttempt,
            boundary,
            hookId: def.hookId,
            handlerId: def.handlerId,
            requirement: def.requirement,
            hookResult: resultDto,
            detail: sanitizeTelemetryPayload(rawOutcome?.detail ?? executionError ?? {}),
          },
        });

        if (persisted.conflict) {
          return {
            ok: false,
            conflict: true,
            blocked: true,
            boundary,
            denialCode: persisted.code ?? 'hook_invocation_digest_mismatch',
            results,
            advisoryFailures,
          };
        }

        if(persisted.deduplicated && persisted.receipt?.hookResult)resultDto=persisted.receipt.hookResult;
        results.push({
          ...resultDto,
          hookId: def.hookId,
          handlerId: def.handlerId,
          deduplicated: persisted.deduplicated,
          detail: rawOutcome?.detail ?? executionError ?? {},
        });

        const telemetryEvent = buildHandoffEvent({
          projectId,
          runId,
          spanContext,
          eventType: `hook.${boundary}`,
          payload: {
            invocationId,
            hookId: def.hookId,
            handlerRelease: def.release,
            outcome: resultDto.outcome,
            diagnosticCodes: resultDto.diagnosticCodes,
          },
        });
        if (typeof onTelemetryEvent === 'function') {
          try{await onTelemetryEvent(telemetryEvent);}catch(error){
            advisoryFailures.push({hookId:def.hookId,handlerId:def.handlerId,outcome:'failed',diagnosticCodes:['telemetry_observer_error'],detail:'Telemetry observation failed; authoritative hook outcome is preserved'});
          }
        }

        if (isAdvisory && (resultDto.outcome === 'failed' || resultDto.outcome === 'timed_out')) {
          advisoryFailures.push({
            hookId: def.hookId,
            handlerId: def.handlerId,
            outcome: resultDto.outcome,
            diagnosticCodes: resultDto.diagnosticCodes,
            detail: executionError?.message ?? 'Advisory handler fault recorded',
          });
        } else if (!isAdvisory && (resultDto.outcome === 'block' || resultDto.outcome === 'defer')) {
          blocked = true;
          blockDetail = {
            hookId: def.hookId,
            handlerId: def.handlerId,
            handlerRelease: def.release,
            outcome: resultDto.outcome,
            diagnosticCodes: resultDto.diagnosticCodes,
            detail: rawOutcome?.detail ?? executionError ?? {},
          };
          break;
        }
      }

      if (blocked) {
        const denialCode = blockDetail?.diagnosticCodes?.[0] ?? 'required_hook_blocked';
        const failureReport = buildFailureReport({
          stage: 'hook_guard',
          code: denialCode,
          boundary,
          observed: blockDetail,
          observedFacts: [
            `Required hook ${blockDetail.hookId} (${blockDetail.handlerId}@${blockDetail.handlerRelease}) returned ${blockDetail.outcome} at ${boundary}`,
          ],
          traceContext: spanContext,
        });
        return {
          ok: false,
          blocked: true,
          boundary,
          denialCode,
          blockDetail,
          results,
          advisoryFailures,
          failureReport,
        };
      }

      return {
        ok: true,
        blocked: false,
        boundary,
        denialCode: null,
        results,
        advisoryFailures,
        failureReport: null,
      };
    } finally {
      activeBoundaries.delete(reentrancyKey);
    }
  }

  return {
    dispatchBoundary,
    readReceipt,
    listDefinitions: () => registry.listDefinitions(),
  };
}
