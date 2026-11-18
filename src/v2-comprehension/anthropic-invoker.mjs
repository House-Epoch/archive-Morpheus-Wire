import { createHash } from 'node:crypto';
import { STEP1_MODEL } from './two-step-engine.mjs';

const PROVIDER_FIELDS = ['model', 'max_tokens', 'system', 'messages', 'output_config'];
const STAGES = new Set(['lexicon', 'cache_ready', 'time_graph']);

function error(code, message) {
  return Object.assign(new Error(message), { code });
}

function redact(value, secret) {
  if (typeof value === 'string') return value.split(secret).join('[redacted]');
  if (Array.isArray(value)) return value.map((item) => redact(item, secret));
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, redact(item, secret)]));
  return value;
}

/** HTTPS transport only: admission/key access happen per invocation; no implicit retry. */
export function createAnthropicStoryInvoker({
  getApiKey,
  authorizeRequest,
  fetchImpl = globalThis.fetch,
  endpoint = 'https://api.anthropic.com/v1/messages',
  timeoutMs = 180000,
  clock = () => Date.now(),
} = {}) {
  if (typeof getApiKey !== 'function' || typeof authorizeRequest !== 'function' || typeof fetchImpl !== 'function') {
    throw new TypeError('Story transport requires getApiKey, authorizeRequest and fetch functions');
  }
  const url = new URL(endpoint);
  if (url.protocol !== 'https:' || url.hostname !== 'api.anthropic.com' || url.pathname !== '/v1/messages') {
    throw new TypeError('Story transport requires the official Anthropic HTTPS messages endpoint');
  }
  if (!Number.isInteger(timeoutMs) || timeoutMs < 1) throw new TypeError('timeoutMs must be positive');

  return async function invokeStoryModel(entry) {
    const { request, stage, projectId, ownerAuthId, sourceId, proposalId, label } = entry;
    if (!STAGES.has(stage) || request?.model !== STEP1_MODEL || !Array.isArray(request?.messages)
      || !Number.isInteger(request?.max_tokens) || request.max_tokens < 1
      || typeof request.system !== 'string' || !request.system.includes('RESPONSE_CONTRACT')) {
      throw error('invalid_story_provider_request', 'Expected a versioned Opus Story request');
    }
    const providerRequest = Object.fromEntries(PROVIDER_FIELDS.filter((key) => request[key] !== undefined).map((key) => [key, request[key]]));
    const body = JSON.stringify(providerRequest);
    const requestSha256 = createHash('sha256').update(body).digest('hex');
    const scope = { projectId, ownerAuthId, sourceId, proposalId, stage, label, model: request.model,
      maxTokens: request.max_tokens, effort: request.output_config?.effort, requestSha256 };
    const admission = await authorizeRequest(scope);
    if (admission?.allowed !== true) throw error('story_provider_effect_denied', 'The runtime denied this Story provider effect');
    const secret = await getApiKey(scope);
    if (typeof secret !== 'string' || !secret.trim()) throw error('story_provider_connection_missing', 'The Anthropic connection is unavailable');

    const started = clock();
    let response;
    try {
      response = await fetchImpl(url.href, {
        method: 'POST', headers: { 'content-type': 'application/json', 'anthropic-version': '2023-06-01', 'x-api-key': secret },
        body, signal: AbortSignal.timeout(timeoutMs),
      });
    } catch {
      // The request may have reached the provider. Never automatically send it again.
      return { raw: null, parsed: null, stop_reason: 'transport_uncertain', receipt: {
        provider: 'anthropic', model: request.model, stage, requestSha256, http_status: null,
        stop_reason: 'transport_uncertain', usage: null, billingState: 'unknown_transport_outcome',
        elapsedMs: Math.max(0, clock() - started), admissionReceiptId: admission.receiptId ?? null,
      } };
    }
    let httpText;
    try { httpText = await response.text(); }
    catch { httpText = ''; }
    let payload;
    try { payload = JSON.parse(httpText); } catch { payload = null; }
    const safe = redact(payload, secret);
    const raw = safe && Array.isArray(safe.content)
      ? safe.content.filter((block) => block?.type === 'text').map((block) => block.text ?? '').join('')
      : redact(httpText, secret);
    let parsed = null;
    if (response.ok) {
      try { parsed = JSON.parse(raw); } catch { /* preserved raw draft; advisory handling is upstream */ }
    }
    const usage = safe?.usage && typeof safe.usage === 'object' ? safe.usage : null;
    return {
      raw, parsed, stop_reason: response.ok ? (safe?.stop_reason ?? 'unknown') : 'http_error',
      receipt: {
        provider: 'anthropic', model: request.model, actualModel: safe?.model ?? null, stage,
        requestSha256, providerRequestId: response.headers?.get?.('request-id') ?? null,
        responseId: safe?.id ?? null, http_status: response.status,
        stop_reason: response.ok ? (safe?.stop_reason ?? 'unknown') : 'http_error', usage,
        billingState: usage ? 'provider_usage_returned' : response.ok ? 'unknown_usage_missing' : 'request_rejected_usage_unavailable',
        ...(safe?.error ? { providerError: { type: safe.error.type ?? 'provider_error', message: safe.error.message ?? '' } } : {}),
        elapsedMs: Math.max(0, clock() - started), admissionReceiptId: admission.receiptId ?? null,
      },
    };
  };
}
