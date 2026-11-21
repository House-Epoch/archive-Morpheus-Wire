import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import postgres from 'postgres';
import { validateContract } from '@morpheus/contracts';
import {
  POLICY_FRESHNESS_LEASE_MS,
  POLICY_FLAG_NAMES,
  DEFAULT_POLICY_FLAGS,
  computePolicyDigest,
  validatePolicyFlags,
  evaluateEffectPolicy,
  insertPolicySnapshot,
  fetchLatestPolicySnapshot,
  runExhaustiveModelCheck,
  MAX_QUALIFICATION_TEST_CREDITS,
  QUALIFICATION_GUARD_SCOPE,
  upsertQualificationCreditGuard,
  getQualificationCreditGuard,
  reserveQualificationCredits,
  createEffectGateway,
} from '../src/policy/index.mjs';
import {
  createSpanContext,
  createChildSpanContext,
  injectTraceHeaders,
  extractTraceContext,
  sanitizeTelemetryPayload,
  buildHandoffEvent,
  correlateOutboxEvents,
  buildFailureReport,
  recordHandoffTrace,
  upsertOutboxDeliveryCursor,
} from '../src/observability/trace-and-report.mjs';

const DB_CONFIG = {
  host: process.env.MORPHEUS_PG_HOST || '127.0.0.1',
  port: Number(process.env.MORPHEUS_PG_PORT || 56322),
  database: process.env.MORPHEUS_PG_DATABASE || 'postgres',
  username: process.env.MORPHEUS_PG_USER || 'postgres',
  password: process.env.PGPASSWORD || 'postgres',
  connect_timeout: 5,
};

const USER_A = '11111111-1111-4111-8111-111111111111';
const USER_B = '22222222-2222-4222-8222-222222222222';
const TEST_PREFIX = `poltest_${crypto.randomUUID().slice(0, 8)}`;

const LIVE_ALL_FLAGS = Object.freeze({
  CANDIDATE_ENGINE_ENABLED: true,
  DARK_LAUNCH: false,
  STORY_ATOM_TWO_STEP_ENABLED: true,
  CALLMESH_ENGINE_ENABLED: true,
  AGENT_SESSION_EXECUTION_ENABLED: true,
  CANDIDATE_PREVIEW_ENABLED: true,
  SHADOW_REPLAY_ENABLED: true,
  CANDIDATE_EMERGENCY_STOP: false,
});

function makeContext(mode = 'authoritative', overrides = {}) {
  return {
    lane: 'candidate',
    mode,
    contractsCompatible: true,
    desiredRoute: 'candidate',
    domainActiveImplementation: 'candidate',
    pinnedAuthorityEpoch: 1,
    domainActiveEpoch: 1,
    claimedWorkerFence: 10,
    currentWorkerFence: 10,
    claimedWorker: 'worker-1',
    currentWorker: 'worker-1',
    actorAuthorized: true,
    providerAuthorized: true,
    storeClass: mode === 'authoritative' ? 'authoritative' : 'sandbox',
    providerTransport: mode === 'authoritative' ? 'gateway' : 'fixture',
    ...overrides,
  };
}

let sql;

describe('Morpheus v2 8-Flag Policy Engine, Exhaustive Checker, Effect Permits & Observability', () => {
  before(async () => {
    sql = postgres(DB_CONFIG);
    const [{ ok }] = await sql`SELECT 1 AS ok`;
    assert.equal(ok, 1);
  });

  after(async () => {
    if (!sql) return;
    await sql`DELETE FROM media_private.domain_outbox WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM media_private.domain_effect_permits WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM media_private.domain_write_fences WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM runtime_private.handoff_traces WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM runtime_private.handoffs WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM runtime_private.outbox_delivery_cursors WHERE consumer_name LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM runtime_private.test_credit_guard WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql`DELETE FROM runtime_private.policy_snapshots WHERE project_id LIKE ${TEST_PREFIX + '%'}`;
    await sql.end();
  });

  it('T09: validates 8 strict boolean flags, 2000ms freshness lease, and contradictory/missing fail-closed decisions', () => {
    assert.equal(POLICY_FLAG_NAMES.length, 8);
    assert.equal(POLICY_FRESHNESS_LEASE_MS, 2000);

    // Defaults fail closed
    const defaultSnap = {
      policyRevision: 1,
      executionMode: 'offline',
      createdAtMs: 10_000,
      policyDigest: computePolicyDigest({ policyRevision: 1, executionMode: 'offline', flags: DEFAULT_POLICY_FLAGS }),
      flags: DEFAULT_POLICY_FLAGS,
    };
    const defaultDecision = evaluateEffectPolicy({
      pinnedSnapshot: defaultSnap,
      liveSnapshot: defaultSnap,
      context: makeContext('offline'),
      effectKind: 'pureCompute',
      nowMs: 10_500,
    });
    assert.equal(defaultDecision.allowed, false);
    assert.ok(defaultDecision.reasons.includes('candidate_disabled'));
    assert.ok(defaultDecision.reasons.includes('emergency_stop'));
    assert.equal(validateContract('runtime.effect_decision/1', defaultDecision.wireContract).valid, true);

    // 2000ms boundary: 2000ms passes, 2001ms fails closed
    const liveSnap = {
      policyRevision: 2,
      executionMode: 'authoritative',
      createdAtMs: 20_000,
      policyDigest: computePolicyDigest({ policyRevision: 2, executionMode: 'authoritative', flags: LIVE_ALL_FLAGS }),
      flags: LIVE_ALL_FLAGS,
    };
    const atLimit = evaluateEffectPolicy({
      pinnedSnapshot: liveSnap,
      liveSnapshot: liveSnap,
      context: makeContext('authoritative'),
      effectKind: 'providerCall',
      requiredCapabilities: ['storyTwoStep', 'callmeshEngine', 'agentSessionExecution'],
      nowMs: 22_000,
    });
    assert.equal(atLimit.allowed, true);
    assert.equal(atLimit.leaseFresh, true);
    assert.equal(atLimit.leaseAgeMs, 2000);
    assert.equal(validateContract('runtime.effect_decision/1', atLimit.wireContract).valid, true);

    const expired = evaluateEffectPolicy({
      pinnedSnapshot: liveSnap,
      liveSnapshot: liveSnap,
      context: makeContext('authoritative'),
      effectKind: 'providerCall',
      nowMs: 22_001,
    });
    assert.equal(expired.allowed, false);
    assert.equal(expired.leaseFresh, false);
    assert.equal(expired.denialCode, 'policy_lease_expired');
    assert.equal(expired.wireContract.allowed, false);
    assert.equal(expired.wireContract.denialCode, 'policy_lease_expired');

    // Missing snapshot fails closed
    const missing = evaluateEffectPolicy({
      pinnedSnapshot: liveSnap,
      liveSnapshot: null,
      context: makeContext('authoritative'),
      nowMs: 20_500,
    });
    assert.equal(missing.allowed, false);
    assert.equal(missing.denialCode, 'policy_unavailable');

    // String coercion / missing flag fails closed
    const coercedFlags = { ...LIVE_ALL_FLAGS, DARK_LAUNCH: 'false' };
    assert.equal(validatePolicyFlags(coercedFlags).valid, false);
    const badSnap = { ...liveSnap, flags: coercedFlags };
    const badDecision = evaluateEffectPolicy({
      pinnedSnapshot: liveSnap,
      liveSnapshot: badSnap,
      context: makeContext('authoritative'),
      nowMs: 20_100,
    });
    assert.equal(badDecision.allowed, false);
    assert.equal(badDecision.denialCode, 'invalid_policy_flags');

    // Contradictory capability flags: AGENT_SESSION_EXECUTION_ENABLED=true without CALLMESH_ENGINE_ENABLED=true
    const contraFlags = { ...LIVE_ALL_FLAGS, CALLMESH_ENGINE_ENABLED: false, AGENT_SESSION_EXECUTION_ENABLED: true };
    const contraSnap = {
      policyRevision: 3,
      executionMode: 'authoritative',
      createdAtMs: 20_000,
      policyDigest: computePolicyDigest({ policyRevision: 3, executionMode: 'authoritative', flags: contraFlags }),
      flags: contraFlags,
    };
    const contraDecision = evaluateEffectPolicy({
      pinnedSnapshot: contraSnap,
      liveSnapshot: contraSnap,
      context: makeContext('authoritative'),
      effectKind: 'authoritativeCommit',
      requiredCapabilities: ['agentSessionExecution'],
      nowMs: 20_100,
    });
    assert.equal(contraDecision.allowed, false);
    assert.ok(contraDecision.reasons.includes('callmesh_engine_disabled'));

    // Mode promotion forbidden (pinned offline cannot run authoritative)
    const offlinePinned = {
      policyRevision: 4,
      executionMode: 'offline',
      createdAtMs: 20_000,
      policyDigest: computePolicyDigest({ policyRevision: 4, executionMode: 'offline', flags: LIVE_ALL_FLAGS }),
      flags: LIVE_ALL_FLAGS,
    };
    const promoAttempt = evaluateEffectPolicy({
      pinnedSnapshot: offlinePinned,
      liveSnapshot: liveSnap,
      context: makeContext('authoritative'),
      effectKind: 'authoritativeCommit',
      nowMs: 20_100,
    });
    assert.equal(promoAttempt.allowed, false);
    assert.ok(promoAttempt.reasons.includes('mode_promotion_forbidden'));
  });

  it('T09: exhaustive 2^8 = 256 finite model checker verifies all states, transitions, and matching proof receipt', () => {
    const policyDir = join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'policy');
    const proofPath = join(policyDir, 'flags-policy-proof.json');
    const receipt = runExhaustiveModelCheck({ writeProofPath: proofPath });

    assert.equal(receipt.status, 'pass');
    assert.equal(receipt.coverage.flagStatesChecked, 256);
    assert.equal(receipt.coverage.truthTableRows, 1024);
    assert.ok(receipt.coverage.exhaustiveContextCases >= 65536);
    assert.ok(receipt.coverage.transitionInvariantsChecked >= 16384);

    const diskProof = JSON.parse(readFileSync(proofPath, 'utf8'));
    assert.equal(diskProof.engineSha256, receipt.engineSha256);
    assert.equal(diskProof.checkerSha256, receipt.checkerSha256);
    assert.equal(diskProof.coverage.flagStatesChecked, 256);
  });

  it('T10: real Postgres policy_snapshots, domain_effect_permits quiescence barrier, and <=300 test_credit_guard', async () => {
    const projId = `${TEST_PREFIX}_gw_proj`;
    const guardId = `${TEST_PREFIX}_guard_1`;
    let fixedNowMs = Date.now();
    const gateway = createEffectGateway({ sql, nowFn: () => fixedNowMs });

    // Seed media_private.domain_write_fences at epoch 1 for candidate
    await sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_media_app');
      await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: USER_A, role: 'authenticated' })}, true)`;
      await tx`
        INSERT INTO media_private.domain_write_fences (
          project_id, owner_auth_id, boundary_id, active_implementation, epoch, lifecycle_state
        ) VALUES (
          ${projId}, ${USER_A}::uuid, 'media.dispatch', 'candidate', 1, 'active'
        )
      `;
    });

    // Persist live snapshot in runtime_private.policy_snapshots
    const liveSnap = await insertPolicySnapshot(sql, {
      projectId: projId,
      ownerAuthId: USER_A,
      policyRevision: 1,
      flags: LIVE_ALL_FLAGS,
      executionMode: 'authoritative',
    });
    const fetched = await fetchLatestPolicySnapshot(sql, { projectId: projId, ownerAuthId: USER_A });
    assert.equal(fetched.snapshotId, liveSnap.snapshotId);
    fixedNowMs = fetched.createdAtMs + 250; // within 2000ms lease

    // RLS check: User B cannot read User A's policy snapshot
    const userBFetched = await fetchLatestPolicySnapshot(sql, { projectId: projId, ownerAuthId: USER_B });
    assert.equal(userBFetched, null);

    // Seed qualification test credit guard (ceiling = 300)
    await assert.rejects(() =>
      upsertQualificationCreditGuard(sql, {
        guardId: `${TEST_PREFIX}_bad_cap`,
        harnessName: 'wave5-qual',
        projectId: projId,
        ownerAuthId: USER_A,
        maxTestCredits: 301,
      }),
    );
    await upsertQualificationCreditGuard(sql, {
      guardId,
      harnessName: 'wave5-qual',
      projectId: projId,
      ownerAuthId: USER_A,
      maxTestCredits: MAX_QUALIFICATION_TEST_CREDITS,
      usedTestCredits: 0,
      scope: QUALIFICATION_GUARD_SCOPE,
    });

    // 1. Happy path authorizeAndStartEffect -> submitted + OTel traceparent propagated + 280 credits reserved
    let observedHeaders = null;
    const okRes = await gateway.authorizeAndStartEffect({
      projectId: projId,
      ownerAuthId: USER_A,
      boundaryId: 'media.dispatch',
      jobId: 'job_ok_1',
      requestId: 'req_ok_1',
      callerImpl: 'candidate',
      expectedEpoch: 1,
      dispatcherGen: 1,
      pinnedSnapshot: fetched,
      context: makeContext('authoritative'),
      qualificationGuard: { guardId, requestedCredits: 280 },
      executeOutboundEffect: async ({ traceHeaders }) => {
        observedHeaders = traceHeaders;
        return { providerRequestId: 'hf_job_001' };
      },
    });
    assert.equal(okRes.allowed, true);
    assert.equal(okRes.status, 'submitted');
    assert.equal(okRes.permit.status, 'submitted');
    assert.ok(extractTraceContext(observedHeaders), 'Outbound effect must receive valid W3C traceparent');
    assert.equal(validateContract('runtime.handoff_event/1', okRes.traceEvent).valid, true);

    const guardAfterOk = await getQualificationCreditGuard(sql, { guardId, projectId: projId, ownerAuthId: USER_A });
    assert.equal(guardAfterOk.used_test_credits, 280);

    // 2. Exceeding <=300 ceiling (280 + 25 = 305 > 300) fails closed & revokes permit before dispatch
    let outboundCalledOnCap = false;
    const capRes = await gateway.authorizeAndStartEffect({
      projectId: projId,
      ownerAuthId: USER_A,
      boundaryId: 'media.dispatch',
      jobId: 'job_cap_2',
      requestId: 'req_cap_2',
      callerImpl: 'candidate',
      expectedEpoch: 1,
      dispatcherGen: 1,
      pinnedSnapshot: fetched,
      context: makeContext('authoritative'),
      qualificationGuard: { guardId, requestedCredits: 25 },
      executeOutboundEffect: async () => {
        outboundCalledOnCap = true;
        return { providerRequestId: 'should_never_happen' };
      },
    });
    assert.equal(capRes.allowed, false);
    assert.equal(capRes.status, 'revoked_unsent');
    assert.equal(capRes.denialCode, 'qualification_credit_cap_exceeded');
    assert.equal(capRes.permit.status, 'revoked_unsent');
    assert.equal(outboundCalledOnCap, false);

    // Direct reserve check for remaining 20 credits succeeds (280 + 20 = 300)
    const exact300 = await reserveQualificationCredits(sql, {
      guardId,
      projectId: projId,
      ownerAuthId: USER_A,
      requestedCredits: 20,
    });
    assert.equal(exact300.allowed, true);
    assert.equal(exact300.guard.used_test_credits, 300);

    // 3. Stale authority epoch fails closed with stale_authority_epoch
    let outboundCalledOnStale = false;
    const staleEpochRes = await gateway.authorizeAndStartEffect({
      projectId: projId,
      ownerAuthId: USER_A,
      boundaryId: 'media.dispatch',
      jobId: 'job_stale_3',
      requestId: 'req_stale_3',
      callerImpl: 'candidate',
      expectedEpoch: 99,
      dispatcherGen: 1,
      pinnedSnapshot: fetched,
      context: makeContext('authoritative', { pinnedAuthorityEpoch: 99, domainActiveEpoch: 99 }),
      executeOutboundEffect: async () => {
        outboundCalledOnStale = true;
        return {};
      },
    });
    assert.equal(staleEpochRes.allowed, false);
    assert.equal(staleEpochRes.denialCode, 'stale_authority_epoch');
    assert.equal(outboundCalledOnStale, false);

    // 4. Outbound transport failure -> dispatch_uncertain -> later reconciled to submitted
    const uncertainRes = await gateway.authorizeAndStartEffect({
      projectId: projId,
      ownerAuthId: USER_A,
      boundaryId: 'media.dispatch',
      jobId: 'job_unc_4',
      requestId: 'req_unc_4',
      callerImpl: 'candidate',
      expectedEpoch: 1,
      dispatcherGen: 1,
      pinnedSnapshot: fetched,
      context: makeContext('authoritative'),
      executeOutboundEffect: async () => {
        throw new Error('ECONNRESET while calling Higgsfield with key hf_secret_token_9999');
      },
    });
    assert.equal(uncertainRes.status, 'dispatch_uncertain');
    assert.equal(uncertainRes.permit.status, 'dispatch_uncertain');
    assert.equal(JSON.stringify(uncertainRes.failureReport).includes('hf_secret_token_9999'), false);
    assert.equal(validateContract('runtime.failure_report/1', uncertainRes.failureReport.wireReport).valid, true);

    const reconciled = await gateway.reconcileUncertainPermit({
      ownerAuthId: USER_A,
      permitId: uncertainRes.permit.permit_id,
      resolvedStatus: 'submitted',
    });
    assert.equal(reconciled.status, 'submitted');

    // 5. Permit-to-send quiescence race: pause after 'issued', run quiesceDispatcherGeneration, resume -> revoked_unsent!
    let outboundCalledDuringQuiesce = false;
    let barrierReport = null;
    const raceRes = await gateway.authorizeAndStartEffect({
      projectId: projId,
      ownerAuthId: USER_A,
      boundaryId: 'media.dispatch',
      jobId: 'job_race_5',
      requestId: 'req_race_5',
      callerImpl: 'candidate',
      expectedEpoch: 1,
      dispatcherGen: 2,
      pinnedSnapshot: fetched,
      context: makeContext('authoritative'),
      onBeforeDispatch: async () => {
        barrierReport = await gateway.quiesceDispatcherGeneration({
          projectId: projId,
          ownerAuthId: USER_A,
          boundaryId: 'media.dispatch',
          dispatcherGen: 2,
        });
      },
      executeOutboundEffect: async () => {
        outboundCalledDuringQuiesce = true;
        return {};
      },
    });
    assert.equal(barrierReport.quiesced, true);
    assert.equal(barrierReport.revokedCount, 1);
    assert.equal(barrierReport.barrierSatisfied, true);
    assert.equal(raceRes.allowed, false);
    assert.equal(raceRes.status, 'revoked_unsent');
    assert.equal(raceRes.denialCode, 'dispatcher_quiescing');
    assert.equal(outboundCalledDuringQuiesce, false);

    // 6. Emergency stop flip race: pause after 'issued', insert EMERGENCY_STOP=true snapshot -> revoked_unsent!
    let outboundCalledOnStop = false;
    const stopRaceRes = await gateway.authorizeAndStartEffect({
      projectId: projId,
      ownerAuthId: USER_A,
      boundaryId: 'media.dispatch',
      jobId: 'job_stop_6',
      requestId: 'req_stop_6',
      callerImpl: 'candidate',
      expectedEpoch: 1,
      dispatcherGen: 3,
      pinnedSnapshot: fetched,
      context: makeContext('authoritative'),
      onBeforeDispatch: async () => {
        const stopSnap = await insertPolicySnapshot(sql, {
          projectId: projId,
          ownerAuthId: USER_A,
          policyRevision: 2,
          flags: { ...LIVE_ALL_FLAGS, CANDIDATE_EMERGENCY_STOP: true },
          executionMode: 'authoritative',
        });
        fixedNowMs = stopSnap.createdAtMs + 100;
      },
      executeOutboundEffect: async () => {
        outboundCalledOnStop = true;
        return {};
      },
    });
    assert.equal(stopRaceRes.allowed, false);
    assert.equal(stopRaceRes.status, 'revoked_unsent');
    assert.equal(stopRaceRes.denialCode, 'emergency_stop');
    assert.equal(outboundCalledOnStop, false);
  });

  it('T11 & T12: W3C OTel trace/span propagation, secret redaction, Postgres outbox correlation & causal failure reports', async () => {
    const projId = `${TEST_PREFIX}_obs_proj`;
    const runId = `${TEST_PREFIX}_run_1`;
    const handoffId = `${TEST_PREFIX}_ho_1`;

    // W3C traceparent propagation
    const rootSpan = createSpanContext();
    const childSpan = createChildSpanContext(rootSpan);
    assert.equal(childSpan.traceId, rootSpan.traceId);
    assert.equal(childSpan.parentSpanId, rootSpan.spanId);
    const headers = injectTraceHeaders(childSpan);
    const extracted = extractTraceContext(headers);
    assert.equal(extracted.traceId, rootSpan.traceId);
    assert.equal(extracted.spanId, childSpan.spanId);

    // Secret redaction
    const dirtyPayload = {
      provider: 'higgsfield_api_key',
      keyHintLast4: '4321',
      apiKey: 'hf_live_secret_value_123456',
      nested: {
        authorization: 'Bearer eyJhbGciOiJIUzI1NiJ9.payload123456.sig123456',
        note: 'Failed with sk-ant-api03-verysecretvalue999',
      },
    };
    const clean = sanitizeTelemetryPayload(dirtyPayload);
    assert.equal(clean.keyHintLast4, '4321');
    assert.equal(clean.apiKey, '[REDACTED]');
    assert.equal(clean.nested.authorization, '[REDACTED]');
    assert.equal(clean.nested.note.includes('sk-ant-api03'), false);

    // Persist outbox rows in media_private.domain_outbox + handoff trace in runtime_private
    const ev1Id = crypto.randomUUID();
    const ev2Id = crypto.randomUUID();

    await sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_media_app');
      await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: USER_A, role: 'authenticated' })}, true)`;
      await tx`
        INSERT INTO media_private.domain_outbox (
          event_id, project_id, owner_auth_id, aggregate_id, aggregate_rev, owner_epoch, payload_digest, payload
        ) VALUES
        (${ev2Id}::uuid, ${projId}, ${USER_A}::uuid, 'shot_1', 2, 1, 'sha256:ev2', '{"step":"collect"}'::jsonb),
        (${ev1Id}::uuid, ${projId}, ${USER_A}::uuid, 'shot_1', 1, 1, 'sha256:ev1', '{"step":"dispatch"}'::jsonb)
      `;
    });

    await sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_runtime_app');
      await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: USER_A, role: 'authenticated' })}, true)`;
      await tx`
        INSERT INTO runtime_private.handoffs (
          handoff_id, project_id, owner_auth_id, from_agent, to_agent, payload, status
        ) VALUES (
          ${handoffId}, ${projId}, ${USER_A}::uuid, 'orchestrator', 'media-worker', '{}'::jsonb, 'sent'
        )
      `;
    });

    const traceRow = await recordHandoffTrace(sql, {
      traceId: childSpan.traceId,
      handoffId,
      projectId: projId,
      ownerAuthId: USER_A,
      eventType: 'handoff.dispatched',
      detail: dirtyPayload,
    });
    assert.equal(JSON.stringify(traceRow.detail).includes('hf_live_secret_value_123456'), false);
    assert.equal(traceRow.detail.keyHintLast4, '4321');

    const cursorRow = await upsertOutboxDeliveryCursor(sql, {
      projectId:projId,
      consumerName: `${TEST_PREFIX}_collector`,
      producerDomain: 'media',
      ownerAuthId: USER_A,
      lastEventId: ev1Id,
    });
    assert.equal(cursorRow.last_event_id, ev1Id);

    // Correlate outbox rows (ev1 delivered twice as duplicate, ev2 missing from collector -> telemetry_gap)
    const outboxRows = await sql.begin(async (tx) => {
      await tx.unsafe('SET LOCAL ROLE role_media_app');
      await tx`SELECT set_config('request.jwt.claims', ${JSON.stringify({ sub: USER_A, role: 'authenticated' })}, true)`;
      return tx`SELECT * FROM media_private.domain_outbox WHERE project_id = ${projId}`;
    });

    const telEv1 = buildHandoffEvent({
      eventId: crypto.randomUUID(),
      projectId: projId,
      runId,
      spanContext: childSpan,
      eventType: 'media.dispatched',
      outboxEventId: ev1Id,
      payload: { apiKey: 'hf_must_be_redacted_12345', keyHintLast4: '8888' },
    });
    assert.equal(JSON.stringify(telEv1).includes('hf_must_be_redacted_12345'), false);

    const correlation = correlateOutboxEvents({
      outboxEvents: outboxRows,
      telemetryEvents: [telEv1, telEv1],
    });
    assert.equal(correlation.duplicateDeliveries, 1);
    assert.equal(correlation.outboxCount, 2);
    assert.equal(correlation.correlated[0].outboxEventId, ev1Id);
    assert.equal(correlation.correlated[0].telemetryStatus, 'correlated');
    assert.equal(correlation.correlated[1].outboxEventId, ev2Id);
    assert.equal(correlation.correlated[1].telemetryStatus, 'telemetry_gap');
    assert.equal(correlation.telemetryGaps.length, 1);
    assert.equal(correlation.telemetryGaps[0].outboxEventId, ev2Id);

    // Causal failure report separates observedFacts from hypotheses & redacts secrets
    const failure = buildFailureReport({
      stage: 'shot_packet_validation',
      code: 'contiguous_interval_gap',
      boundary: 'story.time_points',
      jsonPath: '$.beats[1].range_ms[0]',
      expected: 2000,
      observed: 2100,
      observedFacts: [
        '100 ms gap detected before compilation',
        { kind: 'hypothesis', text: 'Upstream timing splitter may have rounded float seconds' },
        'Hypothesis: video model might ignore gap if unchecked',
      ],
      hypotheses: ['Auth token sk-ant-secret99999 should be redacted'],
      traceContext: childSpan,
    });
    assert.equal(validateContract('runtime.failure_report/1', failure.wireReport).valid, true);
    assert.ok(failure.wireReport.observedFacts.every((f) => !/hypothesis/i.test(f)));
    assert.equal(failure.wireReport.hypotheses.length, 3);
    assert.equal(JSON.stringify(failure).includes('sk-ant-secret99999'), false);
  });
});
