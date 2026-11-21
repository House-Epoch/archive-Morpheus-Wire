import crypto from 'node:crypto';
import {
  canonicalizeJcs,
  validateContract,
} from '@morpheus/contracts';

export const POLICY_FRESHNESS_LEASE_MS = 2000;

export const POLICY_FLAG_NAMES = Object.freeze([
  'CANDIDATE_ENGINE_ENABLED',
  'DARK_LAUNCH',
  'STORY_ATOM_TWO_STEP_ENABLED',
  'CALLMESH_ENGINE_ENABLED',
  'AGENT_SESSION_EXECUTION_ENABLED',
  'CANDIDATE_PREVIEW_ENABLED',
  'SHADOW_REPLAY_ENABLED',
  'CANDIDATE_EMERGENCY_STOP',
]);

export const DEFAULT_POLICY_FLAGS = Object.freeze({
  CANDIDATE_ENGINE_ENABLED: false,
  DARK_LAUNCH: true,
  STORY_ATOM_TWO_STEP_ENABLED: false,
  CALLMESH_ENGINE_ENABLED: false,
  AGENT_SESSION_EXECUTION_ENABLED: false,
  CANDIDATE_PREVIEW_ENABLED: false,
  SHADOW_REPLAY_ENABLED: false,
  CANDIDATE_EMERGENCY_STOP: true,
});

export const EXECUTION_MODES = Object.freeze([
  'offline',
  'preview',
  'shadow',
  'authoritative',
]);

export const EFFECT_KINDS = Object.freeze([
  'pureCompute',
  'sandboxCommit',
  'previewPublish',
  'authoritativeCommit',
  'providerCall',
]);

export const CAPABILITY_FLAGS = Object.freeze({
  storyTwoStep: 'STORY_ATOM_TWO_STEP_ENABLED',
  callmeshEngine: 'CALLMESH_ENGINE_ENABLED',
  agentSessionExecution: 'AGENT_SESSION_EXECUTION_ENABLED',
});

/**
 * Computes a deterministic RFC 8785 JCS SHA-256 digest over a policy snapshot payload.
 */
export function computePolicyDigest({ policyRevision, executionMode, flags }) {
  const canonical = canonicalizeJcs({
    policyRevision: Number(policyRevision),
    executionMode,
    flags: POLICY_FLAG_NAMES.reduce((acc, name) => {
      acc[name] = flags[name];
      return acc;
    }, {}),
  });
  return crypto.createHash('sha256').update(canonical, 'utf8').digest('hex');
}

/**
 * Validates that an object contains all 8 strict boolean policy flags with zero coercion
 * and zero unknown properties. Returns `{ valid, flags, errors }`.
 */
export function validatePolicyFlags(value) {
  const errors = [];
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return {
      valid: false,
      flags: null,
      errors: [{ code: 'invalid_policy_flags', message: 'Policy flags must be a plain object' }],
    };
  }

  const keys = Object.keys(value);
  for (const key of keys) {
    if (!POLICY_FLAG_NAMES.includes(key)) {
      errors.push({ code: 'unknown_policy_flag', message: `Unknown policy flag "${key}"` });
    }
  }
  for (const name of POLICY_FLAG_NAMES) {
    if (!(name in value)) {
      errors.push({ code: 'missing_policy_flag', message: `Missing required policy flag "${name}"` });
    } else if (typeof value[name] !== 'boolean') {
      errors.push({
        code: 'non_boolean_policy_flag',
        message: `Policy flag "${name}" must be a strict boolean, got ${typeof value[name]}`,
      });
    }
  }

  if (errors.length > 0) {
    return { valid: false, flags: null, errors };
  }

  const frozen = Object.freeze(
    POLICY_FLAG_NAMES.reduce((acc, name) => {
      acc[name] = value[name];
      return acc;
    }, {}),
  );

  return { valid: true, flags: frozen, errors: [] };
}

/**
 * Strict assertion helper that throws if any of the 8 flags are missing, unknown, or non-boolean.
 */
export function assertStrictPolicyFlags(value) {
  const res = validatePolicyFlags(value);
  if (!res.valid) {
    throw new Error(res.errors.map((e) => `${e.code}: ${e.message}`).join('; '));
  }
  return res.flags;
}

const successfulDatabaseReads = new WeakMap();

function parseSnapshotTimestampMs(snapshot) {
  if (!snapshot || typeof snapshot !== 'object') return null;
  if (typeof snapshot.createdAtMs === 'number' && Number.isFinite(snapshot.createdAtMs)) {
    return snapshot.createdAtMs;
  }
  const raw = snapshot.createdAt ?? snapshot.created_at ?? null;
  if (raw instanceof Date) {
    const ms = raw.getTime();
    return Number.isFinite(ms) ? ms : null;
  }
  if (typeof raw === 'string' && raw.length > 0) {
    const ms = Date.parse(raw);
    return Number.isFinite(ms) ? ms : null;
  }
  return null;
}

/**
 * Normalizes a runtime_private.policy_snapshots database row (or DTO) into a PolicySnapshot object.
 */
export function rowToPolicySnapshot(row) {
  if (!row || typeof row !== 'object') return null;

  const flags = row.flags ?? {
    CANDIDATE_ENGINE_ENABLED: row.candidate_engine_enabled,
    DARK_LAUNCH: row.dark_launch,
    STORY_ATOM_TWO_STEP_ENABLED: row.story_atom_two_step_enabled,
    CALLMESH_ENGINE_ENABLED: row.callmesh_engine_enabled,
    AGENT_SESSION_EXECUTION_ENABLED: row.agent_session_execution_enabled,
    CANDIDATE_PREVIEW_ENABLED: row.candidate_preview_enabled,
    SHADOW_REPLAY_ENABLED: row.shadow_replay_enabled,
    CANDIDATE_EMERGENCY_STOP: row.candidate_emergency_stop,
  };

  return {
    snapshotId: row.snapshotId ?? row.snapshot_id ?? null,
    projectId: row.projectId ?? row.project_id ?? null,
    ownerAuthId: row.ownerAuthId ?? row.owner_auth_id ?? null,
    policyRevision: row.policyRevision ?? (row.policy_revision !== undefined ? Number(row.policy_revision) : null),
    policyDigest: row.policyDigest ?? row.policy_digest ?? null,
    executionMode: row.executionMode ?? row.execution_mode ?? null,
    createdAt: row.createdAt ?? row.created_at ?? null,
    createdAtMs: parseSnapshotTimestampMs(row),
    flags,
  };
}

/**
 * Evaluates a snapshot's 2,000 ms local freshness lease fail-closed.
 */
export function evaluateSnapshotLease(snapshot, { nowMs = Date.now(), leaseMs = POLICY_FRESHNESS_LEASE_MS } = {}) {
  if (!snapshot || typeof snapshot !== 'object') {
    return { fresh: false, ageMs: null, denialCode: 'policy_unavailable' };
  }
  const tsMs = successfulDatabaseReads.get(snapshot) ?? parseSnapshotTimestampMs(snapshot);
  if (tsMs === null || !Number.isFinite(nowMs) || !Number.isFinite(leaseMs) || leaseMs <= 0) {
    return { fresh: false, ageMs: null, denialCode: 'policy_unavailable' };
  }
  const ageMs = nowMs - tsMs;
  if (ageMs < -1000) {
    return { fresh: false, ageMs, denialCode: 'policy_clock_skew' };
  }
  if (ageMs > leaseMs) {
    return { fresh: false, ageMs, denialCode: 'policy_lease_expired' };
  }
  return { fresh: true, ageMs: Math.max(0, ageMs), denialCode: null };
}

function buildWireEffectDecision({ decisionId, allowed, denialCode, safeFlags, mode }) {
  const f = safeFlags ?? DEFAULT_POLICY_FLAGS;
  const wire = {
    contract: 'runtime.effect_decision/1',
    decisionId,
    allowed,
    denialCode: allowed ? null : (denialCode ?? 'policy_unavailable'),
    policySnapshot: {
      DARK_LAUNCH: Boolean(f.DARK_LAUNCH),
      CANARY_ENABLED: Boolean(
        f.CANDIDATE_ENGINE_ENABLED
        && !f.CANDIDATE_EMERGENCY_STOP
        && !f.DARK_LAUNCH
        && mode === 'authoritative',
      ),
      STORY_ATOM_TWO_STEP_ENABLED: Boolean(f.STORY_ATOM_TWO_STEP_ENABLED),
    },
  };
  const check = validateContract('runtime.effect_decision/1', wire);
  if (!check.valid) {
    throw new Error(`Invalid runtime.effect_decision/1 emitted: ${JSON.stringify(check.errors)}`);
  }
  return wire;
}

function extractFlagsFromInput(input) {
  if (!input || typeof input !== 'object') return null;
  if ('flags' in input && input.flags !== undefined) {
    return input.flags;
  }
  if ('CANDIDATE_ENGINE_ENABLED' in input || 'DARK_LAUNCH' in input) {
    return input;
  }
  if ('candidate_engine_enabled' in input || 'dark_launch' in input) {
    return rowToPolicySnapshot(input).flags;
  }
  return null;
}

/**
 * Evaluates the fail-closed 8-flag boolean policy across all 4 modes and effect kinds.
 * Never throws on missing/stale/malformed/contradictory inputs: returns an explicit
 * denied decision + validated `runtime.effect_decision/1` wire DTO.
 */
export function evaluateEffectPolicy({
  decisionId = `dec_${crypto.randomUUID()}`,
  pinnedSnapshot = null,
  liveSnapshot = null,
  context = {},
  effectKind = 'authoritativeCommit',
  requiredCapabilities = [],
  nowMs = Date.now(),
  leaseMs = POLICY_FRESHNESS_LEASE_MS,
  enforceDigest = true,
} = {}) {
  const ctx = context && typeof context === 'object' ? context : {};

  if (ctx.lane === 'current') {
    const wireContract = buildWireEffectDecision({
      decisionId,
      allowed: true,
      denialCode: null,
      safeFlags: DEFAULT_POLICY_FLAGS,
      mode: ctx.mode ?? 'offline',
    });
    return {
      decisionId,
      delegated: 'currentOwnerPolicy',
      rolloutApplies: false,
      allowed: true,
      denialCode: null,
      reasons: [],
      wireContract,
    };
  }

  const reasons = [];

  if (ctx.lane !== 'candidate') {
    reasons.push('invalid_execution_lane');
  }

  const mode = ctx.mode;
  if (!EXECUTION_MODES.includes(mode)) {
    reasons.push('invalid_execution_mode');
  }

  // Freshness lease evaluation for live snapshot (strict <= 2000ms)
  const leaseCheck = liveSnapshot
    ? evaluateSnapshotLease(liveSnapshot, { nowMs, leaseMs })
    : { fresh: false, ageMs: null, denialCode: 'policy_unavailable' };
  if (!leaseCheck.fresh) {
    reasons.push(leaseCheck.denialCode);
  }

  // Validate pinned & live 8-flag records strictly (no truthiness coercion)
  const rawPinnedFlags = extractFlagsFromInput(pinnedSnapshot);
  const rawLiveFlags = extractFlagsFromInput(liveSnapshot);
  const pinnedValidation = validatePolicyFlags(rawPinnedFlags);
  const liveValidation = validatePolicyFlags(rawLiveFlags);

  if (!pinnedValidation.valid || !liveValidation.valid) {
    reasons.push('invalid_policy_flags');
  }

  const pinnedFlags = pinnedValidation.flags;
  const liveFlags = liveValidation.flags;

  // Digest integrity check when snapshot includes policyDigest + policyRevision + executionMode
  if (enforceDigest && pinnedFlags && pinnedSnapshot?.policyDigest) {
    const expected = computePolicyDigest({
      policyRevision: pinnedSnapshot.policyRevision ?? 1,
      executionMode: pinnedSnapshot.executionMode ?? mode,
      flags: pinnedFlags,
    });
    if (expected !== pinnedSnapshot.policyDigest) {
      reasons.push('policy_digest_mismatch');
    }
  }
  if (enforceDigest && liveFlags && liveSnapshot?.policyDigest) {
    const expected = computePolicyDigest({
      policyRevision: liveSnapshot.policyRevision ?? 1,
      executionMode: liveSnapshot.executionMode ?? mode,
      flags: liveFlags,
    });
    if (expected !== liveSnapshot.policyDigest) {
      reasons.push('policy_digest_mismatch');
    }
  }

  // Mode promotion / snapshot mode contradiction guard
  const pinnedMode = pinnedSnapshot?.executionMode ?? pinnedSnapshot?.execution_mode ?? null;
  if (pinnedMode !== null && mode && pinnedMode !== mode) {
    if (pinnedMode !== 'authoritative' && mode === 'authoritative') {
      reasons.push('mode_promotion_forbidden');
    } else {
      reasons.push('execution_mode_mismatch');
    }
  }

  // Fencing & authority context checks (required typed values: omitted values never compare equal)
  if (ctx.contractsCompatible !== true) reasons.push('contract_incompatible');
  if (ctx.actorAuthorized !== true) reasons.push('actor_authorization_missing');

  const hasValidEpochs = Number.isSafeInteger(ctx.pinnedAuthorityEpoch)
    && ctx.pinnedAuthorityEpoch > 0
    && Number.isSafeInteger(ctx.domainActiveEpoch)
    && ctx.domainActiveEpoch > 0;
  const hasValidFences = Number.isSafeInteger(ctx.claimedWorkerFence)
    && ctx.claimedWorkerFence > 0
    && Number.isSafeInteger(ctx.currentWorkerFence)
    && ctx.currentWorkerFence > 0
    && typeof ctx.claimedWorker === 'string'
    && ctx.claimedWorker.trim().length > 0
    && typeof ctx.currentWorker === 'string'
    && ctx.currentWorker.trim().length > 0;

  if (!hasValidEpochs || !hasValidFences) {
    reasons.push('missing_fencing_identity');
  }

  let effective = null;
  if (pinnedFlags && liveFlags) {
    effective = {
      enabled: pinnedFlags.CANDIDATE_ENGINE_ENABLED && liveFlags.CANDIDATE_ENGINE_ENABLED,
      dark: pinnedFlags.DARK_LAUNCH || liveFlags.DARK_LAUNCH,
      storyAtomTwoStep: pinnedFlags.STORY_ATOM_TWO_STEP_ENABLED && liveFlags.STORY_ATOM_TWO_STEP_ENABLED,
      callmeshEngine: pinnedFlags.CALLMESH_ENGINE_ENABLED && liveFlags.CALLMESH_ENGINE_ENABLED,
      agentSessionExecution:
        pinnedFlags.CALLMESH_ENGINE_ENABLED
        && liveFlags.CALLMESH_ENGINE_ENABLED
        && pinnedFlags.AGENT_SESSION_EXECUTION_ENABLED
        && liveFlags.AGENT_SESSION_EXECUTION_ENABLED,
      preview: pinnedFlags.CANDIDATE_PREVIEW_ENABLED && liveFlags.CANDIDATE_PREVIEW_ENABLED,
      shadow: pinnedFlags.SHADOW_REPLAY_ENABLED && liveFlags.SHADOW_REPLAY_ENABLED,
      stopped:
        pinnedFlags.CANDIDATE_EMERGENCY_STOP
        || liveFlags.CANDIDATE_EMERGENCY_STOP
        || !leaseCheck.fresh,
    };

    if (!effective.enabled) reasons.push('candidate_disabled');
    if (pinnedFlags.CANDIDATE_EMERGENCY_STOP || liveFlags.CANDIDATE_EMERGENCY_STOP) {
      reasons.push('emergency_stop');
    }

    if (mode && mode !== 'authoritative') {
      if (ctx.storeClass !== 'sandbox') reasons.push('sandbox_required');
      if (ctx.providerTransport !== 'fixture') reasons.push('fixture_transport_required');
      if (mode === 'preview' && !effective.preview) reasons.push('preview_disabled');
      if (mode === 'shadow' && !effective.shadow) reasons.push('shadow_disabled');
    } else if (mode === 'authoritative') {
      if (effective.dark) reasons.push('dark_launch');
      if (ctx.desiredRoute !== 'candidate') reasons.push('desired_candidate_route_missing');
      if (ctx.domainActiveImplementation !== 'candidate') reasons.push('domain_owner_mismatch');
      if (hasValidEpochs && ctx.domainActiveEpoch !== ctx.pinnedAuthorityEpoch) {
        reasons.push('stale_authority_epoch');
      }
      if (
        hasValidFences
        && (ctx.claimedWorkerFence !== ctx.currentWorkerFence || ctx.claimedWorker !== ctx.currentWorker)
      ) {
        reasons.push('stale_worker_fence');
      }
      if (ctx.storeClass !== 'authoritative') reasons.push('authoritative_store_required');
    }

    for (const cap of requiredCapabilities) {
      if (cap === 'storyTwoStep' && !effective.storyAtomTwoStep) {
        reasons.push('story_atom_two_step_disabled');
      } else if (cap === 'callmeshEngine' && !effective.callmeshEngine) {
        reasons.push('callmesh_engine_disabled');
      } else if (cap === 'agentSessionExecution') {
        if (!effective.callmeshEngine) {
          reasons.push('callmesh_engine_disabled');
        }
        if (!pinnedFlags.AGENT_SESSION_EXECUTION_ENABLED || !liveFlags.AGENT_SESSION_EXECUTION_ENABLED) {
          reasons.push('agent_session_execution_disabled');
        }
      } else if (!(cap in CAPABILITY_FLAGS)) {
        reasons.push('unknown_capability_requested');
      }
    }
  }

  const baseAdmitted = reasons.length === 0;
  const isolated = mode === 'offline' || mode === 'preview' || mode === 'shadow';
  const decisions = {};

  const recordEffect = (name, eligibleInMode, extraReasons = []) => {
    const effectReasons = [...reasons, ...extraReasons];
    if (!eligibleInMode) effectReasons.push('effect_outside_mode');
    const uniqueReasons = [...new Set(effectReasons)];
    decisions[name] = {
      allowed: baseAdmitted && eligibleInMode && extraReasons.length === 0,
      denialCode: uniqueReasons[0] ?? null,
      reasons: uniqueReasons,
    };
  };

  recordEffect('pureCompute', EXECUTION_MODES.includes(mode));
  recordEffect('sandboxCommit', isolated);
  recordEffect('previewPublish', mode === 'preview');
  recordEffect('authoritativeCommit', mode === 'authoritative');

  const providerDenials = [];
  if (ctx.providerAuthorized !== true) providerDenials.push('provider_authorization_missing');
  if (ctx.providerTransport !== 'gateway') providerDenials.push('provider_transport_unavailable');
  recordEffect('providerCall', mode === 'authoritative', providerDenials);

  if (!EFFECT_KINDS.includes(effectKind)) {
    reasons.push('unknown_effect_kind');
  }

  const targetDecision = EFFECT_KINDS.includes(effectKind)
    ? decisions[effectKind]
    : { allowed: false, denialCode: 'unknown_effect_kind', reasons: [...new Set(reasons)] };

  const wireContract = buildWireEffectDecision({
    decisionId,
    allowed: targetDecision.allowed,
    denialCode: targetDecision.denialCode,
    safeFlags: liveFlags ?? pinnedFlags ?? DEFAULT_POLICY_FLAGS,
    mode: EXECUTION_MODES.includes(mode) ? mode : 'offline',
  });

  return {
    decisionId,
    mode: mode ?? null,
    effectKind,
    allowed: targetDecision.allowed,
    denialCode: targetDecision.allowed ? null : targetDecision.denialCode,
    reasons: targetDecision.reasons,
    admitted: baseAdmitted,
    leaseFresh: leaseCheck.fresh,
    leaseAgeMs: leaseCheck.ageMs,
    flags: liveFlags ?? null,
    pinnedFlags: pinnedFlags ?? null,
    effective,
    decisions,
    wireContract,
  };
}

const ALLOWED_RUNTIME_ROLE = 'role_runtime_app';

async function withRuntimeRoleTx(sql, ownerAuthId, fn) {
  return sql.begin(async (tx) => {
    await tx.unsafe(`SET LOCAL ROLE ${ALLOWED_RUNTIME_ROLE}`);
    const claimsJson = JSON.stringify({ sub: ownerAuthId, role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
    return fn(tx);
  });
}

/**
 * Inserts a new 8-flag policy snapshot row into runtime_private.policy_snapshots
 * with a canonical JCS SHA-256 policy_digest.
 */
export async function insertPolicySnapshot(sql, {
  snapshotId = `ps_${crypto.randomUUID()}`,
  projectId,
  ownerAuthId,
  policyRevision,
  flags,
  executionMode,
  createdAt = null,
}) {
  const strict = assertStrictPolicyFlags(flags);
  if (!EXECUTION_MODES.includes(executionMode)) {
    throw new Error(`Invalid executionMode: ${executionMode}`);
  }
  const policyDigest = computePolicyDigest({ policyRevision, executionMode, flags: strict });

  const row = await withRuntimeRoleTx(sql, ownerAuthId, async (tx) => {
    const [inserted] = await tx`
      INSERT INTO runtime_private.policy_snapshots (
        snapshot_id,
        project_id,
        owner_auth_id,
        policy_revision,
        policy_digest,
        candidate_engine_enabled,
        dark_launch,
        story_atom_two_step_enabled,
        callmesh_engine_enabled,
        agent_session_execution_enabled,
        candidate_preview_enabled,
        shadow_replay_enabled,
        candidate_emergency_stop,
        execution_mode,
        created_at
      ) VALUES (
        ${snapshotId},
        ${projectId},
        ${ownerAuthId}::uuid,
        ${policyRevision},
        ${policyDigest},
        ${strict.CANDIDATE_ENGINE_ENABLED},
        ${strict.DARK_LAUNCH},
        ${strict.STORY_ATOM_TWO_STEP_ENABLED},
        ${strict.CALLMESH_ENGINE_ENABLED},
        ${strict.AGENT_SESSION_EXECUTION_ENABLED},
        ${strict.CANDIDATE_PREVIEW_ENABLED},
        ${strict.SHADOW_REPLAY_ENABLED},
        ${strict.CANDIDATE_EMERGENCY_STOP},
        ${executionMode},
        COALESCE(${createdAt}::timestamptz, now())
      )
      RETURNING *
    `;
    return inserted;
  });

  return rowToPolicySnapshot(row);
}

/**
 * Fetches the latest policy snapshot for (projectId, ownerAuthId) from runtime_private.policy_snapshots
 * under role_runtime_app RLS enforcement.
 */
export async function fetchLatestPolicySnapshot(sql, { projectId, ownerAuthId }) {
  const readStartedAt = Date.now();
  const row = await withRuntimeRoleTx(sql, ownerAuthId, async (tx) => {
    const [latest] = await tx`
      SELECT *, EXTRACT(EPOCH FROM (now() - created_at)) * 1000 AS db_age_ms
      FROM runtime_private.policy_snapshots
      WHERE project_id = ${projectId}
        AND owner_auth_id = ${ownerAuthId}::uuid
      ORDER BY policy_revision DESC, created_at DESC
      LIMIT 1
    `;
    return latest ?? null;
  });

  if (!row) return null;
  const snapshot = rowToPolicySnapshot(row);
  // A new authoritative read renews only this process-local lease. Wire data cannot set it.
  successfulDatabaseReads.set(snapshot, readStartedAt);
  snapshot.dbAgeMs = row.db_age_ms !== undefined ? Number(row.db_age_ms) : null;
  return snapshot;
}
