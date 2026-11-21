import { createHash } from 'node:crypto';

/**
 * Canonicalizes a JSON-compatible value according to RFC 8785 (JCS).
 * - Object keys sorted lexicographically by UTF-16 code units.
 * - `-0` normalized to `0`; non-finite numbers and unsupported types throw.
 * - Object properties with `undefined` values are omitted.
 * @param {unknown} value
 * @returns {string}
 */
export function canonicalizeJcs(value) {
  if (value === null) return 'null';
  const type = typeof value;
  if (type === 'boolean') return value ? 'true' : 'false';
  if (type === 'string') return JSON.stringify(value);
  if (type === 'number') {
    if (!Number.isFinite(value)) {
      throw new TypeError(`RFC 8785 JCS rejects non-finite number: ${value}`);
    }
    return Object.is(value, -0) ? '0' : JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    const items = value.map((item) => {
      if (item === undefined) {
        throw new TypeError('RFC 8785 JCS rejects undefined inside arrays');
      }
      return canonicalizeJcs(item);
    });
    return `[${items.join(',')}]`;
  }
  if (type === 'object') {
    const keys = Object.keys(value)
      .filter((k) => value[k] !== undefined)
      .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
    const pairs = keys.map((k) => `${JSON.stringify(k)}:${canonicalizeJcs(value[k])}`);
    return `{${pairs.join(',')}}`;
  }
  throw new TypeError(`RFC 8785 JCS unsupported value type: ${type}`);
}

/**
 * Extracts the semantic command envelope fields hashed for request deduplication,
 * explicitly excluding transport, trace, span, observed route epoch, and retry timestamps.
 * @param {Record<string, unknown>} envelope
 * @returns {Record<string, unknown>}
 */
export function extractDigestEnvelope(envelope) {
  if (!envelope || typeof envelope !== 'object' || Array.isArray(envelope)) {
    throw new TypeError('Command envelope must be a non-null plain object');
  }
  const semantic = {
    operation: envelope.operation,
    contractVersion: envelope.contractVersion,
    payload: envelope.payload ?? {},
  };
  if (envelope.expectedRevision !== undefined) {
    semantic.expectedRevision = envelope.expectedRevision;
  }
  if (envelope.readSet !== undefined) {
    semantic.readSet = envelope.readSet;
  }
  if (envelope.limits !== undefined) {
    semantic.limits = envelope.limits;
  }
  return semantic;
}

/**
 * Computes the SHA-256 hex digest over RFC 8785 canonical JSON of
 * `{operation, contractVersion, payload, expectedRevision, readSet, limits}`.
 * @param {Record<string, unknown>} commandEnvelope
 * @returns {string}
 */
export function computeRequestDigest(commandEnvelope) {
  const canonical = canonicalizeJcs(extractDigestEnvelope(commandEnvelope));
  return createHash('sha256').update(canonical, 'utf8').digest('hex');
}

/**
 * Builds the canonical 4-tuple deduplication key.
 * @param {{ ownerNamespace: string, principalId: string, projectId: string, requestId: string }} tuple
 * @returns {string}
 */
export function buildDedupeKey({ ownerNamespace, principalId, projectId, requestId }) {
  for (const [k, v] of Object.entries({ ownerNamespace, principalId, projectId, requestId })) {
    if (typeof v !== 'string' || v.length === 0) {
      throw new TypeError(`Dedupe tuple field "${k}" must be a non-empty string`);
    }
  }
  return `${ownerNamespace}:${principalId}:${projectId}:${requestId}`;
}

/**
 * Evaluates idempotent replay vs. 409 idempotency_conflict against a stored receipt.
 * @param {{ requestDigestSha256: string, resultPayload: unknown }} existingReceipt
 * @param {Record<string, unknown>} commandEnvelope
 * @returns {{ status: 'replay', digest: string, receipt: unknown } | { status: 'conflict', httpStatus: 409, code: 'idempotency_conflict', expectedDigest: string, actualDigest: string }}
 */
export function evaluateIdempotency(existingReceipt, commandEnvelope) {
  const actualDigest = computeRequestDigest(commandEnvelope);
  if (existingReceipt.requestDigestSha256 === actualDigest) {
    return {
      status: 'replay',
      digest: actualDigest,
      receipt: existingReceipt.resultPayload,
    };
  }
  return {
    status: 'conflict',
    httpStatus: 409,
    code: 'idempotency_conflict',
    expectedDigest: existingReceipt.requestDigestSha256,
    actualDigest,
  };
}
