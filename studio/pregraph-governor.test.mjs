// Incident 2026-10-29 (one pregraph build fired 454 provider calls in bursts and kept firing on 401s): the Studio engine copy's
// per-build call governor (studio/governor.mjs). Every test runs on a mocked fetch; no request leaves the process.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createGovernor, backoffMs, GOVERNOR_DEFAULTS } from './governor.mjs';
import { CONFIG, callModel, runPregraph, allowedModels } from './pregraph.mjs';

const json = (status, body = {}, headers = {}) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json', ...headers } });
const OK = () => json(200, { id: 'r', choices: [{ message: { content: '{}' } }], usage: { prompt_tokens: 1, completion_tokens: 1 } });
const later = (ms, v) => new Promise(r => setTimeout(() => r(v), ms));
const noSleep = () => Promise.resolve();

// A mocked provider: answer(n) -> Response for the n-th request; counts requests and the most in flight at once.
function provider(answer, delayMs = 5) {
  const p = { calls: 0, inFlight: 0, peak: 0, models: [] };
  p.fetch = async (url, init) => {
    p.calls++; p.inFlight++; p.peak = Math.max(p.peak, p.inFlight);
    try { p.models.push(JSON.parse(init.body).model); } catch { /* no body */ }
    try { return await later(delayMs, answer(p.calls)); } finally { p.inFlight--; }
  };
  return p;
}
const cfg = (p, gov) => ({ ...CONFIG, provider: 'openai', openaiKey: 'test', openaiBase: 'http://127.0.0.1:9/v1', fetch: p.fetch, governor: gov });
const ask = (config, model = 'gpt-6-luna') => callModel({ callType: 't', model, system: 's', prompt: 'p', maxTokens: 10, config });

test('FIX 1: concurrency is capped: 40 calls of one build never have more than 5 in flight', async () => {
  const p = provider(OK, 10);
  const gov = createGovernor({ maxInFlight: 5, budget: 100, models: ['gpt-6-luna'] });
  await Promise.all(Array.from({ length: 40 }, () => ask(cfg(p, gov))));
  assert.equal(p.calls, 40);
  assert.ok(p.peak <= 5, `peak in flight ${p.peak}`);
  assert.equal(gov.stats().peak_in_flight, 5);
});

test('defaults (Nik 2026-10-29): 1000 in flight, one retry, a 5000-call runaway budget, warm-up on', () => {
  assert.equal(GOVERNOR_DEFAULTS.maxInFlight, 1000);
  assert.equal(GOVERNOR_DEFAULTS.maxRetries, 1);
  assert.equal(GOVERNOR_DEFAULTS.budget, 5000);
  assert.equal(GOVERNOR_DEFAULTS.warmup, true);
  assert.equal(CONFIG.maxInFlight, GOVERNOR_DEFAULTS.maxInFlight);
});

test('warm-up: one call in flight until the first ok answer, then the full cap', async () => {
  const p = provider(OK, 10);
  const gov = createGovernor({ maxInFlight: 50, budget: 500, models: ['gpt-6-luna'] });
  await Promise.all(Array.from({ length: 200 }, () => ask(cfg(p, gov))));
  assert.equal(p.calls, 200);
  assert.equal(gov.stats().peak_in_flight, 50);
  assert.equal(gov.stats().warm, true);
});

test('warm-up: a bad key costs ONE request even with 1000 allowed in flight', async () => {
  const p = provider(() => json(401, { error: { message: 'unauthorized' } }), 10);
  const gov = createGovernor({ maxInFlight: 1000, budget: 5000, models: ['gpt-6-luna'] });
  const all = await Promise.allSettled(Array.from({ length: 300 }, () => ask(cfg(p, gov))));
  assert.equal(p.calls, 1);
  assert.ok(all.every(r => r.status === 'rejected'));
  assert.equal(gov.reason.code, 'auth_failed');
  assert.equal(gov.stats().warm, false);
});

test('FIX 2: a 500 is retried once by default (2 requests); maxRetries 3 still backs off exponentially', async () => {
  const p = provider(() => json(500, { error: { message: 'boom' } }), 1);
  const waits = [];
  const gov = createGovernor({ budget: 100, sleep: ms => { waits.push(ms); return Promise.resolve(); }, random: () => 0 });
  await assert.rejects(ask(cfg(p, gov)), /http 500/);
  assert.equal(p.calls, 2);
  assert.deepEqual(waits, [1000]);
  const p3 = provider(() => json(500, { error: { message: 'boom' } }), 1);
  const waits3 = [];
  const gov3 = createGovernor({ budget: 100, maxRetries: 3, sleep: ms => { waits3.push(ms); return Promise.resolve(); }, random: () => 0 });
  await assert.rejects(ask(cfg(p3, gov3)), /http 500/);
  assert.equal(p3.calls, 4);
  assert.deepEqual(waits3, [1000, 2000, 4000], 'exponential backoff');
});

test('FIX 2: backoff has jitter and honors Retry-After on 429; a Retry-After over the ceiling is not waited out', async () => {
  const o = { ...GOVERNOR_DEFAULTS };
  assert.equal(backoffMs(0, new Headers({ 'retry-after': '7' }), o, () => 0), 7000);
  assert.equal(backoffMs(0, new Headers({ 'retry-after-ms': '250' }), o, () => 0), 250);
  assert.equal(backoffMs(2, new Headers(), o, () => 1), 4000 + o.jitterMs);
  assert.equal(backoffMs(0, new Headers({ 'retry-after': '3600' }), o, () => 0), null);
  const p = provider(n => n === 1 ? json(429, { error: { code: 'rate_limit_exceeded' } }, { 'retry-after': '2' }) : OK(), 1);
  const waits = [];
  const gov = createGovernor({ budget: 10, sleep: ms => { waits.push(ms); return Promise.resolve(); }, random: () => 0 });
  await ask(cfg(p, gov));
  assert.equal(p.calls, 2);
  assert.deepEqual(waits, [2000]);
});

test('FIX 3: 400 and 404 are never retried (one request each); the build goes on', async () => {
  for (const status of [400, 404]) {
    const p = provider(() => json(status, { error: { message: 'bad' } }), 1);
    const gov = createGovernor({ budget: 10, sleep: noSleep });
    await assert.rejects(ask(cfg(p, gov)), new RegExp(`http ${status}`));
    assert.equal(p.calls, 1, `status ${status}`);
    assert.equal(gov.aborted, false);
  }
});

test('FIX 3: a 401 or 403 is never retried and aborts the whole build: queued calls are refused without a request', async () => {
  for (const status of [401, 403]) {
    const p = provider(() => json(status, { error: { message: 'no' } }), 20);
    const gov = createGovernor({ maxInFlight: 5, budget: 500, sleep: noSleep });
    const results = await Promise.allSettled(Array.from({ length: 64 }, () => ask(cfg(p, gov))));
    assert.ok(p.calls <= 5, `${status}: ${p.calls} requests`);
    assert.equal(gov.reason.code, 'auth_failed');
    assert.ok(results.every(r => r.status === 'rejected'));
    await assert.rejects(ask(cfg(p, gov)), { code: 'auth_failed' });
    assert.ok(p.calls <= 5);
  }
});

test('FIX 3: the local proxy\'s final answers stop the build: not_connected (401) and the spent call cap (403)', async () => {
  const cap = provider(() => json(403, { error: { code: 'spend_cap_reached' } }), 1);
  const g1 = createGovernor({ sleep: noSleep });
  await assert.rejects(ask(cfg(cap, g1)), { code: 'budget_exhausted' });
  const quota = provider(() => json(429, { error: { code: 'insufficient_quota' } }), 1);
  const g2 = createGovernor({ sleep: noSleep });
  await assert.rejects(ask(cfg(quota, g2)), { code: 'quota_exhausted' });
  assert.equal(cap.calls + quota.calls, 2);
});

test('FIX 4: the per-build call budget aborts the build at the budget, retries included', async () => {
  const p = provider(() => json(500, {}), 1);
  const gov = createGovernor({ maxInFlight: 5, budget: 10, sleep: noSleep });
  await Promise.allSettled(Array.from({ length: 30 }, () => ask(cfg(p, gov))));
  assert.equal(p.calls, 10);
  assert.equal(gov.reason.code, 'budget_exhausted');
});

test('FIX 5: one allow-listed model per role; any other model is refused before a request', async () => {
  assert.deepEqual(allowedModels({ stage1Model: 'gpt-6-luna', repairModel: 'openai/gpt-6-luna' }), ['gpt-6-luna']);
  const p = provider(OK, 1);
  const gov = createGovernor({ models: allowedModels(CONFIG) });
  await assert.rejects(ask(cfg(p, gov), 'gpt-4o'), { code: 'model_not_allowed' });
  assert.equal(p.calls, 0);
  // and outside a build (no governor) the same allow-list holds
  await assert.rejects(ask(cfg(p, undefined), 'o3'), { code: 'model_not_allowed' });
  assert.equal(p.calls, 0);
});

test('FIX 6: nothing is carried over: a new governor (a restart or a new build) starts empty, an aborted one stays aborted', async () => {
  const p = provider(() => json(401, {}), 1);
  const a = createGovernor({ sleep: noSleep });
  await assert.rejects(ask(cfg(p, a)), { code: 'auth_failed' });
  const b = createGovernor({ sleep: noSleep });
  assert.deepEqual({ calls: b.stats().calls, aborted: b.aborted }, { calls: 0, aborted: false });
});

// The free repro, end to end: a 256-time-point script, not signed in (every provider answer 401).
function fakeStoryAtom(points) {
  const pad = n => 'time_point_' + String(n).padStart(4, '0');
  const job = { job: 'job_1', stage: 'extract', time_points: `${pad(1)}..${pad(points)}`, forms: { characters: { known_nodes: [] } } };
  const calls = [];
  return { calls, call: async (name, args) => {
    calls.push(name);
    if (name === 'story_atom_next') return { structuredContent: job };
    if (name === 'story_atom_projects') return { structuredContent: { time_points: points } };
    if (name === 'story_atom_source') return { structuredContent: { source: args.time_points.map((id, i) => ({ time_point: id, order: Number(id.slice(-4)), text: 'Mara walks in. ' + i })) } };
    return { structuredContent: { accepted: true } };
  } };
}

test('REPRO: a whole pregraph build on 401 makes at most maxInFlight requests, never reaches Binding, and ends blocked', async () => {
  const p = provider(() => json(401, { error: { message: 'unauthorized' } }), 15);
  const events = [];
  const client = fakeStoryAtom(256);
  const out = await runPregraph({ client, project: 'project_x', report: e => events.push(e), config: { ...cfg(p), governor: undefined, defs: null } });
  assert.equal(out.blocked, true);
  assert.equal(out.done, false, 'a stopped build is never done (2026-10-29: it read "graph ready")');
  assert.equal(out.abort, 'auth_failed');
  assert.equal(p.calls, 1, `requests ${p.calls} (was 454 on 2026-10-29; warm-up holds a bad key to one)`);
  assert.equal(p.peak, 1);
  assert.ok(!events.some(e => e.type === 'stage2_mode'), 'Binding never starts after an auth failure');
  assert.ok(!client.calls.includes('story_atom_submit'), 'no empty answers are submitted');
});

test('REPRO: a build that keeps getting 500s stops at its budget', async () => {
  const p = provider(() => json(500, {}), 1);
  const client = fakeStoryAtom(256);
  const out = await runPregraph({ client, project: 'project_x', config: { ...cfg(p), governor: undefined, defs: null, callBudget: 20, waitPollMs: 1 } });
  // backoff sleeps are real here (1 s, 2 s, 4 s) but the budget ends the build first
  assert.equal(out.blocked, true);
  assert.equal(out.done, false);
  assert.equal(out.abort, 'budget_exhausted');
  assert.equal(p.calls, 20);
});
