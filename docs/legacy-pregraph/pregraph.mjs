// The Studio's pregraph: builds a project's graph in Story Atom from its source. The chat (studio/skills/pre-graph)
// launches it. Story Atom owns segmentation (~25-token time points), job order, ids, graph writes, validator and cursor.
//   Stage 1 (Time Graph): every time point is answered by a small model call (stage1Batch points per call, all in one
//   parallel wave); the answers are saved to Story Atom in story order as batches (batch_time_points), or per extract
//   job on an older Story Atom. Values go through exactly as the model wrote them (Nik 20:56, 21:00). Owners and
//   presence the answers name are written after the wave (time-graph-owners.mjs).
//   Stage 2 (Graph Binding, studio/skill/binding.mjs): identities, mentions, places and owners, written through
//   story_atom_change. Then the cursor is walked to the end with empty submits.
// No validator gating and no repair rounds: a failed call or a refused write is logged, a refused submit blocks the run,
// and Story Atom's validator report at the end is information only (Nik 21:01). Every model call is recorded with its
// measured tokens.
import { createHash } from 'node:crypto';
import { contextBlock } from './skill/context-block.mjs';
import { normName, countTokens, timePointsOf } from './windows.mjs';
import { writePresence, writeOwners } from './time-graph-owners.mjs';
import { loadDefs, schemaBlock, tier1Text, loadPrompt, tieredCall, usageFields, newVsReused, S, castMention } from './skill/schema.mjs';
import { headingOnly } from './skill/places.mjs';
import { createGovernor, GovernorGaveUp, GOVERNOR_DEFAULTS } from './governor.mjs';
import { CONFIG as SHARED_CONFIG } from '../service/sa/hybrid/model-governor.mjs';

const env = process.env;
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && Number.isFinite(n) ? n : d; };
export const PREGRAPH_STEPS = Object.freeze(['time_graph', 'inverted_collision_binding', 'parallel_2_wave_micro']);

// The build's call budget grows to this many calls per time point (a 6,334-word script used ~600 calls, ~1.8 per time point):
// the budget is the runaway guard, never a limit on a real script (Nik 2026-11-02).
export const CALLS_PER_TIME_POINT = 10;
export const CONFIG = Object.assign(SHARED_CONFIG, {
  provider: (env.PREGRAPH_PROVIDER || 'openai') === 'openai' ? 'openai' : 'replicate',
  // Stage 1 (Time Graph) model and Graph Binding model. repairModel / repairEffort keep their old names (the server and the
  // Railway variables use them) and mean the Graph Binding calls.
  stage1Model: env.PREGRAPH_STAGE1_MODEL || 'gpt-6-luna',
  repairModel: env.PREGRAPH_REPAIR_MODEL || 'gpt-6-luna',
  // Stage 1 runs at 'low' by default (live reasoning_effort enum: none|low|medium|high|xhigh); override with PREGRAPH_STAGE1_EFFORT.
  stage1Effort: env.PREGRAPH_STAGE1_EFFORT || 'low',
  repairEffort: env.PREGRAPH_REPAIR_EFFORT || 'low',
  bindingEffort: env.PREGRAPH_BINDING_EFFORT || env.PREGRAPH_REPAIR_EFFORT || 'low',
  // PLAN-010 (Nik): Stage 2 runs at effort 'low', single fast parallel pass by default (override via BINDING_PASSES).
  bindingPasses: num(env.BINDING_PASSES, 1),
  noCodeMerges: env.PREGRAPH_CODE_MERGES !== '1',
  collisionBuckets: env.PREGRAPH_COLLISION_BUCKETS !== '0',
  collisionBucketMax: num(env.PREGRAPH_COLLISION_BUCKET_MAX, 18),
  twoWaveLocations: env.PREGRAPH_TWO_WAVE_LOCATIONS !== '0',

  timePointFlow: env.PREGRAPH_TIME_POINT_FLOW !== '0',
  timePointPresence: env.PREGRAPH_TIME_POINT_PRESENCE !== '0',
  twoWaveCharacters: env.PREGRAPH_TWO_WAVE_CHARACTERS !== '0',
  // Time Graph: a failed call goes again alone, up to this many times, inside the wave. 0 by default: callModel already
  // retries 429/5xx/network (governor.mjs, max 3); a second retry layer multiplied the calls (incident 2026-10-29).
  stage1Retries: 0,
  // Time Graph batch save: the most time points one Story Atom write carries.
  stage1SaveMax: num(env.PREGRAPH_STAGE1_SAVE_MAX, 32),
  // Calls in flight per build (incident 2026-10-29: 0 used to mean every Stage 1 call at once). The build's governor caps
  // every model call of the build at maxInFlight whatever this says; 0 or unset = that cap.
  parallel: num(env.PREGRAPH_PARALLEL, 0),
  // Per-build governor (governor.mjs): in-flight cap, call budget, retry policy and the one model each role may use.
  maxInFlight: GOVERNOR_DEFAULTS.maxInFlight,
  // One provider attempt's longest wait for its answer, counted from when it has its slot (EJ 2026-11-05: a call never
  // answered held a 1,055-moment build until a deploy cut it off). A timeout is a dropped connection: retried like one.
  requestMs: Math.max(1000, num(env.PREGRAPH_REQUEST_MS, 180000)),
  callBudget: GOVERNOR_DEFAULTS.budget,
  // Directive 20: time points per Stage 1 call (each still tagged with its own id, as in an SA_EXTRACT_WINDOW job).
  stage1Batch: Math.max(1, num(env.PREGRAPH_STAGE1_BATCH, 4)),
  // No output cap by default (Nik 2026-11-02: limits are instructions, not code). At a 400 cap, 10 of 184 calls once spent it all
  // on reasoning and answered nothing. PREGRAPH_STAGE1_MAX_TOKENS / PREGRAPH_REPAIR_MAX_TOKENS set one only if ever wanted.
  stage1MaxTokens: num(env.PREGRAPH_STAGE1_MAX_TOKENS, 0),
  repairMaxTokens: num(env.PREGRAPH_REPAIR_MAX_TOKENS, 0),
  replicateToken: env.REPLICATE_API_TOKEN || '',
  openaiKey: env.OPENAI_API_KEY || '',
  openaiBase: (env.OPENAI_BASE_URL || 'https://api.openai.com/v1').replace(/\/+$/, ''), }); const _UNUSED_CFG = {
};
const REPLICATE = 'https://api.replicate.com/v1';

/** Whether the chosen provider has its key; names the missing key, never its value. */
export function providerReady(config = CONFIG) {
  const name = config.provider === 'openai' ? 'OPENAI_API_KEY' : 'REPLICATE_API_TOKEN';
  return (config.provider === 'openai' ? config.openaiKey : config.replicateToken) ? { ok: true } : { ok: false, missing_key_name: name };
}

/** Stage 1's system prompt: one Story Atom time point in, one JSON form out. */
export const STAGE1_PROMPT = `Go through this text extraction: one Story Atom time point. Use the exact source words, verbatim as stated. Identify these aspects only if seen, and fill the form as one JSON object (leave out empty keys):
{"characters":[{"name":"","appearance":""}],"wardrobe":[{"name":"","appearance":""}],"locations":[{"name":"","interior_exterior":"interior|exterior"}],"props":[{"name":""}],"dialogue":["exact words spoken"],"action":"what happens","time_of_day":"dawn|morning|midday|afternoon|late_afternoon|dusk|evening|night","owners":[{"of":"the exact dialogue line, action, prop or outfit","rel":"spoken_by|done_by|held_by|worn_by","who":"character name as written"}],"mentions":["he"]}
characters: the cast present or speaking, each by full name as written, titles attached; pronouns and vague mentions (he, the man) go in mentions, never in characters. wardrobe: an outfit worn. locations: the literal place of this moment. props: objects present or used. dialogue: spoken words exactly as written. action: what happens on screen. time_of_day: only when stated. owners: who speaks each line, who does the action, who holds a prop, who wears an outfit, only when the text shows who.
Naming: names in plain words; code builds each id as full-word lowercase snake_case with its kind prefix (character_evan_mercer, time_point_0001); never write ids or short names.`;
/**
 * The Stage 1 prompt for a call of `n` time points: STAGE1_PROMPT as is for one; for more, only the two phrases batching
 * needs change (how many points, and one form per point keyed by its id). The form and the rules stay word for word.
 */
export function stage1Prompt(n = 1) {
  if (n <= 1) return STAGE1_PROMPT;
  return STAGE1_PROMPT
    .replace('one Story Atom time point.', `${n} Story Atom time points, each marked [time_point_id].`)
    .replace('fill the form as one JSON object (leave out empty keys):', 'fill the form for each time point, as one JSON object keyed by its time point id ({"time_point_0001":{...},"time_point_0002":{...}}), leave out empty keys. The form:');
}

// ---------------------------------------------------------------- Time Graph (Stage 1) tiered call
const TG_KINDS = ['characters', 'wardrobe', 'locations', 'props', 'action', 'dialogue', 'time_of_day'];
const TG_RELATIONS = ['spoken_by', 'done_by', 'held_by', 'involves', 'positioned_at'];
/** The Time Graph answer form (strict JSON schema), from Story Atom's own definitions. No snapshot, so no id enums. */
export function timeGraphFormat(defs) {
  const look = S.obj({ name: S.str(), appearance: S.nstr() });
  return S.obj({ time_points: S.arr(S.obj({
    time_point: S.str(),
    characters: S.arr(look),
    wardrobe: S.arr(look),
    locations: S.arr(S.obj({ name: S.str(), interior_exterior: S.enum(['interior', 'exterior'], undefined, true) })),
    props: S.arr(S.obj({ name: S.str() })),
    dialogue: S.arr(S.str()),
    action: S.nstr(),
    time_of_day: S.enum(defs.timeOfDay, undefined, true),
    owners: S.arr(S.obj({ of: S.str(), rel: S.enum(['spoken_by', 'done_by', 'held_by', 'worn_by']), who: S.str() })),
    mentions: S.arr(S.str()),
  })) });
}
/** Time Graph Tier 1: identical for every call (no ids, no counts, no graph data). */
export function timeGraphTier1(defs) {
  return tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - TIME GRAPH', kinds: TG_KINDS, relations: TG_RELATIONS }), prompt: loadPrompt('time_graph'), format: timeGraphFormat(defs) });
}
/** {time_points:[{time_point,...}]} -> {[time_point]: form}; any other shape (old keyed object) is returned as is. */
export function keyedAnswer(answer, tps) {
  if (!answer || !Array.isArray(answer.time_points)) return answer;
  const ids = new Set(tps.map(t => t.time_point)), keyed = {};
  answer.time_points.forEach((entry, i) => {
    if (!entry || typeof entry !== 'object') return;
    const { time_point, ...form } = entry;
    const key = ids.has(time_point) ? time_point : [...ids].find(id => digitsOf(id) && Number(digitsOf(id)) === Number(digitsOf(time_point))) ?? tps[i]?.time_point;
    if (key && !(key in keyed)) keyed[key] = form;
  });
  return keyed;
}
// Defs for the call: config.defs, else the cached Story Atom definitions; null when no Story Atom checkout is readable.
async function defsFor(config, given) {
  if (given !== undefined) return given;
  if (config.defs !== undefined) return config.defs;
  try { return await loadDefs(); } catch (e) { console.warn('time graph: Story Atom definitions unavailable, using the legacy prompt: ' + e.message); return null; }
}

class TransportError extends Error { constructor(m, retryWait = 0) { super(m); this.transport = true; this.retryWaitMs = retryWait; } }
/** The models a build may call: one per role (stage1Model, repairModel), nothing else. */
/** A config without its own role models (a partial test or caller config) falls back to CONFIG's, never to "none allowed". */
export const allowedModels = config => [...new Set([config.stage1Model ?? CONFIG.stage1Model, config.repairModel ?? CONFIG.repairModel].filter(Boolean).map(m => String(m).replace(/^openai\//, '')))];
/** A build's governor (config.governor); a call outside a build gets its own, so the retry policy holds there too. */
const governorOf = config => config.governor ?? createGovernor({ budget: GOVERNOR_DEFAULTS.maxRetries + 1, models: allowedModels(config), jitterMs: config.retryJitterMs,
  ...(config.providerTaskLedger ? { maxRetries: 0 } : {}) });
/**
 * One provider attempt through the governor. Returns the Response (ok or not); a build abort or a network failure throws.
 * `rate` counts this call's 429 waits (rate_limited, rate_wait_ms) and tells config.onRateLimit about each, as before the governor.
 */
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
/** A non-retryable provider answer: the governor already retried what may be retried, so nothing above it tries again. */
const httpFailure = (status, message, extra) => Object.assign(new Error(`http ${status}: ${String(message || '').slice(0, 300)}`), { transport: false, status }, extra);
const sleep = ms => new Promise(r => setTimeout(r, ms));

// OpenAI's rate-limit headers, without the "x-ratelimit-" prefix (limit/remaining/reset for requests and tokens).
const RATE_HEADERS = ['limit-requests', 'limit-tokens', 'remaining-requests', 'remaining-tokens', 'reset-requests', 'reset-tokens'];
/** Directive 72b (correction.wadd.5): every model answer goes to config.onAnswer (the server appends it to answers.jsonl). Logging only; the answer is returned unchanged. */
export function answerLogged(config, callType, model, out) {
  try { config?.onAnswer?.({ at: new Date().toISOString(), stage: callType ?? null, api: out.api ?? 'chat', model, id: out.id ?? null, text: out.text, calls: out.calls ?? [] }); } catch { /* a logging failure never changes the answer */ }
  return out;
}
export const limitsOf = h => Object.fromEntries(RATE_HEADERS.map(k => [k, h?.get?.('x-ratelimit-' + k)]).filter(([, v]) => v != null));
/** OpenAI's reset spelling ("20ms", "1s", "6m0s", "1h2m3.5s") in ms; undefined when it can't be read. */
export function resetMs(v) {
  let ms = 0, any = false;
  for (const [, n, u] of String(v ?? '').matchAll(/(\d+(?:\.\d+)?)(ms|h|m|s)/g)) { any = true; ms += Number(n) * { ms: 1, s: 1e3, m: 6e4, h: 36e5 }[u]; }
  return any ? ms : undefined;
}
/** How long to wait after a 429: the server's retry-after, else its reset time, else exponential; plus jitter. */
export function retryWaitMs(h, attempt = 0, config = {}) {
  const ra = Number(h?.get?.('retry-after-ms')) || (Number(h?.get?.('retry-after')) * 1000) || 0;
  const reset = Math.max(resetMs(h?.get?.('x-ratelimit-reset-requests')) ?? 0, resetMs(h?.get?.('x-ratelimit-reset-tokens')) ?? 0);
  const base = ra || reset || Math.min(30000, 1000 * 2 ** attempt);
  return Math.round(Math.min(config.maxRetryWaitMs ?? 60000, base) + Math.random() * (config.retryJitterMs ?? 1000));
}
const nz = v => Number.isFinite(Number(v)) && v !== null && v !== '' ? Number(v) : undefined;

/** Token usage from either of Replicate's metric spellings (token_input_count or input_token_count). */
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

/**
 * One model call on the configured provider, waited for. Returns {text, input, output, reasoning, id, metrics}.
 * Replicate: create + poll, system_prompt + prompt. OpenAI: chat/completions (not live-tested: needs OPENAI_API_KEY).
 */
// Phase 2 (directive 43): structured output. A call may carry `messages` (the three cache tiers, studio/skill/schema.mjs),
// `responseFormat` ({type:'json_schema', json_schema:{name, strict:true, schema}}) and `cacheKey` (prompt_cache_key). When
// the endpoint refuses json_schema (a 400 naming response_format / json_schema), the SAME call is sent once more with
// json_object and every later call of the process uses json_object (logged once through config.onFormatFallback); a
// refused prompt_cache_key is dropped the same way. The answer is still parsed by answerOf, so a fallback loses nothing.
export const FORMAT_STATE = { jsonSchema: true, cacheKey: true, fallbackReason: null };
const formatRefused = (status, body) => status === 400 && /response_format|json_schema|strict/i.test(String(body?.error?.message ?? '') + String(body?.error?.param ?? ''));
const cacheKeyRefused = (status, body) => status === 400 && /prompt_cache_key/i.test(String(body?.error?.message ?? '') + String(body?.error?.param ?? ''));
/**
 * Directive C1 (correction.wadd.5): the Responses API. chat/completions refuses function tools together with a reasoning effort,
 * so any openai call that carries tools goes here. Messages are converted to Responses input items (assistant tool calls echoed as
 * function_call, tool results as function_call_output). Returns the same shape callModel returns on the chat path, so the caller's
 * loop is unchanged. A 429 is waited out and the same call retried (at most 3 times, governor.mjs), as on the chat path.
 */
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
  {
    // 429/5xx/network are retried inside the governor (max 3, backoff + jitter, Retry-After); 401/403 stop the build.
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
    // Incident 2026-10-29 (was directive 20's "a 429 is retried until it goes through"): every attempt goes through the build's
    // governor (governor.mjs): at most 3 retries on 429/5xx/network with backoff + jitter and Retry-After honored, none on
    // 400/404, and a 401/403 or an empty quota stops the whole build. Rate-limit headers come back with every answer.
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
  if (messages?.length) { system = messages[0].content; prompt = messages.slice(1).map(m => m.content).join('\n\n'); }   // Replicate: tiers flattened, same order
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

/** Runs `work` over `items`, at most `limit` at a time. */
export async function pool(items, limit, work) {
  let at = 0;
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, async () => { while (at < items.length) await work(items[at++]); }));
}
const stat = (values, q) => {
  const v = values.filter(Number.isFinite).sort((a, b) => a - b);
  return v.length ? v[Math.min(v.length - 1, Math.ceil(q * v.length) - 1)] : 0;
};
/** The answer object in a model's reply: reasoning and code fences removed, the outermost JSON object parsed. */
export function answerOf(text) {
  const body = text.replace(/<think>[\s\S]*?<\/think>/g, '').replace(/```(?:json)?/g, '');
  // The first complete object: a reply can carry text or a second object after it.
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

const jobOf = result => result?.structuredContent ?? {};
const textOf = result => (result?.content || []).map(c => c.text).join(' ');
// The submit receipt: what was written and how many entries were rejected (each is also a Story Atom flag).
export const receiptOf = reply => reply?.structuredContent?.last_submit ?? reply?.structuredContent ?? {};
export const countOf = reply => {
  const r = receiptOf(reply);
  return Number(r.rejected_total ?? (Array.isArray(r.rejected) ? r.rejected.length : 0)) || 0;
};
export const refused = reply => reply?.isError || reply?.structuredContent?.accepted === false;
// A copy of a value that is safe to log: plain JSON; too long to keep whole -> its first 50000 characters as text.
const jsonSafe = v => { try { const t = JSON.stringify(v ?? null); return t.length > 50000 ? { truncated: t.slice(0, 50000) } : JSON.parse(t); } catch { return { unserialisable: true }; } };
const pad = n => 'time_point_' + String(n).padStart(4, '0');
// The time points a job covers: its "time_point_0001..time_point_0008" range, else the ids tagged in its source.
export const idsIn = job => {
  const m = String(job.time_points || '').match(/time_point_(\d+)\.\.time_point_(\d+)/);
  if (m) return Array.from({ length: Number(m[2]) - Number(m[1]) + 1 }, (_, i) => pad(Number(m[1]) + i));
  return [...String(job.source || '').matchAll(/\[(time_point_\d+)\]/g)].map(x => x[1]);
};
// A scoped job's time points: its "A..B" range (Story Atom writes the first and last id) read against the scope's ids in story
// order, so suffixed ids (time_point_0151_01) work. A range that does not read covers nothing, so the job is blocked, never guessed.
export const rangeIn = (range, order) => {
  const m = String(range || '').match(/^(\S+?)\.\.(\S+)$/);
  const a = m ? order.indexOf(m[1]) : -1, b = m ? order.indexOf(m[2]) : -1;
  return a < 0 || b < a ? [] : order.slice(a, b + 1);
};

const asText = v => v && typeof v === 'object' ? (Array.isArray(v) ? v.map(asText).join(', ') : Object.entries(v).filter(([, x]) => x != null && x !== '').map(([k, x]) => k + ': ' + asText(x)).join('; ')) : v;
const filled = v => !(v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length));

// Stage 1 entries against the job's own fields (job.forms[kind].fields): a key the form does not have, or an enum value it does not
// list, is not sent as a field (Story Atom would refuse the whole entry) but as a text line in the entry's notes.
const FORM_KEYS = new Set(['name', 'time_points', 'time_point', 'notes', 'node', 'expected_version']);
export function notesForMisfits(entry, fields) {
  if (!entry || typeof entry !== 'object' || !fields) return entry;
  const e = { ...entry }, lines = [];
  for (const [k, v] of Object.entries(entry)) {
    if (FORM_KEYS.has(k)) continue;
    const f = fields[k];
    if (!f) { delete e[k]; if (filled(v)) lines.push(`${k}: ${asText(v)}`); }
    else if (f.type === 'enum' && Array.isArray(f.enum) && typeof v === 'string' && v !== '' && !f.enum.includes(v)) { delete e[k]; lines.push(`${k}: ${v}`); }
  }
  if (lines.length) e.notes = [typeof e.notes === 'string' ? e.notes : null, ...lines].filter(Boolean).join('\n');
  return e;
}

const KINDS = ['characters', 'wardrobe', 'locations', 'props', 'action', 'dialogue', 'time_of_day'];
const NAMED = ['characters', 'wardrobe', 'locations', 'props'];
const text1 = v => typeof v === 'string' ? v.trim() : '';

export function cleanPropName(raw) {
  const s = text1(raw);
  const stripped = s.replace(/^(?:a|an|another|the)\s+/i, '').trim();
  return stripped.length >= 2 ? stripped : s;
}

export function isQuoteOnlyProp(propName, sliceText = '', dialogueLines = [], actionText = '') {
  if (!sliceText) return false;
  const target = cleanPropName(propName).toLowerCase();
  if (!target) return false;
  const escaped = target.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const wordRe = new RegExp(`\\b${escaped}\\b`, 'i');
  if (actionText && wordRe.test(String(actionText))) return false;
  const narrationOnly = String(sliceText)
    .replace(/“[^”]*”|"[^"]*"/g, ' ')
    .replace(/\s+/g, ' ');
  if (wordRe.test(narrationOnly)) return false;
  const quoteSpans = [...String(sliceText).matchAll(/“([^”]*)”|"([^"]*)"/g)].map(m => m[1] ?? m[2] ?? '');
  const allQuoted = [...quoteSpans, ...listOf(dialogueLines).map(text1)].join(' ');
  return wordRe.test(allQuoted);
}

// An item the model gave as a plain string or an object with a name: [name, rest-of-the-object-as-given].
const itemOf = it => {
  if (typeof it === 'string') return [text1(it), {}];
  // null = not seen (strict form): left out
  if (it && typeof it === 'object') { const { name, ...rest } = it; const out = {}; for (const [k, v] of Object.entries(rest)) if (v != null) out[k] = typeof v === 'string' ? v.trim() : v;   return [text1(name), out]; }
  return ['', {}];
};
const listOf = v => v == null || v === '' ? [] : Array.isArray(v) ? v : [v];
const countsOf = a => Object.fromEntries(KINDS.map(k => [k, k === 'action' || k === 'time_of_day' ? (text1(a?.[k]) ? 1 : 0) : listOf(a?.[k]).length]));

/**
 * One answer turned into Story Atom extract forms, WITHOUT judging content: values go through exactly as written
 * (trimmed strings). `known` is {kind: [{node?, name}]}: a name equal (Story Atom's normName) to a known node of that kind
 * is not created again, it is only referenced by name. `offered` (optional array) limits the form kinds emitted. `fieldsOf` (optional,
 * {kind: the job form's fields}): a key or enum value the form does not take is sent as text in the entry's notes, never dropped.
 */
export function stage1Forms(answer, tp, known = {}, offered = null, fieldsOf = null, sliceText = '') {
  const a = answer && typeof answer === 'object' ? answer : {};
  const has = kind => !offered || offered.includes(kind);
  const knownKeys = kind => new Set((known[kind] || []).map(n => normName(n.name)));
  const forms = {};
  const create = (kind, entry) => { if (has(kind)) (forms[kind] ||= []).push(fieldsOf?.[kind] ? notesForMisfits(entry, fieldsOf[kind]) : entry); };
  const names = { characters: [], locations: [], props: [] };
  // Nik (pronouns vs names): a pronoun or vague mention is never cast; it is a MENTION on the time point (Binding absorbs it into the named character).
  const mentions = [], mentionKeys = new Set();
  const mention = m => { const t = text1(m), k = normName(t); if (k && !mentionKeys.has(k)) { mentionKeys.add(k); mentions.push(t); } };
  for (const raw of listOf(a.mentions)) mention(typeof raw === 'string' ? raw : itemOf(raw)[0]);
  for (const kind of NAMED) {
    const seen = new Set(), have = knownKeys(kind);
    for (const raw of listOf(a[kind])) {
      const [rawName, rest] = itemOf(raw);
      const name = kind === 'props' ? cleanPropName(rawName) : rawName;
      const key = normName(name);
      if (!key || seen.has(key)) continue;
      seen.add(key);
      if (kind === 'characters' && castMention(name)) { mention(name); continue; }
      // a scene heading word alone (EXT., INT./EXT.) names no place: never a location node (the place written after it is)
      if (kind === 'locations' && headingOnly(name)) continue;
      // Quote-only props ("golden peaches", "silk crane", "fireflies") that are not already known scene props
      // become a prop_mention on the time point rather than a physical stage prop node.
      if (kind === 'props' && !have.has(key) && isQuoteOnlyProp(name, sliceText, a.dialogue, a.action)) {
        mention(`prop_mention: ${name}`);
        continue;
      }
      if (names[kind]) names[kind].push(name);
      if (!have.has(key)) create(kind, { name, ...rest, time_points: [tp] });
    }
  }
  const lines = [];
  const single = (kind, value) => {
    const name = text1(value), key = normName(name);
    if (!key) return '';
    if (!knownKeys(kind).has(key)) create(kind, { name, time_points: [tp] });
    return name;
  };
  const action = single('action', a.action);
  // Dialogue is evidence per utterance: every line is its own node entry, even a repeat or a known node's words.
  for (const raw of listOf(a.dialogue)) {
    const line = text1(raw);
    if (!normName(line)) continue;
    lines.push(line); create('dialogue', { name: line, time_points: [tp] });
  }
  const tod = single('time_of_day', a.time_of_day);
  if (has('time_point')) {
    const entry = { time_point: tp };
    if (names.locations.length) entry.location = names.locations[0];
    if (names.characters.length) entry.cast = names.characters;
    if (names.props.length) entry.props = names.props;
    if (action) entry.action = action;
    if (lines.length) entry.dialogue = lines;
    if (mentions.length) entry.mentions = mentions;
    const entries = [];
    if (Object.keys(entry).length > 1) entries.push(entry);
    // A separate entry, so a value Story Atom's enum refuses never costs the rest of the time point (transport only).
    if (tod) entries.push({ time_point: tp, time_of_day: tod });
    if (entries.length) forms.time_point = entries;
  }
  return forms;
}

// gpt-6-luna list prices (Nik, directive 20), USD per million tokens; the cost line is an estimate from measured tokens.
const PRICE = { input: num(env.PREGRAPH_STAGE1_PRICE_IN, 0.10), output: num(env.PREGRAPH_STAGE1_PRICE_OUT, 0.50) };
/** Stage 1 numbers over its CALLS (one call = up to stage1Batch time points). */
const summarise = (calls, config, started, extra = {}) => {
  const ok = calls.filter(r => !r.error), totals = ok.map(r => r.tokens.total);
  const sum = k => ok.reduce((x, r) => x + (r.tokens[k] || 0), 0);
  const starts = calls.map(r => r.started).filter(Number.isFinite), ends = calls.map(r => r.ended).filter(Number.isFinite);
  return {
    calls: calls.length, failed: calls.length - ok.length, time_points: calls.reduce((n, r) => n + r.time_points.length, 0), batch: config.stage1Batch ?? 1,
    tokens: { median: stat(totals, 0.5), p95: stat(totals, 0.95), max: Math.max(0, ...totals), total: totals.reduce((x, y) => x + y, 0) },
    input: { median: stat(ok.map(r => r.tokens.input), 0.5), max: Math.max(0, ...ok.map(r => r.tokens.input)), total: sum('input') },
    output: { median: stat(ok.map(r => r.tokens.output), 0.5), max: Math.max(0, ...ok.map(r => r.tokens.output)), total: sum('output') },
    cost_usd: Number(((sum('input') * PRICE.input + sum('output') * PRICE.output) / 1e6).toFixed(6)),
    call_ms: { median: stat(ok.map(r => r.ms), 0.5), max: Math.max(0, ...ok.map(r => r.ms)) },
    // wave_ms: first call sent -> last call answered (the model side only); wall_ms: all of Stage 1 incl. Story Atom writes.
    wave_ms: starts.length && ends.length ? Math.max(...ends) - Math.min(...starts) : 0,
    rate_limited: calls.reduce((n, r) => n + (r.rate_limited || 0), 0), rate_limited_calls: calls.filter(r => r.rate_limited).length,
    rate_wait_ms: calls.reduce((n, r) => n + (r.rate_wait_ms || 0), 0),
    limits_first: calls.find(r => r.limits && Object.keys(r.limits).length)?.limits ?? null,
    wall_ms: Date.now() - started, model: config.stage1Model, provider: config.provider, effort: config.stage1Effort, parallel: config.parallel || 'all', ...extra,
  };
};

// A batched answer's part for one time point: keyed by its id (or just its number); a one-point call is the answer itself.
const digitsOf = k => String(k).match(/(\d+)\s*\]?\s*$/)?.[1];
export function answerFor(answer, tp, n) {
  const want = Number(digitsOf(tp));
  for (const [k, v] of Object.entries(answer || {})) if (/^\W*(time_point_)?\d+\W*$/.test(k) && v && typeof v === 'object' && !Array.isArray(v) && Number(digitsOf(k)) === want) return v;
  return n <= 1 ? answer : {};
}

/**
 * One Stage 1 call: `tps` (Story Atom time points [{time_point, text}], stage1Batch of them; `tp` = one) in, one answer
 * per point out. Source as Story Atom tags it ("[time_point_0001] text" per line). 429s are waited out inside callModel;
 * one more try on any other transport failure. An unparsed reply is an empty answer ('unparsed'). One cost row per call.
 * Returns {time_points, tokens, ms, started, ended, rate_limited, limits, error?, rows: [{time_point, text, answer}]}.
 */
export async function stage1Call({ tp, tps = [tp], config = CONFIG, signal, record = async () => {}, defs, context = null }) {
  const ask = callModel;
  const n = tps.length;
  const prompt = contextBlock(context) + tps.map(t => `[${t.time_point}] ${t.text}`).join('\n');
  const d = await defsFor(config, defs);
  // Tiered path (Time Graph Tier 1 is the same for every call); legacy system prompt only when no Story Atom checkout is readable.
  const tier1 = d ? timeGraphTier1(d) : stage1Prompt(n), format = d ? timeGraphFormat(d) : null;
  const system = tier1;
  const t0 = Date.now();
  let out = null, error = '', limited = 0, waited = 0, fields = { call_type: 'time_graph', response_format: 'none' };
  // One attempt: callModel's governor already retried what may be retried (two more layers here made 6 calls per batch).
  let abort = null;
  for (let attempt = 1; attempt <= 1 && !out; attempt++) {
    if (signal?.aborted) { error = 'aborted'; break; }
    try {
      const r = d
        ? await tieredCall(ask, { callType: 'time_graph', tier1, tier2: '', tier3: prompt, format, model: config.stage1Model, effort: config.stage1Effort, maxTokens: config.stage1MaxTokens * n, verbosity: 'low', signal, config })
        : { out: await ask({ model: config.stage1Model, system, prompt, effort: config.stage1Effort, maxTokens: config.stage1MaxTokens * n, verbosity: 'low', signal, config }) };
      out = r.out; if (r.fields) fields = r.fields;
    }
    catch (e) { error = e.message; limited += e.limited || 0; waited += e.waited || 0; if (e?.buildAbort) abort = e; if (!e.transport || signal?.aborted) break; }
  }
  if (!d) fields = { ...usageFields(out, 'time_graph', tier1, ''), response_format: 'none' };
  const ended = Date.now(), ms = ended - t0;
  limited += out?.rate_limited || 0; waited += out?.rate_wait_ms || 0;
  let answer = {}, outcome = out ? 'answered' : 'failed', estimated = false, input = out?.input, output = out?.output;
  if (out) {
    try { answer = keyedAnswer(answerOf(out.text), tps); } catch { answer = {}; outcome = 'unparsed'; }
    if (input === undefined) { input = countTokens(system) + countTokens(prompt); estimated = true; }
    if (output === undefined) { output = countTokens(out.text); estimated = true; }
  }
  const tokens = { input: input ?? 0, output: output ?? 0, total: (input ?? 0) + (output ?? 0) };
  const rows = tps.map(t => ({ time_point: t.time_point, text: t.text, answer: answerFor(answer, t.time_point, n) }));
  // Time Graph has no snapshot (no existing nodes), so every name in the answer is new by definition.
  const news = rows.flatMap(r => ['characters', 'locations', 'props', 'wardrobe'].flatMap(k => listOf(r.answer?.[k]).map(x => itemOf(x)[0])));
  await record({ kind: 'model', stage: 'stage1', provider: config.provider, model: config.stage1Model, effort: config.stage1Effort, time_point: tps[0]?.time_point,
    time_points: tps.map(t => t.time_point), batch: n, ...fields, ...newVsReused({ news }, new Set(), new Set()),
    input_tokens: tokens.input, output_tokens: tokens.output, total_tokens: tokens.total, ...(estimated ? { tokens_estimated: true } : {}),
    ...(out?.reasoning !== undefined ? { reasoning_tokens: out.reasoning } : {}), ms, started_at: new Date(t0).toISOString(), outcome, ...(out ? {} : { reason: error || 'failed' }),
    ...(limited ? { rate_limited: limited, rate_wait_ms: waited } : {}), ...(out?.limits && Object.keys(out.limits).length ? { limits: out.limits } : {}),
    items: n <= 1 ? countsOf(answer) : Object.fromEntries(rows.map(r => [r.time_point, countsOf(r.answer)])),
    answer, raw: String(out?.text ?? '').slice(0, 2000 * n) });
  return { time_points: tps.map(t => t.time_point), tokens, ms, started: t0, ended, rate_limited: limited, rate_wait_ms: waited, limits: out?.limits ?? null,
    ...(out ? {} : { error: error || 'failed' }), ...(abort ? { abort } : {}), rows,
    // the one-point shape, kept for callers of a single time point
    ...(n === 1 ? { time_point: tps[0].time_point, text: tps[0].text, answer } : {}) };
}
/** Story Atom time points cut into Stage 1 calls of `size` consecutive points. */
export const batchesOf = (tps, size = 1) => Array.from({ length: Math.ceil(tps.length / size) }, (_, i) => tps.slice(i * size, i * size + size));
const limitOf = (config, n) => Math.min(n, config.parallel > 0 ? config.parallel : config.maxInFlight ?? GOVERNOR_DEFAULTS.maxInFlight);

/**
 * Offline measurement: the text cut into Story Atom's time points, stage1Batch per call, all calls in one wave
 * (or a pool of `parallel`). Returns {windows: [{time_point, text, answer, tokens, ms, error?}], calls, summary}.
 */
export async function stage1Windows({ text, report = () => {}, record = async () => {}, signal, config = CONFIG }) {
  const points = timePointsOf(text), started = Date.now(), batches = batchesOf(points, config.stage1Batch ?? 1), calls = new Array(batches.length);
  report({ type: 'stage1', windows: points.length, calls: batches.length, parallel: limitOf(config, batches.length) });
  let finished = 0;
  await pool(batches.map((b, i) => [b, i]), limitOf(config, batches.length), async ([b, i]) => {
    calls[i] = await stage1Call({ tps: b, config, signal, record });
    report({ type: 'windows_done', done: ++finished, of: batches.length });
  });
  const windows = calls.flatMap(c => c.rows.map(r => ({ ...r, tokens: c.tokens, ms: c.ms, ...(c.error ? { error: c.error } : {}) })));
  const summary = summarise(calls, config, started);
  await record({ kind: 'stage1_summary', ...summary });
  return { windows, calls, summary };
}
export const stage1TimePoints = stage1Windows;

// The source text of some time points, in story order (story_atom_source, at most 96 per call).
const sourceOfIds = async (client, project, ids) => {
  const out = [];
  for (let i = 0; i < ids.length; i += 96) for (const s of jobOf(await client.call('story_atom_source', { project_id: project, time_points: ids.slice(i, i + 96) })).source ?? []) out.push(s);
  return out.sort((a, b) => a.order - b.order);
};

/**
 * add-source, the job is not at extract: the place of each scope time point, read from its own text. A point inserted between
 * existing ones sits below Story Atom's extract cursor, so Stage 1 never reads it. Here the Stage 1 call (same prompt, model,
 * effort and record as stage1Call) reads each point's place, and only `location` is written, through story_atom_change with the
 * time point form (the way Binding writes time_of_day). A point whose text names no place keeps location null: no carry from a
 * neighbour, and the form's suggested place is never used. A place that is not a node yet is written as a location node in the
 * same change, because the time point form refers to nodes by id or name. Returns {placed, unplaced, failed, written, rejected, error?}.
 */
export async function placeScope({ client, project, scope, config = CONFIG, signal, record = async () => {}, report = () => {}, context = null }) {
  const texts = await sourceOfIds(client, project, [...scope]);
  const graph = jobOf(await client.call('story_atom_graph', { project_id: project }));
  const known = { locations: (graph.nodes ?? []).filter(n => n.kind === 'locations' && !n.retired).map(n => ({ node: n.id, name: n.name })) };
  const batches = batchesOf(texts, config.stage1Batch ?? 1), rows = [], failed = [];
  await pool(batches, limitOf(config, batches.length), async b => {
    if (signal?.aborted) return;
    const call = await stage1Call({ tps: b, config, signal, record, context });
    if (call.error) failed.push(...b.map(t => t.time_point));
    rows.push(...call.rows);
  });
  if (signal?.aborted) return { placed: [], unplaced: [], failed, written: 0, rejected: [], aborted: true };
  const order = texts.map(t => t.time_point);
  rows.sort((a, b) => order.indexOf(a.time_point) - order.indexOf(b.time_point));
  const tpEntries = [], newLocs = new Map();
  for (const row of rows) {
    const f = stage1Forms(row.answer, row.time_point, known, ['time_point', 'locations'], null, row.text ?? '');
    const hit = (f.time_point ?? []).find(e => e.location);
    if (!hit) continue;
    tpEntries.push({ time_point: row.time_point, location: hit.location });
    for (const l of f.locations ?? []) {
      const seen = newLocs.get(normName(l.name));
      if (seen) seen.time_points = [...new Set([...seen.time_points, ...l.time_points])];
      else newLocs.set(normName(l.name), { ...l });
    }
  }
  const placed = tpEntries.map(e => e.time_point), unplaced = order.filter(id => !placed.includes(id));
  const forms = {};
  if (newLocs.size) forms.locations = [...newLocs.values()];
  if (tpEntries.length) forms.time_point = tpEntries;
  let written = 0, rejected = [], error = null;
  if (tpEntries.length) {
    try {
      const reply = await client.call('story_atom_change', { project_id: project, forms });
      const sc = reply?.structuredContent ?? {};
      written = sc.written ?? 0;
      rejected = [...(Array.isArray(sc.rejected) ? sc.rejected : []), ...(Array.isArray(sc.rejected_kinds) ? sc.rejected_kinds : [])];
      if (reply?.isError) error = String(reply.content?.[0]?.text ?? 'refused').slice(0, 600);
    } catch (e) { error = String(e.message).slice(0, 600); }
  }
  await record({ kind: 'place_change', stage: 'place', project, sent: { time_point: tpEntries.length, locations: newLocs.size }, placed, unplaced, failed, written, rejected: rejected.length, ...(error ? { error } : {}) });
  report({ type: 'place', placed: placed.length, unplaced: unplaced.length, failed: failed.length });
  return { placed, unplaced, failed, written, rejected, ...(error ? { error } : {}) };
}

/**
 * Runs a project's pregraph: Stage 1 (Time Graph) then Stage 2 (Graph Binding), then the empty close-out submits.
 * `client.call(name, args)` calls Story Atom as the person. `report(event)` gets progress; `record(entry)` gets every
 * model call for the cost log. Story Atom's validator findings at the end are returned as information (`validator`),
 * never acted on. The time point texts are always read from Story Atom.
 */
export async function runPregraph(args) {
  const base = args.config ?? (args.replicateToken ? { ...CONFIG, replicateToken: args.replicateToken } : CONFIG);
  const ready = providerReady(base);
  if (!ready.ok && !base.callModel) throw new Error('missing ' + ready.missing_key_name);
  // Incident 2026-10-29: one governor per build (governor.mjs). Every model call of this build, Stage 1 and Binding, shares
  // its in-flight cap and call budget; a 401/403, an empty quota, a spent budget or a non-allow-listed model aborts the build.
  const ctl = new AbortController();
  if (args.signal) { if (args.signal.aborted) ctl.abort(); else args.signal.addEventListener('abort', () => ctl.abort(), { once: true }); }
  const governor = base.governor ?? createGovernor({ maxInFlight: base.maxInFlight, budget: base.callBudget, models: allowedModels(base), signal: args.signal,
    ...(base.providerTaskLedger ? { maxRetries: 0 } : {}),
    onRetry: e => args.report?.({ type: 'model_retry', ...e }) });
  governor.signal.addEventListener('abort', () => ctl.abort(), { once: true });
  const config = { ...base, governor };
  const stopped = () => {
    const r = governor.reason;
    // A stopped build is never done, whatever the body returned (2026-10-29: an auth abort ended done and read "graph ready").
    const reason = r.message, out = { done: false, blocked: true, abort: r.code, reason, calls: governor.stats() };
    args.report?.({ type: 'blocked', abort: r.code, reason, calls: out.calls });
    return out;
  };
  let result;
  try { result = await pregraphBody({ ...args, config, signal: ctl.signal }); }
  catch (e) { if (e?.buildAbort && governor.aborted && governor.reason.code !== 'aborted') return stopped(); throw e; }
  if (governor.aborted && governor.reason.code !== 'aborted') return { ...result, ...stopped(), time_points: result?.time_points ?? 0 };
  await args.record?.({ kind: 'model_calls', ...governor.stats() });
  return { ...result, calls: governor.stats() };
}

async function pregraphBody({ client, project, report = () => {}, record = async () => {}, signal, stage1Only = false, scope, config, context = null, checkpoint }) {
  const ask = callModel;
  const tally = { time_points: 0, flagged: 0, jobs: 0 };
  const result = (extra, summary) => ({ ...extra, stage1: summary ?? null, ...tally });
  const aborted = () => signal?.aborted;

  // A build that can never start does not wait forever (2026-10-30: a retry polled a project with 0 time points for hours).
  // Only a running ingest is waited on, up to waitMaxMs. No source, a failed ingest or no actionable job stops the build with
  // that reason once it has held for waitBlockedMs (an ingest that just started may answer once before its run is listed).
  const STOP = { waiting_for_source: ['PREGRAPH_NO_SOURCE', 'the project has no source text to build from'],
    ingest_failed: ['PREGRAPH_INGEST_FAILED', 'the source could not be read into time points'] };
  const next = async () => {
    const t0 = Date.now();
    let heldSince = null;
    for (;;) {
      const job = jobOf(await client.call('story_atom_next', { project_id: project }));
      if (job.done || job.graph_done || job.stage === 'repair' || (job.job && job.forms)) return job;
      const ingesting = job.status === 'running';
      const held = STOP[job.stage] ?? (!ingesting && job.blocked === true ? ['PREGRAPH_NO_JOB', 'Story Atom offered no job to work on'] : null);
      heldSince = held ? heldSince ?? Date.now() : null;
      const [code, why] = held && Date.now() - heldSince >= (config.waitBlockedMs ?? 5000) ? held
        : Date.now() - t0 >= (config.waitMaxMs ?? 600000) ? ['PREGRAPH_WAIT_TIMEOUT', 'the source was still being read after ' + Math.round((Date.now() - t0) / 1000) + ' s'] : [];
      if (code) {
        report({ type: 'blocked', stage: job.stage ?? (ingesting ? 'ingest' : null), abort: code, reason: 'The build cannot start: ' + why + '.' });
        throw new Error(code);
      }
      // While the source is still being cut, next answers with the run's status.
      report({ type: 'waiting', status: job.loop_status ?? null });
      await sleep(config.waitPollMs ?? 500);   // was 3 s: the cut of a script now lands in a few seconds
    }
  };
  const done = job => job.done || job.graph_done;
  // Each accepted submit returns the next job; use it when it is complete, else ask.
  const after = async reply => { const n = reply?.structuredContent?.next; return n && n.job && n.forms ? n : next(); };
  // Transport recovery, not a validator: Story Atom can answer a submit INTERNAL_ERROR after its writes landed. Ask next:
  // a moved cursor means the write landed (go on with that job, empty receipt); an unmoved one gets the SAME forms once more
  // (Story Atom's already_applied guard makes that safe). A second failure stays a refusal. Forms are never changed.
  const submit = async (job, forms, extra = {}) => {
    const args = { project_id: project, job: job.job, forms, ...extra };
    // Seen live (directive 20 run): a large save outlasted the operator's 120 s wait for Story Atom's answer while Story
    // Atom kept writing. A timed-out or dropped answer is the same case as INTERNAL_ERROR, with a longer watch: the write
    // may still be running, and a resubmit while it runs would write the forms twice.
    let reply, lost = false;
    try { reply = await client.call('story_atom_submit', args); }
    catch (error) {
      if (aborted() || !/timeout|timed out|network|fetch failed|socket|ECONNRESET/i.test(String(error?.message))) throw error;
      lost = true;
      report({ type: 'submit_answer_lost', job: job.job, reason: String(error.message).slice(0, 200) });
    }
    if (!lost && reply?.structuredContent?.code !== 'INTERNAL_ERROR') return { reply };
    // Story Atom answers an idempotent replay from its receipt. After one lost receipt, further ambiguity blocks the run.
    const waitMs = extra.batch_time_points ? -1 : lost ? config.recoverLostWaitMs ?? 10000 : config.recoverWaitMs ?? 10000, pollMs = config.recoverPollMs ?? 2000, t0 = Date.now();
    for (; waitMs >= 0;) {
      const moved = await next();
      if (done(moved) || moved.job !== job.job) {
        report({ type: 'internal_error_recovered', job: job.job, waited_ms: Date.now() - t0 });
        return { reply: { structuredContent: { accepted: true } }, recovered: true, moved };
      }
      if (Date.now() - t0 >= waitMs || aborted()) break;
      await sleep(pollMs);
    }
    if (extra.batch_time_points) {
      // A batch replay is safe and bounded to one resubmit; further ambiguity blocks the run.
      for (let n = 1; ; n++) {
        try { return { reply: await client.call('story_atom_submit', args) }; }
        catch (error) {
          if (aborted() || !/timeout|timed out|network|fetch failed|socket|ECONNRESET/i.test(String(error?.message))) throw error;
          if (n >= 1) {
            report({ type: 'submit_outcome_ambiguous', job: job.job, reason: String(error.message).slice(0, 200) });
            return { reply: { isError: true, content: [{ text: 'submit outcome is still ambiguous after one safe replay' }] } };
          }
          report({ type: 'submit_answer_lost', job: job.job, reason: String(error.message).slice(0, 200), resubmit: n });
          await sleep(Math.min(30000, (config.resubmitBaseMs ?? 1000) * 2 ** n));
        }
      }
    }
    try { reply = await client.call('story_atom_submit', args); }
    catch (error) {
      if (aborted() || !/timeout|timed out|network|fetch failed|socket|ECONNRESET/i.test(String(error?.message))) throw error;
      report({ type: 'submit_outcome_ambiguous', job: job.job, reason: String(error.message).slice(0, 200) });
      return { reply: { isError: true, content: [{ text: 'submit outcome is still ambiguous after one safe replay' }] } };
    }
    if (reply?.structuredContent?.already_applied && reply.structuredContent.accepted === false) {
      report({ type: 'internal_error_recovered', job: job.job, waited_ms: Date.now() - t0, replay: true });
      return { reply: { structuredContent: { accepted: true, last_submit: reply.structuredContent.last_submit } }, recovered: true, moved: await next() };
    }
    return { reply };
  };
  const blockedBy = (job, reply, summary) => {
    const reason = textOf(reply).slice(0, 600) || 'submit refused';
    report({ type: 'blocked', job: job.job, reason, ...tally });
    return result({ blocked: true, job: job.job, reason }, summary);
  };

  // The place summary of a scoped run (null when the run had no place step).
  const placeOf = p => (p ? { place: { placed: p.placed.length, unplaced: p.unplaced.length, failed: p.failed.length, written: p.written } } : {});
  let job = await next();
  let summary = null, place = null;
  // A resumed run whose first job is already past Stage 1 (Story Atom's cursor is ahead): Stage 1 does not run again.
  if (done(job) || (job.stage && job.stage !== 'extract')) report({ type: 'stage1_skipped', stage: job.stage ?? null });
  const ownersSeen = [], presenceSeen = [];

  // add-source (scope) and the job is not extract: the place of each new time point, read from its own text, before Binding.
  if (scope && !done(job) && job.stage !== 'extract') {
    try { place = await placeScope({ client, project, scope, config, signal, record, report, context }); }
    catch (error) { report({ type: 'blocked', job: job.job, reason: error.message }); return result({ blocked: true, job: job.job, reason: error.message }); }
    if (aborted()) return result({ stopped: true });
    if (place.error) { const reason = 'place write refused: ' + place.error; report({ type: 'blocked', job: job.job, reason }); return result({ blocked: true, job: job.job, reason }); }
  }

  if (!done(job) && job.stage === 'extract') {
    // ---- Stage 1 ------------------------------------------------------------------------------------------------
    // Scoped (add-source): Stage 1 reads the scope's time points only. Unscoped: every time point from the job's first one.
    const first = scope ? 0 : Number(String(idsIn(job)[0] || '').match(/(\d+)$/)?.[1]) || 1;
    let texts;
    try {
      let ids;
      if (scope) ids = [...scope];
      else {
        const total = Number(jobOf(await client.call('story_atom_projects', { action: 'open', project_id: project })).time_points) || 0;
        ids = Array.from({ length: Math.max(0, total - first + 1) }, (_, i) => pad(first + i));
      }
      if (config.callBudget === CONFIG.callBudget) config.governor?.raise?.(ids.length * CALLS_PER_TIME_POINT);   // an explicit budget stays as set
      texts = [];
      for (let i = 0; i < ids.length; i += 96) for (const s of jobOf(await client.call('story_atom_source', { project_id: project, time_points: ids.slice(i, i + 96) })).source ?? []) texts.push(s);
      texts.sort((a, b) => a.order - b.order);
    } catch (error) { report({ type: 'blocked', job: job.job, reason: error.message }); return result({ blocked: true, job: job.job, reason: error.message }); }
    const idsOf = scope ? job => rangeIn(job.time_points, texts.map(t => t.time_point)) : idsIn;

    // Stage 1's own abort: any early return stops the calls still running.
    const ctl = new AbortController();
    signal?.addEventListener('abort', () => ctl.abort());
    const started = Date.now(), rows = [], waiting = new Map();
    let submitMs = 0;
    for (const t of texts) { let resolve; const promise = new Promise(r => { resolve = r; }); waiting.set(t.time_point, { promise, resolve }); }
    // Directive 20: stage1Batch time points per call, every call in one wave (parallel 0 = all at once).
    const batches = batchesOf(texts, config.stage1Batch ?? 1), limit = limitOf(config, batches.length);
    report({ type: 'stage1', windows: texts.length, calls: batches.length, batch: config.stage1Batch ?? 1, parallel: limit });
    // ready: answered rows not saved yet (batch save); wake: the batch saver waiting for the next answers
    const ready = [];
    let settledBatches = 0;
    let wake = null;
    const fan = pool(batches, limit, async b => {
      let call = await stage1Call({ tps: b, config, signal: ctl.signal, record, context });
      // The provider-task ledger owns the only automatic retry and shares its two-attempt cap across layers.
      rows.push(call);
      for (const row of call.rows) waiting.get(row.time_point).resolve(row);
      ready.push(...(call.error ? [] : call.rows));
      settledBatches++;
      if (wake) { const w = wake; wake = null; w(); }
      if (rows.length === batches.length) report({ type: 'stage1_wave_done', calls: rows.length, wave_ms: Date.now() - started });
    });
    fan.catch(() => {});
    const bail = extra => { ctl.abort(); return result(extra); };

    // One submit's forms from answered rows (story order); owners and presence are kept for the writes after Stage 1.
    const formsOf = (job, answered) => {
      const offered = Object.keys(job.forms || {});
      const known = {}, fieldsOf = {};
      for (const k of KINDS) if (job.forms?.[k]) known[k] = job.forms[k].known_nodes || [];
      for (const [k, v] of Object.entries(job.forms || {})) if (v?.fields && typeof v.fields === 'object') fieldsOf[k] = v.fields;
      const forms = {};
      const knownPropKeys = new Set((known.props || []).map(n => normName(n.name)));
      for (const row of answered) {
        if (Array.isArray(row.answer?.owners)) for (const o of row.answer.owners) if (o && typeof o === 'object') ownersSeen.push({ time_point: row.time_point, of: o.of, rel: o.rel, who: o.who });
        for (const kind of NAMED) for (const raw of listOf(row.answer?.[kind])) {
          const [rawName] = itemOf(raw);
          const name = kind === 'props' ? cleanPropName(rawName) : rawName;
          if (!normName(name) || (kind === 'characters' && castMention(name))) continue;
          if (kind === 'props' && !knownPropKeys.has(normName(name)) && isQuoteOnlyProp(name, row.text ?? '', row.answer?.dialogue, row.answer?.action)) continue;
          presenceSeen.push({ time_point: row.time_point, kind, name });
        }
        const f = stage1Forms(row.answer, row.time_point, known, offered, fieldsOf, row.text ?? '');
        for (const [kind, list] of Object.entries(f)) {
          if (kind === 'time_point') forms.time_point = [...(forms.time_point || []), ...list];
          else if (kind === 'dialogue') forms.dialogue = [...(forms.dialogue || []), ...list];
          else {
            // Same name from another time point of this submit: merge its time_points into the first entry (each keeps its tag).
            const mine = forms[kind] || (forms[kind] = []);
            for (const e of list) {
              const first = mine.find(m => normName(m.name) === normName(e.name));
              if (first) first.time_points = [...new Set([...(first.time_points || []), ...(e.time_points || [])])];
              else mine.push(e);
            }
          }
        }
      }
      return forms;
    };

    // TIME GRAPH BATCH SAVE (Nik): answers wait in memory as calls finish; one writer saves whatever is ready as ONE batch
    // (batch_time_points), so one write is in flight at a time and each write carries everything that arrived meanwhile.
    // Each saved batch is one 'stage1_batch_saved' event (one patch for the Studio). Failed calls already went again alone
    // in the wave (stage1Retries). Used when Story Atom offers it (job.windows) on an unscoped run; otherwise the per-job
    // loop below runs as before.
    if (!scope && job.windows && config.stage1Batching !== false) {
      const order = new Map(texts.map((t, i) => [t.time_point, i])), total = texts.length;
      let saved = 0;
      while (saved < total && (settledBatches < batches.length || ready.length > 0)) {
        if (aborted()) return bail({ stopped: true });
        if (!ready.length) {
          if (settledBatches >= batches.length) break;
          await new Promise(r => { wake = r; signal?.addEventListener('abort', () => r()); });
        }
        if (aborted()) return bail({ stopped: true });
        if (!ready.length) continue;
        // at most stage1SaveMax time points per write (story order): every saved batch lands whole well inside Story Atom's
        // answer window, even when Story Atom writes row by row (seen live: 834 points in one write ran for many minutes)
        ready.sort((a, b) => order.get(a.time_point) - order.get(b.time_point));
        const take = ready.splice(0, Math.max(1, config.stage1SaveMax ?? 16));
        const forms = formsOf(job, take), ids = take.map(r => r.time_point);
        const s0 = Date.now();
        const { reply, recovered, moved } = await submit(job, forms, { batch_time_points: ids });
        const saveMs = Date.now() - s0;
        submitMs += saveMs;
        if (refused(reply)) return blockedBy(job, reply);
        saved += take.length;
        tally.flagged += countOf(reply); tally.jobs++; tally.time_points += take.length;
        await record({ kind: 'stage1_submit', project, job: job.job, batch: ids.length, sent: Object.fromEntries(Object.entries(forms).map(([k, v]) => [k, v.length])), written: receiptOf(reply).written, rejected: countOf(reply),
          offered: Object.keys(job.forms || {}), forms, receipt: jsonSafe(receiptOf(reply)), ms: saveMs, ...(recovered ? { recovered: true } : {}) });
        report({ type: 'stage1_batch_saved', ...tally, time_points: ids, saved, of: total, save_ms: saveMs });
        const n = recovered ? moved : reply?.structuredContent?.next;
        if (n?.job && n.forms) job = n;   // fresh known_nodes for the next batch, or the job after Stage 1
        else if (saved >= total) job = await next();
      }
      if (job.stage === 'extract' && !rows.some(call => call.error)) job = await next();
    }

    // Same-kind same-name reconcile is Story Atom's own: each job's forms carry known_nodes, rebuilt from the graph
    // after every submit, so a name Story Atom already holds is referenced, never created again.
    while (!done(job) && job.stage === 'extract' && !rows.some(call => call.error)) {
      if (aborted()) return bail({ stopped: true });
      const ids = idsOf(job), unknown = ids.filter(id => !waiting.has(id));
      if (!ids.length || unknown.length) { const reason = 'job covers unknown time points: ' + (unknown.join(', ') || job.time_points); report({ type: 'blocked', job: job.job, reason }); return bail({ blocked: true, job: job.job, reason }); }
      const answered = await Promise.race([Promise.all(ids.map(id => waiting.get(id).promise)), new Promise(r => { if (signal?.aborted) r(null); else signal?.addEventListener('abort', () => r(null)); })]);
      if (!answered || aborted()) return bail({ stopped: true });
      const failedAnswers = answered.filter(row => row.error);
      if (failedAnswers.length) {
        await fan;
        const provider_task_failures = await config.providerTaskLedger?.failures?.() ?? [];
        report({ type: 'stage1_blocked', failed_time_points: failedAnswers.map(row => row.time_point), provider_task_failures });
        return bail({ blocked: true, stage: 'stage1_retry_required', failed_time_points: failedAnswers.map(row => row.time_point), provider_task_failures });
      }
      const forms = formsOf(job, answered);
      const s0 = Date.now();
      const { reply, recovered, moved } = await submit(job, forms);
      submitMs += Date.now() - s0;
      if (refused(reply)) { const r = blockedBy(job, reply); ctl.abort(); return r; }
      tally.flagged += countOf(reply); tally.jobs++; tally.time_points += ids.length;
      await record({ kind: 'stage1_submit', project, job: job.job, sent: Object.fromEntries(Object.entries(forms).map(([k, v]) => [k, v.length])), written: receiptOf(reply).written, rejected: countOf(reply),
        offered: Object.keys(job.forms || {}), forms, receipt: jsonSafe(receiptOf(reply)), ...(recovered ? { recovered: true } : {}) });
      report({ type: 'progress', job: job.job, stage: 'stage1', ...tally });
      job = recovered ? moved : await after(reply);
    }
    await fan;
    summary = summarise(rows, config, started, { submits: tally.jobs, submit_ms: submitMs });
    await record({ kind: 'stage1_summary', ...summary });
    if (summary.failed) report({ type: 'windows_failed', failed: summary.failed, of: summary.calls });
    if (summary.failed) {
      const provider_task_failures = await config.providerTaskLedger?.failures?.() ?? [];
      report({ type: 'stage1_blocked', failed_time_points: rows.filter(call => call.error).flatMap(call => call.time_points), provider_task_failures });
      return result({ blocked: true, stage: 'stage1_retry_required', failed: summary.failed, provider_task_failures }, summary);
    }
  }
  try { await writePresence({ client, project, presence: presenceSeen, record, report, defs: config.defs }); } catch (e) { report({ type: 'time_graph_presence_failed', error: String(e?.message ?? e) }); }
  try { await writeOwners({ client, project, owners: ownersSeen, record, report, defs: config.defs }); } catch (e) { report({ type: 'time_graph_owners_failed', error: String(e?.message ?? e) }); }
  if (stage1Only) { report({ type: 'stage1_done', ...tally }); return result({ stage1_done: true, ...placeOf(place) }, summary); }

  // ---- Stage 2: Graph Binding (studio/skill/binding.mjs) --------------------------------------------------------------
  let binding = null;   // runBinding's answer: its per-step stats travel on the result (binding_round1), nothing else changes
  if (config.governor?.aborted) return result({ stopped: true }, summary);
  if (!done(job)) {
    const { runBinding } = await import('./skill/binding.mjs');
    const t2 = Date.now();
    // 'stage2_mode' is the event Binding starts with (the Studio's progress and resume key on it)
    report({ type: 'stage2_mode', mode: 'binding' });
    binding = await runBinding({ client, project, ask, config, record, report, signal, ...(scope ? { scope } : {}), ...(context ? { context } : {}), ...(checkpoint ? { checkpoint } : {}) });
    await record({ kind: 'stage2_mode_done', mode: 'binding', project, ms: Date.now() - t2 });
    const provider_task_failures = await config.providerTaskLedger?.failures?.() ?? [];
    if (provider_task_failures.length) {
      report({ type: 'binding_blocked', provider_task_failures });
      return result({ blocked: true, stage: 'binding_retry_required', provider_task_failures }, summary);
    }
    // Close-out: Binding writes through story_atom_change, which does not move Story Atom's cursor. Walk the cursor
    // to the end with EMPTY submits (no model calls, nothing written) so the project ends done like any run.
    while (!done(job) && job.stage !== 'repair') {
      if (aborted()) return result({ stopped: true }, summary);
      const { reply, recovered, moved } = await submit(job, {});
      await record({ kind: 'stage2_closeout', job: job.job, stage: job.stage, project, ...(refused(reply) ? { refused: true, refusal: textOf(reply).slice(0, 600) } : {}), ...(recovered ? { recovered: true } : {}) });
      if (refused(reply)) return blockedBy(job, reply, summary);
      job = recovered ? moved : await after(reply);
    }
  }

  // Story Atom ends either done:true (stage 'satisfied', validation problems as information) or the old 'repair' stop.
  // Story Atom's validator findings after the pass: counted by kind, reported, never repaired here.
  const validator = {};
  // A node with empty born_from whose allowed parent kinds do not exist in the graph at all (Time Graph builds only the lower
  // levels) is counted apart as `<kind>_no_parent_nodes`: no edge could have been written, so it is not an edge-writing miss.
  for (const p of job.validation?.problems ?? []) { const k = p.no_candidates ? p.kind + '_no_parent_nodes' : p.kind; validator[k] = (validator[k] || 0) + 1; }
  const info = { story_atom_stage: done(job) ? 'satisfied' : job.stage, validator };
  report({ type: 'done', ...info, ...tally });
  return result({ done: true, ...info, ...placeOf(place), ...(binding?.round1 ? { binding_round1: binding.round1 } : {}) }, summary);
}
