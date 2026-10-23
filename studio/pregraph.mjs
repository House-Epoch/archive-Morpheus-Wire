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
import { normName, countTokens, timePointsOf } from './windows.mjs';

const env = process.env;
const num = (v, d) => { const n = Number(v); return v !== undefined && v !== '' && Number.isFinite(n) ? n : d; };
export const CONFIG = {
  provider: env.PREGRAPH_PROVIDER === 'openai' ? 'openai' : 'replicate',
  // Directive 8: gpt-6-luna for both. repairModel / repairEffort keep their old names (the server reports them) but
  // mean Story Atom's remaining jobs after Stage 1 (cleanup, l5_pass, living stage), at high effort.
  stage1Model: env.PREGRAPH_STAGE1_MODEL || 'gpt-6-luna',
  repairModel: env.PREGRAPH_REPAIR_MODEL || 'gpt-6-luna',
  // Stage 1 runs at 'low' by default (live reasoning_effort enum: none|low|medium|high|xhigh); override with PREGRAPH_STAGE1_EFFORT.
  stage1Effort: env.PREGRAPH_STAGE1_EFFORT || 'low',
  repairEffort: env.PREGRAPH_REPAIR_EFFORT || 'high',
  parallel: num(env.PREGRAPH_PARALLEL, 24),
  // 700 output (reasoning included) + ~290 input keeps a call near the ~1,000 goal; at 400, 10 of 184 LOW calls spent it all on reasoning and answered nothing.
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
{"characters":[{"name":"","appearance":""}],"wardrobe":[{"name":"","appearance":""}],"locations":[{"name":"","interior_exterior":"interior|exterior"}],"props":[{"name":""}],"dialogue":["exact words spoken"],"action":"what happens","time_of_day":"dawn|morning|midday|afternoon|late_afternoon|dusk|evening|night"}
characters: the cast present or speaking, each by full name as written, titles attached. wardrobe: an outfit worn. locations: the literal place of this moment. props: objects present or used. dialogue: spoken words exactly as written. action: what happens on screen. time_of_day: only when stated.
Naming: names in plain words; code builds each id as full-word lowercase snake_case with its kind prefix (character_evan_mercer, time_point_0001); never write ids or short names.`;
// Story Atom's own jobs after Stage 1: one call each.
// The host (this file) runs Story Atom's tools: it fetched this job and submits the reply as the job's forms. The job's
// instructions describe Story Atom's tool loop; this line only tells the model that the loop is run for it (transport).
const JOB_SYSTEM = 'You answer one Story Atom graph job. Follow its instructions exactly. You have no tools and need none: the host already called story_atom_next for this project and will submit your reply as the forms of this job with story_atom_submit. Never report a blocker or missing tools; answer the forms. Reply with one JSON object only, keyed by the form kinds listed, each an array of entries.';

class TransportError extends Error { constructor(m) { super(m); this.transport = true; } }
const sleep = ms => new Promise(r => setTimeout(r, ms));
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
export async function callModel({ model, system, prompt, effort, maxTokens, verbosity, signal, config = CONFIG }) {
  if (config.provider === 'openai') {
    const body = await http(`${config.openaiBase}/chat/completions`, {
      method: 'POST', headers: { Authorization: 'Bearer ' + config.openaiKey, 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: model.replace(/^openai\//, ''), messages: [{ role: 'system', content: system }, { role: 'user', content: prompt }],
        ...(effort ? { reasoning_effort: effort } : {}), max_completion_tokens: maxTokens, ...(verbosity ? { verbosity } : {}) }),
    }, signal);
    const u = body.usage || {};
    return { text: String(body.choices?.[0]?.message?.content ?? ''), input: nz(u.prompt_tokens), output: nz(u.completion_tokens),
      reasoning: nz(u.completion_tokens_details?.reasoning_tokens), id: body.id, metrics: u };
  }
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

// An entry shaped to its form: Story Atom's rules say "at" for time points and describe appearance as an object,
// while the forms take time_points and text. Fields a form doesn't have are dropped rather than flagged.
const asText = v => v && typeof v === 'object' ? (Array.isArray(v) ? v.map(asText).join(', ') : Object.entries(v).filter(([, x]) => x != null && x !== '').map(([k, x]) => k + ': ' + asText(x)).join('; ')) : v;
// node + expected_version are not form fields but the keys that make an entry CHANGE a known node; dropping them turned
// every change into a new (or nameless, rejected) node (RC1). Merges are updates and depend on them.
// time_point is the time point form's own key (not listed among its fields); dropping it made every entry "time_point undefined".
const UPDATE_KEYS = new Set(['node', 'expected_version', 'time_point']);
export function fit(entry, fields) {
  if (!entry || typeof entry !== 'object' || !fields) return entry;
  const e = { ...entry };
  if (e.at !== undefined && fields.time_points) e.time_points = [...new Set([...(e.time_points || []), ...[].concat(e.at)])];
  delete e.at;
  for (const [k, v] of Object.entries(e)) {
    if (UPDATE_KEYS.has(k)) continue;
    if (!fields[k]) { delete e[k]; continue; }
    if (fields[k].type === 'text' && typeof v === 'object' && v !== null) e[k] = asText(v);
  }
  return e;
}

/** A model's forms reduced to the kinds the job allows (a kind in the other number is the same kind), entries fitted. */
export function normaliseForms(forms, allowedForms) {
  const allowed = Object.keys(allowedForms || {});
  const kindOf = k => allowed.includes(k) ? k : allowed.find(a => a === k + 's' || a + 's' === k) ?? k;
  const given = Object.keys(forms || {});
  const kept = {};
  for (const k of given) if (allowed.includes(kindOf(k))) kept[kindOf(k)] = [...(kept[kindOf(k)] || []), ...(Array.isArray(forms[k]) ? forms[k] : [])];
  if (given.length && !Object.keys(kept).length) throw new Error('wrong form kinds (' + given.join(', ') + '); use only: ' + allowed.join(', '));
  for (const kind of Object.keys(kept)) kept[kind] = kept[kind].map(e => fit(e, allowedForms[kind]?.fields));
  return { kept, dropped: given.filter(k => !allowed.includes(kindOf(k))) };
}

const KINDS = ['characters', 'wardrobe', 'locations', 'props', 'action', 'dialogue', 'time_of_day'];
const NAMED = ['characters', 'wardrobe', 'locations', 'props'];
const text1 = v => typeof v === 'string' ? v.trim() : '';
// An item the model gave as a plain string or an object with a name: [name, rest-of-the-object-as-given].
const itemOf = it => {
  if (typeof it === 'string') return [text1(it), {}];
  if (it && typeof it === 'object') { const { name, ...rest } = it; const out = {}; for (const [k, v] of Object.entries(rest)) out[k] = typeof v === 'string' ? v.trim() : v; return [text1(name), out]; }
  return ['', {}];
};
const listOf = v => v == null || v === '' ? [] : Array.isArray(v) ? v : [v];
const countsOf = a => Object.fromEntries(KINDS.map(k => [k, k === 'action' || k === 'time_of_day' ? (text1(a?.[k]) ? 1 : 0) : listOf(a?.[k]).length]));

/**
 * One answer turned into Story Atom extract forms, WITHOUT judging content: values go through exactly as written
 * (trimmed strings). `known` is {kind: [{node?, name}]}: a name equal (Story Atom's normName) to a known node of that kind
 * is not created again, it is only referenced by name. `offered` (optional array) limits the form kinds emitted.
 */
export function stage1Forms(answer, tp, known = {}, offered = null) {
  const a = answer && typeof answer === 'object' ? answer : {};
  const has = kind => !offered || offered.includes(kind);
  const knownKeys = kind => new Set((known[kind] || []).map(n => normName(n.name)));
  const forms = {};
  const create = (kind, entry) => { if (has(kind)) (forms[kind] ||= []).push(entry); };
  const names = { characters: [], locations: [], props: [] };
  for (const kind of NAMED) {
    const seen = new Set(), have = knownKeys(kind);
    for (const raw of listOf(a[kind])) {
      const [name, rest] = itemOf(raw), key = normName(name);
      if (!key || seen.has(key)) continue;
      seen.add(key);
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
    const entries = [];
    if (Object.keys(entry).length > 1) entries.push(entry);
    // A separate entry, so a value Story Atom's enum refuses never costs the rest of the time point (transport only).
    if (tod) entries.push({ time_point: tp, time_of_day: tod });
    if (entries.length) forms.time_point = entries;
  }
  return forms;
}

const summarise = (rows, config, started) => {
  const ok = rows.filter(r => !r.error), totals = ok.map(r => r.tokens.total);
  return {
    calls: rows.length, failed: rows.length - ok.length,
    tokens: { median: stat(totals, 0.5), p95: stat(totals, 0.95), max: Math.max(0, ...totals), total: totals.reduce((x, y) => x + y, 0) },
    input: { median: stat(ok.map(r => r.tokens.input), 0.5), max: Math.max(0, ...ok.map(r => r.tokens.input)) },
    output: { median: stat(ok.map(r => r.tokens.output), 0.5), max: Math.max(0, ...ok.map(r => r.tokens.output)) },
    wall_ms: Date.now() - started, model: config.stage1Model, provider: config.provider, effort: config.stage1Effort,
  };
};

/**
 * One Stage 1 call: one Story Atom time point `tp` ({time_point, text}) in, one answer out. One retry on a transport
 * failure only. An unparsed reply is an empty answer (outcome 'unparsed'). Records one cost row.
 */
export async function stage1Call({ tp, config = CONFIG, signal, record = async () => {} }) {
  const ask = config.callModel ?? callModel;
  const prompt = `[${tp.time_point}] ${tp.text}`;
  const t0 = Date.now();
  let out = null, error = '';
  for (let attempt = 1; attempt <= 2 && !out; attempt++) {
    if (signal?.aborted) { error = 'aborted'; break; }
    try { out = await ask({ model: config.stage1Model, system: STAGE1_PROMPT, prompt, effort: config.stage1Effort, maxTokens: config.stage1MaxTokens, verbosity: 'low', signal, config }); }
    catch (e) { error = e.message; if (!e.transport || signal?.aborted) break; }
  }
  const ms = Date.now() - t0;
  let answer = {}, outcome = out ? 'answered' : 'failed', estimated = false, input = out?.input, output = out?.output;
  if (out) {
    try { answer = answerOf(out.text); } catch { answer = {}; outcome = 'unparsed'; }
    if (input === undefined) { input = countTokens(STAGE1_PROMPT) + countTokens(prompt); estimated = true; }
    if (output === undefined) { output = countTokens(out.text); estimated = true; }
  }
  const tokens = { input: input ?? 0, output: output ?? 0, total: (input ?? 0) + (output ?? 0) };
  await record({ kind: 'model', stage: 'stage1', provider: config.provider, model: config.stage1Model, effort: config.stage1Effort, time_point: tp.time_point,
    input_tokens: tokens.input, output_tokens: tokens.output, total_tokens: tokens.total, ...(estimated ? { tokens_estimated: true } : {}),
    ...(out?.reasoning !== undefined ? { reasoning_tokens: out.reasoning } : {}), ms, outcome, ...(out ? {} : { reason: error || 'failed' }), items: countsOf(answer),
    answer, raw: String(out?.text ?? '').slice(0, 2000) });
  return { time_point: tp.time_point, text: tp.text, answer, tokens, ms, ...(out ? {} : { error: error || 'failed' }) };
}

/**
 * Offline measurement: the text cut into Story Atom's time points, one Stage 1 call each in a bounded pool.
 * Returns {windows: [{time_point, text, answer, tokens, ms, error?}], summary}.
 */
export async function stage1Windows({ text, report = () => {}, record = async () => {}, signal, config = CONFIG }) {
  const points = timePointsOf(text), started = Date.now(), windows = new Array(points.length);
  report({ type: 'stage1', windows: points.length, parallel: config.parallel });
  let finished = 0;
  await pool(points.map((tp, i) => [tp, i]), config.parallel, async ([tp, i]) => {
    windows[i] = await stage1Call({ tp, config, signal, record });
    report({ type: 'windows_done', done: ++finished, of: points.length });
  });
  const summary = summarise(windows, config, started);
  await record({ kind: 'stage1_summary', ...summary });
  return { windows, summary };
}
export const stage1TimePoints = stage1Windows;

/**
 * Runs a project's pregraph. `client.call(name, args)` calls Story Atom as the person. `report(event)` gets progress;
 * `record(entry)` gets every model call for the cost log. Ends `done` once Story Atom's pass is through its living
 * stage; Story Atom's validator findings at that point are returned as information (`validator`), never acted on.
 * `source` is accepted for compatibility; the time point texts are always read from Story Atom.
 */
export async function runPregraph({ client, project, report = () => {}, record = async () => {}, signal, stage1Only = false, replicateToken, config: given }) {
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
      await sleep(3000);
    }
  };
  const done = job => job.done || job.graph_done;
  // Each accepted submit returns the next job; use it when it is complete, else ask.
  const after = async reply => { const n = reply?.structuredContent?.next; return n && n.job && n.forms ? n : next(); };
  // Transport recovery, not a validator: Story Atom can answer a submit INTERNAL_ERROR after its writes landed. Ask next:
  // a moved cursor means the write landed (go on with that job, empty receipt); an unmoved one gets the SAME forms once more
  // (Story Atom's already_applied guard makes that safe). A second failure stays a refusal. Forms are never changed.
  const submit = async (job, forms) => {
    const args = { project_id: project, job: job.job, forms };
    let reply = await client.call('story_atom_submit', args);
    if (reply?.structuredContent?.code !== 'INTERNAL_ERROR') return { reply };
    // Seen live: Story Atom's store call timed out at 15 s while the database still finished the write; resubmitting at
    // once raced that write and timed out too. So watch the cursor for a while before the one resubmit.
    const waitMs = config.recoverWaitMs ?? 90000, pollMs = config.recoverPollMs ?? 5000, t0 = Date.now();
    for (;;) {
      const moved = await next();
      if (done(moved) || moved.job !== job.job) {
        report({ type: 'internal_error_recovered', job: job.job, waited_ms: Date.now() - t0 });
        return { reply: { structuredContent: { accepted: true } }, recovered: true, moved };
      }
      if (Date.now() - t0 >= waitMs || aborted()) break;
      await sleep(pollMs);
    }
    reply = await client.call('story_atom_submit', args);
    return { reply };
  };
  const blockedBy = (job, reply, summary) => {
    const reason = textOf(reply).slice(0, 600) || 'submit refused';
    report({ type: 'blocked', job: job.job, reason, ...tally });
    return result({ blocked: true, job: job.job, reason }, summary);
  };

  let job = await next();
  let summary = null;

  if (!done(job) && job.stage === 'extract') {
    // ---- Stage 1 ------------------------------------------------------------------------------------------------
    const first = Number(String(idsIn(job)[0] || '').match(/(\d+)$/)?.[1]) || 1;
    let texts;
    try {
      const total = Number(jobOf(await client.call('story_atom_projects', { action: 'open', project_id: project })).time_points) || 0;
      const ids = Array.from({ length: Math.max(0, total - first + 1) }, (_, i) => pad(first + i));
      texts = [];
      for (let i = 0; i < ids.length; i += 96) for (const s of jobOf(await client.call('story_atom_source', { project_id: project, time_points: ids.slice(i, i + 96) })).source ?? []) texts.push(s);
      texts.sort((a, b) => a.order - b.order);
    } catch (error) { report({ type: 'blocked', job: job.job, reason: error.message }); return result({ blocked: true, job: job.job, reason: error.message }); }

    // Stage 1's own abort: any early return stops the calls still running.
    const ctl = new AbortController();
    signal?.addEventListener('abort', () => ctl.abort());
    const started = Date.now(), rows = [], waiting = new Map();
    for (const t of texts) { let resolve; const promise = new Promise(r => { resolve = r; }); waiting.set(t.time_point, { promise, resolve }); }
    report({ type: 'stage1', windows: texts.length, parallel: config.parallel });
    const fan = pool(texts, config.parallel, async t => {
      const row = await stage1Call({ tp: t, config, signal: ctl.signal, record });
      rows.push(row); waiting.get(t.time_point).resolve(row);
    });
    fan.catch(() => {});
    const bail = extra => { ctl.abort(); return result(extra); };

    // Same-kind same-name reconcile is Story Atom's own: each job's forms carry known_nodes, rebuilt from the graph
    // after every submit, so a name Story Atom already holds is referenced, never created again.
    while (!done(job) && job.stage === 'extract') {
      if (aborted()) return bail({ stopped: true });
      const ids = idsIn(job), unknown = ids.filter(id => !waiting.has(id));
      if (!ids.length || unknown.length) { const reason = 'job covers unknown time points: ' + (unknown.join(', ') || job.time_points); report({ type: 'blocked', job: job.job, reason }); return bail({ blocked: true, job: job.job, reason }); }
      const answered = await Promise.race([Promise.all(ids.map(id => waiting.get(id).promise)), new Promise(r => { if (signal?.aborted) r(null); else signal?.addEventListener('abort', () => r(null)); })]);
      if (!answered || aborted()) return bail({ stopped: true });
      const offered = Object.keys(job.forms || {});
      const known = {};
      for (const k of KINDS) if (job.forms?.[k]) known[k] = job.forms[k].known_nodes || [];
      const forms = {};
      for (const row of answered) {
        const f = stage1Forms(row.answer, row.time_point, known, offered);
        for (const [kind, list] of Object.entries(f)) {
          if (kind === 'time_point') forms.time_point = [...(forms.time_point || []), ...list];
          else if (kind === 'dialogue') forms.dialogue = [...(forms.dialogue || []), ...list];
          else {
            // Same name from another time point of this job: merge its time_points into the first entry (each keeps its tag).
            const mine = forms[kind] || (forms[kind] = []);
            for (const e of list) {
              const first = mine.find(m => normName(m.name) === normName(e.name));
              if (first) first.time_points = [...new Set([...(first.time_points || []), ...(e.time_points || [])])];
              else mine.push(e);
            }
          }
        }
      }
      const { reply, recovered, moved } = await submit(job, forms);
      if (refused(reply)) { const r = blockedBy(job, reply); ctl.abort(); return r; }
      tally.flagged += countOf(reply); tally.jobs++; tally.time_points += ids.length;
      await record({ kind: 'stage1_submit', project, job: job.job, sent: Object.fromEntries(Object.entries(forms).map(([k, v]) => [k, v.length])), written: receiptOf(reply).written, rejected: countOf(reply),
        offered: Object.keys(job.forms || {}), forms, receipt: jsonSafe(receiptOf(reply)), ...(recovered ? { recovered: true } : {}) });
      report({ type: 'progress', job: job.job, stage: 'stage1', ...tally });
      job = recovered ? moved : await after(reply);
    }
    await fan;
    summary = summarise(rows, config, started);
    await record({ kind: 'stage1_summary', ...summary });
    if (summary.failed) report({ type: 'windows_failed', failed: summary.failed, of: summary.calls });
  }
  if (stage1Only) { report({ type: 'stage1_done', ...tally }); return result({ stage1_done: true }, summary); }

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
        forms = normaliseForms((a => a.forms ?? a)(answerOf(out.text)), job.forms).kept;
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
  return result({ done: true, ...info }, summary);
}
