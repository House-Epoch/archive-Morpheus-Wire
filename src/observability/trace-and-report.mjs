import crypto from 'node:crypto';
import { validateContract } from '@morpheus/contracts';

const TRACEPARENT_RE = /^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$/;
const ZERO_TRACE_ID = '0'.repeat(32);
const ZERO_SPAN_ID = '0'.repeat(16);

const SENSITIVE_KEY_RE = /(secret|api[_-]?key|token|password|authorization|ciphertext|auth_tag|iv_b64|private_key|credential|master_key|bearer|cookie|signing_key)/i;
const SAFE_KEY_ALLOWLIST = new Set([
  'keyHintLast4',
  'key_hint_last4',
  'leaseToken',
  'lease_token',
  'approvalToken',
  'approval_token',
  'tokenCount',
  'token_count',
  'maxTokens',
  'max_tokens',
]);

const INLINE_SECRET_PATTERNS = [
  /\bsk-[A-Za-z0-9_-]{8,}\b/g,
  /\bhf_[A-Za-z0-9_-]{8,}\b/g,
  /\bBearer\s+[A-Za-z0-9._-]{8,}/gi,
  /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/g,
];

/**
 * Generates a non-zero 16-byte W3C Trace Context traceId (32 lowercase hex chars).
 */
export function generateTraceId() {
  let id = crypto.randomBytes(16).toString('hex');
  while (id === ZERO_TRACE_ID) {
    id = crypto.randomBytes(16).toString('hex');
  }
  return id;
}

/**
 * Generates a non-zero 8-byte W3C Trace Context spanId (16 lowercase hex chars).
 */
export function generateSpanId() {
  let id = crypto.randomBytes(8).toString('hex');
  while (id === ZERO_SPAN_ID) {
    id = crypto.randomBytes(8).toString('hex');
  }
  return id;
}

/**
 * Formats a W3C `traceparent` header (`00-<traceId>-<spanId>-<flags>`).
 */
export function formatTraceparent({ traceId, spanId, traceFlags = '01' }) {
  if (!/^[0-9a-f]{32}$/.test(traceId) || traceId === ZERO_TRACE_ID) {
    throw new Error('Invalid W3C traceId');
  }
  if (!/^[0-9a-f]{16}$/.test(spanId) || spanId === ZERO_SPAN_ID) {
    throw new Error('Invalid W3C spanId');
  }
  if (!/^[0-9a-f]{2}$/.test(traceFlags)) {
    throw new Error('Invalid W3C traceFlags');
  }
  return `00-${traceId}-${spanId}-${traceFlags}`;
}

/**
 * Parses a W3C `traceparent` header. Returns null if invalid or all-zeros.
 */
export function parseTraceparent(header) {
  if (typeof header !== 'string') return null;
  const match = TRACEPARENT_RE.exec(header.trim().toLowerCase());
  if (!match) return null;
  const [, version, traceId, spanId, traceFlags] = match;
  if (version === 'ff') return null;
  if (traceId === ZERO_TRACE_ID || spanId === ZERO_SPAN_ID) return null;
  return {
    version,
    traceId,
    spanId,
    traceFlags,
    sampled: (parseInt(traceFlags, 16) & 1) === 1,
  };
}

/**
 * Creates a root or child W3C OTel span context.
 */
export function createSpanContext({ traceparent = null, tracestate = null, traceFlags = '01' } = {}) {
  const parsed = traceparent ? parseTraceparent(traceparent) : null;
  const traceId = parsed ? parsed.traceId : generateTraceId();
  const parentSpanId = parsed ? parsed.spanId : null;
  const spanId = generateSpanId();
  const flags = parsed ? parsed.traceFlags : traceFlags;
  return Object.freeze({
    traceId,
    spanId,
    parentSpanId,
    traceFlags: flags,
    sampled: (parseInt(flags, 16) & 1) === 1,
    traceparent: formatTraceparent({ traceId, spanId, traceFlags: flags }),
    tracestate: typeof tracestate === 'string' && tracestate.trim().length > 0 ? tracestate.trim() : null,
  });
}

/**
 * Derives a child span preserving `traceId` and setting `parentSpanId` to the parent's `spanId`.
 */
export function createChildSpanContext(parentContextOrHeader, { tracestate = null } = {}) {
  if (typeof parentContextOrHeader === 'string') {
    return createSpanContext({ traceparent: parentContextOrHeader, tracestate });
  }
  if (parentContextOrHeader && typeof parentContextOrHeader === 'object' && parentContextOrHeader.traceId && parentContextOrHeader.spanId) {
    return createSpanContext({
      traceparent: formatTraceparent({
        traceId: parentContextOrHeader.traceId,
        spanId: parentContextOrHeader.spanId,
        traceFlags: parentContextOrHeader.traceFlags ?? '01',
      }),
      tracestate: tracestate ?? parentContextOrHeader.tracestate ?? null,
    });
  }
  return createSpanContext({ tracestate });
}

/**
 * Injects W3C trace headers into an outbound carrier header map.
 */
export function injectTraceHeaders(spanContext, headers = {}) {
  const out = { ...headers };
  out.traceparent = spanContext.traceparent;
  if (spanContext.tracestate) {
    out.tracestate = spanContext.tracestate;
  }
  return out;
}

/**
 * Extracts W3C trace context from incoming carrier headers (case-insensitive).
 */
export function extractTraceContext(headers = {}) {
  if (!headers || typeof headers !== 'object') return null;
  let traceparent = null;
  let tracestate = null;
  for (const [k, v] of Object.entries(headers)) {
    const lower = k.toLowerCase();
    if (lower === 'traceparent' && typeof v === 'string') traceparent = v;
    if (lower === 'tracestate' && typeof v === 'string') tracestate = v;
  }
  const parsed = parseTraceparent(traceparent);
  if (!parsed) return null;
  return { ...parsed, traceparent, tracestate };
}

/**
 * Redacts all secret/credential strings and sensitive key values recursively.
 */
export function redactSecretString(text) {
  if (typeof text !== 'string') return text;
  let sanitized = text;
  for (const pattern of INLINE_SECRET_PATTERNS) {
    sanitized = sanitized.replace(pattern, '[REDACTED_SECRET]');
  }
  return sanitized;
}

export function sanitizeTelemetryPayload(value, depth = 0) {
  if (depth > 16) return '[TRUNCATED_DEPTH]';
  if (value === null || value === undefined) return value;
  if (typeof value === 'string') return redactSecretString(value);
  if (typeof value === 'number' || typeof value === 'boolean') return value;
  if (value instanceof Date) return value.toISOString();
  if (Array.isArray(value)) {
    return value.map((item) => sanitizeTelemetryPayload(item, depth + 1));
  }
  if (typeof value === 'object') {
    const out = {};
    for (const [key, val] of Object.entries(value)) {
      // Public policy facts are booleans, never credentials. Do not exempt
      // strings/objects with the same key from normal secret redaction.
      if (key === 'expandsSpendAuthorization' && typeof val === 'boolean') {
        out[key] = val;
      } else if (!SAFE_KEY_ALLOWLIST.has(key) && SENSITIVE_KEY_RE.test(key)) {
        out[key] = '[REDACTED]';
      } else {
        out[key] = sanitizeTelemetryPayload(val, depth + 1);
      }
    }
    return out;
  }
  return String(value);
}

/**
 * Builds and validates a `runtime.handoff_event/1` wire event correlated with W3C OTel trace/span
 * and optional `domain_outbox` event ID. Redacts all BYO secrets.
 */
export function buildHandoffEvent({
  eventId = crypto.randomUUID(),
  projectId,
  runId,
  spanContext = createSpanContext(),
  eventType,
  payload = {},
  outboxEventId = null,
  occurredAt = new Date().toISOString(),
}) {
  const sanitizedPayload = sanitizeTelemetryPayload({
    ...payload,
    spanId: spanContext.spanId,
    parentSpanId: spanContext.parentSpanId ?? null,
    traceparent: spanContext.traceparent,
    ...(outboxEventId ? { outboxEventId } : {}),
  });

  const event = {
    contract: 'runtime.handoff_event/1',
    eventId,
    projectId,
    runId,
    traceId: spanContext.traceId,
    eventType,
    payload: sanitizedPayload,
    occurredAt,
  };

  const check = validateContract('runtime.handoff_event/1', event);
  if (!check.valid) {
    throw new Error(`Invalid runtime.handoff_event/1: ${JSON.stringify(check.errors)}`);
  }
  return event;
}

/**
 * Correlates durable `domain_outbox` records with collected `runtime.handoff_event/1` telemetry events.
 * Explicitly reports telemetry gaps without concluding an operation never executed.
 * Deduplicates duplicate collector deliveries and preserves causal order by `(aggregateRev, ownerEpoch)`.
 */
export function correlateOutboxEvents({ outboxEvents = [], telemetryEvents = [] }) {
  const dedupedTelemetry = [];
  const seenEventIds = new Set();
  let duplicateDeliveries = 0;

  for (const ev of telemetryEvents) {
    if (!ev || !ev.eventId) continue;
    if (seenEventIds.has(ev.eventId)) {
      duplicateDeliveries += 1;
      continue;
    }
    seenEventIds.add(ev.eventId);
    dedupedTelemetry.push(ev);
  }

  const telemetryByOutboxId = new Map();
  for (const ev of dedupedTelemetry) {
    const outboxRef = ev.payload?.outboxEventId ?? ev.eventId;
    if (!telemetryByOutboxId.has(outboxRef)) {
      telemetryByOutboxId.set(outboxRef, []);
    }
    telemetryByOutboxId.get(outboxRef).push(ev);
  }

  const sortedOutbox = [...outboxEvents].sort((a, b) => {
    const revA = Number(a.aggregate_rev ?? a.aggregateRev ?? 0);
    const revB = Number(b.aggregate_rev ?? b.aggregateRev ?? 0);
    if (revA !== revB) return revA - revB;
    const epA = Number(a.owner_epoch ?? a.ownerEpoch ?? 0);
    const epB = Number(b.owner_epoch ?? b.ownerEpoch ?? 0);
    return epA - epB;
  });

  const matchedOutboxIds = new Set();
  const correlated = [];
  const telemetryGaps = [];

  for (const row of sortedOutbox) {
    const outboxId = row.event_id ?? row.eventId;
    const matchedSpans = telemetryByOutboxId.get(outboxId) ?? [];
    if (matchedSpans.length === 0) {
      telemetryGaps.push({
        kind: 'missing_collector_span',
        outboxEventId: outboxId,
        projectId: row.project_id ?? row.projectId,
        aggregateId: row.aggregate_id ?? row.aggregateId,
        aggregateRev: Number(row.aggregate_rev ?? row.aggregateRev ?? 0),
        ownerEpoch: Number(row.owner_epoch ?? row.ownerEpoch ?? 0),
        note: 'Committed outbox record exists; absent collector span is a telemetry gap, not proof of non-execution.',
      });
    } else {
      matchedOutboxIds.add(outboxId);
    }

    correlated.push({
      outboxEventId: outboxId,
      aggregateId: row.aggregate_id ?? row.aggregateId,
      aggregateRev: Number(row.aggregate_rev ?? row.aggregateRev ?? 0),
      ownerEpoch: Number(row.owner_epoch ?? row.ownerEpoch ?? 0),
      payloadDigest: row.payload_digest ?? row.payloadDigest,
      deliveredAt: row.delivered_at ?? row.deliveredAt ?? null,
      telemetryStatus: matchedSpans.length > 0 ? 'correlated' : 'telemetry_gap',
      spans: matchedSpans,
    });
  }

  const orphanTelemetry = dedupedTelemetry.filter((ev) => {
    const ref = ev.payload?.outboxEventId ?? ev.eventId;
    return !sortedOutbox.some((row) => (row.event_id ?? row.eventId) === ref);
  });

  return {
    correlated,
    telemetryGaps,
    orphanTelemetry,
    duplicateDeliveries,
    outboxCount: sortedOutbox.length,
    dedupedTelemetryCount: dedupedTelemetry.length,
  };
}

/**
 * Builds a causal `runtime.failure_report/1` strictly separating directly observed
 * contract/boundary facts (`observedFacts`) from unverified `hypotheses`, redacting all secrets.
 */
export function buildFailureReport({
  reportId = `rep_${crypto.randomUUID()}`,
  stage,
  code,
  observedFacts = [],
  hypotheses = [],
  boundary = null,
  jsonPath = null,
  expected = undefined,
  observed = undefined,
  causeStatus = 'directly_observed_rejection',
  traceContext = null,
  reproduction = null,
  repair = null,
}) {
  const cleanObservedFacts = [];
  const cleanHypotheses = [];

  for (const item of observedFacts) {
    if (typeof item === 'string') {
      const trimmed = redactSecretString(item.trim());
      if (/^hypothesis\b/i.test(trimmed)) {
        cleanHypotheses.push(trimmed);
      } else if (trimmed.length > 0) {
        cleanObservedFacts.push(trimmed);
      }
    } else if (item && typeof item === 'object') {
      const text = redactSecretString(String(item.text ?? item.message ?? ''));
      if (item.kind === 'hypothesis' || item.verified === false) {
        if (text) cleanHypotheses.push(text);
      } else if (text) {
        cleanObservedFacts.push(text);
      }
    }
  }

  if (boundary || jsonPath || expected !== undefined || observed !== undefined) {
    const parts = [];
    if (boundary) parts.push(`boundary=${boundary}`);
    if (jsonPath) parts.push(`path=${jsonPath}`);
    if (expected !== undefined) parts.push(`expected=${JSON.stringify(sanitizeTelemetryPayload(expected))}`);
    if (observed !== undefined) parts.push(`observed=${JSON.stringify(sanitizeTelemetryPayload(observed))}`);
    cleanObservedFacts.unshift(`Observed fault (${parts.join(', ')})`);
  }

  if (traceContext?.traceId) {
    cleanObservedFacts.push(`Trace correlation: traceId=${traceContext.traceId}, spanId=${traceContext.spanId ?? 'none'}`);
  }

  for (const h of hypotheses) {
    const text = typeof h === 'string' ? redactSecretString(h.trim()) : redactSecretString(String(h?.text ?? ''));
    if (text.length > 0) {
      cleanHypotheses.push(/^hypothesis/i.test(text) ? text : `Hypothesis: ${text}`);
    }
  }

  const wireReport = {
    contract: 'runtime.failure_report/1',
    reportId,
    stage,
    code,
    observedFacts: cleanObservedFacts,
    hypotheses: cleanHypotheses,
  };

  const check = validateContract('runtime.failure_report/1', wireReport);
  if (!check.valid) {
    throw new Error(`Invalid runtime.failure_report/1: ${JSON.stringify(check.errors)}`);
  }

  return {
    wireReport,
    detail: sanitizeTelemetryPayload({
      reportId,
      stage,
      code,
      causeStatus,
      firstFailingBoundary: boundary,
      jsonPath,
      expected,
      observed,
      traceContext,
      reproduction,
      repair,
      observedFacts: cleanObservedFacts,
      hypotheses: cleanHypotheses,
    }),
  };
}

async function withRuntimeRoleTx(sql, ownerAuthId, fn) {
  return sql.begin(async (tx) => {
    await tx.unsafe('SET LOCAL ROLE role_runtime_app');
    const claimsJson = JSON.stringify({ sub: ownerAuthId, role: 'authenticated' });
    await tx`SELECT set_config('request.jwt.claims', ${claimsJson}, true)`;
    return fn(tx);
  });
}

/**
 * Persists a sanitized handoff trace row into `runtime_private.handoff_traces` under RLS.
 */
export async function recordHandoffTrace(sql, {
  traceId,
  handoffId,
  projectId,
  ownerAuthId,
  eventType,
  detail = {},
}) {
  const sanitizedDetail = sanitizeTelemetryPayload(detail);
  return withRuntimeRoleTx(sql, ownerAuthId, async (tx) => {
    const [row] = await tx`
      INSERT INTO runtime_private.handoff_traces (
        trace_id, handoff_id, project_id, owner_auth_id, event_type, detail
      ) VALUES (
        ${traceId},
        ${handoffId},
        ${projectId},
        ${ownerAuthId}::uuid,
        ${eventType},
        ${tx.json(sanitizedDetail)}
      )
      RETURNING *
    `;
    return row;
  });
}

/**
 * Upserts a consumer outbox delivery cursor in `runtime_private.outbox_delivery_cursors`.
 */
export async function upsertOutboxDeliveryCursor(sql, {
  consumerName,
  producerDomain,
  ownerAuthId,
  projectId,
  lastEventId,
  lastDeliveredAt = new Date().toISOString(),
}) {
  if(!projectId||projectId==='__legacy_unscoped__')throw new Error('Explicit owned project is required for delivery cursor');
  return withRuntimeRoleTx(sql, ownerAuthId, async (tx) => {
    const [row] = await tx`
      INSERT INTO runtime_private.outbox_delivery_cursors (
        consumer_name, producer_domain, owner_auth_id, project_id, last_event_id, last_delivered_at, updated_at
      ) VALUES (
        ${consumerName},
        ${producerDomain},
        ${ownerAuthId}::uuid,
        ${projectId},
        ${lastEventId}::uuid,
        ${lastDeliveredAt}::timestamptz,
        now()
      )
      ON CONFLICT (owner_auth_id, project_id, consumer_name, producer_domain) DO UPDATE SET
        last_event_id     = EXCLUDED.last_event_id,
        last_delivered_at = EXCLUDED.last_delivered_at,
        updated_at        = now()
      RETURNING *
    `;
    return row;
  });
}
