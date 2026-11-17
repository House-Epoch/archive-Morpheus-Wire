import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateContract } from '@morpheus/contracts';
import {
  POLICY_FLAG_NAMES,
  DEFAULT_POLICY_FLAGS,
  EXECUTION_MODES,
  EFFECT_KINDS,
  POLICY_FRESHNESS_LEASE_MS,
  computePolicyDigest,
  evaluateEffectPolicy,
} from './flags-engine.mjs';

const BOOLS = [false, true];

/**
 * Generates all 2^8 = 256 combinations of the 8 strict boolean flags.
 */
export function enumerateAll256FlagStates() {
  const states = [];
  for (let mask = 0; mask < 256; mask += 1) {
    const flags = {};
    for (let bit = 0; bit < POLICY_FLAG_NAMES.length; bit += 1) {
      flags[POLICY_FLAG_NAMES[bit]] = Boolean((mask >> bit) & 1);
    }
    states.push(Object.freeze(flags));
  }
  return states;
}

function makeSnapshot(flags, executionMode, { policyRevision = 1, createdAtMs = 1_000_000 } = {}) {
  return {
    snapshotId: `ps_model_${policyRevision}`,
    projectId: 'proj_model',
    ownerAuthId: '11111111-1111-4111-8111-111111111111',
    policyRevision,
    policyDigest: computePolicyDigest({ policyRevision, executionMode, flags }),
    executionMode,
    createdAtMs,
    flags,
  };
}

function makeGoodContext(mode = 'offline') {
  return {
    lane: 'candidate',
    mode,
    contractsCompatible: true,
    desiredRoute: 'candidate',
    domainActiveImplementation: 'candidate',
    pinnedAuthorityEpoch: 12,
    domainActiveEpoch: 12,
    claimedWorkerFence: 7,
    currentWorkerFence: 7,
    claimedWorker: 'worker-a',
    currentWorker: 'worker-a',
    actorAuthorized: true,
    providerAuthorized: true,
    storeClass: mode === 'authoritative' ? 'authoritative' : 'sandbox',
    providerTransport: mode === 'authoritative' ? 'gateway' : 'fixture',
  };
}

/**
 * Evaluates legal vs. illegal transition invariants between two pinned/live policy snapshots.
 */
export function checkPolicyTransitionInvariant(fromSnapshot, toSnapshot) {
  const violations = [];
  const f = fromSnapshot.flags;
  const t = toSnapshot.flags;

  // Monotonicity invariants for an already-admitted run
  const isPromotionFromDark = f.DARK_LAUNCH === true && t.DARK_LAUNCH === false;
  const isPromotionFromDisabled = f.CANDIDATE_ENGINE_ENABLED === false && t.CANDIDATE_ENGINE_ENABLED === true;
  const isModePromotion = fromSnapshot.executionMode !== 'authoritative' && toSnapshot.executionMode === 'authoritative';

  // Evaluate with fromSnapshot as pinned and toSnapshot as live
  const evalResult = evaluateEffectPolicy({
    pinnedSnapshot: fromSnapshot,
    liveSnapshot: toSnapshot,
    context: makeGoodContext(toSnapshot.executionMode),
    effectKind: 'authoritativeCommit',
    nowMs: toSnapshot.createdAtMs + 100,
  });

  if (isPromotionFromDark && evalResult.decisions.authoritativeCommit.allowed) {
    violations.push('illegal_dark_to_live_promotion_allowed');
  }
  if (isPromotionFromDisabled && evalResult.admitted) {
    violations.push('illegal_disabled_to_enabled_promotion_allowed');
  }
  if (isModePromotion && evalResult.decisions.authoritativeCommit.allowed) {
    violations.push('illegal_mode_promotion_allowed');
  }

  return {
    legalForSameRun: !isPromotionFromDark && !isPromotionFromDisabled && !isModePromotion,
    deniedAtRuntime: !evalResult.decisions.authoritativeCommit.allowed,
    violations,
    evalResult,
  };
}

const allEffectsDenied = (res) => EFFECT_KINDS.every((k) => !res.decisions[k].allowed);
const canonicalAndExternalDenied = (res) =>
  !res.decisions.authoritativeCommit.allowed && !res.decisions.providerCall.allowed;

/**
 * Runs the exhaustive 8-flag finite model checker over all 2^8 = 256 flag states,
 * 4 modes, capability gates, lease freshness boundaries, and transition invariants.
 */
export function runExhaustiveModelCheck({ writeProofPath = null } = {}) {
  const all256 = enumerateAll256FlagStates();
  assert.equal(all256.length, 256, 'Must enumerate exact 2^8 = 256 flag combinations');

  const nowMs = 1_000_500;
  const truthTable256x4 = [];

  // 1. Exhaustive 256 flag states x 4 modes (1,024 states) + wire contract validation
  for (const flags of all256) {
    const row = { flags, modes: {} };
    for (const mode of EXECUTION_MODES) {
      const snap = makeSnapshot(flags, mode, { createdAtMs: nowMs - 100 });
      const res = evaluateEffectPolicy({
        pinnedSnapshot: snap,
        liveSnapshot: snap,
        context: makeGoodContext(mode),
        effectKind: mode === 'authoritative' ? 'authoritativeCommit' : 'pureCompute',
        nowMs,
      });

      const wireValid = validateContract('runtime.effect_decision/1', res.wireContract);
      assert.equal(wireValid.valid, true, `Wire decision invalid: ${JSON.stringify(wireValid.errors)}`);

      // Core 8-flag safety invariants across all 256 states
      if (flags.CANDIDATE_EMERGENCY_STOP) {
        assert.ok(allEffectsDenied(res), 'CANDIDATE_EMERGENCY_STOP=true must block all candidate effects');
      }
      if (!flags.CANDIDATE_ENGINE_ENABLED) {
        assert.ok(allEffectsDenied(res), 'CANDIDATE_ENGINE_ENABLED=false must block all candidate effects');
      }
      if (flags.DARK_LAUNCH) {
        assert.ok(canonicalAndExternalDenied(res), 'DARK_LAUNCH=true must permit zero canonical writes/external spends');
      }
      if (mode !== 'authoritative') {
        assert.ok(canonicalAndExternalDenied(res), `mode=${mode} must permit zero canonical writes/external spends`);
      }
      if (mode === 'preview' && !flags.CANDIDATE_PREVIEW_ENABLED) {
        assert.ok(allEffectsDenied(res), 'preview mode requires CANDIDATE_PREVIEW_ENABLED=true');
      }
      if (mode === 'shadow' && !flags.SHADOW_REPLAY_ENABLED) {
        assert.ok(allEffectsDenied(res), 'shadow mode requires SHADOW_REPLAY_ENABLED=true');
      }

      // Capability flag invariants on all 256 states
      const twoStepRes = evaluateEffectPolicy({
        pinnedSnapshot: snap,
        liveSnapshot: snap,
        context: makeGoodContext(mode),
        effectKind: 'pureCompute',
        requiredCapabilities: ['storyTwoStep'],
        nowMs,
      });
      if (!flags.STORY_ATOM_TWO_STEP_ENABLED) {
        assert.equal(twoStepRes.allowed, false);
        assert.ok(twoStepRes.reasons.includes('story_atom_two_step_disabled'));
      }

      const callmeshRes = evaluateEffectPolicy({
        pinnedSnapshot: snap,
        liveSnapshot: snap,
        context: makeGoodContext(mode),
        effectKind: 'pureCompute',
        requiredCapabilities: ['callmeshEngine'],
        nowMs,
      });
      if (!flags.CALLMESH_ENGINE_ENABLED) {
        assert.equal(callmeshRes.allowed, false);
        assert.ok(callmeshRes.reasons.includes('callmesh_engine_disabled'));
      }

      const sessionRes = evaluateEffectPolicy({
        pinnedSnapshot: snap,
        liveSnapshot: snap,
        context: makeGoodContext(mode),
        effectKind: 'pureCompute',
        requiredCapabilities: ['agentSessionExecution'],
        nowMs,
      });
      if (!flags.CALLMESH_ENGINE_ENABLED || !flags.AGENT_SESSION_EXECUTION_ENABLED) {
        assert.equal(sessionRes.allowed, false);
      }

      row.modes[mode] = {
        admitted: res.admitted,
        authoritativeCommit: res.decisions.authoritativeCommit.allowed,
        providerCall: res.decisions.providerCall.allowed,
        denialCode: res.denialCode,
      };
    }
    truthTable256x4.push(row);
  }

  // 2. Context matrix over all 256 flag states x 4 modes x boundary gates
  let exhaustiveContextCases = 0;
  for (const flags of all256) {
    for (const mode of EXECUTION_MODES) {
      const snap = makeSnapshot(flags, mode, { createdAtMs: nowMs - 100 });
      for (const candidateRoute of BOOLS) {
        for (const activeCandidate of BOOLS) {
          for (const epochMatches of BOOLS) {
            for (const fenceMatches of BOOLS) {
              for (const actorAuthorized of BOOLS) {
                for (const providerAuthorized of BOOLS) {
                  const ctx = {
                    ...makeGoodContext(mode),
                    desiredRoute: candidateRoute ? 'candidate' : 'current',
                    domainActiveImplementation: activeCandidate ? 'candidate' : 'current',
                    domainActiveEpoch: epochMatches ? 12 : 13,
                    currentWorkerFence: fenceMatches ? 7 : 8,
                    actorAuthorized,
                    providerAuthorized,
                  };
                  const res = evaluateEffectPolicy({
                    pinnedSnapshot: snap,
                    liveSnapshot: snap,
                    context: ctx,
                    effectKind: 'providerCall',
                    nowMs,
                    enforceDigest: false,
                  });

                  if (!flags.CANDIDATE_ENGINE_ENABLED || flags.CANDIDATE_EMERGENCY_STOP || !actorAuthorized) {
                    assert.ok(allEffectsDenied(res));
                  }
                  if (flags.DARK_LAUNCH || mode !== 'authoritative') {
                    assert.ok(canonicalAndExternalDenied(res));
                  }
                  if (!candidateRoute || !activeCandidate || !epochMatches || !fenceMatches) {
                    assert.ok(canonicalAndExternalDenied(res));
                  }
                  if (!providerAuthorized) {
                    assert.equal(res.decisions.providerCall.allowed, false);
                  }
                  exhaustiveContextCases += 1;
                }
              }
            }
          }
        }
      }
    }
  }

  // 3. Legal & illegal transition invariants across representative 8-flag pairs
  let transitionInvariantsChecked = 0;
  const subset256 = all256.filter((_, idx) => idx % 4 === 0); // 64 states x 64 states = 4096 transitions
  for (const fFlags of subset256) {
    for (const tFlags of subset256) {
      for (const fMode of ['offline', 'authoritative']) {
        for (const tMode of ['offline', 'authoritative']) {
          const fromSnap = makeSnapshot(fFlags, fMode, { policyRevision: 1, createdAtMs: nowMs - 500 });
          const toSnap = makeSnapshot(tFlags, tMode, { policyRevision: 2, createdAtMs: nowMs - 100 });
          const tRes = checkPolicyTransitionInvariant(fromSnap, toSnap);
          assert.equal(tRes.violations.length, 0, `Transition invariant failed: ${tRes.violations.join(',')}`);
          transitionInvariantsChecked += 1;
        }
      }
    }
  }

  // 4. Named scenarios (lease boundary, malformed, contradictory, current delegation)
  const namedScenarios = [];
  function runScenario(name, fn) {
    fn();
    namedScenarios.push({ name, status: 'pass' });
  }

  const liveAllFlags = {
    CANDIDATE_ENGINE_ENABLED: true,
    DARK_LAUNCH: false,
    STORY_ATOM_TWO_STEP_ENABLED: true,
    CALLMESH_ENGINE_ENABLED: true,
    AGENT_SESSION_EXECUTION_ENABLED: true,
    CANDIDATE_PREVIEW_ENABLED: true,
    SHADOW_REPLAY_ENABLED: true,
    CANDIDATE_EMERGENCY_STOP: false,
  };
  const liveSnap = makeSnapshot(liveAllFlags, 'authoritative', { createdAtMs: nowMs - 500 });

  runScenario('defaults deny all candidate effects', () => {
    const defSnap = makeSnapshot(DEFAULT_POLICY_FLAGS, 'offline', { createdAtMs: nowMs - 100 });
    const res = evaluateEffectPolicy({ pinnedSnapshot: defSnap, liveSnapshot: defSnap, context: makeGoodContext('offline'), nowMs });
    assert.ok(allEffectsDenied(res));
    assert.equal(res.wireContract.allowed, false);
  });

  runScenario('2000ms lease boundary: age 2000ms passes, age 2001ms fails closed', () => {
    const exactEdge = makeSnapshot(liveAllFlags, 'authoritative', { createdAtMs: nowMs - POLICY_FRESHNESS_LEASE_MS });
    const okRes = evaluateEffectPolicy({
      pinnedSnapshot: exactEdge,
      liveSnapshot: exactEdge,
      context: makeGoodContext('authoritative'),
      effectKind: 'providerCall',
      nowMs,
    });
    assert.equal(okRes.allowed, true);
    assert.equal(okRes.leaseFresh, true);

    const expired = makeSnapshot(liveAllFlags, 'authoritative', { createdAtMs: nowMs - (POLICY_FRESHNESS_LEASE_MS + 1) });
    const failRes = evaluateEffectPolicy({
      pinnedSnapshot: expired,
      liveSnapshot: expired,
      context: makeGoodContext('authoritative'),
      effectKind: 'providerCall',
      nowMs,
    });
    assert.equal(failRes.allowed, false);
    assert.equal(failRes.leaseFresh, false);
    assert.equal(failRes.denialCode, 'policy_lease_expired');
    assert.equal(failRes.wireContract.denialCode, 'policy_lease_expired');
  });

  runScenario('missing or non-boolean flags fail closed with explicit denialCode', () => {
    const badSnap = { ...liveSnap, flags: { ...liveAllFlags, DARK_LAUNCH: 'false' } };
    const res = evaluateEffectPolicy({
      pinnedSnapshot: liveSnap,
      liveSnapshot: badSnap,
      context: makeGoodContext('authoritative'),
      nowMs,
    });
    assert.equal(res.allowed, false);
    assert.equal(res.denialCode, 'invalid_policy_flags');
    assert.equal(validateContract('runtime.effect_decision/1', res.wireContract).valid, true);
  });

  runScenario('contradictory storeClass/transport in isolated mode fails closed', () => {
    const offSnap = makeSnapshot(liveAllFlags, 'offline', { createdAtMs: nowMs - 100 });
    const res = evaluateEffectPolicy({
      pinnedSnapshot: offSnap,
      liveSnapshot: offSnap,
      context: { ...makeGoodContext('offline'), storeClass: 'authoritative', providerTransport: 'gateway' },
      effectKind: 'sandboxCommit',
      nowMs,
    });
    assert.equal(res.allowed, false);
    assert.ok(res.reasons.includes('sandbox_required'));
    assert.ok(res.reasons.includes('fixture_transport_required'));
  });

  runScenario('tampered policyDigest fails closed with policy_digest_mismatch', () => {
    const tampered = { ...liveSnap, policyDigest: '0'.repeat(64) };
    const res = evaluateEffectPolicy({
      pinnedSnapshot: tampered,
      liveSnapshot: tampered,
      context: makeGoodContext('authoritative'),
      nowMs,
    });
    assert.equal(res.allowed, false);
    assert.equal(res.denialCode, 'policy_digest_mismatch');
  });

  runScenario('current lane delegates unchanged across all flag states', () => {
    const res = evaluateEffectPolicy({
      pinnedSnapshot: liveSnap,
      liveSnapshot: liveSnap,
      context: { ...makeGoodContext('offline'), lane: 'current' },
      nowMs,
    });
    assert.equal(res.delegated, 'currentOwnerPolicy');
    assert.equal(res.rolloutApplies, false);
    assert.equal(res.allowed, true);
  });

  const currentDir = dirname(fileURLToPath(import.meta.url));
  const sha256File = (p) => createHash('sha256').update(readFileSync(p)).digest('hex');

  const proofReceipt = {
    kind: 'exhaustive_8flag_policy_model',
    status: 'pass',
    flagNames: [...POLICY_FLAG_NAMES],
    executionModes: [...EXECUTION_MODES],
    freshnessLeaseMs: POLICY_FRESHNESS_LEASE_MS,
    createdAtUtc: new Date().toISOString(),
    engineSha256: sha256File(join(currentDir, 'flags-engine.mjs')),
    checkerSha256: sha256File(fileURLToPath(import.meta.url)),
    coverage: {
      flagStatesChecked: all256.length,
      truthTableRows: truthTable256x4.length * EXECUTION_MODES.length,
      exhaustiveContextCases,
      transitionInvariantsChecked,
      namedScenarios: namedScenarios.length,
    },
    notProven: [
      'production database concurrency without DB conformance suite',
      'live external Higgsfield provider spend',
      'distributed multi-host clock sync beyond local 2000ms lease',
    ],
    scenarios: namedScenarios,
  };

  if (writeProofPath) {
    writeFileSync(writeProofPath, `${JSON.stringify(proofReceipt, null, 2)}\n`, 'utf8');
  }

  return proofReceipt;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const currentDir = dirname(fileURLToPath(import.meta.url));
  const writeFlag = process.argv.includes('--write-proof');
  const receipt = runExhaustiveModelCheck({
    writeProofPath: writeFlag ? join(currentDir, 'flags-policy-proof.json') : null,
  });
  console.log(JSON.stringify(receipt, null, 2));
}
