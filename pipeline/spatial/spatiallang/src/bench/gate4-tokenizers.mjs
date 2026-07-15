import { createHash } from 'node:crypto';
import { countTokens, TARGET_TOKENIZERS } from '../agent/mnemonic-tokens.mjs';

const SHA256 = /^sha256:[0-9a-f]{64}$/u;
const SEMVER = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?$/u;
const ADAPTER_MARK = Symbol('spatiallang.gate4.tokenizer-adapter');

export const GATE4_XAI_MODEL = 'grok-4.3';
export const XAI_TOKENIZE_TEXT_URL = 'https://api.x.ai/v1/tokenize-text';

export function tokenTextSha256(text) {
  return 'sha256:' + createHash('sha256').update(String(text), 'utf8').digest('hex');
}

/**
 * Reusable official xAI tokenize-text client. The key is held only in the
 * request header; it is never returned, logged, persisted, or copied to an
 * error message. Inject fetchImpl for tests or controlled service runtimes.
 */
export async function tokenizeText({
  text,
  apiKey,
  model = GATE4_XAI_MODEL,
  fetchImpl = globalThis.fetch,
  signal,
}) {
  if (typeof text !== 'string' || text.length === 0) throw new Error('tokenizeText requires non-empty text');
  if (typeof apiKey !== 'string' || apiKey.length === 0) {
    const error = new Error('XAI_API_KEY is required for tokenizeText');
    error.code = 'XAI_TOKENIZER_NOT_CONFIGURED';
    throw error;
  }
  if (typeof model !== 'string' || !model.trim()) throw new Error('tokenizeText requires a model');
  if (typeof fetchImpl !== 'function') throw new Error('tokenizeText requires a fetch implementation');

  let response;
  try {
    response = await fetchImpl(XAI_TOKENIZE_TEXT_URL, {
      method: 'POST',
      headers: {
        Authorization: 'Bearer ' + apiKey,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ text, model }),
      signal,
    });
  } catch {
    const error = new Error('xAI tokenize-text request failed');
    error.code = 'XAI_TOKENIZER_REQUEST_FAILED';
    throw error;
  }

  let payload;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const error = new Error('xAI tokenize-text returned HTTP ' + response.status);
    error.code = 'XAI_TOKENIZER_' + response.status;
    throw error;
  }
  if (!payload || !Array.isArray(payload.token_ids)) {
    const error = new Error('xAI tokenize-text returned an invalid token_ids payload');
    error.code = 'XAI_TOKENIZER_INVALID_RESPONSE';
    throw error;
  }
  const tokens = payload.token_ids.map((token) =>
    Object.freeze({
      tokenId: typeof token === 'number' ? token : token?.token_id ?? null,
      stringToken: typeof token?.string_token === 'string' ? token.string_token : null,
      tokenBytes: Array.isArray(token?.token_bytes) ? Object.freeze([...token.token_bytes]) : Object.freeze([]),
    }),
  );
  const rawRequestId =
    response.headers?.get?.('x-request-id') ?? response.headers?.get?.('xai-request-id') ?? null;
  const requestId =
    typeof rawRequestId === 'string' && /^[A-Za-z0-9._:-]{1,160}$/u.test(rawRequestId) ? rawRequestId : null;
  return Object.freeze({
    provider: 'xai',
    model,
    tokenCount: tokens.length,
    tokens: Object.freeze(tokens),
    requestId,
  });
}

function assertTokenCount(value, label = 'text') {
  if (!Number.isSafeInteger(value) || value <= 0) {
    throw new Error('Tokenizer returned an invalid positive token count for ' + label);
  }
  return value;
}

function freezeAdapter(adapter) {
  return Object.freeze({
    ...adapter,
    [ADAPTER_MARK]: true,
    certification: Object.freeze({ ...adapter.certification }),
  });
}

/** Deterministic development adapter. Proxy counts can never certify Gate 4. */
export function createProxyTokenizerAdapter(id = 'bpe-proxy-v1') {
  const known = TARGET_TOKENIZERS.find((item) => item.id === id);
  if (!known) throw new Error('Unknown offline proxy tokenizer ' + id);
  return freezeAdapter({
    id,
    provider: 'offline-proxy',
    model: known.models.join(','),
    mode: 'proxy',
    async count(text, context = {}) {
      return assertTokenCount(countTokens(id, text), context.label);
    },
    certification: {
      eligible: false,
      authority: 'proxy',
      blocker: 'TOKENIZER_PROXY',
      note: 'Development estimate only. Proxy tokenizers never certify or support a headline claim.',
    },
  });
}

/**
 * Injection point for a real xAI tokenizer supplied by the caller. This module
 * performs no network requests. The caller must attach auditable provenance.
 */
export function createInjectedXaiTokenizerAdapter({
  model,
  tokenizerRevision,
  evidenceId,
  countTokens: injectedCount,
}) {
  if (typeof model !== 'string' || !model.trim() || /proxy/iu.test(model)) {
    throw new Error('A non-proxy xAI model identifier is required');
  }
  if (typeof tokenizerRevision !== 'string' || !tokenizerRevision.trim()) {
    throw new Error('A tokenizer revision is required');
  }
  if (typeof evidenceId !== 'string' || evidenceId.trim().length < 3) {
    throw new Error('An auditable tokenizer evidence ID is required');
  }
  if (typeof injectedCount !== 'function') throw new Error('Injected xAI adapter requires countTokens(text)');
  return freezeAdapter({
    id: 'xai:' + model + '@' + tokenizerRevision,
    provider: 'xai',
    model,
    tokenizerRevision,
    evidenceId,
    mode: 'injected-vendor-tokenizer',
    async count(text, context = {}) {
      return assertTokenCount(await injectedCount(String(text), context), context.label);
    },
    certification: {
      eligible: true,
      authority: 'xai-tokenizer',
      evidenceId,
      note: 'Eligible only for the exact model, revision, fixture hashes, and measured texts in the certificate.',
    },
  });
}

/** Live certifying adapter for the official endpoint; creation itself performs no request. */
export function createLiveXaiTokenizerAdapter({
  apiKey,
  model = GATE4_XAI_MODEL,
  tokenizerRevision = 'xai-tokenize-text-v1',
  fetchImpl = globalThis.fetch,
} = {}) {
  if (model !== GATE4_XAI_MODEL) {
    throw new Error('Gate 4 live certification is pinned to ' + GATE4_XAI_MODEL);
  }
  if (typeof apiKey !== 'string' || apiKey.length === 0) {
    const error = new Error('XAI_API_KEY is required for the live Gate 4 tokenizer');
    error.code = 'XAI_TOKENIZER_NOT_CONFIGURED';
    throw error;
  }
  return createInjectedXaiTokenizerAdapter({
    model,
    tokenizerRevision,
    evidenceId: 'xai-tokenize-text:' + model + '@' + tokenizerRevision,
    async countTokens(text) {
      const result = await tokenizeText({ text, apiKey, model, fetchImpl });
      return result.tokenCount;
    },
  });
}

function validateUsageEvidence(evidence) {
  if (!evidence || typeof evidence !== 'object' || Array.isArray(evidence)) {
    throw new Error('xAI usage evidence must be an object');
  }
  if (evidence.format !== 'spatiallang-xai-token-usage-evidence' || evidence.formatVersion !== '1.0.0') {
    throw new Error('Unsupported xAI usage evidence format');
  }
  if (evidence.provider !== 'xai' || typeof evidence.model !== 'string' || /proxy/iu.test(evidence.model)) {
    throw new Error('Usage evidence must identify a real xAI model');
  }
  if (typeof evidence.tokenizerRevision !== 'string' || !evidence.tokenizerRevision.trim()) {
    throw new Error('Usage evidence must identify the tokenizer revision');
  }
  if (typeof evidence.evidenceId !== 'string' || evidence.evidenceId.trim().length < 3) {
    throw new Error('Usage evidence must include an evidenceId');
  }
  if (!['xai-tokenizer', 'xai-usage-delta'].includes(evidence.method)) {
    throw new Error('Usage evidence method must be xai-tokenizer or xai-usage-delta');
  }
  if (!Array.isArray(evidence.measurements) || evidence.measurements.length < 2) {
    throw new Error('Usage evidence needs exact-text measurements for both benchmark inputs');
  }
  const hashes = new Set();
  for (const measurement of evidence.measurements) {
    if (!SHA256.test(measurement.textSha256 ?? '')) throw new Error('Usage evidence contains an invalid text SHA-256');
    if (hashes.has(measurement.textSha256)) throw new Error('Usage evidence contains a duplicate text SHA-256');
    hashes.add(measurement.textSha256);
    assertTokenCount(measurement.tokens, measurement.label);
    if (typeof measurement.reference !== 'string' || measurement.reference.trim().length < 3) {
      throw new Error('Each usage measurement requires an auditable reference');
    }
  }
  return evidence;
}

/** Create a no-network real-token adapter from previously captured xAI usage evidence. */
export function createXaiUsageEvidenceAdapter(input) {
  const evidence = validateUsageEvidence(input);
  const byHash = new Map(evidence.measurements.map((item) => [item.textSha256, item]));
  return freezeAdapter({
    id: 'xai-evidence:' + evidence.evidenceId,
    provider: 'xai',
    model: evidence.model,
    tokenizerRevision: evidence.tokenizerRevision,
    evidenceId: evidence.evidenceId,
    mode: 'usage-evidence',
    async count(text, context = {}) {
      const hash = tokenTextSha256(text);
      const measurement = byHash.get(hash);
      if (!measurement) {
        throw new Error('xAI usage evidence does not cover exact text hash ' + hash + ' (' + (context.label ?? 'text') + ')');
      }
      return measurement.tokens;
    },
    certification: {
      eligible: true,
      authority: evidence.method,
      evidenceId: evidence.evidenceId,
      note: 'Previously captured xAI evidence; valid only for exact matching text hashes.',
    },
  });
}

export function assertTokenizerAdapter(adapter) {
  if (!adapter || typeof adapter !== 'object' || adapter[ADAPTER_MARK] !== true || typeof adapter.count !== 'function') {
    throw new Error('Gate 4 requires an explicit tokenizer adapter');
  }
  if (typeof adapter.id !== 'string' || typeof adapter.provider !== 'string') {
    throw new Error('Tokenizer adapter must expose id and provider');
  }
  if (!adapter.certification || typeof adapter.certification.eligible !== 'boolean') {
    throw new Error('Tokenizer adapter must expose certification eligibility');
  }
  return adapter;
}

export function isSemver(value) {
  return SEMVER.test(String(value ?? ''));
}
