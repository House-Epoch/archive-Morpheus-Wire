// The Story Atom pregraph, unchanged, plus ONE addition: Stage 1 fan-out. The Morpheus agent (the Studio's Grok chat)
// launches it and Story Atom's own cloud operations run exactly as for any host. Story Atom owns segmentation (25-word
// time points), job order, ids, graph writes, validator and cursor. This file supplies only the answers.
//   Stage 1 (Cloud lean fan-out): Story Atom's extract jobs are one time point each. Every pending time point is one
//   tiny model call (STAGE1_PROMPT + "[time_point_id] text", no history), all in parallel (a bounded pool). The answers
//   are written to Story Atom as extract forms STRICTLY in Story Atom's job order, whatever order the calls finish in.
//   Values go through exactly as the model wrote them (Nik 20:56, 21:00): no checks, no filters, no dropped items.
//   Then Story Atom's own remaining jobs in its own order (cleanup, l5_pass, living_stage / rehydrate, anything else):
//   each job is ONE call carrying Story Atom's job exactly as returned (instructions, time points, source, forms,
//   option lists), at high effort, and its answer is submitted as given. Rejected entries are Story Atom flags and the
//   cursor moves on; a refused submit (wrong job, graph done, malformed forms) is recorded as given and the run stops
//   blocked. Nothing is ever re-submitted or swapped for an empty answer (13d).
// No repair rounds, no validator gating, no retries, no stall logic (Nik 20:17, 20:18): the model's answer is trusted, a
// failed call or a refused write is logged, and whatever Story Atom's validator reports at the end is information only
// (Nik 21:01). Every model call is recorded with its measured tokens.
import { contextBlock } from './skill/context-block.mjs';
import { normName, countTokens, timePointsOf } from './windows.mjs';
import { writePresence, writeOwners } from './time-graph-owners.mjs';
import { loadDefs, schemaBlock, tier1Text, loadPrompt, tieredCall, usageFields, newVsReused, S, castMention } from './skill/schema.mjs';
import { headingOnly } from './skill/places.mjs';

const env = process.env;
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && Number.isFinite(n) ? n : d; };
// an on/off env switch with a default: '1' on, '0' off, unset -> the default
const flag = (v, d) => (v === undefined || v === '' ? d : v === '1');
// Binding v2 "Clean Gold" (2026-10-25; EXP-004 + EXP-008, proven on test five against gold): the default binding profile.
// BINDING_PROFILE=classic restores the binding as it was before (every switch below off, 8 read rounds).
const CLEAN_GOLD = env.BINDING_PROFILE !== 'classic';
export const CONFIG = {
  provider: (env.PREGRAPH_PROVIDER || 'openai') === 'openai' ? 'openai' : 'replicate',
  // Directive 8: gpt-6-luna for both. repairModel / repairEffort keep their old names (the server reports them) but
  // mean Story Atom's remaining jobs after Stage 1 (cleanup, l5_pass, living stage), at high effort.
  stage1Model: env.PREGRAPH_STAGE1_MODEL || 'gpt-6-luna',
  repairModel: env.PREGRAPH_REPAIR_MODEL || 'gpt-6-luna',
  // Stage 1 runs at 'low' by default (live reasoning_effort enum: none|low|medium|high|xhigh); override with PREGRAPH_STAGE1_EFFORT.
  stage1Effort: env.PREGRAPH_STAGE1_EFFORT || 'low',
  repairEffort: env.PREGRAPH_REPAIR_EFFORT || 'high',
  // Stage 2 mode after Stage 1 (DEFAULT 'binding': Time Graph -> Graph Binding R1 + R2 = MVG, Lead decision). Others: 'cloud' (this file's sequential loop), 'cloud-parallel' or 'proposed4' (studio/stage2-modes.mjs).
  stage2Mode: env.PREGRAPH_STAGE2_MODE || 'binding',
  // Nik (FINAL): Graph Binding = two full passes R1 -> R2 -> R1 -> R2, one call per row or chunk, no tie-break.
  bindingPasses: num(env.BINDING_PASSES, 2),
  bindingDoubled: env.BINDING_DOUBLED === '1',
  // Binding v2 "Clean Gold" switches (each can be set alone with its env var):
  //   names first: deterministic merges (studio/skill/merge-rules.mjs: surnames, named place fragments and their chain) checked by one agent call
  //   no props call: props keep the Time Graph's nodes and nearby links
  //   places evidence: the places list call carries the code's per-place evidence (locationEvidence), reading capped at 2 rounds
  bindingProfile: CLEAN_GOLD ? 'clean-gold' : 'classic',
  bindingMergeRules: flag(env.BINDING_MERGE_RULES, CLEAN_GOLD),
  bindingSkipProps: flag(env.BINDING_SKIP_PROPS, CLEAN_GOLD),
  bindingListEvidence: flag(env.BINDING_LIST_EVIDENCE, CLEAN_GOLD),
  bindingToolRounds: env.BINDING_TOOL_ROUNDS ? num(env.BINDING_TOOL_ROUNDS, 8) : (CLEAN_GOLD ? 2 : undefined),
  // Time Graph: a failed call goes again alone, up to this many times, inside the wave.
  stage1Retries: num(env.PREGRAPH_STAGE1_RETRIES, 2),
  // Time Graph batch save: the most time points one Story Atom write carries.
  stage1SaveMax: num(env.PREGRAPH_STAGE1_SAVE_MAX, 1000),
  // Directive 20: the whole script in one wave. 0 = every Stage 1 call at once; a positive number caps the pool.
  parallel: num(env.PREGRAPH_PARALLEL, 0),
  // Directive 20: time points per Stage 1 call (each still tagged with its own id, as in an SA_EXTRACT_WINDOW job).
  stage1Batch: Math.max(1, num(env.PREGRAPH_STAGE1_BATCH, 4)),
  // 700 output (reasoning included) + ~290 input keeps a call near the ~1,000 goal; at 400, 10 of 184 LOW calls spent it all on reasoning and answered nothing.
  // Per time point; a batched call gets stage1MaxTokens x its time points.
  stage1MaxTokens: num(env.PREGRAPH_STAGE1_MAX_TOKENS, 700),
  repairMaxTokens: num(env.PREGRAPH_REPAIR_MAX_TOKENS, 32768),
  replicateToken: env.REPLICATE_API_TOKEN || '',
  openaiKey: env.OPENAI_API_KEY || '',
  openaiBase: (env.OPENAI_BASE_URL || 'https://api.openai.com/v1').replace(/\/+$/, ''),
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

// Story Atom's own jobs after Stage 1: one call each.
// The host (this file) runs Story Atom's tools: it fetched this job and submits the reply as the job's forms. The job's
// instructions describe Story Atom's tool loop; this line only tells the model that the loop is run for it (transport).
export const JOB_SYSTEM = 'You answer one Story Atom graph job. Follow its instructions exactly. You have no tools and need none: the host already called story_atom_next for this project and will submit your reply as the forms of this job with story_atom_submit. Never report a blocker or missing tools; answer the forms. Reply with one JSON object only, keyed by the form kinds listed, each an array of entries.';

class TransportError extends Error { constructor(m) { super(m); this.transport = true; } }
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
 * loop is unchanged. A 429 is waited out and the same call retried, as on the chat path.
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
  let limited = 0, waited = 0;
  for (;;) {
    let res;
    try { res = await doFetch(`${config.openaiBase}/responses`, { method: 'POST', headers: { Authorization: 'Bearer ' + config.openaiKey, 'Content-Type': 'application/json' }, body, signal }); }
    catch (e) { if (signal?.aborted) throw e; throw new TransportError('network: ' + e.message); }
    const data = await res.json().catch(() => ({}));
    const limits = limitsOf(res.headers);
    if (res.status === 429 && data.error?.code !== 'insufficient_quota') {
      const ms = retryWaitMs(res.headers, limited++, config);
      config.onRateLimit?.({ attempt: limited, wait_ms: ms, code: data.error?.code ?? data.error?.type ?? null, limits });
      waited += ms; await sleep(ms);
      if (signal?.aborted) throw new Error('aborted');
      continue;
    }
    if (!res.ok) throw Object.assign(new TransportError(`http ${res.status}: ${String(data.error?.message || data.error || '').slice(0, 300)}`), { limited, waited });
    const out = Array.isArray(data.output) ? data.output : [];
    const text = out.filter(i => i.type === 'message').flatMap(i => i.content ?? []).filter(c => c.type === 'output_text').map(c => c.text).join('');
    const calls = out.filter(i => i.type === 'function_call').map(i => ({ id: i.call_id ?? i.id, type: 'function', function: { name: i.name, arguments: i.arguments ?? '{}' } }));
    const u = data.usage || {};
    const cached = nz(u.input_tokens_details?.cached_tokens);
    return answerLogged(config, callType, model, { api: 'responses', text, calls, input: nz(u.input_tokens), output: nz(u.output_tokens), reasoning: nz(u.output_tokens_details?.reasoning_tokens),
      cached: cached ?? 0, uncached: nz(u.input_tokens) !== undefined ? nz(u.input_tokens) - (cached ?? 0) : undefined,
      format: responseFormat ? 'json_schema' : 'none', cache_key: cacheKey ?? null, id: data.id, metrics: u, limits, rate_limited: limited, rate_wait_ms: waited });
  }
}

export async function callModel({ callType, model, system, prompt, messages, tools, responseFormat, cacheKey, effort, maxTokens, verbosity, signal, config = CONFIG }) {
  if (config.provider === 'openai' && tools?.length) return responsesCall({ callType, model, system, prompt, messages, tools, responseFormat, cacheKey, effort, maxTokens, signal, config });
  if (config.provider === 'openai') {
    const state = config.formatState ?? FORMAT_STATE;
    const bodyFor = () => {
      const fmt = !responseFormat ? null : state.jsonSchema ? responseFormat : { type: 'json_object' };
      return JSON.stringify({ model: model.replace(/^openai\//, ''), messages: messages ?? [{ role: 'system', content: system }, { role: 'user', content: prompt }],
        ...(tools?.length ? { tools } : {}),
        ...(effort ? { reasoning_effort: effort } : {}), max_completion_tokens: maxTokens, ...(verbosity ? { verbosity } : {}),
        ...(fmt ? { response_format: fmt } : {}), ...(cacheKey && state.cacheKey ? { prompt_cache_key: cacheKey } : {}) });
    };
    const headers = { Authorization: 'Bearer ' + config.openaiKey, 'Content-Type': 'application/json' };
    // Directive 20: a 429 (rate limit or slow_down) is waited out and the SAME call retried until it goes through; it is
    // never dropped. Only an empty quota (insufficient_quota) is final. Rate-limit headers come back with every answer.
    const doFetch = config.fetch ?? fetch;
    let limited = 0, waited = 0;
    for (;;) {
      let res;
      try { res = await doFetch(`${config.openaiBase}/chat/completions`, { method: 'POST', headers, body: bodyFor(), signal }); }
      catch (e) { if (signal?.aborted) throw e; throw new TransportError('network: ' + e.message); }
      const body = await res.json().catch(() => ({}));
      const limits = limitsOf(res.headers);
      if (res.status === 429 && body.error?.code !== 'insufficient_quota') {
        const ms = retryWaitMs(res.headers, limited++, config);
        config.onRateLimit?.({ attempt: limited, wait_ms: ms, code: body.error?.code ?? body.error?.type ?? null, limits });
        waited += ms; await sleep(ms);
        if (signal?.aborted) throw new Error('aborted');
        continue;
      }
      if (responseFormat && state.jsonSchema && formatRefused(res.status, body)) {
        state.jsonSchema = false; state.fallbackReason = String(body.error?.message ?? 'refused').slice(0, 300);
        config.onFormatFallback?.({ from: 'json_schema', to: 'json_object', reason: state.fallbackReason });
        continue;
      }
      if (cacheKey && state.cacheKey && cacheKeyRefused(res.status, body)) { state.cacheKey = false; config.onFormatFallback?.({ dropped: 'prompt_cache_key', reason: String(body.error?.message ?? '').slice(0, 300) }); continue; }
      if (!res.ok) throw Object.assign(new TransportError(`http ${res.status}: ${String(body.error?.message || body.error || '').slice(0, 300)}`), { limited, waited });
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
    body: JSON.stringify({ input: { system_prompt: system, prompt, ...(effort ? { reasoning_effort: effort } : {}), max_completion_tokens: maxTokens, ...(verbosity ? { verbosity } : {}) } }),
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

// An entry shaped to its form: Story Atom's rules say "at" for time points and describe appearance as an object,
// while the forms take time_points and text. Fields a form doesn't have are NOT dropped: they ride as text lines `field: value`
// in the entry's notes (a node form); the time point form has no notes field, so its entries keep every key (Story Atom notes them).
const asText = v => v && typeof v === 'object' ? (Array.isArray(v) ? v.map(asText).join(', ') : Object.entries(v).filter(([, x]) => x != null && x !== '').map(([k, x]) => k + ': ' + asText(x)).join('; ')) : v;
const filled = v => !(v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length));
// node + expected_version are not form fields but the keys that make an entry CHANGE a known node; dropping them turned
// every change into a new (or nameless, rejected) node (RC1). Merges are updates and depend on them.
// time_point is the time point form's own key (not listed among its fields); dropping it made every entry "time_point undefined".
const UPDATE_KEYS = new Set(['node', 'expected_version', 'time_point']);
export function fit(entry, fields) {
  if (!entry || typeof entry !== 'object' || !fields) return entry;
  const e = { ...entry }, lines = [], nodeForm = !!(fields.description || fields.notes);
  if (e.at !== undefined && fields.time_points) e.time_points = [...new Set([...(e.time_points || []), ...[].concat(e.at)])];
  delete e.at;
  for (const [k, v] of Object.entries(e)) {
    if (UPDATE_KEYS.has(k) || k === 'notes') continue;
    if (!fields[k]) { if (nodeForm) { delete e[k]; if (filled(v)) lines.push(`${k}: ${asText(v)}`); } continue; }   // a form with no notes (time point form) keeps the key: Story Atom notes it
    if (fields[k].type === 'text' && typeof v === 'object' && v !== null) e[k] = asText(v);
    else if (nodeForm && fields[k].type === 'enum' && Array.isArray(fields[k].enum) && typeof v === 'string' && v !== '' && !fields[k].enum.includes(v)) { delete e[k]; lines.push(`${k}: ${v}`); }
  }
  if (lines.length) e.notes = [typeof e.notes === 'string' ? e.notes : null, ...lines].filter(Boolean).join('\n');
  return e;
}

/**
 * A model's forms with kinds mapped to the job's (a kind in the other number is the same kind), entries fitted. Nothing is dropped:
 * a kind the job does not list is sent under its own name (Story Atom keeps an unknown kind as a free-text node, fields as notes).
 * `dropped` is kept for callers and is always [].
 */
export function normaliseForms(forms, allowedForms) {
  const allowed = Object.keys(allowedForms || {});
  const kindOf = k => allowed.includes(k) ? k : allowed.find(a => a === k + 's' || a + 's' === k) ?? k;
  const kept = {};
  for (const k of Object.keys(forms || {})) kept[kindOf(k)] = [...(kept[kindOf(k)] || []), ...(Array.isArray(forms[k]) ? forms[k] : forms[k] == null ? [] : [forms[k]])];
  for (const kind of Object.keys(kept)) if (allowedForms?.[kind]?.fields) kept[kind] = kept[kind].map(e => fit(e, allowedForms[kind].fields));
  return { kept, dropped: [], unattached: [] };
}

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
export function stage1Forms(answer, tp, known = {}, offered = null, fieldsOf = null) {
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
      const [name, rest] = itemOf(raw), key = normName(name);
      if (!key || seen.has(key)) continue;
      seen.add(key);
      if (kind === 'characters' && castMention(name)) { mention(name); continue; }
      // a scene heading word alone (EXT., INT./EXT.) names no place: never a location node (the place written after it is)
      if (kind === 'locations' && headingOnly(name)) continue;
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
  const ask = config.callModel ?? callModel;
  const n = tps.length;
  const prompt = contextBlock(context) + tps.map(t => `[${t.time_point}] ${t.text}`).join('\n');
  const d = await defsFor(config, defs);
  // Tiered path (Time Graph Tier 1 is the same for every call); legacy system prompt only when no Story Atom checkout is readable.
  const tier1 = d ? timeGraphTier1(d) : stage1Prompt(n), format = d ? timeGraphFormat(d) : null;
  const system = tier1;
  const t0 = Date.now();
  let out = null, error = '', limited = 0, waited = 0, fields = { call_type: 'time_graph', response_format: 'none' };
  for (let attempt = 1; attempt <= 2 && !out; attempt++) {
    if (signal?.aborted) { error = 'aborted'; break; }
    try {
      const r = d
        ? await tieredCall(ask, { callType: 'time_graph', tier1, tier2: '', tier3: prompt, format, model: config.stage1Model, effort: config.stage1Effort, maxTokens: config.stage1MaxTokens * n, verbosity: 'low', signal, config })
        : { out: await ask({ model: config.stage1Model, system, prompt, effort: config.stage1Effort, maxTokens: config.stage1MaxTokens * n, verbosity: 'low', signal, config }) };
      out = r.out; if (r.fields) fields = r.fields;
    }
    catch (e) { error = e.message; limited += e.limited || 0; waited += e.waited || 0; if (!e.transport || signal?.aborted) break; }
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
    ...(out ? {} : { error: error || 'failed' }), rows,
    // the one-point shape, kept for callers of a single time point
    ...(n === 1 ? { time_point: tps[0].time_point, text: tps[0].text, answer } : {}) };
}
/** Story Atom time points cut into Stage 1 calls of `size` consecutive points. */
export const batchesOf = (tps, size = 1) => Array.from({ length: Math.ceil(tps.length / size) }, (_, i) => tps.slice(i * size, i * size + size));
const limitOf = (config, n) => config.parallel > 0 ? config.parallel : n;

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
    const f = stage1Forms(row.answer, row.time_point, known, ['time_point', 'locations'], null);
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
 * Runs a project's pregraph. `client.call(name, args)` calls Story Atom as the person. `report(event)` gets progress;
 * `record(entry)` gets every model call for the cost log. Ends `done` once Story Atom's pass is through its living
 * stage; Story Atom's validator findings at that point are returned as information (`validator`), never acted on.
 * `source` is accepted for compatibility; the time point texts are always read from Story Atom.
 */
export async function runPregraph({ client, project, report = () => {}, record = async () => {}, signal, stage1Only = false, stage2Mode, scope, replicateToken, config: given, context = null, checkpoint }) {
  const config = given ?? (replicateToken ? { ...CONFIG, replicateToken } : CONFIG);
  const ready = providerReady(config);
  if (!ready.ok) throw new Error('missing ' + ready.missing_key_name);
  const ask = config.callModel ?? callModel;
  const tally = { time_points: 0, flagged: 0, jobs: 0 };
  const result = (extra, summary) => ({ ...extra, stage1: summary ?? null, ...tally });
  const aborted = () => signal?.aborted;

  const next = async () => {
    for (;;) {
      const job = jobOf(await client.call('story_atom_next', { project_id: project }));
      if (job.done || job.graph_done || job.stage === 'repair' || (job.job && job.forms)) return job;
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
    // Story Atom now runs one submit per project at a time and answers a replay from its receipt (a batch replay writes
    // nothing), so the build never sits idle: a batch goes again at once; any other job gets a short cursor watch (was up
    // to 15 minutes) and then the one resubmit. An already_applied answer to that resubmit means the first write landed.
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
      // A batch replay is safe (Story Atom runs one submit per project at a time and writes no time point twice), so a
      // resubmit whose answer is lost too goes again, up to batchResubmits times, instead of ending the run.
      for (let n = 1; ; n++) {
        try { return { reply: await client.call('story_atom_submit', args) }; }
        catch (error) {
          if (aborted() || n >= (config.batchResubmits ?? 10) || !/timeout|timed out|network|fetch failed|socket|ECONNRESET/i.test(String(error?.message))) throw error;
          report({ type: 'submit_answer_lost', job: job.job, reason: String(error.message).slice(0, 200), resubmit: n });
          await sleep(Math.min(30000, (config.resubmitBaseMs ?? 1000) * 2 ** n));
        }
      }
    }
    reply = await client.call('story_atom_submit', args);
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
    let wake = null;
    const fan = pool(batches, limit, async b => {
      let call = await stage1Call({ tps: b, config, signal: ctl.signal, record, context });
      // only a failed call goes again, alone (stage1Retries); the rest of the wave never waits on it
      for (let n = 1; call.error && call.error !== 'aborted' && n <= (config.stage1Retries ?? 2) && !ctl.signal.aborted; n++) {
        report({ type: 'stage1_retry', time_points: b.map(t => t.time_point), attempt: n });
        call = await stage1Call({ tps: b, config, signal: ctl.signal, record, context });
      }
      rows.push(call);
      for (const row of call.rows) waiting.get(row.time_point).resolve(row);
      ready.push(...call.rows);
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
      for (const row of answered) {
        if (Array.isArray(row.answer?.owners)) for (const o of row.answer.owners) if (o && typeof o === 'object') ownersSeen.push({ time_point: row.time_point, of: o.of, rel: o.rel, who: o.who });
        for (const kind of NAMED) for (const raw of listOf(row.answer?.[kind])) { const [name] = itemOf(raw); if (normName(name) && !(kind === 'characters' && castMention(name))) presenceSeen.push({ time_point: row.time_point, kind, name }); }
        const f = stage1Forms(row.answer, row.time_point, known, offered, fieldsOf);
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
      while (saved < total) {
        if (aborted()) return bail({ stopped: true });
        if (!ready.length) await new Promise(r => { wake = r; signal?.addEventListener('abort', () => r()); });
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
      if (job.stage === 'extract') job = await next();
    }

    // Same-kind same-name reconcile is Story Atom's own: each job's forms carry known_nodes, rebuilt from the graph
    // after every submit, so a name Story Atom already holds is referenced, never created again.
    while (!done(job) && job.stage === 'extract') {
      if (aborted()) return bail({ stopped: true });
      const ids = idsOf(job), unknown = ids.filter(id => !waiting.has(id));
      if (!ids.length || unknown.length) { const reason = 'job covers unknown time points: ' + (unknown.join(', ') || job.time_points); report({ type: 'blocked', job: job.job, reason }); return bail({ blocked: true, job: job.job, reason }); }
      const answered = await Promise.race([Promise.all(ids.map(id => waiting.get(id).promise)), new Promise(r => { if (signal?.aborted) r(null); else signal?.addEventListener('abort', () => r(null)); })]);
      if (!answered || aborted()) return bail({ stopped: true });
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
  }
  try { await writePresence({ client, project, presence: presenceSeen, record, report, defs: config.defs }); } catch (e) { report({ type: 'time_graph_presence_failed', error: String(e?.message ?? e) }); }
  try { await writeOwners({ client, project, owners: ownersSeen, record, report, defs: config.defs }); } catch (e) { report({ type: 'time_graph_owners_failed', error: String(e?.message ?? e) }); }
  if (stage1Only) { report({ type: 'stage1_done', ...tally }); return result({ stage1_done: true, ...placeOf(place) }, summary); }

  const mode = stage2Mode ?? config.stage2Mode ?? 'binding';
  if (mode !== 'cloud' && !done(job)) {
    const { runStage2Mode } = await import('./stage2-modes.mjs');
    const t2 = Date.now();
    report({ type: 'stage2_mode', mode });
    await runStage2Mode({ mode, client, project, ask, config, record, report, signal, ...(scope ? { scope } : {}), ...(context ? { context } : {}), ...(checkpoint ? { checkpoint } : {}) });
    await record({ kind: 'stage2_mode_done', mode, project, ms: Date.now() - t2 });
    // Close-out: the passes wrote through story_atom_change, which does not move Story Atom's cursor. Walk the cursor
    // to the end with EMPTY submits (no model calls, nothing written) so the project ends done like any run.
    while (!done(job) && job.stage !== 'repair') {
      if (aborted()) return result({ stopped: true }, summary);
      const { reply, recovered, moved } = await submit(job, {});
      await record({ kind: 'stage2_closeout', job: job.job, stage: job.stage, project, ...(refused(reply) ? { refused: true } : {}) });
      if (refused(reply)) return blockedBy(job, reply, summary);
      job = recovered ? moved : await after(reply);
    }
  }

  // ---- Story Atom's remaining jobs, in its order: one call each ------------------------------------------------------
  while (!done(job) && job.stage !== 'repair') {
    if (aborted()) return result({ stopped: true }, summary);
    const prompt = JSON.stringify({ stage: job.stage, job: job.job, instructions: job.instructions, time_points: job.time_points, source: job.source, forms: job.forms, option_lists: job.option_lists });
    const row = { kind: 'model', stage: job.stage, job: job.job, provider: config.provider, model: config.repairModel, effort: config.repairEffort, project };
    let forms = {}, out = null;
    const t0 = Date.now();
    try {
      out = await ask({ model: config.repairModel, system: JOB_SYSTEM, prompt, effort: config.repairEffort, maxTokens: config.repairMaxTokens, signal, config });
      const input = out.input ?? countTokens(JOB_SYSTEM) + countTokens(prompt), output = out.output ?? countTokens(out.text);
      Object.assign(row, { input_tokens: input, output_tokens: output, total_tokens: input + output, ...(out.reasoning !== undefined ? { reasoning_tokens: out.reasoning } : {}), ms: Date.now() - t0 });
      try {
        const norm = normaliseForms((a => a.forms ?? a)(answerOf(out.text)), job.forms);
        forms = norm.kept;
        row.outcome = 'answered'; row.entries = Object.values(forms).reduce((n, v) => n + v.length, 0);
      } catch (error) { row.outcome = 'unparsed'; row.reason = error.message.slice(0, 300); }
    } catch (error) { row.outcome = 'failed'; row.reason = error.message.slice(0, 300); row.ms = Date.now() - t0; }
    const { reply, recovered, moved } = await submit(job, forms);
    if (recovered) row.recovered = true;
    if (refused(reply)) { row.refused = true; row.refusal = textOf(reply).slice(0, 600); }
    row.written = receiptOf(reply).written; row.rejected = countOf(reply);
    row.sent = Object.fromEntries(Object.entries(forms).map(([k, v]) => [k, v.length]));
    row.offered = Object.keys(job.forms || {});
    row.rejected_list = jsonSafe(receiptOf(reply).rejected ?? []);
    row.raw = String(out?.text ?? '').slice(0, 4000);
    await record(row);
    if (refused(reply)) return blockedBy(job, reply, summary);
    tally.jobs++; tally.flagged += countOf(reply);
    report({ type: 'progress', job: job.job, stage: job.stage, ...tally });
    job = recovered ? moved : await after(reply);
  }

  // Story Atom ends either done:true (stage 'satisfied', validation problems as information) or the old 'repair' stop.
  // Story Atom's validator findings after the pass: counted by kind, reported, never repaired here.
  const validator = {};
  for (const p of job.validation?.problems ?? []) validator[p.kind] = (validator[p.kind] || 0) + 1;
  const info = { story_atom_stage: done(job) ? 'satisfied' : job.stage, validator };
  report({ type: 'done', ...info, ...tally });
  return result({ done: true, ...info, ...placeOf(place) }, summary);
}
