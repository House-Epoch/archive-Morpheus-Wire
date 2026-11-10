// Self-contained model transport + governor for the Hybrid W0-W5 engine.
// Self-contained model transport + governor for the Hybrid W0-W5 engine: it owns the build CONFIG and the governor contract (the legacy engine it was ported from is archived under docs/legacy-pregraph/).
import { createHash } from 'node:crypto';

const env = process.env;
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && Number.isFinite(n) ? n : d; };

export const GOVERNOR_DEFAULTS = Object.freeze({
  maxInFlight: Math.max(1, num(env.PREGRAPH_MAX_IN_FLIGHT, 2000)),
  budget: Math.max(1, num(env.PREGRAPH_CALL_BUDGET, 5000)),
  maxRetries: Math.max(0, Math.min(3, num(env.PREGRAPH_MAX_RETRIES, 1))),
  warmup: true,
  baseMs: 1000,
  maxWaitMs: 30000,
  maxRetryAfterMs: 60000,
  jitterMs: 500,
  // RATE-LIMIT WAITS (2026-11-09, Julie build through the Local Studio proxy: 2,682 of 6,042 calls answered 429). A 429, 502, 503
  // or 504 is waited out inside the call and tried again: it never uses one of maxRetries, never counts against the call budget,
  // and so never consumes one of the provider task ledger's two attempts. Retry-After (or retry-after-ms) is honoured; otherwise
  // exponential backoff with jitter, throttleBaseMs doubling to throttleMaxMs. After throttleCapMs of waiting in one call the
  // status is handled exactly as before (the call fails and is recorded).
  throttleBaseMs: 1000,
  throttleMaxMs: 60000,
  throttleCapMs: 240000,
});
export const THROTTLE_STATUSES = Object.freeze([429, 502, 503, 504]);
const retryAfterMs = headers => Number(headers?.get?.('retry-after-ms')) || (Number(headers?.get?.('retry-after')) * 1000) || 0;
/** The wait before the next throttled try: Retry-After when given, else base * 2^n with jitter, both capped by max and by what is left. */
export function throttleWaitMs(n, headers, { throttleBaseMs, throttleMaxMs, jitterMs }, left, random = Math.random) {
  const ra = retryAfterMs(headers);
  const base = ra || Math.min(throttleMaxMs, throttleBaseMs * 2 ** n) + random() * Math.min(jitterMs, throttleBaseMs);
  return Math.max(0, Math.round(Math.min(base, throttleMaxMs, left)));
}

export class BuildAbort extends Error {
  constructor(code, message) { super(message); this.name = 'BuildAbort'; this.code = code; this.buildAbort = true; this.transport = false; }
}
export class GovernorGaveUp extends Error {
  constructor(status, response, attempts) { super(`http ${status}: gave up after ${attempts} attempts`); this.name = 'GovernorGaveUp'; this.status = status; this.response = response; this.attempts = attempts; this.transport = false; }
}

export const isAuthStatus = s => s === 401 || s === 403;
export const isRetryableStatus = s => s === 429 || (s >= 500 && s <= 599);

export function backoffMs(n, headers, { baseMs, maxWaitMs, maxRetryAfterMs, jitterMs }, random = Math.random) {
  const raMs = Number(headers?.get?.('retry-after-ms')) || (Number(headers?.get?.('retry-after')) * 1000) || 0;
  if (raMs > maxRetryAfterMs) return null;
  const base = raMs || Math.min(maxWaitMs, baseMs * 2 ** n);
  return Math.round(base + random() * jitterMs);
}

export function createGovernor(opts = {}) {
  const o = { ...GOVERNOR_DEFAULTS, ...Object.fromEntries(Object.entries(opts).filter(([, v]) => v !== undefined)) };
  const models = o.models ? new Set([].concat(o.models).filter(Boolean)) : null;
  const sleep = o.sleep ?? (ms => new Promise(r => setTimeout(r, ms)));
  const random = o.random ?? Math.random;
  const ctl = new AbortController();
  let reason = null, inFlight = 0, peak = 0, calls = 0, retries = 0, warm = !o.warmup, throttled = 0, throttleWaited = 0;
  const cap = () => (warm ? o.maxInFlight : 1);
  const queue = [];
  const statuses = {};

  const abort = (code, message = code) => {
    if (reason) return reason;
    reason = new BuildAbort(code, message);
    ctl.abort(reason);
    while (queue.length) queue.shift().reject(reason);
    o.onAbort?.(reason);
    return reason;
  };
  if (o.signal) { if (o.signal.aborted) abort('aborted', 'build stopped'); else o.signal.addEventListener('abort', () => abort('aborted', 'build stopped'), { once: true }); }

  const acquire = () => {
    if (reason) return Promise.reject(reason);
    if (inFlight < cap()) { inFlight++; peak = Math.max(peak, inFlight); return Promise.resolve(); }
    return new Promise((resolve, reject) => queue.push({ resolve: () => { inFlight++; peak = Math.max(peak, inFlight); resolve(); }, reject }));
  };
  const release = () => { inFlight--; while (queue.length && !reason && inFlight < cap()) queue.shift().resolve(); };
  const wait = ms => new Promise((resolve, reject) => {
    if (reason) return reject(reason);
    const onAbort = () => reject(reason);
    ctl.signal.addEventListener('abort', onAbort, { once: true });
    sleep(ms).then(() => { ctl.signal.removeEventListener('abort', onAbort); reason ? reject(reason) : resolve(); });
  });

  async function send(model, attempt, onRetry) {
    if (reason) throw reason;
    if (models && !models.has(String(model ?? '').replace(/^openai\//, ''))) throw abort('model_not_allowed', `model ${model} is not allow-listed for this build`);
    let waitedHere = 0, tn = 0;   // this call's throttle waits: never counted as retries or against the budget
    for (let n = 0; ; n++) {
      await acquire();
      let res, netError = null, code = null;
      try {
        if (reason) throw reason;
        if (calls - throttled >= o.budget) throw abort('budget_exhausted', `call budget of ${o.budget} reached; build stopped`);
        calls++;
        o.onCall?.({ n: calls, model, retry: n });
        try { res = await attempt(ctl.signal); } catch (e) { if (reason) throw reason; netError = e; }
        if (res) {
          statuses[res.status] = (statuses[res.status] ?? 0) + 1;
          if (res.ok) { warm = true; o.onSuccess?.(); return res; }
          if (isAuthStatus(res.status) || res.status === 429) {
            code = await Promise.resolve().then(() => (res.clone ? res.clone() : res).json()).then(b => b?.error?.code ?? b?.error ?? null, () => null);
            if (code === 'spend_cap_reached') throw abort('budget_exhausted', 'local provider call cap reached; build stopped');
            if (code === 'insufficient_quota') throw abort('quota_exhausted', 'provider quota is empty; build stopped');
            if (isAuthStatus(res.status)) throw abort('auth_failed', `provider answered ${res.status}; build stopped (sign in to Connect and start again)`);
          }
          if (!isRetryableStatus(res.status)) { warm = true; return res; }
        }
      } finally { release(); }
      if (res && THROTTLE_STATUSES.includes(res.status) && waitedHere < o.throttleCapMs) {
        const ms = throttleWaitMs(tn++, res.headers, o, o.throttleCapMs - waitedHere, random);
        waitedHere += ms; throttleWaited += ms; throttled++;
        o.onThrottle?.({ status: res.status, wait_ms: ms, attempt: tn });
        if (res.status === 429) onRetry?.({ attempt: tn, wait_ms: ms, status: 429, code: typeof code === 'string' ? code : null, headers: res.headers ?? null });
        await res.body?.cancel?.().catch(() => {});
        await wait(ms);
        n--;   // the same try again: a throttle wait is not a retry
        continue;
      }
      const ms = n < o.maxRetries ? backoffMs(n, res?.headers, o, random) : null;
      if (ms === null) { if (netError) throw netError; throw new GovernorGaveUp(res.status, res, n + 1); }
      retries++;
      o.onRetry?.({ attempt: n + 1, wait_ms: ms, status: res?.status ?? null, error: netError?.message ?? null });
      onRetry?.({ attempt: n + 1, wait_ms: ms, status: res?.status ?? null, code: typeof code === 'string' ? code : null, headers: res?.headers ?? null });
      await res?.body?.cancel?.().catch(() => {});
      await wait(ms);
    }
  }

  const raise = n => { const v = Math.floor(Number(n)); if (Number.isFinite(v) && v > o.budget) o.budget = v; return o.budget; };

  return {
    send, abort, raise, signal: ctl.signal,
    get aborted() { return !!reason; },
    get reason() { return reason; },
    stats: () => ({ calls, retries, throttled, throttle_wait_ms: throttleWaited, peak_in_flight: peak, in_flight: inFlight, budget: o.budget, max_in_flight: o.maxInFlight, warm, statuses: { ...statuses }, ...(reason ? { aborted: reason.code } : {}) }),
  };
}

export const CONFIG = {
  provider: (env.PREGRAPH_PROVIDER || 'openai') === 'openai' ? 'openai' : 'replicate',
  stage1Model: env.PREGRAPH_STAGE1_MODEL || 'gpt-6-luna',
  repairModel: env.PREGRAPH_REPAIR_MODEL || 'gpt-6-luna',
  stage1Effort: env.PREGRAPH_STAGE1_EFFORT || 'low',
  repairEffort: env.PREGRAPH_REPAIR_EFFORT || 'low',
  bindingEffort: env.PREGRAPH_BINDING_EFFORT || env.PREGRAPH_REPAIR_EFFORT || 'low',
  bindingPasses: num(env.BINDING_PASSES, 1),
  noCodeMerges: env.PREGRAPH_CODE_MERGES !== '1',
  collisionBuckets: env.PREGRAPH_COLLISION_BUCKETS !== '0',
  collisionBucketMax: num(env.PREGRAPH_COLLISION_BUCKET_MAX, 18),
  twoWaveLocations: env.PREGRAPH_TWO_WAVE_LOCATIONS !== '0',
  timePointFlow: env.PREGRAPH_TIME_POINT_FLOW !== '0',
  timePointPresence: env.PREGRAPH_TIME_POINT_PRESENCE !== '0',
  twoWaveCharacters: env.PREGRAPH_TWO_WAVE_CHARACTERS !== '0',
  stage1Retries: 0,
  stage1SaveMax: num(env.PREGRAPH_STAGE1_SAVE_MAX, 32),
  parallel: num(env.PREGRAPH_PARALLEL, 0),
  maxInFlight: GOVERNOR_DEFAULTS.maxInFlight,
  requestMs: Math.max(1000, num(env.PREGRAPH_REQUEST_MS, 180000)),
  callBudget: GOVERNOR_DEFAULTS.budget,
  stage1Batch: Math.max(1, num(env.PREGRAPH_STAGE1_BATCH, 4)),
  stage1MaxTokens: num(env.PREGRAPH_STAGE1_MAX_TOKENS, 0),
  repairMaxTokens: num(env.PREGRAPH_REPAIR_MAX_TOKENS, 0),
  replicateToken: env.REPLICATE_API_TOKEN || '',
  openaiKey: env.OPENAI_API_KEY || '',
  openaiBase: (env.OPENAI_BASE_URL || 'https://api.openai.com/v1').replace(/\/+$/, ''),
};
const REPLICATE = 'https://api.replicate.com/v1';

export function providerReady(config = CONFIG) {
  const name = config.provider === 'openai' ? 'OPENAI_API_KEY' : 'REPLICATE_API_TOKEN';
  return (config.provider === 'openai' ? config.openaiKey : config.replicateToken) ? { ok: true } : { ok: false, missing_key_name: name };
}

class TransportError extends Error { constructor(m, retryWait = 0) { super(m); this.transport = true; this.retryWaitMs = retryWait; } }

export const allowedModels = config => [...new Set([config.stage1Model ?? CONFIG.stage1Model, config.repairModel ?? CONFIG.repairModel, config.hybridModel].filter(Boolean).map(m => String(m).replace(/^openai\//, '')))];

const governorOf = config => config.governor ?? createGovernor({ budget: GOVERNOR_DEFAULTS.maxRetries + 1, models: allowedModels(config), jitterMs: config.retryJitterMs,
  ...(config.providerTaskLedger ? { maxRetries: 0 } : {}),
  // rate-limit waits: shared run-level control (hybrid runner) hears every wait and every success; the clock can be injected
  sleep: config.sleep, throttleBaseMs: config.throttleBaseMs, throttleMaxMs: config.throttleMaxMs, throttleCapMs: config.throttleCapMs,
  onThrottle: config.rateControl?.throttled, onSuccess: config.rateControl?.ok });

async function governed(config, model, signal, request, rate) {
  const onRetry = e => {
    if (e.status !== 429) return;
    rate.limited++; rate.waited += e.wait_ms;
    config.onRateLimit?.({ attempt: rate.limited, wait_ms: e.wait_ms, code: e.code, limits: e.headers ? limitsOf(e.headers) : null });
  };
  const requestMs = config.requestMs ?? CONFIG.requestMs;
  try { return await governorOf(config).send(model, s => request(AbortSignal.any([...(signal ? [signal] : []), s, AbortSignal.timeout(requestMs)])), onRetry); }
  catch (e) {
    if (e instanceof GovernorGaveUp) return e.response;
    if (e?.buildAbort || signal?.aborted) throw e;
    throw new TransportError('network: ' + e.message, retryWaitMs(undefined, 0, config));
  }
}

const httpFailure = (status, message, extra) => Object.assign(new Error(`http ${status}: ${String(message || '').slice(0, 300)}`), { transport: false, status }, extra);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const RATE_HEADERS = ['limit-requests', 'limit-tokens', 'remaining-requests', 'remaining-tokens', 'reset-requests', 'reset-tokens'];

export function answerLogged(config, callType, model, out) {
  try { config?.onAnswer?.({ at: new Date().toISOString(), stage: callType ?? null, api: out.api ?? 'chat', model, id: out.id ?? null, text: out.text, calls: out.calls ?? [] }); } catch { /* logging only */ }
  return out;
}
export const limitsOf = h => Object.fromEntries(RATE_HEADERS.map(k => [k, h?.get?.('x-ratelimit-' + k)]).filter(([, v]) => v != null));

export function resetMs(v) {
  let ms = 0, any = false;
  for (const [, n, u] of String(v ?? '').matchAll(/(\d+(?:\.\d+)?)(ms|h|m|s)/g)) { any = true; ms += Number(n) * { ms: 1, s: 1e3, m: 6e4, h: 36e5 }[u]; }
  return any ? ms : undefined;
}
export function retryWaitMs(h, attempt = 0, config = {}) {
  const ra = Number(h?.get?.('retry-after-ms')) || (Number(h?.get?.('retry-after')) * 1000) || 0;
  const reset = Math.max(resetMs(h?.get?.('x-ratelimit-reset-requests')) ?? 0, resetMs(h?.get?.('x-ratelimit-reset-tokens')) ?? 0);
  const base = ra || reset || Math.min(30000, 1000 * 2 ** attempt);
  return Math.round(Math.min(config.maxRetryWaitMs ?? 60000, base) + Math.random() * (config.retryJitterMs ?? 1000));
}
const nz = v => Number.isFinite(Number(v)) && v !== null && v !== '' ? Number(v) : undefined;

export function usageFromMetrics(m = {}) {
  const input = nz(m.token_input_count ?? m.input_token_count), output = nz(m.token_output_count ?? m.output_token_count);
  return { input, output };
}

async function http(url, init, signal) {
  let res;
  try { res = await fetch(url, { ...init, signal }); } catch (e) { if (signal?.aborted) throw e; throw new TransportError('network: ' + e.message); }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new TransportError(`http ${res.status}: ${String(body.detail || body.error?.message || body.error || '').slice(0, 300)}`);
  return body;
}

export const FORMAT_STATE = { jsonSchema: true, cacheKey: true, fallbackReason: null };
const formatRefused = (status, body) => status === 400 && /response_format|json_schema|strict/i.test(String(body?.error?.message ?? '') + String(body?.error?.param ?? ''));
const cacheKeyRefused = (status, body) => status === 400 && /prompt_cache_key/i.test(String(body?.error?.message ?? '') + String(body?.error?.param ?? ''));

export async function responsesCall({ callType, model, system, prompt, messages, tools, responseFormat, cacheKey, effort, maxTokens, signal, config = CONFIG }) {
  const input = [];
  if (messages?.length) {
    for (const m of messages) {
      if (m.role === 'tool') input.push({ type: 'function_call_output', call_id: m.tool_call_id, output: String(m.content ?? '') });
      else if (m.role === 'assistant' && Array.isArray(m.tool_calls) && m.tool_calls.length) {
        if (m.content) input.push({ role: 'assistant', content: m.content });
        for (const c of m.tool_calls) input.push({ type: 'function_call', call_id: c.id, name: c.function?.name, arguments: c.function?.arguments ?? '{}' });
      } else input.push({ role: m.role, content: m.content ?? '' });
    }
  } else {
    if (system) input.push({ role: 'system', content: system });
    input.push({ role: 'user', content: prompt ?? '' });
  }
  const body = JSON.stringify({ model: model.replace(/^openai\//, ''), input,
    tools: tools.map(t => ({ type: 'function', name: t.function.name, description: t.function.description, parameters: t.function.parameters })),
    ...(effort ? { reasoning: { effort } } : {}), ...(maxTokens ? { max_output_tokens: maxTokens } : {}),
    ...(responseFormat ? { text: { format: { type: 'json_schema', ...responseFormat.json_schema } } } : {}),
    ...(cacheKey ? { prompt_cache_key: cacheKey } : {}) });
  const doFetch = config.fetch ?? fetch;
  const rate = { limited: 0, waited: 0 };
  const res = await governed(config, model, signal, sig => doFetch(`${config.openaiBase}/responses`, { method: 'POST', headers: { Authorization: 'Bearer ' + config.openaiKey, 'Content-Type': 'application/json' }, body, signal: sig }), rate);
  const { limited, waited } = rate;
  const data = await res.json().catch(() => ({}));
  const limits = limitsOf(res.headers);
  if (!res.ok) throw httpFailure(res.status, data.error?.message || data.error, { limited, waited, retryWaitMs: retryWaitMs(res.headers, 0, config) });
  const out = Array.isArray(data.output) ? data.output : [];
  const text = out.filter(i => i.type === 'message').flatMap(i => i.content ?? []).filter(c => c.type === 'output_text').map(c => c.text).join('');
  const calls = out.filter(i => i.type === 'function_call').map(i => ({ id: i.call_id ?? i.id, type: 'function', function: { name: i.name, arguments: i.arguments ?? '{}' } }));
  const u = data.usage || {};
  const cached = nz(u.input_tokens_details?.cached_tokens);
  return answerLogged(config, callType, model, { api: 'responses', text, calls, ...(data.status === 'incomplete' ? { incomplete: data.incomplete_details?.reason || 'incomplete' } : {}), input: nz(u.input_tokens), output: nz(u.output_tokens), reasoning: nz(u.output_tokens_details?.reasoning_tokens),
    cached: cached ?? 0, uncached: nz(u.input_tokens) !== undefined ? nz(u.input_tokens) - (cached ?? 0) : undefined,
    format: responseFormat ? 'json_schema' : 'none', cache_key: cacheKey ?? null, id: data.id, metrics: u, limits, rate_limited: limited, rate_wait_ms: waited });
}

async function callModelRaw({ callType, model, system, prompt, messages, tools, responseFormat, cacheKey, effort, maxTokens, verbosity, signal, config = CONFIG }) {
  if (config.provider === 'openai' && tools?.length) return responsesCall({ callType, model, system, prompt, messages, tools, responseFormat, cacheKey, effort, maxTokens, signal, config });
  if (config.provider === 'openai') {
    const state = config.formatState ?? FORMAT_STATE;
    const bodyFor = () => {
      const fmt = !responseFormat ? null : state.jsonSchema ? responseFormat : { type: 'json_object' };
      return JSON.stringify({ model: model.replace(/^openai\//, ''), messages: messages ?? [{ role: 'system', content: system }, { role: 'user', content: prompt }],
        ...(tools?.length ? { tools } : {}),
        ...(effort ? { reasoning_effort: effort } : {}), ...(maxTokens ? { max_completion_tokens: maxTokens } : {}), ...(verbosity ? { verbosity } : {}),
        ...(fmt ? { response_format: fmt } : {}), ...(cacheKey && state.cacheKey ? { prompt_cache_key: cacheKey } : {}) });
    };
    const headers = { Authorization: 'Bearer ' + config.openaiKey, 'Content-Type': 'application/json' };
    const doFetch = config.fetch ?? fetch;
    const rate = { limited: 0, waited: 0 };
    for (;;) {
      const res = await governed(config, model, signal, sig => doFetch(`${config.openaiBase}/chat/completions`, { method: 'POST', headers, body: bodyFor(), signal: sig }), rate);
      const { limited, waited } = rate;
      const body = await res.json().catch(() => ({}));
      const limits = limitsOf(res.headers);
      if (responseFormat && state.jsonSchema && formatRefused(res.status, body)) {
        state.jsonSchema = false; state.fallbackReason = String(body.error?.message ?? 'refused').slice(0, 300);
        config.onFormatFallback?.({ from: 'json_schema', to: 'json_object', reason: state.fallbackReason });
        continue;
      }
      if (cacheKey && state.cacheKey && cacheKeyRefused(res.status, body)) { state.cacheKey = false; config.onFormatFallback?.({ dropped: 'prompt_cache_key', reason: String(body.error?.message ?? '').slice(0, 300) }); continue; }
      if (!res.ok) throw httpFailure(res.status, body.error?.message || body.error, { limited, waited, retryWaitMs: retryWaitMs(res.headers, 0, config) });
      const u = body.usage || {};
      const cached = nz(u.prompt_tokens_details?.cached_tokens);
      return answerLogged(config, callType, model, { text: String(body.choices?.[0]?.message?.content ?? ''), calls: body.choices?.[0]?.message?.tool_calls ?? [], input: nz(u.prompt_tokens), output: nz(u.completion_tokens),
        reasoning: nz(u.completion_tokens_details?.reasoning_tokens), cached: cached ?? 0,
        uncached: nz(u.prompt_tokens) !== undefined ? nz(u.prompt_tokens) - (cached ?? 0) : undefined,
        format: !responseFormat ? 'none' : state.jsonSchema ? 'json_schema' : 'json_object', cache_key: cacheKey && state.cacheKey ? cacheKey : null,
        id: body.id, metrics: u, limits, rate_limited: limited, rate_wait_ms: waited });
    }
  }
  if (messages?.length) { system = messages[0].content; prompt = messages.slice(1).map(m => m.content).join('\n\n'); }
  const auth = { Authorization: 'Bearer ' + config.replicateToken };
  let p = await http(`${REPLICATE}/models/${model}/predictions`, {
    method: 'POST', headers: { ...auth, 'Content-Type': 'application/json', Prefer: 'wait=60' },
    body: JSON.stringify({ input: { system_prompt: system, prompt, ...(effort ? { reasoning_effort: effort } : {}), ...(maxTokens ? { max_completion_tokens: maxTokens } : {}), ...(verbosity ? { verbosity } : {}) } }),
  }, signal);
  while (p.status && !['succeeded', 'failed', 'canceled'].includes(p.status)) {
    await sleep(1000);
    p = await http(p.urls.get, { headers: auth }, signal);
  }
  if (p.status !== 'succeeded') throw new TransportError('replicate ' + (p.status || 'error') + ': ' + String(p.error || p.detail || '').slice(0, 300));
  const text = Array.isArray(p.output) ? p.output.join('') : typeof p.output === 'string' ? p.output : '';
  const { input, output } = usageFromMetrics(p.metrics);
  return { text, input, output, id: p.id, metrics: p.metrics || {} };
}

export async function callModel(args) {
  const config = args.config ?? CONFIG;
  const invoke = () => typeof config.callModel === 'function' ? config.callModel(args) : callModelRaw(args);
  if (!config.providerTaskLedger) return invoke();
  const identity = JSON.stringify({ callType: args.callType, model: args.model, system: args.system, prompt: args.prompt,
    messages: args.messages, tools: args.tools, responseFormat: args.responseFormat, cacheKey: args.cacheKey,
    effort: args.effort, maxTokens: args.maxTokens, verbosity: args.verbosity, provider: config.provider, base: config.openaiBase });
  const key = createHash('sha256').update(identity).digest('hex');
  return config.providerTaskLedger.runTask(key, key, invoke, { callType: args.callType });
}

/** The answer object in a model's reply: reasoning and code fences removed, the outermost JSON object parsed. */
export function answerOf(text) {
  const body = String(text ?? '').replace(/<think>[\s\S]*?<\/think>/g, '').replace(/```(?:json)?/g, '');
  const start = body.indexOf('{');
  if (start < 0) throw new Error('no JSON object in the reply');
  let depth = 0, quoted = false, escaped = false;
  for (let i = start; i < body.length; i++) {
    const c = body[i];
    if (quoted) { if (escaped) escaped = false; else if (c === '\\') escaped = true; else if (c === '"') quoted = false; continue; }
    if (c === '"') quoted = true;
    else if (c === '{') depth++;
    else if (c === '}' && --depth === 0) return JSON.parse(body.slice(start, i + 1));
  }
  throw new Error('the JSON object in the reply is not closed');
}
