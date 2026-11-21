// Hybrid call runner for the service: same call surface as hybrid/src/lib.mjs makeRunner (ask / wave / metrics), but every
// model call goes through callModel (pregraph/pregraph.mjs), so it gets the governor, the 180 s request timeout, transport
// retries, the per-project provider task ledger (an answered call is read back from its receipt, never paid twice) and
// config.callModel for tests. Code only chooses inputs and measures: an answer is parsed, never checked, gated or re-asked.
import fs from 'node:fs';
import path from 'node:path';
import { callModel } from './model-governor.mjs';

// gpt-6-luna Standard list price per million tokens (same numbers as hybrid/src/lib.mjs PRICE, which is frozen).
export const PRICE = { in: 0.10, cached: 0.01, write: 0.125, out: 0.50 };
const DEFAULT_REQUEST_MS = 180_000;
// Fan-out: config.hybridConcurrency, else env SA_HYBRID_CONCURRENCY, else 48 (unchanged default).
const envConcurrency = () => { const n = Math.floor(Number(process.env.SA_HYBRID_CONCURRENCY)); return Number.isFinite(n) && n >= 1 ? n : null; };

/**
 * Adaptive concurrency for the whole run (every wave shares it): a 429 halves the number of calls allowed at once (at most once
 * per cooldownMs, never below 1); successes creep it back up by one per `current` successes, never above the configured fan-out.
 * Calls wait for a slot before they are sent. rate.* is copied into metrics.rate (visible in story_atom_run).
 */
export function createRateControl(max, { cooldownMs = 2000, now = Date.now } = {}) {
  const rate = { configured: max, current: max, lowest: max, waits_429: 0, waits_5xx: 0, waited_ms: 0 };
  let active = 0, okRun = 0, lastCut = -Infinity;
  const queue = [];
  const wake = () => { while (queue.length && active < rate.current) { active++; queue.shift()(); } };
  return {
    rate,
    acquire: () => (active < rate.current ? (active++, Promise.resolve()) : new Promise(r => queue.push(r))),
    release: () => { active--; wake(); },
    throttled: ({ status, wait_ms }) => {
      rate.waited_ms += wait_ms;
      if (status !== 429) { rate.waits_5xx++; return; }
      rate.waits_429++;
      if (now() - lastCut >= cooldownMs && rate.current > 1) { rate.current = Math.max(1, Math.floor(rate.current / 2)); rate.lowest = Math.min(rate.lowest, rate.current); lastCut = now(); okRun = 0; }
    },
    ok: () => { if (rate.current >= max) return; if (++okRun >= rate.current) { rate.current++; okRun = 0; wake(); } },
  };
}

export function makeServiceRunner({ config = {}, project_id, run = null, generation = 0, progress = null, outDir = null, front = '' }) {
  const model = config.hybridModel ?? 'gpt-6-luna', baseEffort = 'low', concurrency = config.hybridConcurrency ?? envConcurrency() ?? 48, maxShards = 24;
  if (outDir) fs.mkdirSync(outDir, { recursive: true });
  const rc = config.rateControl ?? createRateControl(concurrency, config.rateControlOptions);
  const metrics = { run: run?.id ?? run ?? null, project_id, generation, model, effort: baseEffort, price_per_million: PRICE, concurrency, started: new Date().toISOString(), waves: {}, failed_calls: [], rate: rc.rate };
  const shardsOf = new Map();
  let spent = 0, seq = 0;
  const stats = w => (metrics.waves[w] ??= { calls: 0, ok: 0, failed: 0, replayed: 0, prompt_tokens: 0, cached_tokens: 0, output_tokens: 0, cost_usd: 0 });
  const logLine = o => { if (outDir) fs.appendFileSync(path.join(outDir, 'calls.jsonl'), JSON.stringify(o) + '\n'); };
  // the parsed answers beside calls.jsonl, so a run folder can be re-measured or the writer replayed without paying again
  const logAnswer = o => { if (outDir) fs.appendFileSync(path.join(outDir, 'answers.jsonl'), JSON.stringify(o) + '\n'); };

  // `front` can be overridden per call: the front waves (W0-W2) and the back waves (W3-W5) read different instructions.
  async function ask({ wave, job, snapshot = '', task, schema, shard = 0, cacheWave, effort, front: callFront }) {
    const st = stats(wave), id = ++seq, ta = Date.now();
    st.calls++;
    const system = (callFront ?? front) + (snapshot ? '\n\n' + snapshot : '');
    const cw = cacheWave ?? wave;
    // The cache key names the call's generation/wave/shard, never the project: it is part of the provider task
    // ledger's call identity (model-governor callModel), and receipts must stay portable across projects so the
    // recovery preflight can replay a build inside its shadow project (Phase 3 finding, 2026-11-10: with the
    // project id in the key, every shadow replay missed its receipts and recovery always read cache-incomplete).
    const cacheKey = `hy-g${generation}-${cw}-${shard % (shardsOf.get(cw) ?? 1)}`;
    // The ledger is wrapped only to learn whether this call was paid or read back from a receipt (replays cost nothing).
    let fresh = !config.providerTaskLedger;
    const ledger = config.providerTaskLedger && { ...config.providerTaskLedger, runTask: (k, h, invoke, o) => config.providerTaskLedger.runTask(k, h, () => { fresh = true; return invoke(); }, o) };
    const cfg = { ...config, rateControl: rc, requestMs: config.requestMs ?? DEFAULT_REQUEST_MS, ...(ledger ? { providerTaskLedger: ledger } : {}) };
    let res = null, error = '';
    await rc.acquire();
    try {
      res = await callModel({ callType: 'hybrid_' + wave, model, system, prompt: task, effort: effort ?? baseEffort, cacheKey, config: cfg,
        responseFormat: { type: 'json_schema', json_schema: { name: schema.name, strict: true, schema: schema.schema } } });
    } catch (e) {
      if (e?.buildAbort) throw e;   // 401/403, an empty quota, a recovery miss: the whole build stops, not just this call
      error = String(e?.message || e).slice(0, 300);
    } finally { rc.release(); }
    let parsed = null;
    if (res) { try { parsed = JSON.parse(res.text); } catch { error = 'unparsed answer'; } }   // logged, never re-asked
    const usage = res && fresh ? { prompt_tokens: res.input ?? 0, cached_tokens: res.cached ?? 0, completion_tokens: res.output ?? 0 } : null;
    if (usage) {
      const c = ((usage.prompt_tokens - usage.cached_tokens) * PRICE.in + usage.cached_tokens * PRICE.cached + usage.completion_tokens * PRICE.out) / 1e6;
      spent += c; st.cost_usd += c; st.prompt_tokens += usage.prompt_tokens; st.cached_tokens += usage.cached_tokens; st.output_tokens += usage.completion_tokens;
    }
    if (res && !fresh) st.replayed++;
    logLine({ id, wave, job, ms: Date.now() - ta, ...(usage ?? {}), cached_share: usage ? +(usage.cached_tokens / Math.max(1, usage.prompt_tokens)).toFixed(4) : null, ...(res && !fresh ? { replayed: true } : {}), ...(error ? { error } : {}) });
    if (parsed) { st.ok++; logAnswer({ id, wave, job, answer: parsed }); return parsed; }
    st.failed++; metrics.failed_calls.push({ wave, job, error: error || 'no answer' });
    return null;
  }

  // One warm-up call per cache shard first (it writes the new front to the cache), then the rest, at most `inFlight` at once.
  async function wave(wname, jobs, work, { shards, inFlight = concurrency } = {}) {
    const t0 = Date.now(), results = new Array(jobs.length);
    const n = Math.max(1, Math.min(maxShards, shards ?? Math.ceil(jobs.length / 30)));
    shardsOf.set(wname, n);
    const runOne = async i => { results[i] = await work(jobs[i], i, i % n); };
    const idx = jobs.map((_, i) => i);
    await Promise.all(idx.slice(0, n).map(runOne));
    const rest = idx.slice(n);
    let next = 0;
    await Promise.all(Array.from({ length: Math.min(inFlight, rest.length) }, async () => { while (next < rest.length) await runOne(rest[next++]); }));
    stats(wname).wall_ms = Date.now() - t0; stats(wname).shards = n;
    save();
    if (progress) await progress(wname);
    return results;
  }

  function save() {
    const tot = Object.values(metrics.waves).reduce((a, w) => { for (const [k, v] of Object.entries(w)) if (typeof v === 'number' && k !== 'shards') a[k] = (a[k] ?? 0) + v; return a; }, {});
    metrics.total = { ...tot, cached_share: +((tot.cached_tokens ?? 0) / Math.max(1, tot.prompt_tokens ?? 0)).toFixed(4), cost_usd: +spent.toFixed(4) };
    if (outDir) fs.writeFileSync(path.join(outDir, 'metrics.json'), JSON.stringify(metrics, null, 2));
  }
  async function close() { save(); }
  return { ask, wave, metrics, save, close, spent: () => spent };
}
