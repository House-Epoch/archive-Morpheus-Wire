// MCP-backed Graph Edit, Enrichment, Media Dispatchers, and Model Client for Cloud Studio.
// Replaces the legacy duplicate local pregraph/sa-defs/skill engines with clean MCP tool calls.
import { mkdir, readFile, writeFile, rename as fsRename } from 'node:fs/promises';
import path from 'node:path';
import { sa } from './tool-helpers.mjs';
import { runTool, validateArgs } from './tools.mjs';
import { createGovernor, GovernorGaveUp, GOVERNOR_DEFAULTS } from './governor.mjs';

const env = process.env;
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && Number.isFinite(n) ? n : d; };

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
  stage1Retries: Math.min(1, num(env.PREGRAPH_STAGE1_RETRIES, 0)),
  stage1SaveMax: num(env.PREGRAPH_STAGE1_SAVE_MAX, 1000),
  parallel: num(env.PREGRAPH_PARALLEL, 0),
  maxInFlight: GOVERNOR_DEFAULTS.maxInFlight,
  callBudget: GOVERNOR_DEFAULTS.budget,
  stage1Batch: Math.max(1, num(env.PREGRAPH_STAGE1_BATCH, 4)),
  stage1MaxTokens: num(env.PREGRAPH_STAGE1_MAX_TOKENS, 0),
  repairMaxTokens: num(env.PREGRAPH_REPAIR_MAX_TOKENS, 0),
  replicateToken: env.REPLICATE_API_TOKEN || '',
  openaiKey: env.OPENAI_API_KEY || '',
  openaiBase: (env.OPENAI_BASE_URL || 'https://api.openai.com/v1').replace(/\/+$/, ''),
};

export function providerReady(config = CONFIG) {
  const name = config.provider === 'openai' ? 'OPENAI_API_KEY' : 'REPLICATE_API_TOKEN';
  return (config.provider === 'openai' ? config.openaiKey : config.replicateToken) ? { ok: true } : { ok: false, missing_key_name: name };
}

export const statusOf = r => r.blocked && r.abort ? 'failed' : r.done
  ? r.graph_status === 'satisfied' ? 'done' : r.graph_status === 'empty' ? 'graph_missing' : 'graph_unverified'
  : r.needs_repair ? 'needs_repair' : r.stage1_done ? 'stage1_done' : r.blocked ? 'blocked' : 'stopped';

export function fileStateStore(dir, project) {
  const file = path.join(dir, project + '.json');
  return {
    file,
    async load() { try { return JSON.parse(await readFile(file, 'utf8')); } catch { return null; } },
    async save(state) { await mkdir(dir, { recursive: true }); const tmp = file + '.tmp'; await writeFile(tmp, JSON.stringify(state, null, 1), 'utf8'); await fsRename(tmp, file); },
  };
}

export const allowedModels = config => [...new Set([config.stage1Model ?? CONFIG.stage1Model, config.repairModel ?? CONFIG.repairModel].filter(Boolean).map(m => String(m).replace(/^openai\//, '')))];
const governorOf = config => config.governor ?? createGovernor({ budget: GOVERNOR_DEFAULTS.maxRetries + 1, models: allowedModels(config), jitterMs: config.retryJitterMs });
const RATE_HEADERS = ['limit-requests', 'limit-tokens', 'remaining-requests', 'remaining-tokens', 'reset-requests', 'reset-tokens'];
export const limitsOf = h => Object.fromEntries(RATE_HEADERS.map(k => [k, h?.get?.('x-ratelimit-' + k)]).filter(([, v]) => v != null));
const nz = v => Number.isFinite(Number(v)) && v !== null && v !== '' ? Number(v) : undefined;
const httpFailure = (status, message, extra) => Object.assign(new Error(`http ${status}: ${String(message || '').slice(0, 300)}`), { transport: false, status }, extra);

export function answerLogged(config, callType, model, out) {
  try { config?.onAnswer?.({ at: new Date().toISOString(), stage: callType ?? null, api: out.api ?? 'chat', model, id: out.id ?? null, text: out.text, calls: out.calls ?? [] }); } catch {}
  return out;
}

async function governed(config, model, signal, request, rate) {
  const onRetry = e => {
    if (e.status !== 429) return;
    rate.limited++; rate.waited += e.wait_ms;
    config.onRateLimit?.({ attempt: rate.limited, wait_ms: e.wait_ms, code: e.code, limits: e.headers ? limitsOf(e.headers) : null });
  };
  try { return await governorOf(config).send(model, s => request(signal ? AbortSignal.any([signal, s]) : s), onRetry); }
  catch (e) {
    if (e instanceof GovernorGaveUp) return e.response;
    if (e?.buildAbort || signal?.aborted) throw e;
    throw Object.assign(new Error('network: ' + e.message), { transport: true });
  }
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
  if (!res.ok) throw httpFailure(res.status, data.error?.message || data.error, { limited, waited });
  const out = Array.isArray(data.output) ? data.output : [];
  const text = out.filter(i => i.type === 'message').flatMap(i => i.content ?? []).filter(c => c.type === 'output_text').map(c => c.text).join('');
  const calls = out.filter(i => i.type === 'function_call').map(i => ({ id: i.call_id ?? i.id, type: 'function', function: { name: i.name, arguments: i.arguments ?? '{}' } }));
  const u = data.usage || {};
  const cached = nz(u.input_tokens_details?.cached_tokens);
  return answerLogged(config, callType, model, { api: 'responses', text, calls, ...(data.status === 'incomplete' ? { incomplete: data.incomplete_details?.reason || 'incomplete' } : {}), input: nz(u.input_tokens), output: nz(u.output_tokens), reasoning: nz(u.output_tokens_details?.reasoning_tokens),
    cached: cached ?? 0, uncached: nz(u.input_tokens) !== undefined ? nz(u.input_tokens) - (cached ?? 0) : undefined,
    format: responseFormat ? 'json_schema' : 'none', cache_key: cacheKey ?? null, id: data.id, metrics: u, limits, rate_limited: limited, rate_wait_ms: waited });
}

export async function callModel({ callType, model, system, prompt, messages, tools, responseFormat, cacheKey, effort, maxTokens, verbosity, signal, config = CONFIG }) {
  if (config.provider === 'openai' && tools?.length) return responsesCall({ callType, model, system, prompt, messages, tools, responseFormat, cacheKey, effort, maxTokens, signal, config });
  const state = config.formatState ?? FORMAT_STATE;
  const bodyFor = () => {
    const fmt = !responseFormat ? null : state.jsonSchema ? responseFormat : { type: 'json_object' };
    return JSON.stringify({ model: String(model || config.stage1Model).replace(/^openai\//, ''), messages: messages ?? [{ role: 'system', content: system }, { role: 'user', content: prompt }],
      ...(tools?.length ? { tools } : {}),
      ...(effort ? { reasoning_effort: effort } : {}), ...(maxTokens ? { max_completion_tokens: maxTokens } : {}), ...(verbosity ? { verbosity } : {}),
      ...(fmt ? { response_format: fmt } : {}), ...(cacheKey && state.cacheKey ? { prompt_cache_key: cacheKey } : {}) });
  };
  const headers = { Authorization: 'Bearer ' + config.openaiKey, 'Content-Type': 'application/json' };
  const doFetch = config.fetch ?? fetch;
  const rate = { limited: 0, waited: 0 };
  for (;;) {
    const res = await governed(config, model || config.stage1Model, signal, sig => doFetch(`${config.openaiBase}/chat/completions`, { method: 'POST', headers, body: bodyFor(), signal: sig }), rate);
    const { limited, waited } = rate;
    const body = await res.json().catch(() => ({}));
    const limits = limitsOf(res.headers);
    if (responseFormat && state.jsonSchema && formatRefused(res.status, body)) {
      state.jsonSchema = false; state.fallbackReason = String(body.error?.message ?? 'refused').slice(0, 300);
      config.onFormatFallback?.({ from: 'json_schema', to: 'json_object', reason: state.fallbackReason });
      continue;
    }
    if (cacheKey && state.cacheKey && cacheKeyRefused(res.status, body)) { state.cacheKey = false; config.onFormatFallback?.({ dropped: 'prompt_cache_key', reason: String(body.error?.message ?? '').slice(0, 300) }); continue; }
    if (!res.ok) throw httpFailure(res.status, body.error?.message || body.error, { limited, waited });
    const u = body.usage || {};
    const cached = nz(u.prompt_tokens_details?.cached_tokens);
    return answerLogged(config, callType, model, { text: String(body.choices?.[0]?.message?.content ?? ''), calls: body.choices?.[0]?.message?.tool_calls ?? [], input: nz(u.prompt_tokens), output: nz(u.completion_tokens),
      reasoning: nz(u.completion_tokens_details?.reasoning_tokens), cached: cached ?? 0,
      uncached: nz(u.prompt_tokens) !== undefined ? nz(u.prompt_tokens) - (cached ?? 0) : undefined,
      format: !responseFormat ? 'none' : state.jsonSchema ? 'json_schema' : 'json_object', cache_key: cacheKey && state.cacheKey ? cacheKey : null,
      id: body.id, metrics: u, limits, rate_limited: limited, rate_wait_ms: waited });
  }
}

export async function stage1Windows() {
  return { windows: [], calls: [], summary: { calls: 0, failed: 0, time_points: 0 } };
}

// ---------------------------------------------------------------- Graph Enrichment (MCP-backed)
const enrichInvalid = () => Object.assign(new Error('invalid_request'), { code: 'invalid_request' });
const enrichSleepFor = (ms, signal) => new Promise(resolve => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true });
});
const enrichTransient = e => !e?.rpcError && e?.status !== 401 && e?.status !== 403 && e?.name !== 'AbortError';

export const shouldAutostartEnrichment = ({ status, env: e = {} } = {}) => status === 'done' && e.GRAPH_ENRICH_AUTOSTART !== '0';

export async function startEnrichment({ client, project_id, force = false, report = () => undefined, signal, pollMs = 5000, sleep = enrichSleepFor,
  outageMs = 60000, graceMs = 30000, maxResumes = 3, now = Date.now } = {}) {
  if (!client || typeof client.call !== 'function' || typeof project_id !== 'string' || !project_id) throw enrichInvalid();
  const startArgs = { project_id, ...(force ? { force: true } : {}) };
  const started = await client.call('story_atom_enrich_start', startArgs);
  let run = started?.run;
  if (!run) throw new Error('story_atom_enrich_start: no run');
  report({ type: 'enrich_started', run, status: started.status ?? 'running' });
  const already = started.status === 'done' && !force;
  let downSince = null, resumes = 0, stage = null;
  for (;;) {
    if (signal?.aborted) return { status: 'stopped', run, enrichment: null };
    let r;
    try { r = (await client.call('story_atom_run', { run })) ?? {}; }
    catch (error) {
      if (signal?.aborted) continue;
      if (!enrichTransient(error)) throw error;
      if (downSince === null) { downSince = now(); report({ type: 'enrich_unreachable', run, reason: String(error?.message ?? error).slice(0, 200) }); }
      if (now() - downSince >= outageMs) throw new Error('story_atom_unreachable: ' + String(error?.message ?? error).slice(0, 200));
      await sleep(Math.min(pollMs, 5000), signal);
      continue;
    }
    if (downSince !== null) { report({ type: 'enrich_back', run, down_ms: now() - downSince }); downSince = null; }
    if (r.stage && r.stage !== stage) { stage = r.stage; report({ type: 'enrich_progress', stage }); }
    if (r.status === 'failed' && r.error === 'RUN_INTERRUPTED' && resumes < maxResumes) {
      resumes++;
      report({ type: 'enrich_interrupted', run, resume: resumes });
      await sleep(graceMs, signal);
      if (signal?.aborted) continue;
      const again = await client.call('story_atom_enrich_start', startArgs);
      if (!again?.run) throw new Error('story_atom_enrich_start: no run');
      run = again.run;
      report({ type: 'enrich_resumed', run, resume: resumes });
      continue;
    }
    if (r.status === 'failed') throw new Error(String(r.error?.message ?? r.error ?? 'enrichment_failed'));
    if (r.done && r.result?.blocked) return { status: 'blocked', run, enrichment: r.result?.enrichment ?? null, reason: r.result?.abort ?? r.result?.reason ?? null };
    if (r.done || r.status === 'done') return { status: 'done', run, enrichment: r.result?.enrichment ?? null, ...(already ? { already_done: true } : {}) };
    await sleep(pollMs, signal);
  }
}

export async function enrichmentStatus({ client, run } = {}) {
  if (!client || typeof client.call !== 'function' || typeof run !== 'string' || !run) throw enrichInvalid();
  const r = (await client.call('story_atom_run', { run })) ?? {};
  const status = r.status === 'failed' ? 'failed' : r.done || r.status === 'done' ? 'done' : 'running';
  return { status, run, enrichment: r.result?.enrichment ?? null, ...(status === 'failed' ? { error: String(r.error?.message ?? r.error ?? 'enrichment_failed') } : {}) };
}

export async function graphEnrichment({ ctx, action, force, project_id } = {}) {
  const project = project_id ?? ctx?.project;
  if (!ctx?.enrichment || typeof project !== 'string' || !project) throw enrichInvalid();
  if (action === 'start') return ctx.enrichment.start(project, { force: force === true });
  if (action === 'status') return ctx.enrichment.status(project);
  throw enrichInvalid();
}

// ---------------------------------------------------------------- Graph Edit (MCP-backed via story_atom_change)
export const OPS = ['rename', 'fold', 'nest', 'link', 'unlink', 'retire', 'move', 'place', 'alias', 'unalias'];
const RELATIONS = ['refers_to', 'persona', 'owner', 'present_at'];
const REF_KINDS = ['characters', 'locations'];
const LISTS = { characters: 'cast', props: 'props' };
const LIVE = new Set(['awaiting_approval', 'running']);
const MOMENT = /^time_point_\w+$/;

const idOf = n => n?.node ?? n?.id;
const norm = s => String(s ?? '').trim().toLowerCase();
const unique = xs => [...new Set(xs)];
const proper = name => { const s = String(name ?? '').trim(); return /^[A-Z]/.test(s) && !/^(A|An|The)\s/.test(s); };
const outcome = (done, not_done) => ({ done, not_done, tell: [...done, ...not_done].join(' ') });
const choose = names => (names.length <= 1 ? names.join('') : `${names.slice(0, -1).join(', ')} or ${names[names.length - 1]}`);
const PLAN_MS = 30 * 60 * 1000;
const CONFIRM_FIRST = 'confirm_first: tell the person the plan and ask; apply only after their yes.';

export const personTurns = async (ctx, project) => (await ctx.store.readChat(ctx.person.id, project)).filter(e => e?.role === 'user' && !e.notice).length;

function refusal(entry) {
  const m = JSON.stringify(entry ?? {});
  if (/write_conflict|version changed/i.test(m)) return 'the story changed while I was working.';
  if (/Incoming references/i.test(m)) return 'other parts of the story still link to it.';
  if (/Linked media/i.test(m)) return 'it has pictures attached.';
  return 'the graph would not take that change.';
}

const readNode = async (ctx, project, id) => {
  const r = await sa(ctx, 'story_atom_node', { project_id: project, node: id });
  return r?.node ? { ...r.node, semantic_relations: r.semantic_relations ?? [] } : null;
};
const readMoment = async (ctx, project, id) => (await sa(ctx, 'story_atom_node', { project_id: project, node: id }))?.time_points?.find(t => t.time_point === id) ?? null;
async function write(ctx, project, forms) {
  const res = await sa(ctx, 'story_atom_change', { project_id: project, forms });
  return (res?.rejected ?? [])[0] ?? null;
}
const findNamed = async (ctx, project, name) => {
  const res = await sa(ctx, 'story_atom_find', { project_id: project, query: name });
  return (Array.isArray(res?.nodes) ? res.nodes : []).filter(idOf);
};
const listed = async (ctx, project, name, id) => (await findNamed(ctx, project, name)).some(n => idOf(n) === id);

const relationsOf = n => n?.semantic_relations ?? n?.fields?._semantic_relations ?? [];
const linked = (src, tgt) => relationsOf(src).some(r => r.relation === 'refers_to' && r.target === tgt.node);
const valueIn = (m, kind, id) => (m ? (kind === 'locations' ? m.location === id : (m[LISTS[kind]] ?? []).includes(id)) : false);
function revised(m, kind, { out = null, into = null }) {
  if (kind === 'locations') return { location: into ?? (m.location === out ? '' : (m.location ?? '')) };
  const cur = (m[LISTS[kind]] ?? []).filter(x => x !== out);
  return { [LISTS[kind]]: into && !cur.includes(into) ? [...cur, into] : cur };
}
const moment = v => {
  const t = String(v ?? '').trim();
  if (!MOMENT.test(t)) throw new Error('time_point_required');
  return t;
};
const relationOf = a => {
  if (!RELATIONS.includes(a.relation)) throw new Error('relation_required');
  return a.relation;
};

const momentsOf = n => (typeof n?.time_points === 'number' ? n.time_points : Array.isArray(n?.time_point_ids) ? n.time_point_ids.length : null);
const ORDINALS = ['the first one', 'the second one', 'the third one', 'the fourth one', 'the fifth one'];
function describeAll(cands) {
  const counts = cands.map(momentsOf);
  const known = counts.filter(c => c !== null);
  const max = known.length ? Math.max(...known) : null;
  const leader = known.filter(c => c === max).length === 1;
  const labels = counts.map(c => {
    if (c === null) return null;
    if (c === 1) return 'the one in a single scene';
    if (c === max && leader) return 'the one in most of the story';
    return `the one in ${c} scenes`;
  });
  const clash = labels.some((l, i) => l === null || labels.indexOf(l) !== i);
  return clash ? cands.map((_, i) => ORDINALS[i] ?? `the number ${i + 1} one`) : labels;
}

async function pick(ctx, project, name, role = 'node', pin = null, kinds = null) {
  if (pin) {
    const chosen = await readNode(ctx, project, pin);
    if (chosen) return { node: chosen };
  }
  const want = String(name ?? '').trim();
  if (!want) throw new Error('name_required');
  const all = await findNamed(ctx, project, want);
  const fit = kinds ? all.filter(n => kinds.includes(n.kind)) : all;
  const found = fit.length ? fit : all;
  const bare = s => norm(s).replace(/^(?:the|a|an)\s+/, '');
  const same = found.filter(n => norm(n.name) === norm(want) || idOf(n) === want);
  const exact = same.length ? same : found.filter(n => bare(n.name) === bare(want));
  if (exact.length === 1) {
    const full = await readNode(ctx, project, idOf(exact[0]));
    if (full) return { node: full };
  }
  if (!exact.length && /^[a-z][a-z0-9]*(_[a-z0-9]+)+$/.test(want)) {
    const byId = await readNode(ctx, project, want).catch(() => null);
    if (byId && !byId.retired && (!kinds || kinds.includes(byId.kind))) return { node: byId };
  }
  if (exact.length || found.length) {
    const cands = (exact.length ? exact : found).slice(0, 5);
    const sameName = unique(cands.map(n => n.name)).length < cands.length;
    const labels = sameName ? describeAll(cands) : cands.map(n => n.name);
    const options = cands.map((n, i) => ({ label: labels[i], node: idOf(n), name: n.name }));
    return { stop: { ask: `Which one do you mean: ${choose(labels)}?`, choices: labels, options, role } };
  }
  return { stop: { ask: `I can't find ${want} in the story. Who do you mean?` } };
}
const roleValue = (a, role) => role === 'node' ? (a.node ?? a.merge ?? a.from ?? a.source) : role === 'target' ? (a.target ?? a.into ?? a.keep ?? a.to) : a[role];
const pickIn = (ctx, project, a, role, kinds = null) => pick(ctx, project, roleValue(a, role), role, a.pins?.[role] ?? null, kinds);

async function pair(ctx, project, a, kinds = null) {
  let x = await pickIn(ctx, project, a, 'node', kinds);
  if (x.stop && !x.stop.options) return x;
  const y = await pickIn(ctx, project, a, 'target', kinds ?? (x.node ? [x.node.kind] : null));
  if (x.stop && y.node && !kinds) x = await pickIn(ctx, project, a, 'node', [y.node.kind]);
  if (x.stop) return x;
  if (y.stop) return y;
  return { from: x.node, to: y.node };
}

async function rename(ctx, project, a) {
  const x = await pickIn(ctx, project, a, 'node');
  if (x.stop) return x.stop;
  const n = x.node;
  const to = String(a.name ?? '').trim();
  if (!to) throw new Error('name_required');
  const no = await write(ctx, project, { [n.kind]: [{ node: n.node, name: to }] });
  if (no) return outcome([], [`The name did not change: ${refusal(no)}`]);
  const now = await readNode(ctx, project, n.node);
  return now?.name === to ? outcome([`It is now called ${to}.`], []) : outcome([], [`The name did not change; it is still ${now?.name ?? n.name}.`]);
}

const NEST_CHILD = ['locations', 'state', 'wardrobe'];
const NEST_HOLDER = ['locations', 'characters', 'props', 'wardrobe'];
const STATE_BASES = ['characters', 'locations', 'props', 'wardrobe'];
const ids = v => (Array.isArray(v) ? v : typeof v === 'string' && v ? [v] : []);
async function nest(ctx, project, a) {
  const x = await pickIn(ctx, project, a, 'node', NEST_CHILD);
  if (x.stop) return x.stop;
  const holderKinds = { locations: ['locations'], state: STATE_BASES, wardrobe: ['characters'] }[x.node.kind] ?? NEST_HOLDER;
  const y = await pickIn(ctx, project, a, 'target', holderKinds);
  if (y.stop) return y.stop;
  const c = x.node, holder = y.node;
  if (holder.node === c.node) return outcome([], [`${c.name} can't hold itself.`]);
  let form, holds, said;
  if (c.kind === 'locations' && holder.kind === 'locations') {
    if (c.fields?.parent === holder.node) return outcome([`${c.name} is already inside ${holder.name}.`], []);
    for (let up = holder, seen = new Set(); up?.fields?.parent && !seen.has(up.node) && seen.size < 50; up = await readNode(ctx, project, up.fields.parent)) {
      seen.add(up.node);
      if (up.fields.parent === c.node) return outcome([], [`${c.name} can't go inside ${holder.name}: ${holder.name} is already inside ${c.name}.`]);
    }
    form = { locations: [{ node: c.node, parent: holder.node }] }; holds = n => n?.fields?.parent === holder.node; said = 'inside';
  } else if (c.kind === 'state' && STATE_BASES.includes(holder.kind)) {
    if (c.fields?.of_node === holder.node) return outcome([`${c.name} already belongs to ${holder.name}.`], []);
    form = { state: [{ node: c.node, of_node: holder.node }] }; holds = n => n?.fields?.of_node === holder.node; said = 'a state of';
  } else if (c.kind === 'wardrobe' && holder.kind === 'characters') {
    if (ids(c.fields?.worn_by).includes(holder.node)) return outcome([`${holder.name} already wears ${c.name}.`], []);
    form = { wardrobe: [{ node: c.node, worn_by: unique([...ids(c.fields?.worn_by), holder.node]) }] }; holds = n => ids(n?.fields?.worn_by).includes(holder.node); said = 'worn by';
  } else return outcome([], [`${c.name} can't go under ${holder.name}: a place goes inside a place, a state under what it changes, wardrobe under who wears it.`]);
  const no = await write(ctx, project, form);
  if (no) return outcome([], [`${c.name} is not ${said} ${holder.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, c.node);
  return holds(now) ? outcome([`${c.name} is now ${said} ${holder.name}.`], []) : outcome([], [`${c.name} is not ${said} ${holder.name} yet.`]);
}

async function placeIn(ctx, project, c, tp, on) {
  if (!(c.kind === 'locations' || LISTS[c.kind])) return outcome([], [`${c.name} can't be placed in a part of the story.`]);
  const m = await readMoment(ctx, project, tp);
  if (!m) return outcome([], ["I can't find that part of the story."]);
  if (valueIn(m, c.kind, c.node) === on) {
    return on ? outcome([`${c.name} is already in that part of the story.`], []) : outcome([], [`${c.name} is not in that part of the story.`]);
  }
  const no = await write(ctx, project, {
    time_point: [{ time_point: tp, ...revised(m, c.kind, on ? { into: c.node } : { out: c.node }) }],
    [c.kind]: [{ node: c.node, time_points: on ? unique([...c.time_point_ids, tp]) : c.time_point_ids.filter(t => t !== tp) }],
  });
  if (no) return outcome([], [`That did not change: ${refusal(no)}`]);
  const m2 = await readMoment(ctx, project, tp);
  const now = m2 ? valueIn(m2, c.kind, c.node) : null;
  if (now !== on) return outcome([], [`${c.name} did not change in that part of the story.`]);
  return on ? outcome([`${c.name} is now in that part of the story.`], []) : outcome([`${c.name} is no longer in that part of the story.`], []);
}

const personaLine = other => `persona of ${other.name} (${other.node})`;
const notesOf = n => String(n?.fields?.notes ?? '');
const hasNoteLine = (n, line) => notesOf(n).split('\n').some(l => l.trim() === line);
async function persona(ctx, project, c, t) {
  if (c.kind !== 'characters' || t.kind !== 'characters') return outcome([], [`${c.name} and ${t.name} can't be linked as personas.`]);
  const pairs = [[c, t], [t, c]];
  const todo = pairs.filter(([n, o]) => !hasNoteLine(n, personaLine(o)));
  if (!todo.length) return outcome([`${c.name} and ${t.name} are already personas of each other.`], []);
  const no = await write(ctx, project, { characters: todo.map(([n, o]) => ({ node: n.node, expected_version: n.version, notes: personaLine(o) })) });
  if (no) return outcome([], [`${c.name} and ${t.name} are not linked as personas: ${refusal(no)}`]);
  const back = { [c.node]: await readNode(ctx, project, c.node), [t.node]: await readNode(ctx, project, t.node) };
  return pairs.every(([n, o]) => hasNoteLine(back[n.node], personaLine(o)))
    ? outcome([`${c.name} and ${t.name} are now personas of each other.`], [])
    : outcome([], [`${c.name} and ${t.name} are not marked as personas yet.`]);
}

async function link(ctx, project, a) {
  const rel = relationOf(a);
  const x = await pickIn(ctx, project, a, 'node');
  if (x.stop) return x.stop;
  const c = x.node;
  if (rel === 'present_at') return placeIn(ctx, project, c, moment(a.time_point), true);
  const y = await pickIn(ctx, project, a, 'target');
  if (y.stop) return y.stop;
  const t = y.node;
  if (rel === 'persona') return persona(ctx, project, c, t);
  if (rel === 'owner') {
    if (c.kind !== 'props') return outcome([], [`${c.name} can't have an owner.`]);
    if (t.kind !== 'characters') return outcome([], [`Only a character can own ${c.name}.`]);
    if (c.fields?.owner === t.node) return outcome([`${t.name} already owns ${c.name}.`], []);
    const no = await write(ctx, project, { props: [{ node: c.node, owner: t.node }] });
    if (no) return outcome([], [`${t.name} does not own ${c.name}: ${refusal(no)}`]);
    const now = await readNode(ctx, project, c.node);
    return now?.fields?.owner === t.node ? outcome([`${t.name} now owns ${c.name}.`], []) : outcome([], [`${t.name} does not own ${c.name} yet.`]);
  }
  if (!REF_KINDS.includes(c.kind) || !REF_KINDS.includes(t.kind)) return outcome([], [`${c.name} and ${t.name} can't be linked that way.`]);
  if (!c.time_point_ids.length) return outcome([], [`${c.name} has no part of the story to tie the link to yet.`]);
  if (linked(c, t)) return outcome([`${c.name} is already linked to ${t.name}.`], []);
  const no = await write(ctx, project, { semantic_relation: [{ node: c.node, operation: 'add', relation: 'refers_to', target: t.node, time_points: c.time_point_ids }] });
  if (no) return outcome([], [`${c.name} is not linked to ${t.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, c.node);
  return linked(now, t) ? outcome([`${c.name} is now linked to ${t.name}.`], []) : outcome([], [`${c.name} is not linked to ${t.name} yet.`]);
}

async function unlink(ctx, project, a) {
  const rel = relationOf(a);
  const x = await pickIn(ctx, project, a, 'node');
  if (x.stop) return x.stop;
  const c = x.node;
  if (rel === 'present_at') return placeIn(ctx, project, c, moment(a.time_point), false);
  const y = await pickIn(ctx, project, a, 'target');
  if (y.stop) return y.stop;
  const t = y.node;
  if (rel === 'persona') return outcome([], [`Removing a persona note from ${c.name} is not supported yet.`]);
  if (rel === 'owner') {
    if (c.kind !== 'props' || c.fields?.owner !== t.node) return outcome([], [`${t.name} does not own ${c.name}.`]);
    const no = await write(ctx, project, { props: [{ node: c.node, owner: '' }] });
    if (no) return outcome([], [`${c.name} still has an owner: ${refusal(no)}`]);
    const now = await readNode(ctx, project, c.node);
    return now?.fields?.owner ? outcome([], [`${c.name} still has an owner.`]) : outcome([`${c.name} has no owner now.`], []);
  }
  if (!linked(c, t)) return outcome([], [`${c.name} is not linked to ${t.name}.`]);
  const no = await write(ctx, project, { semantic_relation: [{ node: c.node, operation: 'remove', relation: 'refers_to', target: t.node, time_points: c.time_point_ids }] });
  if (no) return outcome([], [`${c.name} is still linked to ${t.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, c.node);
  return linked(now, t) ? outcome([], [`${c.name} is still linked to ${t.name}.`]) : outcome([`${c.name} is no longer linked to ${t.name}.`], []);
}

async function retire(ctx, project, a) {
  const x = await pickIn(ctx, project, a, 'node');
  if (x.stop) return x.stop;
  const n = x.node;
  if (a.confirm !== true) {
    await planFor(ctx, project, 'retire', [n.node]);
    return { plan: `I will retire ${n.name}. It drops out of the story and cannot be brought back from here.`, ask: 'Shall I do that?' };
  }
  await applyPlan(ctx, project, 'retire', [n.node]);
  const reason = String(a.reason ?? '').trim() || "retired at the person's request";
  let no = await write(ctx, project, { node_retire: [{ node: n.node, expected_version: n.version, reason, time_points: n.time_point_ids }] });
  if (no && n.time_point_ids?.length && (n.kind === 'locations' || LISTS[n.kind])) {
    const moments = [];
    for (const t of n.time_point_ids) {
      const m = await readMoment(ctx, project, t).catch(() => null);
      if (valueIn(m, n.kind, n.node)) moments.push({ time_point: t, ...revised(m, n.kind, { out: n.node }) });
    }
    if (moments.length) await write(ctx, project, { time_point: moments });
    const latest = (await readNode(ctx, project, n.node).catch(() => null)) ?? n;
    no = await write(ctx, project, { node_retire: [{ node: n.node, expected_version: latest.version, reason, time_points: latest.time_point_ids ?? n.time_point_ids }] });
  }
  if (no) return outcome([], [`I couldn't retire ${n.name}: ${refusal(no)}`]);
  const now = await readNode(ctx, project, n.node);
  return now?.retired === true && !(await listed(ctx, project, n.name, n.node))
    ? outcome([`${n.name} is retired. It no longer shows in the story.`], [])
    : outcome([], [`${n.name} is still in the story.`]);
}

const REF_FORM = { owner: 'props', parent: 'locations', identity_of: 'characters', worn_by: 'wardrobe', of_node: 'state', members: 'factions', from: 'relationships', to: 'relationships' };
const refersTo = (v, id) => v === id || (Array.isArray(v) ? v.some(x => refersTo(x, id)) : Boolean(v) && typeof v === 'object' && Object.values(v).some(x => refersTo(x, id)));
const posOf = r => (r.position !== undefined ? { position: r.position } : {});
const graphRead = (ctx, project) => sa(ctx, 'story_atom_graph', { project_id: project });
const nameIn = (g, id) => g.nodes.find(n => n.id === id)?.name ?? 'another item';

function pointingAt(g, id) {
  const others = g.nodes.filter(n => n.id !== id);
  const born = others.filter(n => (g.parents?.[n.id] ?? []).includes(id));
  const semantic = (g.semantic ?? []).filter(r => r.target === id && r.node !== id);
  const fields = others.flatMap(n => Object.entries(n.fields ?? {})
    .filter(([key, v]) => key !== '_semantic_relations' && refersTo(v, id))
    .map(([key]) => ({ node: n, key })));
  return { born, semantic, fields };
}

const planFor = (ctx, project, op, nodes) => personTurns(ctx, project).then(turns => ctx.store.writeGraphPlan(ctx.person.id, project, { op, nodes, turns, at: Date.now() }));

async function applyPlan(ctx, project, op, nodes) {
  if (ctx?.external === true) { await ctx.store?.writeGraphPlan?.(ctx.person?.id, project, null).catch(() => {}); return; }
  const plan = await ctx.store.readGraphPlan(ctx.person.id, project);
  const same = Boolean(plan) && plan.op === op && Array.isArray(plan.nodes) && plan.nodes.length === nodes.length && plan.nodes.every((id, i) => id === nodes[i]);
  const fresh = Boolean(plan) && Date.now() - plan.at <= PLAN_MS;
  if (!same || !fresh || (await personTurns(ctx, project)) <= plan.turns) throw new Error(CONFIRM_FIRST);
  await ctx.store.writeGraphPlan(ctx.person.id, project, null);
}

export const MERGE_SNAPSHOTS = new Map();

async function foldApply(ctx, project, W, L) {
  const done = [];
  const g0 = await graphRead(ctx, project);
  const own = L.semantic_relations ?? [];
  const toWinner = own.filter(r => r.target !== W.node && r.target !== L.node);
  const pointing = pointingAt(g0, L.node);
  const stuckAt = left => outcome(done, [...left, `${L.name} is still in the story, so nothing was retired.`, `To finish, move the rest to ${W.name} first, then fold again.`]);

  const blocked = pointing.fields.filter(({ node: c, key }) => REF_FORM[key] !== c.kind).map(({ node: c }) => `${c.name} still points at ${L.name}.`);
  if (blocked.length) return stuckAt(blocked);

  const moments = [], preMoments = [];
  for (const t of L.time_point_ids) {
    const m = await readMoment(ctx, project, t);
    if (valueIn(m, L.kind, L.node)) {
      preMoments.push({ time_point: t, ...(L.kind === 'locations' ? { location: m.location } : { [LISTS[L.kind]]: [...(m[LISTS[L.kind]] ?? [])] }) });
      moments.push({ time_point: t, ...revised(m, L.kind, { out: L.node, into: W.node }) });
    }
  }
  const snap = {
    kind: L.kind,
    winner: { node: W.node, name: W.name, time_points: [...(W.time_point_ids ?? [])] },
    loser: { node: L.node, name: L.name, time_points: [...(L.time_point_ids ?? [])], fields: { ...(L.fields ?? {}) } },
    preMoments,
    toWinner: [...toWinner],
    pointingSemantic: [...pointing.semantic],
    pointingFields: pointing.fields.map(({ node: c, key }) => ({ node: c.id, kind: c.kind, key, value: c.fields[key] })),
    pointingBorn: pointing.born.map(c => ({ node: c.id, kind: c.kind, born_from: [...(g0.parents[c.id] ?? [])] })),
  };
  MERGE_SNAPSHOTS.set(`${project}|${L.node}`, snap);
  MERGE_SNAPSHOTS.set(`${project}|${W.node}`, snap);
  const joined = unique([...W.time_point_ids, ...L.time_point_ids, ...toWinner.flatMap(r => r.time_points ?? [])]);
  if (moments.length > 0 || joined.length !== W.time_point_ids.length) {
    const forms = { ...(moments.length ? { time_point: moments } : {}), [W.kind]: [{ node: W.node, time_points: joined }] };
    const no = await write(ctx, project, forms);
    if (no) return outcome([], [`I couldn't fold ${L.name} into ${W.name}: ${refusal(no)}`]);
    const w2 = await readNode(ctx, project, W.node);
    if (!L.time_point_ids.every(t => (w2?.time_point_ids ?? []).includes(t))) {
      return outcome([], [`The moments of ${L.name} did not move to ${W.name}, so ${L.name} is still in the story.`]);
    }
    done.push(`The moments of ${L.name} are now with ${W.name}.`);
  }

  if (toWinner.length) {
    const no = await write(ctx, project, { semantic_relation: toWinner.map(r => ({ node: W.node, operation: 'add', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) })) });
    if (no) return stuckAt([`Links from ${L.name} could not move to ${W.name}: ${refusal(no)}`]);
  }
  if (own.length) {
    const no = await write(ctx, project, { semantic_relation: own.map(r => ({ node: L.node, operation: 'remove', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) })) });
    if (no) return stuckAt([`${L.name} still has its own links: ${refusal(no)}`]);
    if (toWinner.length) done.push(`The links of ${L.name} are now with ${W.name}.`);
  }

  if (pointing.semantic.length) {
    const forms = pointing.semantic.flatMap(r => [
      { node: r.node, operation: 'remove', relation: r.relation, target: L.node, time_points: r.time_points, ...posOf(r) },
      ...(r.node === W.node ? [] : [{ node: r.node, operation: 'add', relation: r.relation, target: W.node, time_points: r.time_points, ...posOf(r) }]),
    ]);
    const no = await write(ctx, project, { semantic_relation: forms });
    if (no) return stuckAt([`Links to ${L.name} from other items could not move to ${W.name}: ${refusal(no)}`]);
    done.push(`Links to ${L.name} now point at ${W.name}.`);
  }

  if (pointing.fields.length) {
    const byForm = {};
    for (const { node: c, key } of pointing.fields) {
      const v = c.fields[key];
      (byForm[c.kind] ??= []).push({ node: c.id, [key]: Array.isArray(v) ? unique(v.map(x => (x === L.node ? W.node : x))) : W.node });
    }
    const no = await write(ctx, project, byForm);
    if (no) return stuckAt([`Things that point at ${L.name} could not move to ${W.name}: ${refusal(no)}`]);
    done.push(`Things that pointed at ${L.name} now point at ${W.name}.`);
  }

  if (pointing.born.length) {
    const byForm = {};
    for (const c of pointing.born) (byForm[c.kind] ??= []).push({ node: c.id, born_from: unique([...(g0.parents[c.id] ?? []).filter(p => p !== L.node), ...(c.id === W.node ? [] : [W.node])]) });
    const no = await write(ctx, project, byForm);
    if (no) return stuckAt(pointing.born.map(c => `${c.name} still comes from ${L.name}: ${refusal(no)}`));
    done.push(`Items that came from ${L.name} now come from ${W.name}.`);
  }

  const g1 = await graphRead(ctx, project);
  const left = pointingAt(g1, L.node);
  const l1 = await readNode(ctx, project, L.node);
  const w1 = await readNode(ctx, project, W.node);
  const winnerHas = r => (w1?.semantic_relations ?? []).some(x => x.relation === r.relation && x.target === r.target);
  const leftovers = [
    ...left.born.map(c => `${c.name} still comes from ${L.name}.`),
    ...left.semantic.map(r => `${nameIn(g1, r.node)} is still linked to ${L.name}.`),
    ...left.fields.map(({ node: c }) => `${c.name} still points at ${L.name}.`),
    ...(l1?.semantic_relations ?? []).filter(r => r.target !== L.node).map(r => `${L.name} still has a link to ${nameIn(g1, r.target)}.`),
    ...toWinner.filter(r => !winnerHas(r)).map(r => `The link from ${L.name} to ${nameIn(g1, r.target)} did not arrive at ${W.name}.`),
  ];
  if (leftovers.length) return stuckAt(leftovers);

  const l2 = await readNode(ctx, project, L.node);
  const no = await write(ctx, project, { node_retire: [{ node: l2.node, expected_version: l2.version, reason: `folded into ${W.name}`, time_points: l2.time_point_ids, replacement: W.node }] });
  if (no) return outcome(done, [`${L.name} is still in the story: ${refusal(no)}`]);
  const l3 = await readNode(ctx, project, L.node);
  return l3?.retired === true && !(await listed(ctx, project, L.name, L.node))
    ? outcome([...done, `${L.name} is folded into ${W.name} and no longer shows in the story.`], [])
    : outcome(done, [`${L.name} is still in the story.`]);
}

export async function keeperSaid(ctx, project, A, B, a = {}) {
  const explicit = a?.keep ?? a?.into ?? a?.choice;
  if (explicit !== undefined && explicit !== null) {
    if (explicit === 0) return A;
    if (explicit === 1) return B;
    const w = norm(explicit);
    if (w && (w === norm(A.name) || explicit === A.node)) return A;
    if (w && (w === norm(B.name) || explicit === B.node)) return B;
  }
  const said = [...(await ctx.store.readChat(ctx.person.id, project).catch(() => []))].reverse().find(e => e?.role === 'user' && !e.notice);
  const text = String(ctx?.message || said?.display || said?.content || '');
  const esc = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const keeps = n => new RegExp(`\\b(?:keep|keeping|use)\\s+(?:the\\s+name\\s+)?${esc(n.name)}\\b(?!\\s*\\w*\\s*into)|\\b${esc(n.name)}\\s+stays\\b|\\binto\\s+${esc(n.name)}\\b`, 'i').test(text);
  const [long, short] = A.name.length >= B.name.length ? [A, B] : [B, A];
  const keepLong = keeps(long);
  const keepShort = new RegExp(`\\b(?:keep|keeping|use)\\s+(?:the\\s+name\\s+)?${esc(short.name)}\\b|\\b${esc(short.name)}\\s+stays\\b|\\binto\\s+(?:him|her|them|${esc(short.name)})\\b`, 'i')
    .test(text.replace(new RegExp(esc(long.name), 'gi'), ' '));
  if (keepLong !== keepShort) return keepLong ? long : short;
  if (ctx?.external === true) return B;
  return null;
}

async function fold(ctx, project, a) {
  const p = await pair(ctx, project, a);
  if (p.stop) return p.stop;
  const { from: A, to: B } = p;
  if (A.node === B.node || A.kind !== B.kind) return outcome([], [`${A.name} and ${B.name} can't be joined.`]);
  const plan = await ctx.store.readGraphPlan(ctx.person.id, project).catch(() => null);
  const planned = plan?.op === 'fold' && Array.isArray(plan.nodes) && plan.nodes.includes(A.node) && plan.nodes.includes(B.node) && [A.node, B.node].includes(plan.nodes[0])
    ? (plan.nodes[0] === A.node ? A : B) : null;
  const kept = proper(A.name) === proper(B.name) ? (await keeperSaid(ctx, project, A, B, a)) ?? planned : null;
  if (proper(A.name) === proper(B.name) && !kept) return { ask: `Which one stays: ${choose([A.name, B.name])}?`, choices: [A.name, B.name] };
  const [W, L] = kept ? (kept === A ? [A, B] : [B, A]) : proper(A.name) ? [A, B] : [B, A];
  if (a.confirm !== true) {
    await planFor(ctx, project, 'fold', [W.node, L.node]);
    return { plan: `${L.name} will be folded into ${W.name}: its moments and links move to ${W.name}, and ${L.name} drops out of the story. This cannot be undone.`, ask: 'Shall I do that?' };
  }
  await applyPlan(ctx, project, 'fold', [W.node, L.node]);
  return foldApply(ctx, project, W, L);
}

async function move(ctx, project, a) {
  const p = await pair(ctx, project, a);
  if (p.stop) return p.stop;
  const { from: A, to: B } = p;
  const tp = moment(a.time_point);
  if (A.kind !== B.kind || A.node === B.node || !(A.kind === 'locations' || LISTS[A.kind])) {
    return outcome([], [`A part of the story can't move from ${A.name} to ${B.name}.`]);
  }
  if (!A.time_point_ids.includes(tp)) return outcome([], [`${A.name} is not in that part of the story.`]);
  const m = await readMoment(ctx, project, tp);
  if (!m) return outcome([], ["I can't find that part of the story."]);
  const no = await write(ctx, project, {
    time_point: [{ time_point: tp, ...revised(m, A.kind, { out: A.node, into: B.node }) }],
    [A.kind]: [
      { node: A.node, time_points: A.time_point_ids.filter(t => t !== tp) },
      { node: B.node, time_points: unique([...B.time_point_ids, tp]) },
    ],
  });
  if (no) return outcome([], [`The part of the story did not move: ${refusal(no)}`]);
  const a2 = await readNode(ctx, project, A.node);
  const b2 = await readNode(ctx, project, B.node);
  const m2 = await readMoment(ctx, project, tp);
  const ok = !(a2?.time_point_ids ?? []).includes(tp) && (b2?.time_point_ids ?? []).includes(tp) && valueIn(m2, A.kind, B.node) && !valueIn(m2, A.kind, A.node);
  return ok ? outcome([`That part of the story is now with ${B.name}, not ${A.name}.`], []) : outcome([], [`The part of the story did not move from ${A.name} to ${B.name}.`]);
}

async function place(ctx, project, a) {
  const tps = unique((a.time_points?.length ? a.time_points : [a.time_point]).map(moment));
  const p = await pickIn(ctx, project, a, 'target', ['locations']);
  if (p.stop) return p.stop;
  const L = p.node;
  const beforeMoments = await Promise.all(tps.map(tp => readMoment(ctx, project, tp).catch(() => null)));
  const oldLocIds = unique(beforeMoments.map(m => m?.location).filter(loc => loc && loc !== L.node));
  const oldLocNodes = (await Promise.all(oldLocIds.map(id => readNode(ctx, project, id).catch(() => null)))).filter(Boolean);
  const no = await write(ctx, project, {
    time_point: tps.map(time_point => ({ time_point, location: L.node })),
    locations: [
      { node: L.node, time_points: unique([...L.time_point_ids, ...tps]) },
      ...oldLocNodes.map(old => ({ node: old.node, time_points: (old.time_point_ids ?? []).filter(t => !tps.includes(t)) })),
    ],
  });
  if (no) return outcome([], [`Those parts of the story were not placed: ${refusal(no)}`]);
  const read = await Promise.all(tps.map(tp => readMoment(ctx, project, tp)));
  const missed = tps.filter((_, i) => !valueIn(read[i], 'locations', L.node));
  if (missed.length) return outcome([], [`${missed.length} of ${tps.length} parts of the story did not take ${L.name}.`]);
  return outcome([`${tps.length === 1 ? 'That part of the story now happens' : `Those ${tps.length} parts of the story now happen`} in ${L.name}.`], []);
}

const charIn = (g, id) => g.nodes.some(n => n.id === id && n.kind === 'characters');
const charParentsIn = (g, id) => (g.parents?.[id] ?? []).filter(p => charIn(g, p));
const versionIn = (g, id) => g.nodes.find(n => n.id === id)?.version;
function derives(g, from, to) {
  const seen = new Set(), stack = [from];
  while (stack.length) {
    const id = stack.pop();
    if (id === to) return true;
    if (seen.has(id)) continue;
    seen.add(id);
    stack.push(...charParentsIn(g, id));
  }
  return false;
}
function sameIdentity(g, a, b) {
  const seen = new Set([a]), stack = [a];
  while (stack.length) {
    const id = stack.pop();
    if (id === b) return true;
    const near = [...charParentsIn(g, id), ...g.nodes.filter(n => n.kind === 'characters' && charParentsIn(g, n.id).includes(id)).map(n => n.id)];
    for (const x of near) if (!seen.has(x)) { seen.add(x); stack.push(x); }
  }
  return false;
}
function topOf(g, id) {
  const seen = new Set([id]);
  let cur = id;
  for (let up = charParentsIn(g, cur)[0]; up && !seen.has(up); up = charParentsIn(g, cur)[0]) { seen.add(up); cur = up; }
  return cur;
}
const liveIn = (g, n) => {
  if (!n || n.retired === true || !g.nodes.some(x => x.id === n.node)) throw new Error('node_not_found');
  return n;
};

async function alias(ctx, project, a) {
  const p = await pair(ctx, project, a, ['characters']);
  if (p.stop) return p.stop;
  const g = await graphRead(ctx, project);
  const c = liveIn(g, p.from), t = liveIn(g, p.to);
  const names = { node: { id: c.node, name: c.name }, target: { id: t.node, name: t.name } };
  if (c.node === t.node) return { ...outcome([], [`${c.name} is already that person.`]), names };
  if (c.kind !== 'characters' || t.kind !== 'characters') return { ...outcome([], [`Only two characters can be marked as one person; ${c.kind !== 'characters' ? c.name : t.name} is not a character.`]), names };
  if (derives(g, t.node, c.node)) return { ...outcome([], [`${t.name} already comes from ${c.name}, so ${c.name} can't also come from ${t.name}.`]), names };
  if (sameIdentity(g, c.node, t.node)) return { ...outcome([`${c.name} and ${t.name} are already one person.`], []), names };
  const from = topOf(g, c.node);
  const had = g.parents?.[from] ?? [];
  const no = await write(ctx, project, { characters: [{ node: from, expected_version: versionIn(g, from), born_from: unique([...had, t.node]) }] });
  if (no) return { ...outcome([], [`${c.name} and ${t.name} are not one person yet: ${refusal(no)}`]), names };
  const g1 = await graphRead(ctx, project);
  const now = g1.parents?.[from] ?? [];
  const ok = now.includes(t.node) && had.every(x => now.includes(x));
  return { ...(ok ? outcome([`${c.name} and ${t.name} are now one person.`], []) : outcome([], [`${c.name} and ${t.name} are not one person yet.`])), names };
}

async function unalias(ctx, project, a) {
  const rawId = roleValue(a, 'node') ?? a.pins?.node;
  const foldSnap = rawId ? MERGE_SNAPSHOTS.get(`${project}|${rawId}`) : null;
  const x = await pickIn(ctx, project, a, 'node', ['characters']);
  if (x.stop && !foldSnap) return x.stop;
  const g = await graphRead(ctx, project);
  if (foldSnap && (!x.node || x.node.retired === true || (!charParentsIn(g, x.node.node).length && !g.nodes.some(n => n.kind === 'characters' && n.id !== x.node.node && charParentsIn(g, n.id).includes(x.node.node))))) {
    const { winner, loser, kind, preMoments, toWinner, pointingSemantic, pointingFields, pointingBorn } = foldSnap;
    const restoreForms = {
      [kind]: [
        { node: loser.node, name: loser.name, time_points: loser.time_points },
        { node: winner.node, time_points: winner.time_points },
      ],
      ...(preMoments.length ? { time_point: preMoments } : {}),
    };
    await write(ctx, project, restoreForms);
    if (toWinner.length || pointingSemantic.length) {
      const semForms = [
        ...toWinner.flatMap(r => [
          { node: winner.node, operation: 'remove', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) },
          { node: loser.node, operation: 'add', relation: r.relation, target: r.target, time_points: r.time_points, ...posOf(r) },
        ]),
        ...pointingSemantic.flatMap(r => [
          ...(r.node === winner.node ? [] : [{ node: r.node, operation: 'remove', relation: r.relation, target: winner.node, time_points: r.time_points, ...posOf(r) }]),
          { node: r.node, operation: 'add', relation: r.relation, target: loser.node, time_points: r.time_points, ...posOf(r) },
        ]),
      ];
      if (semForms.length) await write(ctx, project, { semantic_relation: semForms });
    }
    if (pointingFields.length) {
      const byForm = {};
      for (const f of pointingFields) (byForm[f.kind] ??= []).push({ node: f.node, [f.key]: f.value });
      await write(ctx, project, byForm);
    }
    if (pointingBorn.length) {
      const byForm = {};
      for (const b of pointingBorn) (byForm[b.kind] ??= []).push({ node: b.node, born_from: b.born_from });
      await write(ctx, project, byForm);
    }
    MERGE_SNAPSHOTS.delete(`${project}|${loser.node}`);
    MERGE_SNAPSHOTS.delete(`${project}|${winner.node}`);
    return { ...outcome([`${loser.name} is its own item again.`], []), names: { node: { id: loser.node, name: loser.name } } };
  }
  const c = liveIn(g, x.node);
  const names = { node: { id: c.node, name: c.name } };
  if (c.kind !== 'characters') return { ...outcome([], [`${c.name} is not a character.`]), names };
  const own = charParentsIn(g, c.node);
  const kids = g.nodes.filter(n => n.kind === 'characters' && n.id !== c.node && charParentsIn(g, n.id).includes(c.node));
  if (!own.length && !kids.length) return { ...outcome([`${c.name} is already its own person.`], []), names };
  const keep = id => (g.parents?.[id] ?? []).filter(p => !charIn(g, p));
  const forms = [
    ...(own.length ? [{ node: c.node, expected_version: versionIn(g, c.node), born_from: keep(c.node) }] : []),
    ...kids.map(k => ({ node: k.id, expected_version: k.version, born_from: (g.parents?.[k.id] ?? []).filter(p => p !== c.node) })),
  ];
  const no = await write(ctx, project, { characters: forms });
  if (no) return { ...outcome([], [`${c.name} is still one person with the others: ${refusal(no)}`]), names };
  const g1 = await graphRead(ctx, project);
  const parentsNow = id => g1.parents?.[id] ?? [];
  const ok = !charParentsIn(g1, c.node).length
    && !kids.some(k => parentsNow(k.id).includes(c.node))
    && keep(c.node).every(p => parentsNow(c.node).includes(p));
  return { ...(ok ? outcome([`${c.name} is its own person again.`], []) : outcome([], [`${c.name} is still one person with the others.`])), names };
}

const RUN = { rename, fold, nest, link, unlink, retire, move, place, alias, unalias };

async function building(ctx, project) {
  const b = (await ctx.activeBuild?.()) ?? null;
  return Boolean(b && b.project === project && LIVE.has(b.status));
}

const FILLER = new Set(['the', 'one', 'in', 'of', 'a', 'an']);
const keepInput = ({ op, node, target, name, relation, time_point, reason, pins }) => ({ op, node, target, name, relation, time_point, reason, pins });
function matchOption(options, choice) {
  if (typeof choice === 'number') return Number.isInteger(choice) ? options[choice] ?? null : null;
  const text = norm(choice);
  if (!text) return null;
  const exact = options.find(o => norm(o.label) === text);
  if (exact) return exact;
  const said = new Set(text.split(/[^a-z0-9]+/).filter(Boolean));
  const hits = options.filter(o => {
    const keys = norm(o.label).split(/[^a-z0-9]+/).filter(w => w && !FILLER.has(w));
    return keys.length > 0 && keys.every(w => said.has(w));
  });
  return hits.length === 1 ? hits[0] : null;
}

async function answerChoice(ctx, project, input) {
  const pending = await ctx.store.readGraphPlan(ctx.person.id, project);
  const live = pending?.kind === 'choice' && pending.op === input.op && Date.now() - pending.at <= PLAN_MS && (ctx?.external === true || (await personTurns(ctx, project)) > pending.turns);
  if (!live) throw new Error('no_pending_choice');
  const hit = matchOption(pending.options, input.choice);
  if (!hit) {
    const labels = pending.options.map(o => o.label);
    await ctx.store.writeGraphPlan(ctx.person.id, project, { ...pending, turns: await personTurns(ctx, project), at: Date.now() });
    return { again: { ask: `Which one do you mean: ${choose(labels)}?`, choices: labels } };
  }
  await ctx.store.writeGraphPlan(ctx.person.id, project, null);
  return { input: { ...pending.input, op: pending.op, pins: { ...(pending.input.pins ?? {}), [pending.role]: hit.node } } };
}

async function askChoice(ctx, project, a, out) {
  await ctx.store.writeGraphPlan(ctx.person.id, project, { kind: 'choice', op: a.op, role: out.role, options: out.options, input: keepInput(a), turns: await personTurns(ctx, project), at: Date.now() });
  return { ask: out.ask, choices: out.choices };
}

export async function graphEdit(input = {}) {
  const { ctx } = input;
  const resolvedOp = ctx?.external === true && input.op === 'merge' ? 'fold' : input.op;
  if (!OPS.includes(resolvedOp)) throw new Error('unknown_op');
  const project = ctx?.project;
  if (!project) throw new Error('no_project');
  if (await building(ctx, project)) return { held: true, done: [], not_done: [], tell: "I'll make that change once the story is built." };
  let a = resolvedOp !== input.op ? { ...input, op: resolvedOp } : input;
  if (input.choice !== undefined && input.choice !== null) {
    const answer = await answerChoice(ctx, project, input).catch(e => (e?.message === 'no_pending_choice' ? null : Promise.reject(e)));
    if (answer?.again) return answer.again;
    a = answer ? { ...answer.input, ctx } : { ...a, choice: undefined };
  }
  let out;
  try { out = ctx?.saSupportsGraphOp ? await sa(ctx, 'story_atom_change', { project_id: project, ...keepInput(a), confirm: a.confirm }) : await RUN[a.op](ctx, project, a); }
  catch (e) {
    if (a.confirm === true && String(e?.message).startsWith('confirm_first')) out = await RUN[a.op](ctx, project, { ...a, confirm: false });
    else throw e;
  }
  if (out?.options) return askChoice(ctx, project, a, out);
  return out?.plan ? { ...out, tell: 'Nothing has changed yet. Tell the person this plan in your words and ask "Shall I do that?"; it is applied only after their yes in their next message.' } : out;
}

// ---------------------------------------------------------------- Media & Reference Skill Dispatchers (over runTool)
const PROJECT = { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$' };
const NODE = { type: 'string', pattern: '^[a-z][a-z0-9]*(_[a-z0-9]+)*$', maxLength: 160 };
const TIME_POINT = { type: 'string', pattern: '^time_point_[0-9a-z_]{1,60}$', maxLength: 80 };
const WAVE_ID = { type: 'string', pattern: '^wave_[0-9a-f]{32}$' };
const MEDIA = { type: 'string', pattern: '^media_[0-9a-f]{32}$' };
const DECISION = {
  type: 'object',
  properties: {
    item: { type: 'string', minLength: 1, maxLength: 200 },
    decision: { type: 'string', enum: ['keep', 'redo'] },
    note: { type: 'string', maxLength: 500 },
  },
  required: ['item', 'decision'],
  additionalProperties: false,
};

const invalid = details => Object.assign(new Error('invalid_request'), { code: 'invalid_request', ...(details ? { details } : {}) });
function checkInput(schema, input) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) throw invalid();
  const v = validateArgs(schema, input);
  if (!v.ok) throw invalid({ errors: v.errors });
  return input;
}
function checkList(name, list, { min = 1, max = 50 } = {}) {
  if (!Array.isArray(list) || list.length < min || list.length > max) throw invalid({ errors: [`${name}: needs ${min} to ${max} items`] });
  if (new Set(list.map(String)).size !== list.length) throw invalid({ errors: [`${name}: items must be unique`] });
}
function checkDecisions(decisions) {
  if (!Array.isArray(decisions) || decisions.length < 1 || decisions.length > 500) throw invalid({ errors: ['decisions: needs 1 to 500 items'] });
  if (new Set(decisions.map(d => d.item)).size !== decisions.length) throw invalid({ errors: ['decisions: each item once'] });
}
async function callTool(ctx, name, args, run = runTool) {
  const r = await run(ctx, name, JSON.stringify(args));
  if (!r?.ok) {
    const code = r?.data?.error ?? 'tool_error';
    throw Object.assign(new Error(code), { code, details: r?.data });
  }
  return r.data;
}
function waveArgs({ project_id, workspace_id, wave, nodes, exclude }) {
  return {
    action: 'request_approval',
    project_id,
    ...(workspace_id ? { workspace_id } : {}),
    wave,
    ...(nodes ? { include: nodes.map(n => `${n}:`) } : {}),
    ...(exclude?.length ? { exclude } : {}),
  };
}
function reviewArgs({ project_id, action, wave_id, decisions }) {
  return Object.fromEntries(Object.entries({ action, project_id, wave_id, decisions }).filter(([, v]) => v !== undefined));
}
async function linkGrounding(ctx, project_id, items, run = runTool) {
  for (const it of items) await callTool(ctx, 'media', { action: 'ground', project_id, node: it.node, slot: it.slot, media_id: it.media_id }, run);
}

const CAST_SCHEMA = { type: 'object', properties: { project_id: PROJECT, cast: { type: 'array', items: NODE } }, required: ['project_id', 'cast'], additionalProperties: false };
export async function generateCastReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(CAST_SCHEMA, input);
  checkList('cast', a.cast, { max: 50 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.cast }), run);
}

const LOC_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    locations: { type: 'array', items: NODE },
    grounding: { type: 'array', items: { type: 'object', properties: { node: NODE, top_down: MEDIA, left: MEDIA, right: MEDIA }, required: ['node'], additionalProperties: false } },
  },
  required: ['project_id', 'locations'],
  additionalProperties: false,
};
export async function generateLocationReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(LOC_SCHEMA, input);
  checkList('locations', a.locations, { max: 50 });
  const slots = { top_down: 'grounding_top_down', left: 'grounding_left', right: 'grounding_right' };
  const items = [];
  for (const g of a.grounding ?? []) {
    if (!a.locations.includes(g.node)) throw invalid({ errors: [`grounding: ${g.node} is not in locations`] });
    for (const [k, slot] of Object.entries(slots)) if (g[k]) items.push({ node: g.node, slot, media_id: g[k] });
  }
  await linkGrounding(ctx, a.project_id, items, run);
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.locations }), run);
}

const PROP_SCHEMA = { type: 'object', properties: { project_id: PROJECT, props: { type: 'array', items: NODE } }, required: ['project_id', 'props'], additionalProperties: false };
export async function generatePropReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(PROP_SCHEMA, input);
  checkList('props', a.props, { max: 50 });
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, wave: 'references', nodes: a.props }), run);
}

const STATE_ACTIONS = ['list', 'suggest', 'accept', 'decline', 'confirm', 'drop', 'add', 'swap'];
const STATE_NEEDS = { accept: ['suggestions'], decline: ['suggestions'], confirm: ['states'], drop: ['states'], add: ['of_node', 'differences', 'time_points'], swap: ['state', 'differences'] };
const STATE_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    action: { type: 'string', enum: STATE_ACTIONS },
    suggestions: { type: 'array', items: { type: ['integer', 'string'] } },
    decide: { type: 'boolean' },
    states: { type: 'array', items: { type: 'string', maxLength: 100 } },
    state: { type: 'string', maxLength: 100 },
    of_node: NODE,
    differences: { type: 'string', minLength: 1, maxLength: 500 },
    time_points: { type: 'array', items: { type: 'string', maxLength: 60 } },
  },
  required: ['project_id', 'action'],
  additionalProperties: false,
};
export async function suggestStates({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(STATE_SCHEMA, input);
  for (const key of STATE_NEEDS[a.action] ?? []) {
    const v = a[key];
    if (v === undefined || (Array.isArray(v) && !v.length)) throw invalid({ missing: key });
  }
  if (a.states) checkList('states', a.states, { min: 1, max: 50 });
  if (a.suggestions) checkList('suggestions', a.suggestions.map(String), { min: 1, max: 50 });
  if (a.time_points) checkList('time_points', a.time_points, { min: 1, max: 200 });
  return callTool(ctx, 'states', a, run);
}

const MAKE_REF_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    workspace_id: { type: 'string', maxLength: 120 },
    nodes: { type: 'array', items: NODE },
    exclude: { type: 'array', items: { type: 'string', maxLength: 200 } },
    grounding: { type: 'array', items: { type: 'object', properties: { node: NODE, top_down: MEDIA, left: MEDIA, right: MEDIA }, required: ['node'], additionalProperties: false } },
  },
  required: ['project_id'],
  additionalProperties: false,
};
export async function makeReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(MAKE_REF_SCHEMA, input);
  if (a.nodes !== undefined) checkList('nodes', a.nodes, { min: 1, max: 500 });
  if (a.exclude !== undefined) checkList('exclude', a.exclude, { min: 1, max: 500 });
  const slots = { top_down: 'grounding_top_down', left: 'grounding_left', right: 'grounding_right' };
  const items = [];
  for (const g of a.grounding ?? []) {
    if (a.nodes && !a.nodes.includes(g.node)) throw invalid({ errors: [`grounding: ${g.node} is not in nodes`] });
    for (const [k, slot] of Object.entries(slots)) if (g[k]) items.push({ node: g.node, slot, media_id: g[k] });
  }
  await linkGrounding(ctx, a.project_id, items, run);
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, workspace_id: a.workspace_id, wave: 'references', nodes: a.nodes, exclude: a.exclude }), run);
}

const REVIEW_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    action: { type: 'string', enum: ['list', 'submit', 'redo_wave'] },
    wave_id: WAVE_ID,
    decisions: { type: 'array', items: DECISION },
  },
  required: ['project_id', 'action'],
  additionalProperties: false,
};
export async function reviewReferences({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(REVIEW_SCHEMA, input);
  if (a.action === 'submit') {
    if (!a.decisions) throw invalid({ missing: 'decisions' });
    checkDecisions(a.decisions);
  }
  return callTool(ctx, 'review', reviewArgs(a), run);
}

const STORYBOARD_SCHEMA = {
  type: 'object',
  properties: {
    project_id: PROJECT,
    workspace_id: { type: 'string', maxLength: 120 },
    time_points: { type: 'array', items: TIME_POINT },
    exclude: { type: 'array', items: { type: 'string', maxLength: 200 } },
    grounding: { type: 'array', items: { type: 'object', properties: { time_point: TIME_POINT, media_id: MEDIA }, required: ['time_point', 'media_id'], additionalProperties: false } },
  },
  required: ['project_id'],
  additionalProperties: false,
};
export async function buildStoryboard({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(STORYBOARD_SCHEMA, input);
  if (a.time_points !== undefined) checkList('time_points', a.time_points, { min: 1, max: 500 });
  if (a.exclude !== undefined) checkList('exclude', a.exclude, { min: 1, max: 500 });
  const items = [];
  for (const g of a.grounding ?? []) {
    if (a.time_points && !a.time_points.includes(g.time_point)) throw invalid({ errors: [`grounding: ${g.time_point} is not in time_points`] });
    items.push({ node: g.time_point, slot: `grounding_${g.time_point}`, media_id: g.media_id });
  }
  await linkGrounding(ctx, a.project_id, items, run);
  return callTool(ctx, 'wave', waveArgs({ project_id: a.project_id, workspace_id: a.workspace_id, wave: 'boards', nodes: a.time_points, exclude: a.exclude }), run);
}

export async function reviewStoryboard({ ctx, run = runTool, ...input } = {}) {
  const a = checkInput(REVIEW_SCHEMA, input);
  if (a.action === 'submit') {
    if (!a.decisions) throw invalid({ missing: 'decisions' });
    checkDecisions(a.decisions);
  }
  return callTool(ctx, 'review', reviewArgs(a), run);
}
