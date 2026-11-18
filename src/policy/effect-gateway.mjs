import crypto from 'node:crypto';
import {
  POLICY_FRESHNESS_LEASE_MS,
  evaluateEffectPolicy,
  fetchLatestPolicySnapshot,
} from './flags-engine.mjs';
import {
  createSpanContext,
  createChildSpanContext,
  injectTraceHeaders,
  buildHandoffEvent,
  buildFailureReport,
  redactSecretString,
} from '../observability/trace-and-report.mjs';

export const MAX_QUALIFICATION_TEST_CREDITS = 300;
export const QUALIFICATION_GUARD_SCOPE = 'qualification_harness_only';

const ALLOWED_ROLES = new Set([
  'role_runtime_app',
  'role_media_app',
]);

async function withDomainRoleTx(sql, roleName, ownerAuthId, fn) {
  if (!ALLOWED_ROLES.has(roleName)) {
    throw new Error(`Disallowed role: ${roleName}`);
  }
  return sql.begin(async (tx) => {
    await tx.unsafe(`SET LOCAL ROLE ${roleName}`);
    const claimsJson = JSON.stringify({ sub: ownerAuthId, role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
    return fn(tx);
  });
}

function createMutex() {
  let queue = Promise.resolve();
  return async function runExclusive(fn) {
    const prev = queue;
    let release;
    queue = new Promise((resolve) => {
      release = resolve;
    });
    await prev;
    try {
      return await fn();
    } finally {
      release();
    }
  };
}

/**
 * Upserts a qualification-only test credit guard row in `runtime_private.test_credit_guard`.
 * Enforces Nik's temporary <= 300 credit ceiling and `scope = 'qualification_harness_only'`.
 */
export async function upsertQualificationCreditGuard(sql, {
  guardId,
  harnessName,
  projectId,
  ownerAuthId,
  maxTestCredits = MAX_QUALIFICATION_TEST_CREDITS,
  usedTestCredits = 0,
  scope = QUALIFICATION_GUARD_SCOPE,
}) {
  if (scope !== QUALIFICATION_GUARD_SCOPE) {
    throw new Error(`Invalid test_credit_guard scope "${scope}"; must be ${QUALIFICATION_GUARD_SCOPE}`);
  }
  if (!Number.isInteger(maxTestCredits) || maxTestCredits <= 0 || maxTestCredits > MAX_QUALIFICATION_TEST_CREDITS) {
    throw new Error(`maxTestCredits must be an integer in 1..${MAX_QUALIFICATION_TEST_CREDITS}`);
  }
  if (!Number.isInteger(usedTestCredits) || usedTestCredits < 0 || usedTestCredits > maxTestCredits) {
    throw new Error(`usedTestCredits must be an integer in 0..${maxTestCredits}`);
  }

  return withDomainRoleTx(sql, 'role_runtime_app', ownerAuthId, async (tx) => {
    const [row] = await tx`
      INSERT INTO runtime_private.test_credit_guard (
        guard_id, harness_name, project_id, owner_auth_id, max_test_credits, used_test_credits, scope
      ) VALUES (
        ${guardId},
        ${harnessName},
        ${projectId},
        ${ownerAuthId}::uuid,
        ${maxTestCredits},
        ${usedTestCredits},
        ${scope}
      )
      ON CONFLICT (guard_id) DO UPDATE SET
        harness_name      = EXCLUDED.harness_name,
        max_test_credits  = EXCLUDED.max_test_credits,
        used_test_credits = EXCLUDED.used_test_credits,
        updated_at        = now()
      RETURNING *
    `;
    return row;
  });
}

/**
 * Reads a qualification credit guard row under RLS.
 */
export async function getQualificationCreditGuard(sql, { guardId, projectId, ownerAuthId }) {
  return withDomainRoleTx(sql, 'role_runtime_app', ownerAuthId, async (tx) => {
    const [row] = await tx`
      SELECT *
      FROM runtime_private.test_credit_guard
      WHERE guard_id = ${guardId}
        AND project_id = ${projectId}
        AND owner_auth_id = ${ownerAuthId}::uuid
    `;
    return row ?? null;
  });
}

/**
 * Atomically reserves qualification credits in `runtime_private.test_credit_guard`.
 * Fails closed if guard is missing, scope != qualification_harness_only, or ceiling <= 300 would be exceeded.
 */
export async function reserveQualificationCredits(sql, {
  guardId,
  projectId,
  ownerAuthId,
  requestedCredits,
}) {
  if (!Number.isInteger(requestedCredits) || requestedCredits <= 0 || requestedCredits > MAX_QUALIFICATION_TEST_CREDITS) {
    return {
      allowed: false,
      code: 'qualification_credit_cap_exceeded',
      guard: null,
      reason: `requestedCredits must be a positive integer <= ${MAX_QUALIFICATION_TEST_CREDITS}`,
    };
  }

  return withDomainRoleTx(sql, 'role_runtime_app', ownerAuthId, async (tx) => {
    const [updated] = await tx`
      UPDATE runtime_private.test_credit_guard
      SET used_test_credits = used_test_credits + ${requestedCredits},
          updated_at = now()
      WHERE guard_id = ${guardId}
        AND project_id = ${projectId}
        AND owner_auth_id = ${ownerAuthId}::uuid
        AND scope = ${QUALIFICATION_GUARD_SCOPE}
        AND max_test_credits <= ${MAX_QUALIFICATION_TEST_CREDITS}
        AND used_test_credits + ${requestedCredits} <= max_test_credits
      RETURNING *
    `;

    if (updated) {
      return { allowed: true, code: null, guard: updated };
    }

    const [existing] = await tx`
      SELECT *
      FROM runtime_private.test_credit_guard
      WHERE guard_id = ${guardId}
        AND project_id = ${projectId}
        AND owner_auth_id = ${ownerAuthId}::uuid
    `;

    return {
      allowed: false,
      code: existing ? 'qualification_credit_cap_exceeded' : 'qualification_guard_missing',
      guard: existing ?? null,
    };
  });
}

function generationKey(projectId, boundaryId, dispatcherGen) {
  return `${projectId}::${boundaryId}::${dispatcherGen}`;
}

/**
 * Creates a serialized dispatcher gateway enforcing the 8-flag policy, 2,000ms freshness lease,
 * `media_private.domain_effect_permits` quiescence barrier, and qualification credit guard.
 */
export function createEffectGateway({
  sql,
  domainSql = sql,
  leaseMs = POLICY_FRESHNESS_LEASE_MS,
  nowFn = () => Date.now(),
} = {}) {
  const runExclusive = createMutex();
  const quiescedGenerations = new Set();

  async function updatePermitStatus({ ownerAuthId, permitId, nextStatus }) {
    return withDomainRoleTx(domainSql, 'role_media_app', ownerAuthId, async (tx) => {
      const [row] = await tx`
        UPDATE media_private.domain_effect_permits
        SET status = ${nextStatus}, updated_at = now()
        WHERE permit_id = ${permitId}::uuid
          AND owner_auth_id = ${ownerAuthId}::uuid
        RETURNING *
      `;
      return row ?? null;
    });
  }

  async function quiesceDispatcherGeneration({
    projectId,
    ownerAuthId,
    boundaryId = 'media.dispatch',
    dispatcherGen,
  }) {
    return runExclusive(async () => {
      const key = generationKey(projectId, boundaryId, dispatcherGen);
      quiescedGenerations.add(key);

      return withDomainRoleTx(domainSql, 'role_media_app', ownerAuthId, async (tx) => {
        const revoked = await tx`
          UPDATE media_private.domain_effect_permits
          SET status = 'revoked_unsent', updated_at = now()
          WHERE project_id = ${projectId}
            AND owner_auth_id = ${ownerAuthId}::uuid
            AND boundary_id = ${boundaryId}
            AND dispatcher_gen = ${dispatcherGen}
            AND status = 'issued'
          RETURNING permit_id, job_id, attempt_id, request_id, status
        `;

        const activeRows = await tx`
          SELECT permit_id, job_id, attempt_id, request_id, status
          FROM media_private.domain_effect_permits
          WHERE project_id = ${projectId}
            AND owner_auth_id = ${ownerAuthId}::uuid
            AND boundary_id = ${boundaryId}
            AND dispatcher_gen = ${dispatcherGen}
            AND status IN ('issued', 'dispatching', 'dispatch_uncertain')
          ORDER BY created_at ASC
        `;

        const dispatchingCount = activeRows.filter((r) => r.status === 'dispatching').length;
        const uncertainPermits = activeRows.filter((r) => r.status === 'dispatch_uncertain');

        return {
          projectId,
          boundaryId,
          dispatcherGen,
          quiesced: true,
          revokedCount: revoked.length,
          revokedPermits: revoked,
          dispatchingCount,
          uncertainCount: uncertainPermits.length,
          uncertainPermits,
          barrierSatisfied: dispatchingCount === 0,
        };
      });
    });
  }

  async function reconcileUncertainPermit({
    ownerAuthId,
    permitId,
    resolvedStatus = 'submitted',
  }) {
    if (resolvedStatus !== 'submitted') {
      throw new Error('dispatch_uncertain permits may only reconcile to submitted per trigger invariant');
    }
    return updatePermitStatus({ ownerAuthId, permitId, nextStatus: resolvedStatus });
  }

  async function authorizeAndStartEffect({
    projectId,
    ownerAuthId,
    runId = `run_${crypto.randomUUID()}`,
    boundaryId = 'media.dispatch',
    jobId,
    attemptId = crypto.randomUUID(),
    requestId = `req_${crypto.randomUUID()}`,
    callerImpl = 'candidate',
    expectedEpoch,
    dispatcherGen = 1,
    pinnedSnapshot,
    liveSnapshot = undefined,
    refreshLiveSnapshot = null,
    context,
    effectKind = 'providerCall',
    requiredCapabilities = [],
    qualificationGuard = null,
    parentSpanContext = null,
    onBeforeDispatch = null,
    executeOutboundEffect,
  }) {
    const spanContext = parentSpanContext
      ? createChildSpanContext(parentSpanContext)
      : createSpanContext();

    const resolveLiveSnapshot = async () => {
      if (typeof refreshLiveSnapshot === 'function') {
        return refreshLiveSnapshot();
      }
      if (liveSnapshot !== undefined) {
        return liveSnapshot;
      }
      return fetchLatestPolicySnapshot(sql, { projectId, ownerAuthId });
    };

    // Step 1 + Step 2 inside short serialized gate (NO outbound network I/O here)
    const admission = await runExclusive(async () => {
      const genKey = generationKey(projectId, boundaryId, dispatcherGen);
      if (quiescedGenerations.has(genKey)) {
        const failure = buildFailureReport({
          stage: 'policy_gate',
          code: 'dispatcher_quiescing',
          boundary: 'runtime.dispatcher_quiescence_barrier',
          expected: { dispatcherGen, quiescing: false },
          observed: { dispatcherGen, quiescing: true },
          observedFacts: [`Dispatcher generation ${dispatcherGen} is quiescing for ${projectId}/${boundaryId}`],
          traceContext: spanContext,
        });
        const traceEvent = buildHandoffEvent({
          projectId,
          runId,
          spanContext,
          eventType: 'effect.denied',
          payload: { denialCode: 'dispatcher_quiescing', boundaryId, jobId, requestId, dispatcherGen },
        });
        return { ok: false, status: 'denied', denialCode: 'dispatcher_quiescing', failureReport: failure, traceEvent };
      }

      const currentLive = await resolveLiveSnapshot();
      const decision = evaluateEffectPolicy({
        pinnedSnapshot,
        liveSnapshot: currentLive,
        context,
        effectKind,
        requiredCapabilities,
        nowMs: nowFn(),
        leaseMs,
      });

      if (!decision.allowed) {
        const failure = buildFailureReport({
          stage: 'policy_gate',
          code: decision.denialCode,
          boundary: 'runtime.policy_evaluator',
          expected: { allowed: true, mode: context?.mode },
          observed: { allowed: false, reasons: decision.reasons, leaseAgeMs: decision.leaseAgeMs },
          observedFacts: [`Policy evaluator denied ${effectKind} with code ${decision.denialCode}`],
          traceContext: spanContext,
        });
        const traceEvent = buildHandoffEvent({
          projectId,
          runId,
          spanContext,
          eventType: 'effect.denied',
          payload: {
            denialCode: decision.denialCode,
            reasons: decision.reasons,
            decisionId: decision.decisionId,
            boundaryId,
            jobId,
            requestId,
          },
        });
        return { ok: false, status: 'denied', denialCode: decision.denialCode, decision, failureReport: failure, traceEvent };
      }

      // Persist permit in media_private.domain_effect_permits checking domain write fence atomically
      const permitId = crypto.randomUUID();
      let permitRow;
      try {
        permitRow = await withDomainRoleTx(domainSql, 'role_media_app', ownerAuthId, async (tx) => {
          await tx`SELECT media_private.assert_domain_writer_epoch(${projectId}, ${boundaryId}, ${callerImpl}, ${expectedEpoch})`;
          const [inserted] = await tx`
            INSERT INTO media_private.domain_effect_permits (
              permit_id, project_id, owner_auth_id, boundary_id, job_id, attempt_id,
              owner_epoch, dispatcher_gen, request_id, status
            ) VALUES (
              ${permitId}::uuid,
              ${projectId},
              ${ownerAuthId}::uuid,
              ${boundaryId},
              ${jobId},
              ${attemptId}::uuid,
              ${expectedEpoch},
              ${dispatcherGen},
              ${requestId},
              'issued'
            )
            RETURNING *
          `;
          return inserted;
        });
      } catch (err) {
        const code = err?.code === '40001' ? 'stale_authority_epoch' : 'domain_fence_rejected';
        const failure = buildFailureReport({
          stage: 'domain_fence',
          code,
          boundary: 'media_private.assert_domain_writer_epoch',
          expected: { callerImpl, expectedEpoch },
          observed: { sqlState: err?.code ?? null, detail: redactSecretString(err?.message ?? 'fence error') },
          observedFacts: [`Domain fence rejected permit issuance (${code})`],
          traceContext: spanContext,
        });
        const traceEvent = buildHandoffEvent({
          projectId,
          runId,
          spanContext,
          eventType: 'effect.fence_denied',
          payload: { denialCode: code, boundaryId, jobId, requestId, expectedEpoch },
        });
        return { ok: false, status: 'denied', denialCode: code, decision, failureReport: failure, traceEvent };
      }

      // Reserve qualification credits if running inside qualification harness (<= 300cr)
      let creditGuardRow = null;
      if (qualificationGuard) {
        const creditRes = await reserveQualificationCredits(sql, {
          guardId: qualificationGuard.guardId,
          projectId,
          ownerAuthId,
          requestedCredits: qualificationGuard.requestedCredits,
        });
        if (!creditRes.allowed) {
          const revoked = await updatePermitStatus({ ownerAuthId, permitId, nextStatus: 'revoked_unsent' });
          const failure = buildFailureReport({
            stage: 'qualification_credit_guard',
            code: creditRes.code,
            boundary: 'runtime_private.test_credit_guard',
            expected: { maxTestCredits: creditRes.guard?.max_test_credits ?? MAX_QUALIFICATION_TEST_CREDITS },
            observed: {
              usedTestCredits: creditRes.guard?.used_test_credits ?? null,
              requestedCredits: qualificationGuard.requestedCredits,
            },
            observedFacts: [`Qualification test credit guard denied request: ${creditRes.code}`],
            traceContext: spanContext,
          });
          const traceEvent = buildHandoffEvent({
            projectId,
            runId,
            spanContext,
            eventType: 'effect.credit_cap_denied',
            payload: { denialCode: creditRes.code, permitId, jobId, requestId },
          });
          return {
            ok: false,
            status: 'revoked_unsent',
            denialCode: creditRes.code,
            decision,
            permit: revoked,
            failureReport: failure,
            traceEvent,
          };
        }
        creditGuardRow = creditRes.guard;
      }

      return { ok: true, decision, permit: permitRow, creditGuard: creditGuardRow };
    });

    if (!admission.ok) {
      return {
        allowed: false,
        status: admission.status,
        denialCode: admission.denialCode,
        decision: admission.decision ?? null,
        permit: admission.permit ?? null,
        traceEvent: admission.traceEvent,
        failureReport: admission.failureReport,
        spanContext,
      };
    }

    // Optional pause hook for deterministic race-condition testing between 'issued' and 'dispatching'
    if (typeof onBeforeDispatch === 'function') {
      await onBeforeDispatch({ permit: admission.permit, decision: admission.decision });
    }

    // Step 3: Serialized pre-send re-verification (stop/dark/lease/quiescence barrier)
    const preSend = await runExclusive(async () => {
      const genKey = generationKey(projectId, boundaryId, dispatcherGen);
      const currentLive = await resolveLiveSnapshot();
      const recheck = evaluateEffectPolicy({
        pinnedSnapshot,
        liveSnapshot: currentLive,
        context,
        effectKind,
        requiredCapabilities,
        nowMs: nowFn(),
        leaseMs,
      });

      const [latestPermit] = await withDomainRoleTx(domainSql, 'role_media_app', ownerAuthId, async (tx) => {
        return tx`
          SELECT * FROM media_private.domain_effect_permits
          WHERE permit_id = ${admission.permit.permit_id}::uuid
            AND owner_auth_id = ${ownerAuthId}::uuid
        `;
      });

      const alreadyRevoked = latestPermit?.status === 'revoked_unsent';
      const quiescing = quiescedGenerations.has(genKey);

      if (alreadyRevoked || quiescing || !recheck.allowed) {
        const denialCode = alreadyRevoked || quiescing ? 'dispatcher_quiescing' : recheck.denialCode;
        const revoked = alreadyRevoked
          ? latestPermit
          : await updatePermitStatus({
              ownerAuthId,
              permitId: admission.permit.permit_id,
              nextStatus: 'revoked_unsent',
            });

        const failure = buildFailureReport({
          stage: 'pre_send_barrier',
          code: denialCode,
          boundary: 'runtime.effect_gateway_pre_send',
          expected: { permitStatus: 'issued', quiescing: false, allowed: true },
          observed: { permitStatus: latestPermit?.status, quiescing, recheckAllowed: recheck.allowed },
          observedFacts: [`Pre-send barrier revoked permit ${admission.permit.permit_id} before outbound send (${denialCode})`],
          traceContext: spanContext,
        });
        const traceEvent = buildHandoffEvent({
          projectId,
          runId,
          spanContext,
          eventType: 'effect.revoked_unsent',
          payload: { denialCode, permitId: admission.permit.permit_id, jobId, requestId },
        });
        return {
          ok: false,
          status: 'revoked_unsent',
          denialCode,
          permit: revoked,
          decision: recheck,
          failureReport: failure,
          traceEvent,
        };
      }

      const dispatchingPermit = await updatePermitStatus({
        ownerAuthId,
        permitId: admission.permit.permit_id,
        nextStatus: 'dispatching',
      });

      return { ok: true, permit: dispatchingPermit, decision: recheck };
    });

    if (!preSend.ok) {
      return {
        allowed: false,
        status: preSend.status,
        denialCode: preSend.denialCode,
        decision: preSend.decision,
        permit: preSend.permit,
        traceEvent: preSend.traceEvent,
        failureReport: preSend.failureReport,
        spanContext,
      };
    }

    // Step 4: Outbound network call strictly OUTSIDE DB TX & serialized lock
    try {
      const providerResult = typeof executeOutboundEffect === 'function'
        ? await executeOutboundEffect({
            permit: preSend.permit,
            spanContext,
            traceHeaders: injectTraceHeaders(spanContext),
          })
        : { accepted: true };

      const submittedPermit = await updatePermitStatus({
        ownerAuthId,
        permitId: preSend.permit.permit_id,
        nextStatus: 'submitted',
      });

      const traceEvent = buildHandoffEvent({
        projectId,
        runId,
        spanContext,
        eventType: 'effect.submitted',
        payload: {
          permitId: submittedPermit.permit_id,
          jobId,
          requestId,
          providerRequestId: providerResult?.providerRequestId ?? null,
        },
      });

      return {
        allowed: true,
        status: 'submitted',
        denialCode: null,
        decision: preSend.decision,
        permit: submittedPermit,
        creditGuard: admission.creditGuard,
        providerResult,
        traceEvent,
        failureReport: null,
        spanContext,
      };
    } catch (err) {
      // Failed/timed-out HTTP response is NEVER proof that provider didn't accept request -> dispatch_uncertain
      const uncertainPermit = await updatePermitStatus({
        ownerAuthId,
        permitId: preSend.permit.permit_id,
        nextStatus: 'dispatch_uncertain',
      });

      const sanitizedMessage = redactSecretString(err?.message ?? 'Outbound effect outcome uncertain');
      const failureReport = buildFailureReport({
        stage: 'outbound_dispatch',
        code: 'dispatch_uncertain',
        boundary: 'media.provider_gateway',
        expected: { status: 'submitted' },
        observed: { status: 'dispatch_uncertain', error: sanitizedMessage },
        observedFacts: [`Outbound dispatch threw/timed out after permit entered dispatching (${sanitizedMessage})`],
        hypotheses: ['Provider may have accepted the request before transport failure; reconcile by requestId before retry.'],
        causeStatus: 'reconcile_required',
        traceContext: spanContext,
      });

      const traceEvent = buildHandoffEvent({
        projectId,
        runId,
        spanContext,
        eventType: 'effect.dispatch_uncertain',
        payload: {
          permitId: uncertainPermit.permit_id,
          jobId,
          requestId,
          error: sanitizedMessage,
        },
      });

      return {
        allowed: true,
        status: 'dispatch_uncertain',
        denialCode: null,
        decision: preSend.decision,
        permit: uncertainPermit,
        creditGuard: admission.creditGuard,
        error: sanitizedMessage,
        traceEvent,
        failureReport,
        spanContext,
      };
    }
  }

  return {
    authorizeAndStartEffect,
    quiesceDispatcherGeneration,
    reconcileUncertainPermit,
  };
}

/**
 * Convenience single-shot helper creating a gateway and running `authorizeAndStartEffect`.
 */
export async function authorizeAndStartEffect(options) {
  const gateway = createEffectGateway({
    sql: options.sql,
    leaseMs: options.leaseMs ?? POLICY_FRESHNESS_LEASE_MS,
    nowFn: options.nowFn ?? (() => Date.now()),
  });
  return gateway.authorizeAndStartEffect(options);
}
