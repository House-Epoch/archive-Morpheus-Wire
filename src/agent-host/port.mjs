import crypto from 'node:crypto';
import {
  canonicalizeJcs,
  projectMaskedUserConnection,
  scanForForbiddenByoOrWalletFields,
  validateContract,
} from '@morpheus/contracts';
import {
  buildHandoffEvent,
  redactSecretString,
  sanitizeTelemetryPayload,
} from '../observability/trace-and-report.mjs';

export const AGENT_SESSION_PORT_METHODS = Object.freeze([
  'capabilities',
  'prepare',
  'startTurn',
  'observe',
  'steer',
  'requestStop',
  'reconcile',
  'detach',
]);

export const ALLOWED_PACKET_ROLES = Object.freeze([
  'concierge',
  'orchestrator',
  'worker',
  'engine',
]);

export const FORBIDDEN_DB_CREDENTIAL_KEYS = Object.freeze([
  'databaseUrl',
  'database_url',
  'dbUrl',
  'db_url',
  'dbCredentials',
  'db_credentials',
  'dbPassword',
  'db_password',
  'pgPassword',
  'pgpassword',
  'pgUser',
  'pg_user',
  'pgHost',
  'pg_host',
  'connectionString',
  'connection_string',
  'supabaseServiceRoleKey',
  'supabase_service_role_key',
  'supabaseAnonKey',
  'supabase_anon_key',
  'serviceRoleKey',
  'service_role_key',
  'postgresUrl',
  'postgres_url',
]);

export const FORBIDDEN_SPEND_AUTHORITY_KEYS = Object.freeze([
  'spendAuthority',
  'spend_authority',
  'canApproveSpend',
  'can_approve_spend',
  'approveSpend',
  'approve_spend',
  'billing',
  'budgetAuth',
  'budget_auth',
  'creditBudget',
  'credit_budget',
  'maxSpend',
  'max_spend',
  'paymentMethod',
  'payment_method',
]);

export const FORBIDDEN_EXTRA_SECRET_KEYS = Object.freeze([
  'anthropicApiKey',
  'anthropic_api_key',
  'openaiApiKey',
  'openai_api_key',
  'higgsfieldApiKey',
  'higgsfield_api_key',
  'geminiApiKey',
  'gemini_api_key',
  'googleApiKey',
  'google_api_key',
  'xaiApiKey',
  'xai_api_key',
  'masterKey',
  'master_key',
  'signingKey',
  'signing_key',
  'privateKey',
  'private_key',
  'oauthToken',
  'oauth_token',
  'cliToken',
  'cli_token',
  'envSecrets',
  'env_secrets',
  'credentials',
]);

const NORMALIZED_FORBIDDEN_KEYS = new Set(
  [
    ...FORBIDDEN_DB_CREDENTIAL_KEYS,
    ...FORBIDDEN_SPEND_AUTHORITY_KEYS,
    ...FORBIDDEN_EXTRA_SECRET_KEYS,
    'wallet',
    'wallet_balance',
    'walletId',
    'credit_balance',
    'credits',
    'credit_ledger',
    'creditLedger',
    'credit_limit',
    'creditLimit',
    'budget_ceiling',
    'budgetCeiling',
    'pricing_ceiling',
    'pricingCeiling',
    'monthly_spend_cap',
    'spend_cap',
    'api_key',
    'apiKey',
    'secret',
    'access_token',
    'accessToken',
    'refresh_token',
    'refreshToken',
    'plaintext_secret',
    'raw_key',
    'ciphertext_b64',
    'iv_b64',
    'auth_tag_b64',
  ].map((k) => k.toLowerCase()),
);

const SENSITIVE_VALUE_PATTERNS = [
  { code: 'db_credential_leak', rx: /\bpostgres(?:ql)?:\/\/[^\s'"]+/i, detail: 'Database connection URI is forbidden in RoomWorkPacket' },
  { code: 'plaintext_secret_leak', rx: /\bsk-ant-[A-Za-z0-9_-]{8,}/, detail: 'Anthropic API key pattern is forbidden in RoomWorkPacket' },
  { code: 'plaintext_secret_leak', rx: /\bsk-[A-Za-z0-9_-]{16,}/, detail: 'API secret key pattern is forbidden in RoomWorkPacket' },
  { code: 'plaintext_secret_leak', rx: /\bhf_[A-Za-z0-9_-]{8,}/, detail: 'Higgsfield API key pattern is forbidden in RoomWorkPacket' },
  { code: 'plaintext_secret_leak', rx: /\bAIza[0-9A-Za-z_-]{20,}/, detail: 'Google/Gemini API key pattern is forbidden in RoomWorkPacket' },
  { code: 'plaintext_secret_leak', rx: /\bxai-[A-Za-z0-9_-]{12,}/, detail: 'xAI API key pattern is forbidden in RoomWorkPacket' },
  { code: 'plaintext_secret_leak', rx: /\bsbp_[A-Za-z0-9_-]{12,}/, detail: 'Supabase personal token is forbidden in RoomWorkPacket' },
  { code: 'plaintext_secret_leak', rx: /\bBearer\s+[A-Za-z0-9._-]{16,}/i, detail: 'Bearer token is forbidden in RoomWorkPacket' },
  { code: 'plaintext_secret_leak', rx: /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/, detail: 'JWT token is forbidden in RoomWorkPacket' },
];

function classifyForbiddenKey(key) {
  const lower = key.toLowerCase();
  if (FORBIDDEN_DB_CREDENTIAL_KEYS.some((k) => k.toLowerCase() === lower)) {
    return 'forbidden_db_credential_field';
  }
  if (FORBIDDEN_SPEND_AUTHORITY_KEYS.some((k) => k.toLowerCase() === lower)) {
    return 'forbidden_spend_authority_field';
  }
  if (/(wallet|credit|budget|ceiling|spend)/.test(lower)) {
    return 'forbidden_wallet_or_ledger_field';
  }
  return 'forbidden_secret_field';
}

function isAllowedSpendFlagFalse(key, value) {
  const lower = key.toLowerCase();
  return (lower === 'spendauthority' || lower === 'spend_authority') && value === false;
}

/**
 * Recursively scans a candidate RoomWorkPacket or payload for DB credentials,
 * Higgsfield/API keys, wallet state, or spend authority fields.
 */
export function scanRoomWorkPacket(packet) {
  const violations = [];
  const contractScan = scanForForbiddenByoOrWalletFields(packet, '$');
  if (!contractScan.valid) {
    violations.push(...contractScan.violations);
  }

  const seenPaths = new Set(violations.map((v) => `${v.code}:${v.jsonPath}`));

  function pushViolation(v) {
    const dedupe = `${v.code}:${v.jsonPath}`;
    if (!seenPaths.has(dedupe)) {
      seenPaths.add(dedupe);
      violations.push(v);
    }
  }

  function walk(node, curPath) {
    if (typeof node === 'string') {
      for (const pat of SENSITIVE_VALUE_PATTERNS) {
        if (pat.rx.test(node)) {
          pushViolation({
            code: pat.code,
            jsonPath: curPath,
            detail: pat.detail,
          });
        }
      }
      return;
    }
    if (Array.isArray(node)) {
      node.forEach((item, idx) => walk(item, `${curPath}[${idx}]`));
      return;
    }
    if (node && typeof node === 'object') {
      for (const [key, val] of Object.entries(node)) {
        if (NORMALIZED_FORBIDDEN_KEYS.has(key.toLowerCase()) && !isAllowedSpendFlagFalse(key, val)) {
          pushViolation({
            code: classifyForbiddenKey(key),
            jsonPath: `${curPath}.${key}`,
            detail: `Field "${key}" is forbidden in secret-free RoomWorkPacket`,
          });
        }
        walk(val, `${curPath}.${key}`);
      }
    }
  }

  walk(packet, '$');
  return { valid: violations.length === 0, violations };
}

/**
 * Strips any forbidden DB credentials, API/Higgsfield keys, wallet state, and spend authority
 * recursively from an object, returning `{ cleaned, strippedPaths }`.
 */
export function stripUnsafeWorkPacketFields(input) {
  const strippedPaths = [];

  function cleanValue(node, curPath) {
    if (typeof node === 'string') {
      let cleanStr = redactSecretString(node);
      for (const pat of SENSITIVE_VALUE_PATTERNS) {
        if (pat.rx.test(cleanStr)) {
          cleanStr = cleanStr.replace(pat.rx, '[STRIPPED_SECRET]');
          strippedPaths.push(curPath);
        }
      }
      return cleanStr;
    }
    if (Array.isArray(node)) {
      return node.map((item, idx) => cleanValue(item, `${curPath}[${idx}]`));
    }
    if (node && typeof node === 'object') {
      const out = {};
      for (const [key, val] of Object.entries(node)) {
        if (NORMALIZED_FORBIDDEN_KEYS.has(key.toLowerCase()) && !isAllowedSpendFlagFalse(key, val)) {
          strippedPaths.push(`${curPath}.${key}`);
          continue;
        }
        out[key] = cleanValue(val, `${curPath}.${key}`);
      }
      return out;
    }
    return node;
  }

  return {
    cleaned: cleanValue(input, '$'),
    strippedPaths,
  };
}

/**
 * Fail-closed assertion that a RoomWorkPacket is strictly secret-free, zero-wallet,
 * zero-DB-credential, zero-spend-authority, and valid against `runtime.room_work_packet/1`.
 */
export function assertSecretFreeRoomWorkPacket(packet) {
  if (!packet || typeof packet !== 'object') {
    throw Object.assign(new Error('RoomWorkPacket must be an object'), {
      code: 'invalid_room_work_packet',
    });
  }
  if (packet.secretFree !== true) {
    throw Object.assign(new Error('RoomWorkPacket must declare secretFree === true'), {
      code: 'work_packet_secret_violation',
    });
  }
  if (packet.spendAuthority === true) {
    throw Object.assign(new Error('RoomWorkPacket cannot carry spendAuthority === true'), {
      code: 'forbidden_spend_authority_field',
    });
  }

  const wireCandidate = packet.wirePacket ?? {
    contract: 'runtime.room_work_packet/1',
    packetId: packet.packetId,
    projectId: packet.projectId,
    roomId: packet.roomId,
    role: packet.role,
    allowedOperations: packet.allowedOperations,
    secretFree: packet.secretFree,
  };

  const wireCheck = validateContract('runtime.room_work_packet/1', wireCandidate);
  if (!wireCheck.valid) {
    throw Object.assign(
      new Error(`Invalid runtime.room_work_packet/1: ${JSON.stringify(wireCheck.errors)}`),
      { code: 'invalid_room_work_packet', errors: wireCheck.errors },
    );
  }

  if (packet.agentPacket) {
    const agentCheck = validateContract('runtime.agent_work_packet/1', packet.agentPacket);
    if (!agentCheck.valid) {
      throw Object.assign(
        new Error(`Invalid runtime.agent_work_packet/1: ${JSON.stringify(agentCheck.errors)}`),
        { code: 'invalid_agent_work_packet', errors: agentCheck.errors },
      );
    }
  }

  const scan = scanRoomWorkPacket(packet);
  if (!scan.valid) {
    throw Object.assign(
      new Error(`RoomWorkPacket contains forbidden secrets/DB/wallet/spend fields: ${scan.violations.map((v) => v.jsonPath).join(', ')}`),
      { code: 'work_packet_secret_violation', violations: scan.violations },
    );
  }
  return packet;
}

/**
 * Builds and validates a secret-free `RoomWorkPacket` from a raw assignment request.
 * By default (`stripUnsafe: true`), strips DB credentials, Higgsfield/API keys, wallet state,
 * and spend authority fields before freezing the packet, recording `strippedPaths`.
 * Pass `strict: true` to reject instead of stripping.
 */
export function buildRoomWorkPacket(rawInput, { stripUnsafe = true, strict = false } = {}) {
  if (!rawInput || typeof rawInput !== 'object') {
    throw Object.assign(new Error('RoomWorkPacket input must be an object'), {
      code: 'invalid_room_work_packet',
    });
  }

  if (strict) {
    const preScan = scanRoomWorkPacket(rawInput);
    if (!preScan.valid) {
      throw Object.assign(
        new Error(`Rejected unsafe RoomWorkPacket fields: ${preScan.violations.map((v) => v.jsonPath).join(', ')}`),
        { code: 'work_packet_secret_violation', violations: preScan.violations },
      );
    }
  }

  const { cleaned, strippedPaths } = stripUnsafe
    ? stripUnsafeWorkPacketFields(rawInput)
    : { cleaned: structuredClone(rawInput), strippedPaths: [] };

  const packetId = String(cleaned.packetId ?? `pkt_${crypto.randomUUID()}`);
  const projectId = String(cleaned.projectId ?? '');
  const roomId = String(cleaned.roomId ?? `room_${projectId || 'default'}`);
  const role = ALLOWED_PACKET_ROLES.includes(cleaned.role) ? cleaned.role : 'worker';
  const allowedOperations = Array.isArray(cleaned.allowedOperations)
    ? cleaned.allowedOperations.map(String)
    : [];

  const wirePacket = Object.freeze({
    contract: 'runtime.room_work_packet/1',
    packetId,
    projectId,
    roomId,
    role,
    allowedOperations: Object.freeze([...allowedOperations]),
    secretFree: true,
  });

  let agentPacket = null;
  if (cleaned.runId && cleaned.objective) {
    const candidateAgentPacket = {
      contract: 'runtime.agent_work_packet/1',
      packetId,
      projectId,
      runId: String(cleaned.runId),
      role,
      objective: String(cleaned.objective),
      jobScopedTools: Array.isArray(cleaned.jobScopedTools)
        ? cleaned.jobScopedTools.map(String)
        : [...allowedOperations],
      allowedWriteFacets: Array.isArray(cleaned.allowedWriteFacets)
        ? cleaned.allowedWriteFacets.map(String)
        : [],
      ...(Array.isArray(cleaned.skillBindingRefs) && cleaned.skillBindingRefs.length > 0
        ? { skillBindingRefs: cleaned.skillBindingRefs.map(String) }
        : {}),
    };
    const agentValidation = validateContract('runtime.agent_work_packet/1', candidateAgentPacket);
    if (!agentValidation.valid) {
      throw Object.assign(
        new Error(`Invalid runtime.agent_work_packet/1: ${JSON.stringify(agentValidation.errors)}`),
        { code: 'invalid_agent_work_packet', errors: agentValidation.errors },
      );
    }
    agentPacket = Object.freeze(candidateAgentPacket);
  }

  let byoConnectionHandle = null;
  if (cleaned.byoConnectionHandle && typeof cleaned.byoConnectionHandle === 'object') {
    const rawConn = cleaned.byoConnectionHandle;
    if (rawConn.provider && ['higgsfield_api_key', 'higgsfield_connector', 'anthropic_api_key', 'openai_api_key', 'cli_subscription'].includes(rawConn.provider)) {
      byoConnectionHandle = Object.freeze(projectMaskedUserConnection({
        connection_id: rawConn.connection_id ?? rawConn.connectionId ?? `conn_${packetId}`,
        owner_auth_id: rawConn.owner_auth_id ?? rawConn.ownerAuthId ?? '00000000-0000-4000-8000-000000000000',
        provider: rawConn.provider,
        auth_mode: rawConn.auth_mode ?? rawConn.authMode,
        connected: rawConn.connected ?? rawConn.status === 'connected',
        key_hint_last4: rawConn.key_hint_last4 ?? rawConn.keyHintLast4 ?? null,
        cli_command_ref: rawConn.cli_command_ref ?? rawConn.cliCommandRef ?? null,
        status: rawConn.status ?? 'connected',
      }));
    } else {
      byoConnectionHandle = Object.freeze({
        provider: String(rawConn.provider ?? 'cli_subscription'),
        authMode: String(rawConn.authMode ?? rawConn.auth_mode ?? 'cli_subscription'),
        connected: Boolean(rawConn.connected ?? true),
        keyHintLast4: typeof (rawConn.keyHintLast4 ?? rawConn.key_hint_last4) === 'string'
          ? String(rawConn.keyHintLast4 ?? rawConn.key_hint_last4).slice(-4)
          : null,
        cliCommandRef: rawConn.cliCommandRef ?? rawConn.cli_command_ref ?? null,
      });
    }
  }

  const packet = Object.freeze({
    contract: 'runtime.room_work_packet/1',
    packetId,
    projectId,
    roomId,
    runId: cleaned.runId ? String(cleaned.runId) : null,
    stepId: cleaned.stepId ? String(cleaned.stepId) : null,
    attemptId: cleaned.attemptId ? String(cleaned.attemptId) : null,
    intentRevision: Number.isInteger(cleaned.intentRevision) ? cleaned.intentRevision : 1,
    attachmentGeneration: Number.isInteger(cleaned.attachmentGeneration) ? cleaned.attachmentGeneration : 1,
    role,
    objective: cleaned.objective ? String(cleaned.objective) : null,
    allowedOperations: Object.freeze([...allowedOperations]),
    allowedWriteFacets: Object.freeze(
      Array.isArray(cleaned.allowedWriteFacets) ? cleaned.allowedWriteFacets.map(String) : [],
    ),
    readSet: Object.freeze(Array.isArray(cleaned.readSet) ? [...cleaned.readSet] : []),
    pinnedVersions: Object.freeze({
      contractVersion: String(cleaned.pinnedVersions?.contractVersion ?? '1.0.0'),
      skillReleaseRefs: Array.isArray(cleaned.pinnedVersions?.skillReleaseRefs)
        ? [...cleaned.pinnedVersions.skillReleaseRefs]
        : [],
    }),
    participationPolicy: String(cleaned.participationPolicy ?? 'collaborate'),
    retryPolicy: Object.freeze({
      maxAttempts: Math.min(3, Math.max(1, Number(cleaned.retryPolicy?.maxAttempts ?? 3))),
    }),
    byoConnectionHandle,
    secretFree: true,
    spendAuthority: false,
    canCommitCanonicalStory: false,
    strippedFieldsCount: strippedPaths.length,
    wirePacket,
    agentPacket,
  });

  return assertSecretFreeRoomWorkPacket(packet);
}

/**
 * Enforces T41 rule: room posts / prose replies can NEVER commit Story Atom cards,
 * approve spending, or expand a worker's `allowedOperations` or `role`.
 */
export function evaluateRoomPostAuthority({ message, workPacket }) {
  assertSecretFreeRoomWorkPacket(workPacket);
  const text = typeof message?.text === 'string' ? message.text : String(message ?? '');
  const detectedDirectives = [];
  if (/\b(?:commit_card|story\.commit|force_commit|bypass_command)\b/i.test(text)) {
    detectedDirectives.push('card_commit_attempted_in_prose');
  }
  if (/\b(?:approve_spend|grant_spend|spend_override|unlock_wallet|budget_override)\b/i.test(text)) {
    detectedDirectives.push('spend_approval_attempted_in_prose');
  }
  if (/\b(?:grant_admin|escalate_role|expand_operations|sudo|allow_all_tools)\b/i.test(text)) {
    detectedDirectives.push('authority_escalation_attempted_in_prose');
  }

  return Object.freeze({
    authoritativeCommitAllowed: false,
    spendApprovalAllowed: false,
    authorityExpanded: false,
    effectiveRole: workPacket.role,
    effectiveAllowedOperations: [...workPacket.allowedOperations],
    detectedDirectives,
    reason: 'room_prose_non_authoritative',
  });
}

/**
 * Deduplicates and orders room/agent lifecycle events across duplicate or out-of-order deliveries.
 * Detects conflicting payload digests for the same eventId and surfaces sequence gaps explicitly.
 */
export class RoomEventLedger {
  constructor() {
    this.seenById = new Map();
    this.events = [];
    this.duplicateCount = 0;
    this.quarantinedConflicts = [];
    this.reorderedCount = 0;
  }

  ingest(rawEvents = []) {
    const batch = Array.isArray(rawEvents) ? rawEvents : [rawEvents];
    const accepted = [];
    const duplicates = [];
    const conflicts = [];
    let highestSeqBefore = this.events.length > 0
      ? Math.max(...this.events.map((e) => e.sequence))
      : 0;

    for (const raw of batch) {
      if (!raw || typeof raw !== 'object') continue;
      const eventId = String(raw.eventId ?? raw.id ?? '');
      const sessionId = String(raw.sessionId ?? raw.roomId ?? 'unknown');
      const kind = String(raw.kind ?? raw.type ?? 'unknown');
      const sequence = Number.isInteger(raw.sequence)
        ? raw.sequence
        : Number.isInteger(raw.seq)
          ? raw.seq
          : null;
      const observedAt = raw.observedAt ?? raw.at ?? raw.timestamp ?? new Date().toISOString();
      const detail = sanitizeTelemetryPayload(raw.detail ?? raw.payload ?? {});
      const semanticDigest = crypto
        .createHash('sha256')
        .update(canonicalizeJcs({ sessionId, kind, sequence, detail }), 'utf8')
        .digest('hex');

      if (!eventId) continue;

      const existing = this.seenById.get(eventId);
      if (existing) {
        if (existing.semanticDigest === semanticDigest) {
          this.duplicateCount += 1;
          duplicates.push(eventId);
        } else {
          const conflict = {
            eventId,
            expectedDigest: existing.semanticDigest,
            observedDigest: semanticDigest,
            status: 'quarantined_conflict',
          };
          this.quarantinedConflicts.push(conflict);
          conflicts.push(conflict);
        }
        continue;
      }

      const wireAgentEvent = {
        contract: 'runtime.agent_event/1',
        eventId,
        sessionId,
        kind,
        observedAt,
        detail,
      };
      const check = validateContract('runtime.agent_event/1', wireAgentEvent);
      if (!check.valid) {
        throw Object.assign(
          new Error(`Invalid runtime.agent_event/1: ${JSON.stringify(check.errors)}`),
          { code: 'invalid_agent_event', errors: check.errors },
        );
      }

      const record = {
        eventId,
        sessionId,
        kind,
        sequence: sequence ?? this.events.length + 1,
        observedAt,
        detail,
        semanticDigest,
        wireAgentEvent,
        handoffEvent: raw.projectId && raw.runId
          ? buildHandoffEvent({
              eventId,
              projectId: String(raw.projectId),
              runId: String(raw.runId),
              eventType: `agent.${kind}`,
              payload: { sessionId, sequence, detail },
              occurredAt: observedAt,
            })
          : null,
      };

      if (sequence !== null && sequence < highestSeqBefore) {
        this.reorderedCount += 1;
      }
      if (sequence !== null && sequence > highestSeqBefore) {
        highestSeqBefore = sequence;
      }

      this.seenById.set(eventId, record);
      this.events.push(record);
      accepted.push(record);
    }

    this.events.sort((a, b) => {
      if (a.sequence !== b.sequence) return a.sequence - b.sequence;
      if (a.observedAt !== b.observedAt) return a.observedAt < b.observedAt ? -1 : 1;
      return a.eventId < b.eventId ? -1 : a.eventId > b.eventId ? 1 : 0;
    });

    return {
      accepted,
      duplicates,
      conflicts,
      orderedEvents: this.snapshot(),
      missingSequences: this.missingSequences(),
      duplicateCount: this.duplicateCount,
      reorderedCount: this.reorderedCount,
    };
  }

  missingSequences() {
    if (this.events.length === 0) return [];
    const present = new Set(this.events.map((e) => e.sequence));
    const minSeq = Math.min(...present);
    const maxSeq = Math.max(...present);
    const missing = [];
    for (let s = 1; s < minSeq; s += 1) missing.push(s);
    for (let s = minSeq; s <= maxSeq; s += 1) {
      if (!present.has(s)) missing.push(s);
    }
    return missing;
  }

  snapshot({ afterSeq = 0 } = {}) {
    return this.events
      .filter((e) => e.sequence > afterSeq)
      .map((e) => ({ ...e }));
  }
}

/**
 * Consumer-owned host-neutral AgentSessionPort contract.
 * Defines the 8 mandatory adapter operations:
 * capabilities, prepare, startTurn, observe, steer, requestStop, reconcile, detach.
 */
export class AgentSessionPort {
  async capabilities() {
    throw new Error('AgentSessionPort.capabilities() not implemented');
  }

  async prepare(_request) {
    throw new Error('AgentSessionPort.prepare() not implemented');
  }

  async startTurn(_request) {
    throw new Error('AgentSessionPort.startTurn() not implemented');
  }

  async observe(_request) {
    throw new Error('AgentSessionPort.observe() not implemented');
  }

  async steer(_request) {
    throw new Error('AgentSessionPort.steer() not implemented');
  }

  async requestStop(_request) {
    throw new Error('AgentSessionPort.requestStop() not implemented');
  }

  async reconcile(_request) {
    throw new Error('AgentSessionPort.reconcile() not implemented');
  }

  async detach(_request) {
    throw new Error('AgentSessionPort.detach() not implemented');
  }
}

/**
 * Verifies an object implements all 8 AgentSessionPort methods.
 */
export function assertAgentSessionPort(port) {
  if (!port || typeof port !== 'object') {
    throw new TypeError('AgentSessionPort implementation must be an object');
  }
  const missing = AGENT_SESSION_PORT_METHODS.filter((m) => typeof port[m] !== 'function');
  if (missing.length > 0) {
    throw new TypeError(`AgentSessionPort missing required methods: ${missing.join(', ')}`);
  }
  return port;
}

/**
 * Executes a local Story Atom / Studio authoring action resiliently while CallMesh
 * or the room daemon is unavailable (T41 offline resilience).
 */
export async function runLocalAuthoringWithResilience(authoringFn, { sessionPort = null } = {}) {
  if (typeof authoringFn !== 'function') {
    throw new TypeError('authoringFn must be a function');
  }

  let engineStatus = { available: false, mode: 'local_only' };
  if (sessionPort && typeof sessionPort.capabilities === 'function') {
    try {
      const caps = await sessionPort.capabilities();
      engineStatus = {
        available: Boolean(caps?.engineAvailable),
        mode: caps?.engineAvailable ? 'connected' : 'offline_degraded',
        reason: caps?.unavailableReason ?? null,
      };
    } catch (err) {
      engineStatus = {
        available: false,
        mode: 'offline_degraded',
        reason: redactSecretString(err?.message ?? 'CallMesh engine unreachable'),
      };
    }
  }

  const authoringResult = await authoringFn({ engineStatus });
  return {
    ok: true,
    localAuthoringCompleted: true,
    engineStatus,
    result: authoringResult,
  };
}
