// Story Atom hybrid BACK: copy of src/lib.mjs (read-only front), changed only in the ledger (runs-back/spend.jsonl) and budget ($12). Shared machinery:
//  - the tokenizer cut (25 o200k tokens per time point, snapped forward to the next word start) and the marked source;
//  - a runner whose every call carries one fixed system message (instructions + whole source + snapshot) so prompt caching hits,
//    with the task alone in the user message and a strict JSON schema as the shape contract;
//  - a spend ledger shared by every run in this folder (budget stop $12 for the back half).
// Code only chooses inputs, organizes, indexes and measures. It never checks, gates, repairs or re-asks a model answer:
// a call is retried only for transport failures (network, 429, 5xx), never because of what the answer says.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Tiktoken } from 'js-tiktoken/lite';
import o200k from 'js-tiktoken/ranks/o200k_base';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const enc = new Tiktoken(o200k);
export const countTokens = s => enc.encode(String(s)).length;
export const pad = n => String(n).padStart(4, '0');
export const chunk = (a, n) => Array.from({ length: Math.ceil(a.length / n) }, (_, i) => a.slice(i * n, i * n + n));
export const ranges = nums => { const s = [...new Set(nums)].sort((a, b) => a - b), out = []; for (const n of s) { const r = out.at(-1); if (r && n === r[1] + 1) r[1] = n; else out.push([n, n]); } return out.map(([a, b]) => (a === b ? pad(a) : pad(a) + '-' + pad(b))).join(','); };
/** "0001-0040,0050" -> [1..40, 50]; unreadable parts are skipped (indexing, not checking). */
export function expandRanges(spec) {
  const out = new Set();
  for (const part of String(spec ?? '').split(',')) {
    const m = part.trim().replace(/^tp/i, '').match(/^(\d+)(?:\s*-\s*(?:tp)?(\d+))?$/i); if (!m) continue;
    for (let n = Number(m[1]); n <= Number(m[2] ?? m[1]); n++) out.add(n);
  }
  return [...out].sort((x, y) => x - y);
}

/**
 * Tokenizer cut. The source is LF-normalised and trimmed, encoded with o200k_base, and a new time point starts once the
 * current one holds at least 25 tokens AND the next token begins a word (starts with whitespace), so no word is split.
 * Returns [{n, id, start, end, tokens, text}] with character offsets into the normalised source.
 */
export function cutTimePoints(source, size = 25) {
  const text = String(source).replace(/\r\n?/g, '\n').trim();
  const ids = enc.encode(text);
  const pieces = ids.map(t => enc.decode([t]));
  const points = [];
  let start = 0, pos = 0, count = 0;
  for (let i = 0; i < pieces.length; i++) {
    if (count >= size && /^\s/.test(pieces[i])) { points.push({ start, end: pos, tokens: count }); start = pos; count = 0; }
    pos += pieces[i].length; count++;
  }
  if (count) points.push({ start, end: pos, tokens: count });
  // decode piecewise can differ from the source only on multi-token characters; re-anchor offsets on the real text length
  if (pos !== text.length) console.warn(`cut: decoded length ${pos} != source length ${text.length}`);
  return { text, points: points.map((p, i) => ({ n: i + 1, id: pad(i + 1), ...p, text: text.slice(p.start, p.end).trim() })) };
}
/** The whole source with a [tp0001] marker before the first word of every time point. */
export function markedSource({ text, points }) {
  let out = '';
  for (const p of points) { const s = text.slice(p.start, p.end); const lead = s.match(/^\s*/)[0]; out += lead + `[tp${p.id}] ` + s.slice(lead.length); }
  return out;
}

// ------------------------------------------------------------------ prices and the spend ledger
// gpt-6-luna Standard list price per million tokens, short context (developers.openai.com/api/docs/pricing, read 2026-11-06, T1):
// input 0.10, cached input 0.01, cache write (30m) 0.125, output 0.50. A token is billed once: uncached, cached read or write.
export const PRICE = { in: 0.10, cached: 0.01, write: 0.125, out: 0.50 };
export const BUDGET = Number(process.env.HY_BUDGET || 12);   // back half budget (PACKET-back.md)
const LEDGER = path.join(ROOT, 'runs-back', 'spend.jsonl');
export const spentSoFar = () => (fs.existsSync(LEDGER) ? fs.readFileSync(LEDGER, 'utf8').trim().split('\n').filter(Boolean).reduce((a, l) => a + JSON.parse(l).usd, 0) : 0);
export const costOf = u => ((u.prompt_tokens - u.cached - u.write) * PRICE.in + u.cached * PRICE.cached + u.write * PRICE.write + u.completion_tokens * PRICE.out) / 1e6;

const sleep = ms => new Promise(r => setTimeout(r, ms));

/**
 * makeRunner({run, outDir, front}) -> { ask, wave, metrics, close }
 * ask({wave, job, snapshot, task, schema, shard}): system = front + snapshot, user = task, strict json_schema.
 * wave(name, jobs, work, {shards}): one warm-up call per cache shard first (writes the new front to the cache), then the rest,
 * at most `concurrency` in flight.
 */
export function makeRunner({ run, outDir, front, model = 'gpt-6-luna', effort = 'low', concurrency = 48, maxShards = 24 }) {
  const KEY = process.env.OPENAI_API_KEY || process.env.OPENAI_API;
  if (!KEY) { console.error('OpenAI key missing (OPENAI_API_KEY / OPENAI_API)'); process.exit(2); }
  fs.mkdirSync(outDir, { recursive: true });
  const before = spentSoFar();
  const metrics = { run, model, effort, price_per_million: PRICE, concurrency, started: new Date().toISOString(), front_tokens: countTokens(front), waves: {} };
  const log = fs.createWriteStream(path.join(outDir, 'calls.jsonl'), { flags: 'a' });
  const answers = fs.createWriteStream(path.join(outDir, 'answers.jsonl'), { flags: 'a' });
  const shardsOf = new Map();
  let spent = 0, stopped = false, seq = 0;
  const stats = w => (metrics.waves[w] ??= { calls: 0, ok: 0, failed: 0, transport_retries: 0, rate_limited: 0, prompt_tokens: 0, cached_tokens: 0, cache_write_tokens: 0, output_tokens: 0, reasoning_tokens: 0, cost_usd: 0 });

  async function ask({ wave, job, snapshot = '', task, schema, shard = 0, cacheWave, effort: callEffort }) {
    const st = stats(wave);
    const system = front + (snapshot ? '\n\n' + snapshot : '');
    const messages = [{ role: 'system', content: system }, { role: 'user', content: task }];
    const cw = cacheWave ?? wave;
    const cacheKey = `hy-${run}-${cw}-${shard % (shardsOf.get(cw) ?? 1)}`;
    const id = ++seq; st.calls++;
    for (let attempt = 1; attempt <= 6; attempt++) {
      if (stopped) break;
      let status = 0, body = null, err = '', retryAfter = 0;
      const ta = Date.now();
      try {
        const res = await fetch('https://api.openai.com/v1/chat/completions', {
          method: 'POST', headers: { Authorization: 'Bearer ' + KEY, 'Content-Type': 'application/json' },
          body: JSON.stringify({ model, messages, reasoning_effort: callEffort ?? effort, prompt_cache_key: cacheKey,
            response_format: { type: 'json_schema', json_schema: { name: schema.name, strict: true, schema: schema.schema } } }),
          signal: AbortSignal.timeout(900_000),
        });
        status = res.status; retryAfter = Number(res.headers.get('retry-after')) || 0;
        body = await res.json().catch(() => null);
        if (!res.ok) err = String(body?.error?.message ?? 'http ' + status).slice(0, 300);
      } catch (e) { err = String(e?.message || e).slice(0, 300); }
      const u = body?.usage;
      let usage = null;
      if (u) {
        usage = { prompt_tokens: u.prompt_tokens ?? 0, cached_tokens: u.prompt_tokens_details?.cached_tokens ?? 0, cache_write_tokens: u.prompt_tokens_details?.cache_write_tokens ?? 0, completion_tokens: u.completion_tokens ?? 0, reasoning_tokens: u.completion_tokens_details?.reasoning_tokens ?? 0 };
        const c = costOf({ prompt_tokens: usage.prompt_tokens, cached: usage.cached_tokens, write: usage.cache_write_tokens, completion_tokens: usage.completion_tokens });
        spent += c; st.cost_usd += c; st.prompt_tokens += usage.prompt_tokens; st.cached_tokens += usage.cached_tokens; st.cache_write_tokens += usage.cache_write_tokens; st.output_tokens += usage.completion_tokens; st.reasoning_tokens += usage.reasoning_tokens;
        if (before + spent > BUDGET && !stopped) { stopped = true; console.log(`BUDGET STOP: $${(before + spent).toFixed(2)} > $${BUDGET}`); }
      }
      let content = status === 200 ? body?.choices?.[0]?.message?.content ?? null : null;
      let parsed = null;
      if (content != null) { try { parsed = JSON.parse(content); } catch { err = 'unparsed answer'; } }
      log.write(JSON.stringify({ id, wave, job, attempt, shard: cacheKey, status, ms: Date.now() - ta, ...(usage ?? {}),
        cached_share: usage ? +(usage.cached_tokens / Math.max(1, usage.prompt_tokens)).toFixed(4) : null,
        finish: body?.choices?.[0]?.finish_reason ?? null, ...(err ? { error: err } : {}) }) + '\n');
      if (parsed) { st.ok++; answers.write(JSON.stringify({ id, wave, job, answer: parsed }) + '\n'); return parsed; }
      if (status === 200 || [400, 401, 403, 404].includes(status)) break;   // an answer that does not parse is logged, never re-asked
      st.transport_retries++; if (status === 429) st.rate_limited++;
      await sleep(retryAfter ? retryAfter * 1000 : Math.min(60_000, 1500 * 2 ** attempt) * (0.5 + Math.random()));
    }
    st.failed++;
    return null;
  }

  async function wave(wname, jobs, work, { shards, inFlight = concurrency } = {}) {   // inFlight: back waves that run side by side split the 48
    const t0 = Date.now(), results = new Array(jobs.length);
    const n = Math.max(1, Math.min(maxShards, shards ?? Math.ceil(jobs.length / 30)));
    shardsOf.set(wname, n);
    let done = 0;
    const runOne = async i => { results[i] = await work(jobs[i], i, i % n); if (++done % 100 === 0 || done === jobs.length) console.log(`  ${wname}: ${done}/${jobs.length}  run $${spent.toFixed(3)}`); };
    const warm = jobs.map((_, i) => i).slice(0, n);
    await Promise.all(warm.map(runOne));
    const rest = jobs.map((_, i) => i).slice(n);
    let next = 0;
    await Promise.all(Array.from({ length: Math.min(inFlight, rest.length) }, async () => { while (next < rest.length && !stopped) await runOne(rest[next++]); }));
    stats(wname).wall_ms = Date.now() - t0; stats(wname).shards = n;
    save();
    return results;
  }

  function save() {
    const tot = Object.values(metrics.waves).reduce((a, w) => { for (const [k, v] of Object.entries(w)) if (typeof v === 'number' && k !== 'shards') a[k] = (a[k] ?? 0) + v; return a; }, {});
    metrics.total = { ...tot, cached_share: +(tot.cached_tokens / Math.max(1, tot.prompt_tokens)).toFixed(4), cost_usd: +spent.toFixed(4), uncached_equivalent_usd: +((tot.prompt_tokens * PRICE.in + tot.output_tokens * PRICE.out) / 1e6).toFixed(4) };
    metrics.stopped_by_budget = stopped;
    fs.writeFileSync(path.join(outDir, 'metrics.json'), JSON.stringify(metrics, null, 2));
  }
  async function close() {
    save();
    fs.mkdirSync(path.dirname(LEDGER), { recursive: true });
    fs.appendFileSync(LEDGER, JSON.stringify({ run, at: new Date().toISOString(), usd: +spent.toFixed(5) }) + '\n');
    await Promise.all([new Promise(r => log.end(r)), new Promise(r => answers.end(r))]);
  }
  return { ask, wave, metrics, save, close, spent: () => spent, stopped: () => stopped };
}
