"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.OwnerProofError = exports.OWNER_PROOF_VERSION = void 0;
exports.isVerifiedOwnerProof = isVerifiedOwnerProof;
exports.canonicalOwnerJson = canonicalOwnerJson;
exports.verifyOwnerProof = verifyOwnerProof;
const node_crypto_1 = require("node:crypto");
const node_util_1 = require("node:util");
exports.OWNER_PROOF_VERSION = 'opstead.owner-proof/1';
const MAX_TTL_SECONDS = 300;
const FUTURE_SKEW_SECONDS = 30;
const MAX_PAYLOAD_BYTES = 32 * 1024;
const verifiedProofs = new WeakSet();
function isVerifiedOwnerProof(value) { return !!value && typeof value === 'object' && verifiedProofs.has(value); }
class OwnerProofError extends Error {
    code;
    constructor(code, message) {
        super(message);
        this.code = code;
        this.name = 'OwnerProofError';
    }
}
exports.OwnerProofError = OwnerProofError;
function fail(code, message) {
    throw new OwnerProofError(code, message);
}
/** The shared JSON subset is deliberately limited to null, booleans, strings, safe integers, arrays and plain objects. */
function normalizeJson(value, at = 'value', depth = 0) {
    if (depth > 48)
        fail('invalid_payload', `${at} is nested too deeply`);
    if (value === null || typeof value === 'boolean' || typeof value === 'string')
        return value;
    if (typeof value === 'number') {
        if (!Number.isSafeInteger(value))
            fail('invalid_payload', `${at} must use safe integer numbers`);
        return value;
    }
    if (Array.isArray(value))
        return value.map((item, index) => normalizeJson(item, `${at}[${index}]`, depth + 1));
    if (typeof value === 'object') {
        const proto = Object.getPrototypeOf(value);
        if (proto !== Object.prototype && proto !== null)
            fail('invalid_payload', `${at} must be a plain JSON object`);
        const source = value;
        const out = Object.create(null);
        for (const key of Object.keys(source).sort()) {
            if (source[key] === undefined)
                fail('invalid_payload', `${at}.${key} is undefined`);
            out[key] = normalizeJson(source[key], `${at}.${key}`, depth + 1);
        }
        return out;
    }
    return fail('invalid_payload', `${at} is not a JSON value`);
}
function canonicalOwnerJson(value) {
    return JSON.stringify(normalizeJson(value));
}
function isRecord(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value);
}
function nonEmpty(value, field) {
    if (typeof value !== 'string' || value.trim().length === 0)
        fail('invalid_payload', `${field} must be a non-empty string`);
    return value;
}
function decodeBase64Url(value, field) {
    if (typeof value !== 'string' || !/^[A-Za-z0-9_-]+$/.test(value))
        fail('invalid_encoding', `${field} is not unpadded base64url`);
    const decoded = Buffer.from(value, 'base64url');
    if (decoded.toString('base64url') !== value)
        fail('invalid_encoding', `${field} is not canonical base64url`);
    return decoded;
}
function scopeIsValid(value) {
    return isRecord(value) && Object.keys(value).length > 0 && Object.entries(value).every(([k, v]) => k.length > 0 && typeof v === 'string' && v.length > 0);
}
function verifyKey(value) {
    let key;
    try {
        key = value instanceof node_crypto_1.KeyObject ? value : (0, node_crypto_1.createPublicKey)(typeof value === 'string' ? value : Buffer.from(value));
    }
    catch {
        return fail('unknown_key', 'configured public key is not a valid public key');
    }
    if (key.type !== 'public' || key.asymmetricKeyType !== 'ed25519')
        fail('unknown_key', 'owner proof key must be an Ed25519 public key');
    return key;
}
/** Verify a signed owner envelope against trusted route scope/action/body facts.
 *
 * This validates proof; the kernel still binds operationKey and replay identity
 * in its existing operation transaction. No nonce store is created here.
 */
function verifyOwnerProof(envelope, options) {
    if (!isRecord(envelope) || typeof envelope.version !== 'string' || typeof envelope.keyId !== 'string'
        || typeof envelope.payload !== 'string' || typeof envelope.signature !== 'string') {
        return fail('invalid_envelope', 'owner proof envelope has an invalid shape');
    }
    if (envelope.version !== exports.OWNER_PROOF_VERSION)
        return fail('unsupported_version', 'owner proof version is unsupported');
    const publicKey = options.publicKeys[envelope.keyId];
    if (!publicKey)
        return fail('unknown_key', `owner proof key ${envelope.keyId} is not trusted`);
    const payloadBytes = decodeBase64Url(envelope.payload, 'payload');
    const signature = decodeBase64Url(envelope.signature, 'signature');
    if (payloadBytes.length === 0 || payloadBytes.length > MAX_PAYLOAD_BYTES || signature.length !== 64) {
        return fail('invalid_encoding', 'owner proof payload or Ed25519 signature has an invalid size');
    }
    let payloadText;
    let payload;
    try {
        payloadText = new node_util_1.TextDecoder('utf-8', { fatal: true }).decode(payloadBytes);
        payload = JSON.parse(payloadText);
    }
    catch {
        return fail('invalid_payload', 'owner proof payload is not valid UTF-8 JSON');
    }
    if (!isRecord(payload))
        return fail('invalid_payload', 'owner proof payload must be a JSON object');
    let canonical;
    try {
        canonical = canonicalOwnerJson(payload);
    }
    catch (error) {
        if (error instanceof OwnerProofError)
            throw error;
        return fail('invalid_payload', 'owner proof payload is not canonical JSON');
    }
    if (!Buffer.from(canonical, 'utf8').equals(payloadBytes))
        return fail('invalid_payload', 'owner proof payload is not canonical JSON');
    if (payload.keyId !== envelope.keyId)
        return fail('invalid_envelope', 'envelope keyId does not match its signed payload');
    let key;
    try {
        key = verifyKey(publicKey);
    }
    catch (error) {
        if (error instanceof OwnerProofError)
            throw error;
        return fail('unknown_key', 'owner proof public key could not be loaded');
    }
    if (!(0, node_crypto_1.verify)(null, payloadBytes, key, signature))
        return fail('invalid_signature', 'owner proof signature did not verify');
    if (payload.version !== exports.OWNER_PROOF_VERSION)
        return fail('unsupported_version', 'signed owner proof version is unsupported');
    if (payload.author !== 'Nik')
        return fail('wrong_author', 'signed author is not the authenticated owner');
    const issuer = nonEmpty(payload.issuer, 'issuer');
    const session = nonEmpty(payload.session, 'session');
    const iface = nonEmpty(payload.interface, 'interface');
    const messageId = nonEmpty(payload.messageId, 'messageId');
    const forwardedBy = nonEmpty(payload.forwardedBy, 'forwardedBy');
    const operation = nonEmpty(payload.operation, 'operation');
    const operationKey = nonEmpty(payload.operationKey, 'operationKey');
    const nonce = nonEmpty(payload.nonce, 'nonce');
    const bodyDigest = nonEmpty(payload.bodyDigest, 'bodyDigest');
    if (!/^[a-f0-9]{64}$/.test(bodyDigest))
        return fail('invalid_payload', 'bodyDigest must be a SHA-256 hex digest');
    if (!scopeIsValid(payload.scope))
        return fail('invalid_payload', 'scope must be a non-empty object of strings');
    if (!isRecord(payload.delegation) || !['direct', 'narrow'].includes(String(payload.delegation.kind))
        || payload.delegation.allowedOperation !== operation) {
        return fail('invalid_delegation', 'delegation must allow exactly the signed operation');
    }
    if ((forwardedBy === 'direct') !== (payload.delegation.kind === 'direct')) {
        return fail('invalid_delegation', 'direct/forwarded identity does not match delegation kind');
    }
    if (!scopeIsValid(options.expected.scope) || canonicalOwnerJson(payload.scope) !== canonicalOwnerJson(options.expected.scope)) {
        return fail('wrong_scope', 'owner proof target scope does not match the resolved route scope');
    }
    if (operation !== options.expected.operation)
        return fail('wrong_operation', 'owner proof operation does not match the requested action');
    if (operationKey !== options.expected.operationKey)
        return fail('wrong_operation_key', 'owner proof operation key does not match the kernel request identity');
    const expectedDigest = createHashDigest(options.expected.requestBody);
    if (bodyDigest !== expectedDigest)
        return fail('body_mismatch', 'owner proof body digest does not match the request body');
    const issuedAt = payload.issuedAt;
    const expiresAt = payload.expiresAt;
    if (typeof issuedAt !== 'number' || typeof expiresAt !== 'number' || !Number.isSafeInteger(issuedAt) || !Number.isSafeInteger(expiresAt)) {
        return fail('invalid_timestamp', 'issuedAt and expiresAt must be safe integer seconds');
    }
    const now = options.nowSeconds ?? Math.floor(Date.now() / 1000);
    if (!Number.isSafeInteger(now) || now < 0)
        return fail('invalid_timestamp', 'verification clock must be a non-negative integer');
    if (issuedAt > now + FUTURE_SKEW_SECONDS)
        return fail('not_yet_valid', 'owner proof was issued in the future');
    if (expiresAt <= now)
        return fail('expired', 'owner proof has expired');
    if (expiresAt <= issuedAt || expiresAt - issuedAt > MAX_TTL_SECONDS)
        return fail('invalid_expiry', 'owner proof validity window is invalid');
    const result = Object.freeze({
        principal: 'Nik', keyId: envelope.keyId, issuer, session, interface: iface, messageId, forwardedBy,
        delegation: Object.freeze({ kind: payload.delegation.kind, allowedOperation: operation }),
        scope: Object.freeze({ ...payload.scope }), operation, operationKey, bodyDigest, nonce, issuedAt, expiresAt,
    });
    verifiedProofs.add(result);
    return result;
}
function createHashDigest(requestBody) {
    // Kept local to avoid handing any mutable serialization behavior to callers.
    return (0, node_crypto_1.createHash)('sha256').update(canonicalOwnerJson(requestBody), 'utf8').digest('hex');
}
//# sourceMappingURL=provenance.js.map